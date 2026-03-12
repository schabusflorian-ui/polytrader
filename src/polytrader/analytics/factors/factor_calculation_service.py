"""
Factor Calculation Service - Tiered Scheduled Factor Calculations

This service runs factor calculations on a tiered schedule:
- Tier 1: Top 100 markets by volume → Every 15 minutes  
- Tier 2: All active markets → Every hour
- Tier 3: Category aggregates → Every hour (top of hour)

Architecture: Independent microservice that can scale separately from trading loop.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from polytrader.analytics.factors.factor_calculator import (
    BatchWhaleData,
    FactorCalculator,
    MarketDataAvailability,
    MarketFactors,
)
from polytrader.core.latency_tracker import get_latency_tracker
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.models import MarketModel
from polytrader.observability.alerts import get_alert_manager

logger = get_logger(__name__)

# Suppress APScheduler's noisy "missed job" warnings
# These fire when a job is late by >1 second, which is normal for busy async systems
logging.getLogger("apscheduler.executors.default").setLevel(logging.ERROR)
logging.getLogger("apscheduler.scheduler").setLevel(logging.ERROR)


def _is_transient_db_error(e: Exception) -> bool:
    """Detect transient database errors that are worth retrying with a fresh session."""
    err_str = str(e).lower()
    return any(phrase in err_str for phrase in (
        "connection is closed",
        "cannot switch to state",
        "invalid transaction",
        "terminating connection",
        "connection reset",
        "connection refused",
    ))


class FactorCalculationService:
    """
    Tiered factor calculation service with independent scheduling.
    
    This service calculates market factors on different schedules based on market value,
    ensuring high-value markets stay current while managing compute resources efficiently.
    """
    
    def __init__(
        self,
        database: Optional[Database] = None,
        tier1_interval_minutes: int = 15,
        tier2_interval_minutes: int = 60,
        aggregate_interval_minutes: int = 60,
        tier1_market_count: int = 100,
        tier1_max_concurrent: int = 10,
        tier2_max_concurrent: int = 20,
    ):
        """Initialize factor calculation service.

        Args:
            database: Database instance (uses global if None)
            tier1_interval_minutes: Interval for top markets (default: 15 min)
            tier2_interval_minutes: Interval for all markets (default: 60 min)
            aggregate_interval_minutes: Interval for category aggregates (default: 60 min)
            tier1_market_count: Number of markets in tier 1 (default: 100)
            tier1_max_concurrent: Max concurrent Tier 1 calculations (default: 10)
            tier2_max_concurrent: Max concurrent Tier 2 calculations (default: 20, can increase to 25-30)
        """
        self.database = database or get_database()
        # Configure scheduler with reasonable defaults for factor calculations
        self.scheduler = AsyncIOScheduler(
            job_defaults={
                # If a job is late by <60s, run it anyway (factor calc can be slow)
                "misfire_grace_time": 60,
                # If multiple runs were missed, only run once
                "coalesce": True,
                # Don't allow same job to run concurrently
                "max_instances": 1,
            }
        )
        self.tier1_interval = tier1_interval_minutes
        self.tier2_interval = tier2_interval_minutes
        self.aggregate_interval = aggregate_interval_minutes
        self.tier1_count = tier1_market_count
        self.tier1_max_concurrent = tier1_max_concurrent
        self.tier2_max_concurrent = tier2_max_concurrent
        self.is_running = False

        # Tier 2 completion tracking for tier-aware health checks
        self._last_tier2_completion: Optional[datetime] = None

        # Phase 4: Incremental update tracking
        self._enable_incremental_updates = True  # Feature flag
        self._incremental_cache_hits = 0
        self._incremental_cache_misses = 0

        logger.info(
            "factor_calculation_service_initialized",
            tier1_interval=tier1_interval_minutes,
            tier2_interval=tier2_interval_minutes,
            tier1_count=tier1_market_count,
            tier1_max_concurrent=tier1_max_concurrent,
            tier2_max_concurrent=tier2_max_concurrent,
            incremental_updates=self._enable_incremental_updates,
        )
    
    async def _batch_fetch_tma_freshness(
        self,
        market_ids: List[str],
        session: AsyncSession,
    ) -> dict[str, datetime]:
        """Batch-fetch latest trader_market_activity update time per market.

        Runs ONE query instead of N per-market queries. Used by
        _needs_recalculation() to detect markets with whale/smart_money data
        changes even when no OHLCV data exists.

        Args:
            market_ids: List of market IDs to check.
            session: Database session.

        Returns:
            Dict mapping market_id -> latest TMA update timestamp.
            Markets with no TMA data are omitted.
        """
        if not market_ids:
            return {}

        try:
            query = text("""
                SELECT
                    market_id,
                    MAX(GREATEST(
                        COALESCE(updated_at, '1970-01-01'::timestamptz),
                        COALESCE(last_trade_timestamp, '1970-01-01'::timestamptz)
                    )) AS latest_activity
                FROM trader_market_activity
                WHERE market_id = ANY(:market_ids)
                GROUP BY market_id
            """)
            result = await session.execute(query, {"market_ids": market_ids})
            rows = result.fetchall()

            return {
                row.market_id: row.latest_activity
                for row in rows
                if row.latest_activity is not None
            }
        except Exception as e:
            logger.warning(
                "tma_freshness_batch_failed",
                error=str(e),
                market_count=len(market_ids),
            )
            return {}

    async def _pre_screen_data_availability(
        self,
        market_ids: List[str],
        session: AsyncSession,
    ) -> MarketDataAvailability:
        """Batch-determine which markets have whale/flow/trade data.

        Runs 3 lightweight DISTINCT queries ONCE before the per-market loop.
        Markets without data for a given factor skip those factor calculations
        entirely, avoiding expensive full-table scans on empty results.

        Args:
            market_ids: All market IDs in this tier run.
            session: Database session.

        Returns:
            MarketDataAvailability with sets of market IDs that have data.
        """
        if not market_ids:
            return MarketDataAvailability()

        availability = MarketDataAvailability()

        try:
            # Query 1: Markets with whale_position_snapshots (last 30 days)
            # Bridge: whale_position_snapshots.market_id stores hex CTF condition_ids,
            # but factor service uses numeric markets.id. Join via markets.condition_id.
            # See G-054: same class of token_id vs condition_id mismatch.
            whale_query = text("""
                SELECT DISTINCT m.id AS market_id
                FROM markets m
                JOIN whale_position_snapshots wps ON wps.market_id = m.condition_id
                WHERE m.id = ANY(:market_ids)
                  AND m.condition_id IS NOT NULL
                  AND wps.snapshot_timestamp >= NOW() - INTERVAL '30 days'
            """)
            result = await session.execute(whale_query, {"market_ids": market_ids})
            availability.whale_markets = {row[0] for row in result.fetchall()}
        except Exception as e:
            logger.warning("pre_screen_whale_failed", error=str(e)[:200])

        try:
            # Query 2: Markets with market_flow_metrics (last 1 hour)
            # Uses idx_flow_market_time(market_id, timestamp DESC)
            flow_query = text("""
                SELECT DISTINCT market_id
                FROM market_flow_metrics
                WHERE market_id = ANY(:market_ids)
                  AND timestamp >= NOW() - INTERVAL '1 hour'
            """)
            result = await session.execute(flow_query, {"market_ids": market_ids})
            availability.flow_markets = {row[0] for row in result.fetchall()}
        except Exception as e:
            logger.warning("pre_screen_flow_failed", error=str(e)[:200])

        # Query 3 (trades) removed — steam_move + reverse_line factors removed

        logger.info(
            "data_availability_pre_screened",
            total_markets=len(market_ids),
            whale_markets=len(availability.whale_markets),
            flow_markets=len(availability.flow_markets),
        )

        return availability

    async def _batch_load_whale_data(
        self,
        whale_market_ids: List[str],
        session: AsyncSession,
    ) -> BatchWhaleData:
        """Batch-load whale positions and position changes for all whale markets.

        Runs 2 queries scanning whale_position_snapshots ONCE across all markets,
        replacing N×5 per-market scans of the 8.9GB table.

        IMPORTANT: whale_position_snapshots.market_id stores hex CTF condition_ids
        (from Polymarket CLOB API), NOT numeric markets.id. Both queries bridge
        via markets.condition_id, returning results keyed by numeric market_id
        for compatibility with the factor calculator. See G-054.

        Args:
            whale_market_ids: Numeric market IDs that have whale data (from pre-screening).
            session: Database session.

        Returns:
            BatchWhaleData with positions and changes keyed by numeric market_id.
        """
        from collections import defaultdict
        from decimal import Decimal

        from polytrader.analytics.factors.crowding_detector import WhalePosition
        from polytrader.analytics.factors.smart_money_momentum import PositionChange

        result = BatchWhaleData()

        if not whale_market_ids:
            return result

        # --- Batch Query A: Latest whale positions (for crowding_detector) ---
        # Bridge: markets.condition_id maps numeric market_id → hex condition_id
        # used in whale_position_snapshots. Results keyed by numeric market_id.
        try:
            positions_query = text("""
                WITH market_bridge AS (
                    SELECT id AS market_id, condition_id
                    FROM markets
                    WHERE id = ANY(:whale_market_ids)
                      AND condition_id IS NOT NULL
                ),
                latest_snapshot AS (
                    SELECT wps.whale_address, mb.market_id,
                           wps.market_id AS condition_id,
                           MAX(wps.snapshot_timestamp) AS max_ts
                    FROM whale_position_snapshots wps
                    JOIN market_bridge mb ON wps.market_id = mb.condition_id
                    WHERE wps.snapshot_timestamp >= NOW() - INTERVAL '30 days'
                    GROUP BY wps.whale_address, mb.market_id, wps.market_id
                )
                SELECT
                    tp.trader_id,
                    ls.market_id,
                    tma.total_volume,
                    COALESCE(tma.total_volume / NULLIF(tma.total_trades, 0), 0) AS avg_position_value,
                    tma.last_trade_timestamp AS last_activity,
                    CASE WHEN COALESCE(SUM(wps.shares), 0) > 0 THEN 'LONG' ELSE 'SHORT' END AS direction
                FROM latest_snapshot ls
                JOIN whale_position_snapshots wps
                    ON wps.whale_address = ls.whale_address
                   AND wps.market_id = ls.condition_id
                   AND wps.snapshot_timestamp = ls.max_ts
                JOIN trader_profiles tp ON ls.whale_address = tp.trader_id
                JOIN trader_market_activity tma
                    ON tp.trader_id = tma.trader_id AND tma.market_id = ls.market_id
                WHERE tp.trader_tier = 'whale'
                  AND tp.api_last_updated > NOW() - INTERVAL '7 days'
                  AND tma.last_trade_timestamp > NOW() - INTERVAL '30 days'
                  AND tma.total_volume > 0
                GROUP BY tp.trader_id, ls.market_id, tma.total_volume, tma.total_trades,
                         tma.last_trade_timestamp
            """)
            rows = await session.execute(
                positions_query, {"whale_market_ids": whale_market_ids}
            )
            positions_by_market: dict[str, list] = defaultdict(list)
            for row in rows.fetchall():
                if row.direction:
                    positions_by_market[row.market_id].append(
                        WhalePosition(
                            trader_id=row.trader_id,
                            volume=Decimal(str(row.total_volume)),
                            position_size=Decimal(str(row.avg_position_value)),
                            direction=row.direction,
                            entry_time=row.last_activity,
                        )
                    )
            result.positions = dict(positions_by_market)
            logger.info(
                "batch_whale_positions_loaded",
                markets_with_positions=len(result.positions),
                total_positions=sum(len(v) for v in result.positions.values()),
            )
        except Exception as e:
            logger.warning("batch_whale_positions_failed", error=str(e)[:200])

        # --- Batch Query B: Position changes (for sentiment_divergence + smart_money_momentum) ---
        # Same bridge pattern: numeric market_ids → hex condition_ids via markets table.
        try:
            changes_query = text("""
                WITH market_bridge AS (
                    SELECT id AS market_id, condition_id
                    FROM markets
                    WHERE id = ANY(:whale_market_ids)
                      AND condition_id IS NOT NULL
                ),
                position_snapshots AS (
                    SELECT
                        wps.whale_address AS trader_id,
                        mb.market_id,
                        tp.trader_tier,
                        wps.snapshot_timestamp,
                        SUM(wps.shares) AS position_size
                    FROM whale_position_snapshots wps
                    JOIN market_bridge mb ON wps.market_id = mb.condition_id
                    JOIN trader_profiles tp ON wps.whale_address = tp.trader_id
                    WHERE wps.snapshot_timestamp >= NOW() - INTERVAL '24 hours'
                      AND tp.trader_tier = ANY(ARRAY['whale', 'profitable', 'casual', 'active'])
                    GROUP BY wps.whale_address, mb.market_id, tp.trader_tier, wps.snapshot_timestamp
                ),
                with_lag AS (
                    SELECT *,
                        LAG(position_size) OVER (
                            PARTITION BY trader_id, market_id ORDER BY snapshot_timestamp
                        ) AS prev_size
                    FROM position_snapshots
                )
                SELECT
                    market_id,
                    trader_id,
                    trader_tier,
                    snapshot_timestamp,
                    COALESCE(position_size, 0) - COALESCE(prev_size, 0) AS size_delta,
                    CASE
                        WHEN prev_size IS NULL AND position_size > 0 THEN 'new_position'
                        WHEN prev_size > 0 AND position_size > prev_size THEN 'increase'
                        WHEN prev_size > 0 AND position_size < prev_size AND position_size > 0 THEN 'decrease'
                        WHEN prev_size > 0 AND (position_size IS NULL OR position_size = 0) THEN 'closed'
                        ELSE 'no_change'
                    END AS change_type
                FROM with_lag
                WHERE prev_size IS NOT NULL
                  AND COALESCE(position_size, 0) <> COALESCE(prev_size, 0)
                ORDER BY market_id, trader_id, snapshot_timestamp
            """)
            rows = await session.execute(
                changes_query, {"whale_market_ids": whale_market_ids}
            )
            changes_by_market: dict[str, list] = defaultdict(list)
            for row in rows.fetchall():
                changes_by_market[row.market_id].append(
                    PositionChange(
                        trader_id=row.trader_id,
                        trader_tier=row.trader_tier,
                        size_delta=Decimal(str(row.size_delta)),
                        timestamp=row.snapshot_timestamp,
                        change_type=row.change_type,
                    )
                )
            result.changes = dict(changes_by_market)
            logger.info(
                "batch_whale_changes_loaded",
                markets_with_changes=len(result.changes),
                total_changes=sum(len(v) for v in result.changes.values()),
            )
        except Exception as e:
            logger.warning("batch_whale_changes_failed", error=str(e)[:200])

        return result

    async def _batch_needs_recalculation(
        self,
        market_outcome_pairs: list,
        session,
        tma_freshness: Optional[dict[str, datetime]] = None,
    ) -> set[str]:
        """Batch-determine which markets need recalculation.

        Replaces N per-market _needs_recalculation() calls with 2 batch queries.
        Checks BOTH OHLCV bars AND trader_market_activity (TMA) freshness.

        Args:
            market_outcome_pairs: List of (MarketModel, outcome_id) tuples.
            session: Database session.
            tma_freshness: Pre-fetched dict of {market_id: latest_tma_timestamp}.

        Returns:
            Set of market_ids that need recalculation.
        """
        all_market_ids = [m.id for m, _ in market_outcome_pairs]

        if not self._enable_incremental_updates or not all_market_ids:
            return set(all_market_ids)

        try:
            # Batch query 1: Latest factor updated_at per market (1 query for all)
            factor_query = text("""
                SELECT DISTINCT ON (market_id) market_id, updated_at
                FROM market_factor_scores
                WHERE market_id = ANY(:market_ids)
                ORDER BY market_id, updated_at DESC
            """)
            factor_rows = (await session.execute(
                factor_query, {"market_ids": all_market_ids}
            )).fetchall()
            last_factor_map: dict[str, datetime] = {
                row.market_id: row.updated_at for row in factor_rows
            }

            # Batch query 2: Latest OHLCV timestamp per market (1 query for all)
            ohlcv_query = text("""
                SELECT DISTINCT ON (market_id) market_id, timestamp
                FROM ohlcv_bars
                WHERE market_id = ANY(:market_ids)
                ORDER BY market_id, timestamp DESC
            """)
            ohlcv_rows = (await session.execute(
                ohlcv_query, {"market_ids": all_market_ids}
            )).fetchall()
            last_ohlcv_map: dict[str, datetime] = {
                row.market_id: row.timestamp for row in ohlcv_rows
            }

            # Determine which markets need recalculation
            needs_recalc: set[str] = set()
            for market_id in all_market_ids:
                last_factor = last_factor_map.get(market_id)
                if not last_factor:
                    # No previous calculation — must calculate
                    needs_recalc.add(market_id)
                    continue

                # Check OHLCV freshness
                last_ohlcv = last_ohlcv_map.get(market_id)
                if last_ohlcv is not None and last_ohlcv > last_factor:
                    needs_recalc.add(market_id)
                    continue

                # Check TMA freshness (from batch-prefetched data)
                if tma_freshness:
                    last_tma = tma_freshness.get(market_id)
                    if last_tma is not None and last_tma > last_factor:
                        needs_recalc.add(market_id)

            return needs_recalc

        except Exception as e:
            logger.warning(
                "batch_incremental_check_failed",
                error=str(e),
                market_count=len(all_market_ids),
            )
            # On error, default to recalculating all (safe fallback)
            return set(all_market_ids)

    async def _needs_recalculation(
        self,
        market_id: str,
        outcome_id: str,
        session,
        tma_freshness: Optional[dict[str, datetime]] = None,
    ) -> bool:
        """Check if market needs recalculation based on data freshness.

        Phase 4 optimization: Skip calculation if no new data since last run.
        Checks BOTH OHLCV bars AND trader_market_activity (TMA) freshness.

        .. deprecated::
            Use _batch_needs_recalculation() for tier runs. This per-market
            version is kept for backward compatibility with callers that
            process single markets.

        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            session: Database session
            tma_freshness: Pre-fetched dict of {market_id: latest_tma_timestamp}.
                           If None, TMA check is skipped (backward compatible).

        Returns:
            True if recalculation needed, False if can use cached factors
        """
        if not self._enable_incremental_updates:
            return True  # Feature disabled, always recalculate

        try:
            from polytrader.data.storage.factor_models import MarketFactorScoreModel
            from polytrader.data.storage.models import OHLCVBarModel

            # Get last factor calculation time
            last_factor_query = (
                select(MarketFactorScoreModel.updated_at)
                .where(MarketFactorScoreModel.market_id == market_id)
                .order_by(MarketFactorScoreModel.updated_at.desc())
                .limit(1)
            )
            result = await session.execute(last_factor_query)
            last_factor_calc = result.scalar_one_or_none()

            if not last_factor_calc:
                # No previous calculation - must calculate
                return True

            # Check 1: OHLCV freshness
            last_data_query = (
                select(OHLCVBarModel.timestamp)
                .where(
                    OHLCVBarModel.market_id == market_id,
                    OHLCVBarModel.outcome_id == outcome_id,
                )
                .order_by(OHLCVBarModel.timestamp.desc())
                .limit(1)
            )
            result = await session.execute(last_data_query)
            last_ohlcv_update = result.scalar_one_or_none()

            ohlcv_changed = (
                last_ohlcv_update is not None
                and last_ohlcv_update > last_factor_calc
            )

            # Check 2: TMA freshness (uses batch-prefetched data)
            tma_changed = False
            if tma_freshness is not None:
                last_tma_update = tma_freshness.get(market_id)
                if last_tma_update is not None and last_tma_update > last_factor_calc:
                    tma_changed = True

            # Recalculate if EITHER data source has new data
            return ohlcv_changed or tma_changed

        except Exception as e:
            logger.debug(
                "incremental_check_failed",
                market_id=market_id,
                error=str(e),
            )
            # On error, default to recalculating (safe fallback)
            return True

    async def _touch_verified_factors(
        self,
        market_ids: list[str],
        verified_at: datetime,
    ) -> None:
        """Batch-update updated_at on factor records whose data was verified fresh.

        When _needs_recalculation() returns False (no new OHLCV/TMA data),
        the factor values are still valid but their updated_at stays stale.
        The signal engine's staleness circuit breaker uses updated_at to
        decide if factors are too old. This method tells it: "the factor
        service verified these factors are still valid at this time."

        Uses a single SQL UPDATE with a subquery for efficiency.
        """
        if not market_ids:
            return

        try:
            async with self.database.async_session() as session:
                # Update updated_at on the latest factor record per market.
                # DISTINCT ON picks the most recent score_date per market_id.
                await session.execute(
                    text("""
                        UPDATE market_factor_scores
                        SET updated_at = :verified_at
                        WHERE id IN (
                            SELECT DISTINCT ON (market_id) id
                            FROM market_factor_scores
                            WHERE market_id = ANY(:market_ids)
                            ORDER BY market_id, score_date DESC
                        )
                    """),
                    {"verified_at": verified_at, "market_ids": market_ids},
                )
                await session.commit()
                logger.debug(
                    "verified_factors_touched",
                    market_count=len(market_ids),
                )
        except Exception as e:
            logger.warning(
                "verified_factors_touch_failed",
                error=str(e),
                market_count=len(market_ids),
            )

    @staticmethod
    def _log_factor_coverage(
        factors_dict: dict,
        tier: str,
    ) -> None:
        """Log per-factor None rates for a batch of computed factors.

        Provides visibility into data gaps — factors that return None for most
        markets indicate underlying data issues (e.g. whale factors returning
        None due to missing whale_position_snapshots).
        """
        if not factors_dict:
            return

        # Factor names to check — includes Phase 3-5 risk management factors
        # that are CRITICAL for safe trading (crowding, divergence, etc.)
        check_factors = [
            # Phase 1: Core factors
            "momentum_factor", "volatility_factor", "liquidity_factor",
            "volume_factor", "time_to_close_factor", "market_age_factor",
            # Phase 2: Trading behavior + cross-market
            "smart_money_factor", "whale_activity_factor",
            "flow_imbalance_factor", "orderbook_pressure_factor",
            # Phase 3: Professional whale risk factors
            "sentiment_divergence_factor", "crowding_risk_factor",
            "smart_money_momentum_factor", "tier_performance_factor",
            # Phase 4: Microstructure
            "price_impact_asymmetry_factor", "liquidity_score_micro_factor",
            "toxicity_score_micro_factor",
            # Phase 5: Sharp money intelligence
            "steam_move_factor", "reverse_line_factor",
        ]

        total = len(factors_dict)
        coverage = {}
        for fname in check_factors:
            non_none = sum(
                1 for f in factors_dict.values()
                if getattr(f, fname, None) is not None
            )
            coverage[fname] = round(non_none / total * 100, 1)

        logger.info(
            "factor_coverage",
            tier=tier,
            total_markets=total,
            **coverage,
        )

    async def start(self):
        """Start the factor calculation service with scheduled jobs."""
        if self.is_running:
            logger.warning("factor_calculation_service_already_running")
            return
        
        # Tier 1: Top markets (high-frequency)
        self.scheduler.add_job(
            self._calculate_tier1_markets,
            'interval',
            minutes=self.tier1_interval,
            id='factor_calc_tier1',
            replace_existing=True,
            next_run_time=datetime.now()  # Run immediately on start
        )
        
        # Tier 2: All markets (moderate frequency)
        # Run immediately on start to build factor coverage quickly
        self.scheduler.add_job(
            self._calculate_all_markets,
            'interval',
            minutes=self.tier2_interval,
            id='factor_calc_tier2',
            replace_existing=True,
            next_run_time=datetime.now()  # Run immediately on start
        )
        
        # Tier 3: Category aggregates (hourly)
        self.scheduler.add_job(
            self._aggregate_category_factors,
            'cron',
            minute=0,  # Top of every hour
            id='factor_aggregate',
            replace_existing=True
        )

        # NOTE: Fresh wallet signal conversion moved to insider-detection service
        # which also runs NewTraderDetector (the source of fresh_wallet_alerts).
        # Running the converter here without the detector is pointless.
        # See scripts/agents/run_insider_detection_pipeline.py

        # Health check: Monitor factor freshness coverage
        self.scheduler.add_job(
            self._check_factor_health,
            'interval',
            minutes=15,
            id='factor_health_check',
            replace_existing=True,
            next_run_time=datetime.now()  # Run immediately on start
        )

        # Add listeners to catch job events (APScheduler swallows exceptions by default)
        def job_error_listener(event):
            if event.exception:
                logger.error(
                    "scheduled_job_failed",
                    job_id=event.job_id,
                    error=str(event.exception),
                    error_type=type(event.exception).__name__,
                    exc_info=True
                )

        def job_executed_listener(event):
            logger.info(
                "scheduled_job_executed",
                job_id=event.job_id,
                scheduled_run_time=str(event.scheduled_run_time) if event.scheduled_run_time else None,
            )

        from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED
        self.scheduler.add_listener(job_error_listener, EVENT_JOB_ERROR)
        self.scheduler.add_listener(job_executed_listener, EVENT_JOB_EXECUTED)

        self.scheduler.start()
        self.is_running = True

        logger.info(
            "factor_calculation_service_started",
            jobs_scheduled=len(self.scheduler.get_jobs())
        )
    
    async def stop(self):
        """Stop the factor calculation service."""
        if not self.is_running:
            return
        
        self.scheduler.shutdown(wait=True)
        self.is_running = False
        logger.info("factor_calculation_service_stopped")
    
    async def _get_top_markets(
        self,
        session: AsyncSession,
        limit: int = 100
    ) -> List[tuple[MarketModel, str]]:
        """Get top N markets by 24h volume with their primary outcome.

        Excludes expired markets (end_date in the past) and hex IDs to match
        the trading loop's list_open() filter. Without this, zombie markets
        (status='open' but expired) occupy top-volume slots and the factor
        service wastes compute on markets the trading loop will never evaluate.

        Returns:
            List of (market, outcome_id) tuples
        """
        now = datetime.now(timezone.utc)
        query = (
            select(MarketModel)
            .where(
                MarketModel.status == 'open',
                ~MarketModel.id.like('0x%'),
                (MarketModel.end_date.is_(None)) | (MarketModel.end_date > now),
            )
            .order_by(MarketModel.volume_24h.desc())
            .limit(limit)
            .options(joinedload(MarketModel.outcomes))
        )
        
        result = await session.execute(query)
        markets = result.unique().scalars().all()
        
        market_outcome_pairs = []
        for market in markets:
            if market.outcomes and len(market.outcomes) > 0:
                outcome_id = market.outcomes[0].id
                market_outcome_pairs.append((market, outcome_id))
        
        return market_outcome_pairs
    
    async def _get_all_active_markets(
        self,
        session: AsyncSession,
        min_liquidity: float = 100.0
    ) -> List[tuple[MarketModel, str]]:
        """Get all active markets above minimum liquidity.

        Excludes expired markets and hex IDs (same as _get_top_markets).

        Returns:
            List of (market, outcome_id) tuples
        """
        now = datetime.now(timezone.utc)
        query = (
            select(MarketModel)
            .where(
                MarketModel.status == 'open',
                ~MarketModel.id.like('0x%'),
                (MarketModel.end_date.is_(None)) | (MarketModel.end_date > now),
                MarketModel.liquidity >= min_liquidity,
            )
            .options(joinedload(MarketModel.outcomes))
        )
        
        result = await session.execute(query)
        markets = result.unique().scalars().all()
        
        market_outcome_pairs = []
        for market in markets:
            if market.outcomes and len(market.outcomes) > 0:
                outcome_id = market.outcomes[0].id
                market_outcome_pairs.append((market, outcome_id))
        
        return market_outcome_pairs
    
    async def _calculate_tier1_markets(self):
        """Calculate factors for top 100 markets (Tier 1) - PARALLELIZED."""
        logger.info("tier1_job_entered")  # Debug: confirm function is called
        start_time = datetime.now(timezone.utc)
        max_concurrent = self.tier1_max_concurrent  # Configurable concurrency

        try:
            # First, get the list of markets, TMA freshness, data availability, and batch whale data
            async with self.database.async_session() as session:
                market_pairs = await self._get_top_markets(session, self.tier1_count)
                # Batch pre-fetch TMA freshness (1 query for all markets)
                market_ids = [m.id for m, _ in market_pairs]
                tma_freshness = await self._batch_fetch_tma_freshness(market_ids, session)
                # Pre-screen which markets have whale/flow/trade data (3 queries)
                data_availability = await self._pre_screen_data_availability(market_ids, session)
                # Batch-load whale positions + changes for markets that have whale data (2 queries)
                batch_whale_data = await self._batch_load_whale_data(
                    list(data_availability.whale_markets), session
                )

            if not market_pairs:
                logger.warning(
                    "factor_calculation_no_markets",
                    tier="tier1",
                    message="No open markets with outcomes in DB; ensure data-collection or market discovery has run",
                )

            # Phase 4: Batch freshness check — 2 queries for ALL markets
            # instead of 2 per-market queries (saves ~200 queries per tier run).
            async with self.database.async_readonly_session() as check_session:
                markets_needing_calc = await self._batch_needs_recalculation(
                    market_pairs, check_session, tma_freshness=tma_freshness,
                )

            logger.info(
                "tier1_calculation_started",
                market_count=len(market_pairs),
                needs_calc=len(markets_needing_calc),
                max_concurrent=max_concurrent,
                tma_markets=len(tma_freshness),
            )

            # Calculate factors for markets IN PARALLEL with semaphore
            semaphore = asyncio.Semaphore(max_concurrent)
            factors_dict = {}
            failed_count = 0
            skipped_count = 0
            skipped_market_ids: list[str] = []
            latency_tracker = get_latency_tracker()

            async def calc_single_market(market, outcome_id):
                """Calculate factors for a single market with concurrency limit.

                Uses AUTOCOMMIT sessions to avoid idle-in-transaction timeouts
                and retries once on transient DB errors for data availability.
                """
                nonlocal skipped_count
                async with semaphore:
                    # Phase 4: Skip if batch freshness check says no new data
                    if market.id not in markets_needing_calc:
                        return (market.id, None, None, True)  # skipped=True

                    last_error = None
                    for attempt in range(2):  # 1 retry on transient DB errors
                        try:
                            # AUTOCOMMIT: each query is its own micro-transaction,
                            # preventing idle-in-transaction timeouts under concurrency
                            async with self.database.async_readonly_session() as market_session:

                                # Cache miss - proceed with calculation
                                calc = FactorCalculator(market_session)

                                # Track latency for individual market calculation
                                with latency_tracker.measure(
                                    "tier1_single_market",
                                    metadata={"market_id": market.id}
                                ):
                                    factors = await calc.calculate_factors(
                                        market=market,
                                        outcome_id=outcome_id,
                                        include_phase2_factors=True,
                                        data_availability=data_availability,
                                        batch_whale_data=batch_whale_data,
                                    )
                                return (market.id, factors, None, False)  # skipped=False
                        except Exception as e:
                            last_error = e
                            if attempt == 0 and _is_transient_db_error(e):
                                logger.warning(
                                    "tier1_factor_calc_retry",
                                    market_id=market.id,
                                    error=str(e)[:200],
                                )
                                continue  # Retry with fresh session
                            return (market.id, None, e, False)
                    return (market.id, None, last_error, False)

            # Run all calculations in parallel
            tasks = [calc_single_market(m, oid) for m, oid in market_pairs]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            # Collect results
            failed_markets = []  # List of (market_id, error_str)
            for result in results:
                if isinstance(result, Exception):
                    failed_count += 1
                    failed_markets.append(("unknown", str(result)[:200]))
                    continue
                market_id, factors, error, skipped = result
                if error:
                    failed_count += 1
                    failed_markets.append((market_id, str(error)[:200]))
                elif skipped:
                    # Cache hit - no new data
                    skipped_count += 1
                    skipped_market_ids.append(market_id)
                    self._incremental_cache_hits += 1
                elif factors:
                    # Cache miss - calculated new factors
                    factors_dict[market_id] = factors
                    self._incremental_cache_misses += 1

            # Log failures as a single summary (not per-market) to stay under Railway 500 logs/sec
            if failed_markets:
                # Deduplicate error messages to show distinct failure modes
                error_types: dict[str, int] = {}
                for _, err_str in failed_markets:
                    # Normalize: take first 80 chars as key
                    key = err_str[:80]
                    error_types[key] = error_types.get(key, 0) + 1
                logger.warning(
                    "tier1_factor_calculations_failed",
                    failed_count=len(failed_markets),
                    sample_market_ids=[m for m, _ in failed_markets[:5]],
                    error_types={k: v for k, v in list(error_types.items())[:5]},
                    sample_errors=[e for _, e in failed_markets[:3]],
                )

            # Calculate percentile rankings (in memory, no DB needed)
            calc_for_ranking = FactorCalculator(None)  # No session needed for ranking
            factors_dict = calc_for_ranking._calculate_percentile_rankings(factors_dict)

            # Log per-factor coverage before storing
            self._log_factor_coverage(factors_dict, "tier1")

            # Stamp computed_at so Redis-cached MarketFactors carry a freshness timestamp.
            # Without this, CachedFactorRepository._is_fresh() treats every cache hit as stale.
            completion_time = datetime.now(timezone.utc)
            for factors in factors_dict.values():
                factors.computed_at = completion_time

            # Store results using a fresh session
            # Use completion time, NOT start_time (batch start).
            # Using start_time caused factors to appear 50+ minutes stale for long
            # Tier 2 batches, triggering the signal engine's staleness circuit breaker.
            if factors_dict:
                try:
                    async with self.database.async_session() as store_session:
                        store_calc = FactorCalculator(store_session)
                        stored = await store_calc.store_factors(factors_dict, completion_time)
                        logger.info(
                            "tier1_factors_stored",
                            count=stored,
                            markets=len(factors_dict),
                        )
                except Exception as e:
                    logger.error(
                        "tier1_factor_storage_failed",
                        error=str(e),
                        error_type=type(e).__name__,
                        market_count=len(factors_dict),
                        exc_info=True,
                    )

                # Warm Redis cache with computed factors (Tier 1 = top 100 markets)
                from polytrader.core.cache import is_redis_cache
                from polytrader.data.storage.repositories.cached_factor_repository import CachedFactorRepository

                if is_redis_cache():
                    warmed = CachedFactorRepository.warm_cache(factors_dict)
                    logger.debug(
                        "tier1_cache_warmed",
                        count=warmed,
                        market_count=len(factors_dict),
                    )

            # Touch updated_at on skipped (verified-fresh) markets so the
            # signal engine's staleness circuit breaker knows the factor
            # service recently confirmed these factors are still valid.
            await self._touch_verified_factors(skipped_market_ids, completion_time)

            # Refresh Redis TTL for skipped markets so they don't fall out
            # of cache and force DB fallback in the trading loop.
            if skipped_market_ids and is_redis_cache():
                refreshed = CachedFactorRepository.refresh_cache_ttl(skipped_market_ids)
                if refreshed:
                    logger.debug(
                        "tier1_cache_ttl_refreshed",
                        count=refreshed,
                        skipped=len(skipped_market_ids),
                    )

            duration = (datetime.now(timezone.utc) - start_time).total_seconds()

            # Get latency statistics for this tier run
            latency_stats = latency_tracker.get_statistics("tier1_single_market")

            # Defensive: Verify all required keys exist (should always be present, but be paranoid)
            # This protects against future changes to get_statistics() and makes debugging easier
            required_keys = ["p50", "p95", "p99", "jitter", "count"]
            for key in required_keys:
                if key not in latency_stats:
                    logger.error(
                        "latency_statistics_missing_key",
                        operation="tier1_single_market",
                        missing_key=key,
                        available_keys=list(latency_stats.keys()),
                    )
                    # Provide fallback zero values
                    latency_stats = {
                        "mean": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0,
                        "jitter": 0.0, "min": 0.0, "max": 0.0, "count": 0,
                    }
                    break

            # Log when no measurements exist (all markets skipped or failed)
            if latency_stats.get("count", 0) == 0:
                logger.info(
                    "tier1_no_latency_measurements",
                    reason="all_markets_skipped_or_failed",
                    skipped_count=skipped_count,
                    failed_count=failed_count,
                    total_markets=len(market_pairs),
                )

            # Calculate cache hit rate (Phase 4 incremental updates)
            total_processed = len(market_pairs)
            cache_hit_rate = (skipped_count / total_processed * 100) if total_processed > 0 else 0

            # Single WARNING log for Railway visibility (INFO is filtered on Railway)
            logger.warning(
                "factor_tier1_run",
                market_count=len(market_pairs),
                factors_stored=len(factors_dict),
                skipped=skipped_count,
                failed=failed_count,
                cache_hit_rate_pct=round(cache_hit_rate, 1),
                duration_seconds=round(duration, 1),
                p95_ms=round(latency_stats.get("p95", 0.0), 2),
                p99_ms=round(latency_stats.get("p99", 0.0), 2),
            )

        except Exception as e:
            logger.error(
                "tier1_calculation_error",
                error=str(e),
                exc_info=True
            )
    
    async def _calculate_all_markets(self):
        """Calculate factors for all active markets (Tier 2) - PARALLELIZED.

        Performance tuning:
        - max_concurrent configurable (default 20, can increase to 25-30)
        - Requires DB_ASYNC_POOL_SIZE=15, DB_ASYNC_MAX_OVERFLOW=10 (25 connections)
        - Without increased pool, tasks will wait for connections (connection starvation)
        - Set these env vars in Railway for the factor-calculation service

        Phase 4 optimizations:
        - Query merging (4 queries → 2-3 queries)
        - Incremental updates (skip if no new data)
        - Gradual concurrency increase (20 → 25 → 30)
        """
        logger.info("tier2_job_entered")  # Debug: confirm function is called
        start_time = datetime.now(timezone.utc)
        max_concurrent = self.tier2_max_concurrent  # Configurable: 20 → 25 → 30 gradual rollout

        try:
            # First, get the list of markets, TMA freshness, data availability, and batch whale data
            async with self.database.async_session() as session:
                market_pairs = await self._get_all_active_markets(session, min_liquidity=100.0)
                # Batch pre-fetch TMA freshness (1 query for all markets)
                market_ids = [m.id for m, _ in market_pairs]
                tma_freshness = await self._batch_fetch_tma_freshness(market_ids, session)
                # Pre-screen which markets have whale/flow/trade data (3 queries)
                data_availability = await self._pre_screen_data_availability(market_ids, session)
                # Batch-load whale positions + changes for markets that have whale data (2 queries)
                batch_whale_data = await self._batch_load_whale_data(
                    list(data_availability.whale_markets), session
                )

            if not market_pairs:
                logger.warning(
                    "factor_calculation_no_markets",
                    tier="tier2",
                    message="No open markets with outcomes in DB; ensure data-collection or market discovery has run",
                )

            # Phase 4: Batch freshness check — 2 queries for ALL markets
            async with self.database.async_readonly_session() as check_session:
                markets_needing_calc = await self._batch_needs_recalculation(
                    market_pairs, check_session, tma_freshness=tma_freshness,
                )

            logger.info(
                "tier2_calculation_started",
                market_count=len(market_pairs),
                needs_calc=len(markets_needing_calc),
                max_concurrent=max_concurrent,
                tma_markets=len(tma_freshness),
            )

            # Calculate factors for markets IN PARALLEL with semaphore
            semaphore = asyncio.Semaphore(max_concurrent)
            factors_dict = {}
            failed_count = 0
            skipped_count = 0
            skipped_market_ids: list[str] = []
            latency_tracker = get_latency_tracker()

            async def calc_single_market(market, outcome_id):
                """Calculate factors for a single market with concurrency limit.

                Uses AUTOCOMMIT sessions to avoid idle-in-transaction timeouts
                and retries once on transient DB errors for data availability.
                """
                nonlocal skipped_count
                async with semaphore:
                    # Phase 4: Skip if batch freshness check says no new data
                    if market.id not in markets_needing_calc:
                        return (market.id, None, None, True)  # skipped=True

                    last_error = None
                    for attempt in range(2):  # 1 retry on transient DB errors
                        try:
                            async with self.database.async_readonly_session() as market_session:

                                # Cache miss - proceed with calculation
                                calc = FactorCalculator(market_session)

                                # Track latency for individual market calculation
                                with latency_tracker.measure(
                                    "tier2_single_market",
                                    metadata={"market_id": market.id}
                                ):
                                    factors = await calc.calculate_factors(
                                        market=market,
                                        outcome_id=outcome_id,
                                        include_phase2_factors=True,
                                        data_availability=data_availability,
                                        batch_whale_data=batch_whale_data,
                                    )
                                return (market.id, factors, None, False)  # skipped=False
                        except Exception as e:
                            last_error = e
                            if attempt == 0 and _is_transient_db_error(e):
                                logger.warning(
                                    "tier2_factor_calc_retry",
                                    market_id=market.id,
                                    error=str(e)[:200],
                                )
                                continue  # Retry with fresh session
                            return (market.id, None, e, False)
                    return (market.id, None, last_error, False)

            # Run all calculations in parallel
            tasks = [calc_single_market(m, oid) for m, oid in market_pairs]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            # Collect results
            failed_markets = []  # List of (market_id, error_str)
            for result in results:
                if isinstance(result, Exception):
                    failed_count += 1
                    failed_markets.append(("unknown", str(result)[:200]))
                    continue
                market_id, factors, error, skipped = result
                if error:
                    failed_count += 1
                    failed_markets.append((market_id, str(error)[:200]))
                elif skipped:
                    # Cache hit - no new data
                    skipped_count += 1
                    skipped_market_ids.append(market_id)
                    self._incremental_cache_hits += 1
                elif factors:
                    # Cache miss - calculated new factors
                    factors_dict[market_id] = factors
                    self._incremental_cache_misses += 1

            # Log failures as a single summary (not per-market) to stay under Railway 500 logs/sec
            if failed_markets:
                error_types: dict[str, int] = {}
                for _, err_str in failed_markets:
                    key = err_str[:80]
                    error_types[key] = error_types.get(key, 0) + 1
                logger.warning(
                    "tier2_factor_calculations_failed",
                    failed_count=len(failed_markets),
                    sample_market_ids=[m for m, _ in failed_markets[:5]],
                    error_types={k: v for k, v in list(error_types.items())[:5]},
                    sample_errors=[e for _, e in failed_markets[:3]],
                )

            # Calculate percentile rankings (in memory, no DB needed)
            calc_for_ranking = FactorCalculator(None)  # No session needed for ranking
            factors_dict = calc_for_ranking._calculate_percentile_rankings(factors_dict)

            # Log per-factor coverage before storing
            self._log_factor_coverage(factors_dict, "tier2")

            # Stamp computed_at — see Tier 1 comment.
            completion_time = datetime.now(timezone.utc)
            for factors in factors_dict.values():
                factors.computed_at = completion_time

            # Store results using a fresh session
            # Use completion time, NOT start_time — see Tier 1 comment.
            if factors_dict:
                try:
                    async with self.database.async_session() as store_session:
                        store_calc = FactorCalculator(store_session)
                        stored = await store_calc.store_factors(factors_dict, completion_time)
                        logger.info(
                            "tier2_factors_stored",
                            count=stored,
                            markets=len(factors_dict),
                        )
                except Exception as e:
                    logger.error(
                        "tier2_factor_storage_failed",
                        error=str(e),
                        error_type=type(e).__name__,
                        market_count=len(factors_dict),
                        exc_info=True,
                    )

                # Warm Redis cache with computed factors
                from polytrader.core.cache import is_redis_cache
                from polytrader.data.storage.repositories.cached_factor_repository import CachedFactorRepository

                if is_redis_cache():
                    warmed = CachedFactorRepository.warm_cache(factors_dict)
                    logger.info(
                        "tier2_cache_warmed",
                        count=warmed,
                        market_count=len(factors_dict),
                    )

            # Touch updated_at on skipped (verified-fresh) markets — see Tier 1 comment.
            await self._touch_verified_factors(skipped_market_ids, completion_time)

            # Refresh Redis TTL for skipped markets — see Tier 1 comment.
            if skipped_market_ids and is_redis_cache():
                refreshed = CachedFactorRepository.refresh_cache_ttl(skipped_market_ids)
                if refreshed:
                    logger.debug(
                        "tier2_cache_ttl_refreshed",
                        count=refreshed,
                        skipped=len(skipped_market_ids),
                    )

            duration = (datetime.now(timezone.utc) - start_time).total_seconds()

            # Get latency statistics for this tier run
            latency_stats = latency_tracker.get_statistics("tier2_single_market")

            # Defensive: Verify all required keys exist (should always be present, but be paranoid)
            # This protects against future changes to get_statistics() and makes debugging easier
            required_keys = ["p50", "p95", "p99", "jitter", "count"]
            for key in required_keys:
                if key not in latency_stats:
                    logger.error(
                        "latency_statistics_missing_key",
                        operation="tier2_single_market",
                        missing_key=key,
                        available_keys=list(latency_stats.keys()),
                    )
                    # Provide fallback zero values
                    latency_stats = {
                        "mean": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0,
                        "jitter": 0.0, "min": 0.0, "max": 0.0, "count": 0,
                    }
                    break

            # Log when no measurements exist (all markets skipped or failed)
            if latency_stats.get("count", 0) == 0:
                logger.info(
                    "tier2_no_latency_measurements",
                    reason="all_markets_skipped_or_failed",
                    skipped_count=skipped_count,
                    failed_count=failed_count,
                    total_markets=len(market_pairs),
                )

            # Calculate cache hit rate (Phase 4 incremental updates)
            total_processed = len(market_pairs)
            cache_hit_rate = (skipped_count / total_processed * 100) if total_processed > 0 else 0

            # Single WARNING log for Railway visibility (INFO is filtered on Railway)
            logger.warning(
                "factor_tier2_run",
                market_count=len(market_pairs),
                factors_stored=len(factors_dict),
                skipped=skipped_count,
                failed=failed_count,
                cache_hit_rate_pct=round(cache_hit_rate, 1),
                duration_seconds=round(duration, 1),
                p95_ms=round(latency_stats.get("p95", 0.0), 2),
                p99_ms=round(latency_stats.get("p99", 0.0), 2),
            )

            # Record Tier 2 completion for tier-aware health checks
            self._last_tier2_completion = datetime.now(timezone.utc)

        except Exception as e:
            logger.error(
                "tier2_calculation_error",
                error=str(e),
                exc_info=True
            )
    
    async def _aggregate_category_factors(self):
        """Aggregate factors at category level (Tier 3)."""
        start_time = datetime.now(timezone.utc)
        
        try:
            async with self.database.async_session() as session:
                # Calculate category aggregates from recent factor scores
                query = text("""
                    WITH recent_factors AS (
                        SELECT 
                            m.category,
                            mfs.liquidity_factor,
                            mfs.momentum_factor,
                            mfs.volatility_factor,
                            mfs.smart_money_factor,
                            mfs.whale_activity_factor,
                            mfs.quality_factor,
                            mfs.composite_score
                        FROM market_factor_scores mfs
                        JOIN markets m ON mfs.market_id = m.id
                        WHERE mfs.created_at > NOW() - INTERVAL '2 hours'
                          AND m.category IS NOT NULL
                    )
                    SELECT 
                        category,
                        COUNT(*) as market_count,
                        AVG(liquidity_factor) as avg_liquidity,
                        AVG(momentum_factor) as avg_momentum,
                        AVG(volatility_factor) as avg_volatility,
                        AVG(smart_money_factor) as avg_smart_money,
                        AVG(whale_activity_factor) as avg_whale_activity,
                        AVG(quality_factor) as avg_quality,
                        AVG(composite_score) as avg_composite
                    FROM recent_factors
                    GROUP BY category
                    HAVING COUNT(*) >= 5  -- At least 5 markets per category
                """)
                
                result = await session.execute(query)
                categories = result.fetchall()
                
                logger.info(
                    "category_aggregation_completed",
                    category_count=len(categories),
                    categories=[c.category for c in categories]
                )
                
                # Store category aggregates (optional table: category_factor_aggregates)
                # For now, just log the results
                for cat in categories:
                    logger.debug(
                        "category_factors",
                        category=cat.category,
                        market_count=cat.market_count,
                        avg_composite=float(cat.avg_composite) if cat.avg_composite else None,
                        avg_smart_money=float(cat.avg_smart_money) if cat.avg_smart_money else None
                    )
                
        except Exception as e:
            logger.error(
                "category_aggregation_error",
                error=str(e),
                exc_info=True
            )

    async def _check_factor_health(self):
        """Monitor factor freshness with tier-aware coverage expectations.

        Measures what fraction of *recently-calculated* markets (calculated within
        last 4 hours) still have fresh factors (within last 2 hours). This aligns
        with incremental Tier 2 behavior where only ~8K markets with new data get
        recalculated per cycle, not all ~112K open markets.

        Uses tier-aware thresholds:
        - post_tier2: After Tier 2 has completed recently, expect 80% coverage
        - tier2_overdue: Tier 2 should have run but hasn't - real alert
        - warmup: Service just started, no Tier 2 yet - expect only Tier 1 coverage
        """
        try:
            async with self.database.async_session() as session:
                min_liquidity = 100.0
                # One query: total = recently-calculated markets (4h window, 2x Tier 2 interval),
                # fresh = subset with factors in last 2h, oldest/newest for context
                query = text("""
                    SELECT
                        (SELECT COUNT(DISTINCT mfs.market_id) FROM market_factor_scores mfs
                         JOIN markets m ON mfs.market_id = m.id
                         WHERE m.status = 'open' AND m.liquidity >= :min_liq
                           AND mfs.score_date > NOW() - INTERVAL '4 hours') AS total,
                        (SELECT COUNT(DISTINCT mfs.market_id) FROM market_factor_scores mfs
                         JOIN markets m ON mfs.market_id = m.id
                         WHERE m.status = 'open' AND m.liquidity >= :min_liq
                           AND mfs.score_date > NOW() - INTERVAL '2 hours') AS fresh,
                        (SELECT MIN(mfs.score_date) FROM market_factor_scores mfs
                         JOIN markets m ON mfs.market_id = m.id
                         WHERE m.status = 'open' AND m.liquidity >= :min_liq) AS oldest_score,
                        (SELECT MAX(mfs.score_date) FROM market_factor_scores mfs
                         JOIN markets m ON mfs.market_id = m.id
                         WHERE m.status = 'open' AND m.liquidity >= :min_liq) AS newest_score
                """)
                result = await session.execute(query, {"min_liq": min_liquidity})
                row = result.fetchone()

                if not row or row.total is None or row.total == 0:
                    logger.warning(
                        "factor_health_check_no_data",
                        message="No in-scope markets (open, liquidity >= 100)"
                    )
                    return

                total = row.total
                fresh = row.fresh or 0
                fresh_pct = fresh / total if total > 0 else 0.0

                # Calculate age of oldest and newest factors (use UTC-aware now for DB timestamp comparison)
                _now = datetime.now(timezone.utc)
                oldest_age_hours = None
                newest_age_hours = None
                if row.oldest_score:
                    _oldest = row.oldest_score.replace(tzinfo=timezone.utc) if getattr(row.oldest_score, "tzinfo", None) is None else row.oldest_score
                    oldest_age_hours = (_now - _oldest).total_seconds() / 3600
                if row.newest_score:
                    _newest = row.newest_score.replace(tzinfo=timezone.utc) if getattr(row.newest_score, "tzinfo", None) is None else row.newest_score
                    newest_age_hours = (_now - _newest).total_seconds() / 3600

                # Tier-aware coverage expectations
                # Grace period: tier2_interval (60) + buffer (30) = 90 min
                tier2_overdue_minutes = self.tier2_interval + 30
                minutes_since_tier2: Optional[float] = None

                if self._last_tier2_completion:
                    minutes_since_tier2 = (_now - self._last_tier2_completion).total_seconds() / 60

                    if minutes_since_tier2 < tier2_overdue_minutes:
                        # Tier 2 completed recently - expect high coverage
                        coverage_window = "post_tier2"
                        expected_coverage = 0.8
                    else:
                        # Tier 2 is overdue - this is a real problem
                        coverage_window = "tier2_overdue"
                        expected_coverage = 0.8
                else:
                    # Service just started, no Tier 2 has completed yet
                    coverage_window = "warmup"
                    expected_coverage = 0.001  # Just expect Tier 1

                # Evaluate coverage based on tier-aware expectations
                alert_manager = get_alert_manager()

                if fresh_pct < expected_coverage:
                    if coverage_window == "tier2_overdue":
                        # Real problem: Tier 2 should have run but hasn't
                        logger.error(
                            "low_factor_coverage",
                            fresh_pct=round(fresh_pct, 3),
                            fresh_count=fresh,
                            total_count=total,
                            stale_count=total - fresh,
                            oldest_factor_hours=round(oldest_age_hours, 1) if oldest_age_hours else None,
                            newest_factor_hours=round(newest_age_hours, 2) if newest_age_hours else None,
                            threshold=expected_coverage,
                            coverage_window=coverage_window,
                            minutes_since_tier2=round(minutes_since_tier2, 1) if minutes_since_tier2 else None,
                            action="Tier 2 overdue - check FactorCalculationService jobs and database health"
                        )
                        # Create alert if none exists for this rule
                        existing = alert_manager.get_active_alerts(
                            component="factor_calculation_service",
                            alert_rule="tier2_overdue",
                        )
                        if not existing:
                            alert_manager.create_alert(
                                severity="critical",
                                title="Factor Calculation Tier 2 Overdue",
                                message=f"Tier 2 hasn't completed in {minutes_since_tier2:.0f} minutes. Factor coverage at {fresh_pct:.1%}.",
                                component="factor_calculation_service",
                                alert_rule="tier2_overdue",
                                metadata={
                                    "minutes_since_tier2": round(minutes_since_tier2, 1) if minutes_since_tier2 else None,
                                    "fresh_count": fresh,
                                    "total_count": total,
                                    "fresh_pct": round(fresh_pct, 3),
                                    "oldest_factor_hours": round(oldest_age_hours, 1) if oldest_age_hours else None,
                                }
                            )
                    elif coverage_window == "warmup":
                        # Expected during startup - log at INFO level
                        logger.info(
                            "factor_coverage_warmup",
                            fresh_pct=round(fresh_pct, 3),
                            fresh_count=fresh,
                            total_count=total,
                            message="Waiting for first Tier 2 completion"
                        )
                    else:
                        # post_tier2 but below threshold - might be a real issue
                        logger.error(
                            "low_factor_coverage",
                            fresh_pct=round(fresh_pct, 3),
                            fresh_count=fresh,
                            total_count=total,
                            stale_count=total - fresh,
                            oldest_factor_hours=round(oldest_age_hours, 1) if oldest_age_hours else None,
                            newest_factor_hours=round(newest_age_hours, 2) if newest_age_hours else None,
                            threshold=expected_coverage,
                            coverage_window=coverage_window,
                            minutes_since_tier2=round(minutes_since_tier2, 1) if minutes_since_tier2 else None,
                            action="Tier 2 completed but coverage low - check for failures"
                        )
                        # Create alert if none exists for this rule
                        existing = alert_manager.get_active_alerts(
                            component="factor_calculation_service",
                            alert_rule="low_factor_coverage",
                        )
                        if not existing:
                            alert_manager.create_alert(
                                severity="warning",
                                title="Low Factor Coverage",
                                message=f"Factor coverage is {fresh_pct:.1%} (expected {expected_coverage:.0%}). {total - fresh} markets stale.",
                                component="factor_calculation_service",
                                alert_rule="low_factor_coverage",
                                metadata={
                                    "minutes_since_tier2": round(minutes_since_tier2, 1) if minutes_since_tier2 else None,
                                    "fresh_count": fresh,
                                    "total_count": total,
                                    "fresh_pct": round(fresh_pct, 3),
                                    "stale_count": total - fresh,
                                    "oldest_factor_hours": round(oldest_age_hours, 1) if oldest_age_hours else None,
                                }
                            )
                else:
                    logger.info(
                        "factor_health_ok",
                        fresh_pct=round(fresh_pct, 3),
                        fresh_count=fresh,
                        total_count=total,
                        newest_factor_hours=round(newest_age_hours, 2) if newest_age_hours else None,
                        coverage_window=coverage_window,
                    )
                    # Auto-resolve any active factor staleness alerts
                    for alert_rule in ["tier2_overdue", "low_factor_coverage"]:
                        active_alerts = alert_manager.get_active_alerts(
                            component="factor_calculation_service",
                            alert_rule=alert_rule,
                        )
                        # DTOs are safe to access - no more DetachedInstanceError
                        for alert in active_alerts:
                            alert_manager.resolve_alert(alert.id)
                            logger.info(
                                "factor_staleness_alert_auto_resolved",
                                alert_id=alert.id,
                                alert_rule=alert_rule,
                                fresh_pct=round(fresh_pct, 3),
                            )

        except Exception as e:
            logger.error(
                "factor_health_check_error",
                error=str(e),
                exc_info=True
            )

    async def calculate_now(self, tier: str = "tier1"):
        """Manually trigger factor calculation.

        Args:
            tier: Which tier to calculate ("tier1", "tier2", "aggregate", or "health")
        """
        if tier == "tier1":
            await self._calculate_tier1_markets()
        elif tier == "tier2":
            await self._calculate_all_markets()
        elif tier == "aggregate":
            await self._aggregate_category_factors()
        elif tier == "health":
            await self._check_factor_health()
        else:
            raise ValueError(f"Invalid tier: {tier}")
    
    def get_status(self) -> dict:
        """Get service status and statistics.
        
        Returns:
            Dictionary with service status
        """
        jobs = self.scheduler.get_jobs() if self.is_running else []
        
        return {
            "running": self.is_running,
            "jobs_scheduled": len(jobs),
            "tier1_interval_minutes": self.tier1_interval,
            "tier2_interval_minutes": self.tier2_interval,
            "tier1_market_count": self.tier1_count,
            "next_runs": {
                job.id: job.next_run_time.isoformat() if job.next_run_time else None
                for job in jobs
            }
        }


# Standalone entry point for running as separate service
async def main():
    """Run factor calculation service as standalone process."""
    service = FactorCalculationService()
    
    logger.info("starting_factor_calculation_service")
    
    try:
        await service.start()
        
        # Keep running until interrupted
        while True:
            await asyncio.sleep(60)
            status = service.get_status()
            logger.debug("service_status", **status)
            
    except KeyboardInterrupt:
        logger.info("shutdown_requested")
    finally:
        await service.stop()
        logger.info("service_shutdown_complete")


if __name__ == "__main__":
    asyncio.run(main())
