"""
Factor Calculator for Polymarket Markets.

Calculates factor scores for individual markets based on:
- Liquidity: Market depth and trading capacity
- Volume: 24-hour trading activity
- Time-to-Close: Time decay characteristic
- Categories: Market type (politics, crypto, sports)
- Momentum: 7-day price change
- Volatility: 7-day price volatility

Adapted from the Investment Project's factorCalculator.js with Polymarket-specific factors.

Future interaction terms to IC-validate (from deleted FactorInteractionGenerator):
- momentum / volatility  (risk-adjusted momentum, Sharpe-like)
- flow_imbalance aligned with momentum  (order flow confirming price trend)
- momentum²  (acceleration / strong trend detection)
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import yaml
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from polytrader.core.logging import get_logger
from polytrader.data.storage.models import MarketModel, OHLCVBarModel

# Import new Phase 2 services
from polytrader.analytics.factors.trader_profiler import TraderProfiler
from polytrader.analytics.factors.success_tracker import MarketSuccessTracker
from polytrader.analytics.factors.flow_tracker import FlowTracker
from polytrader.analytics.factors.quality_tracker import MarketQualityTracker

# Import new Phase 3 professional whale services
from polytrader.analytics.factors.sentiment_divergence import SentimentDivergenceCalculator
from polytrader.analytics.factors.crowding_detector import CrowdingDetector
from polytrader.analytics.factors.smart_money_momentum import SmartMoneyMomentumCalculator
from polytrader.analytics.factors.tier_performance import TierPerformanceAnalyzer
from polytrader.data.storage.models import MarketMetricsModel

# Import Phase 5 Sharp Money Intelligence services (Cross-Domain Alpha)
from polytrader.analytics.factors.steam_move_detector import SteamMoveDetector
from polytrader.analytics.factors.flow_tracker import ReverseLineMovementDetector

logger = get_logger(__name__)


@dataclass
class BatchWhaleData:
    """Pre-computed whale data for batch factor calculation.

    Populated by batch queries that scan whale_position_snapshots ONCE
    for all markets, instead of N times per market. Each field is keyed
    by market_id.
    """

    # For crowding_detector: latest whale positions per market
    positions: dict = field(default_factory=dict)  # market_id -> list[WhalePosition]

    # For sentiment_divergence + smart_money_momentum: position changes per market
    changes: dict = field(default_factory=dict)  # market_id -> list[PositionChange]


@dataclass
class MarketDataAvailability:
    """Pre-screened data availability for batch factor calculation.

    Populated by a single set of 3 DISTINCT queries BEFORE the per-market loop.
    Markets NOT in a given set skip the corresponding expensive factor calculations
    entirely — no DB queries are issued for those factors.
    """

    whale_markets: set[str] = field(default_factory=set)   # Markets with whale_position_snapshots (last 30d)
    flow_markets: set[str] = field(default_factory=set)    # Markets with market_flow_metrics (last 1h)
    trade_markets: set[str] = field(default_factory=set)   # Markets with recent trades (last 4h)


@dataclass
class MarketFactorData:
    """Pre-loaded data for batch factor calculations.

    This dataclass holds all data needed to calculate factors for a single market,
    loaded in 3-4 optimized queries instead of 17+ individual queries.

    Performance improvement: ~80% reduction in database queries per market.
    """

    # Basic data
    market_metrics: Optional["MarketMetricsModel"] = None
    price_history: Optional[List[Tuple[datetime, Decimal]]] = None

    # Trader data (smart money + whales)
    trader_data: Optional[List[Any]] = None  # Combined query for smart_money and whale_activity
    historical_accuracy: float = 0.5  # Default neutral

    # Market-level data
    market_success_metrics: Optional[Any] = None
    avg_correlation: Optional[float] = None
    category_momentum: Optional[float] = None


def _json_to_market_metrics(json_data: dict) -> MarketMetricsModel:
    """Convert JSON dict from database to MarketMetricsModel instance.

    Phase 4 query merging returns JSON objects from row_to_json(). This helper
    reconstructs a detached MarketMetricsModel instance with proper attributes.

    Args:
        json_data: JSON dict from PostgreSQL row_to_json()

    Returns:
        Detached MarketMetricsModel instance (not bound to session)
    """
    # Create detached model instance
    metrics = MarketMetricsModel()

    # Map all fields from JSON to model attributes
    # Using setattr to handle dynamic field mapping
    for key, value in json_data.items():
        if hasattr(metrics, key) and value is not None:
            # Convert string timestamps back to datetime objects
            if key == 'timestamp' and isinstance(value, str):
                # Handle various PostgreSQL timestamp formats
                try:
                    # Try ISO format with 'Z' (UTC)
                    value = datetime.fromisoformat(value.replace('Z', '+00:00'))
                except ValueError:
                    try:
                        # Try without timezone
                        value = datetime.fromisoformat(value)
                        # Make timezone-aware (assume UTC)
                        if value.tzinfo is None:
                            value = value.replace(tzinfo=timezone.utc)
                    except ValueError:
                        # If all else fails, log and skip this field
                        logger.warning(
                            "timestamp_conversion_failed",
                            timestamp_str=value,
                            market_metrics_json=json_data.get('id', 'unknown')
                        )
                        continue
            # Convert numeric strings to Decimal where appropriate
            elif hasattr(MarketMetricsModel, key):
                col = getattr(MarketMetricsModel, key)
                if hasattr(col, 'type') and hasattr(col.type, 'python_type'):
                    if col.type.python_type == Decimal and not isinstance(value, Decimal):
                        try:
                            value = Decimal(str(value))
                        except (ValueError, TypeError):
                            # Skip invalid Decimal conversions
                            continue

            setattr(metrics, key, value)

    return metrics


@dataclass
class MarketFactors:
    """Factor exposures for a single market.

    Data availability (as of Feb 2026 audit):
      FUNCTIONAL (>90% coverage): liquidity, volume, time_to_close, categories,
        momentum, volatility, market_age
      NON-FUNCTIONAL (<1% coverage): smart_money, whale_activity, sentiment_divergence,
        crowding_risk, smart_money_momentum, orderbook_pressure, flow_imbalance
      NOT IMPLEMENTED: manipulation_risk, Phase 4 microstructure stubs
    """

    market_id: str

    # --- FUNCTIONAL FACTORS (>90% coverage, live freshness) ---

    # Simple factors (raw values)
    liquidity_factor: Optional[float] = None  # log(liquidity + 1)
    volume_factor: Optional[float] = None  # log(volume_24h + 1)
    time_to_close_factor: Optional[float] = None  # log(days_until_close). IC=-0.203 (significant)

    # Category factors (one-hot encoded, 0 or 1)
    is_politics: float = 0.0
    is_crypto: float = 0.0
    is_sports: float = 0.0  # IC=+0.154 (significant)

    # Derived factors from price history
    momentum_factor: Optional[float] = None  # 7-day price change (%). IC unvalidated.
    volatility_factor: Optional[float] = None  # 7-day volatility (annualized %)

    # Market Structure Factors
    market_age_factor: Optional[float] = None  # log(hours_since_creation + 1). IC=+0.079 (marginal)

    # --- NON-FUNCTIONAL FACTORS (<1% data coverage, disabled in composite weights) ---

    # Trading Behavior Factors (Phase 2) — require whale_position_snapshots (0.03% coverage)
    smart_money_factor: Optional[float] = None  # 0-1. DISABLED: insufficient whale data
    whale_activity_factor: Optional[float] = None  # 0-1. DISABLED: insufficient whale data
    market_profitability_factor: Optional[float] = None  # Historical edge/Sharpe. Self-referential.

    # Market Quality Factors (Phase 2)
    quality_factor: Optional[float] = None  # 0-1, resolved markets only
    manipulation_risk_factor: Optional[float] = None  # 0-1. NOT IMPLEMENTED: always None

    # Flow Factors (Phase 2)
    flow_imbalance_factor: Optional[float] = None  # -1 to 1. SPARSE: <1% coverage
    orderbook_pressure_factor: Optional[float] = None  # -1 to 1. SPARSE: <1% coverage

    # Cross-Market Factors (Phase 2)
    correlation_factor: Optional[float] = None  # Avg correlation to related markets
    category_momentum_factor: Optional[float] = None  # Category trend strength

    # Professional Whale Factors (Phase 3) — require whale_position_snapshots (0.03% coverage)
    sentiment_divergence_factor: Optional[float] = None  # -1 to 1. DISABLED
    crowding_risk_factor: Optional[float] = None  # 0-1. DISABLED
    smart_money_momentum_factor: Optional[float] = None  # -1 to 1. DISABLED
    tier_performance_factor: Optional[float] = None  # 0-1. DISABLED

    # Microstructure Factors (Phase 4) — stubs, not wired into calculate_factors
    price_impact_asymmetry: Optional[float] = None  # Buy vs sell impact ratio
    effective_spread: Optional[float] = None  # Actual transaction costs (%)
    realized_spread: Optional[float] = None  # Informed vs uninformed (%)
    quote_slope: Optional[float] = None  # Depth curve steepness (0-1)
    flow_correlation: Optional[float] = None  # Order flow across outcomes (-1 to 1)
    liquidity_score: Optional[float] = None  # Overall liquidity quality (0-1)
    toxicity_score: Optional[float] = None  # Flow toxicity/adverse selection (0-1)

    # Sharp Money Intelligence Factors (Phase 5)
    steam_move_factor: Optional[float] = None  # 0-1, rapid price movement intensity
    reverse_line_factor: Optional[float] = None  # 0-1, price vs public flow divergence

    # Factor computation metadata
    computed_at: Optional[datetime] = None  # When factors were last computed (UTC, timezone-aware)

    # Percentile ranks (0-100, populated during cross-sectional ranking)
    liquidity_percentile: Optional[float] = None
    volume_percentile: Optional[float] = None
    momentum_percentile: Optional[float] = None
    volatility_percentile: Optional[float] = None
    
    # Composite score
    composite_score: Optional[float] = None
    # Per-factor weighted contribution to composite (e.g. {"momentum": 56.2, "liquidity": 19.1, ...})
    # Values are percentages summing to ~100, computed during percentile ranking.
    factor_contributions: Optional[Dict[str, float]] = None


class FactorCalculator:
    """
    Calculates factor scores for Polymarket markets.
    
    This class computes both characteristic-based factors (liquidity, volume, time-to-close)
    and return-based factors (momentum, volatility) for individual markets.
    
    Best practices from Investment Project:
    - Use percentile rankings for cross-sectional comparison
    - Calculate composite scores by averaging component percentiles
    - Store both raw values and percentiles for flexibility
    """

    def __init__(self, session: AsyncSession):
        """
        Initialize the FactorCalculator.
        
        Args:
            session: SQLAlchemy async session for database access
        """
        self.session = session
        self.logger = logger
        
        # Initialize Phase 2 services
        self.trader_profiler = TraderProfiler(session)
        self.success_tracker = MarketSuccessTracker(session)
        self.flow_tracker = FlowTracker(session)
        self.quality_tracker = MarketQualityTracker(session)
        
        # Initialize Phase 3 professional whale services
        self.sentiment_divergence = SentimentDivergenceCalculator(session)
        self.crowding_detector = CrowdingDetector(session)
        self.smart_money_momentum = SmartMoneyMomentumCalculator(session)
        self.tier_performance = TierPerformanceAnalyzer(session)
        
        # Initialize Phase 5 Sharp Money Intelligence services (Cross-Domain Alpha)
        self.steam_move_detector = SteamMoveDetector(session)
        self.reverse_line_detector = ReverseLineMovementDetector(session)

    async def _batch_load_factor_data(
        self,
        market_id: str,
        outcome_id: str,
        reference_date: datetime,
        category: Optional[str] = None,
    ) -> MarketFactorData:
        """
        Batch-load all data needed for factor calculations in optimized queries.

        PHASE 4 OPTIMIZATION: Reduced from 4 queries to 3 queries:
        1. Market metrics + price history (MERGED - was 2 separate queries)
        2. Trader data (profiles + activity + whale accuracy in 1 query)
        3. Market-level data (success metrics + correlations + category momentum)

        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            reference_date: Reference date for calculations
            category: Market category (for category momentum)

        Returns:
            MarketFactorData with all pre-loaded data
        """
        data = MarketFactorData()

        # Query 1 (MERGED): Market metrics + price history
        # Phase 4 optimization: Combine 2 queries into 1 to reduce network round-trips
        try:
            cutoff_date = reference_date - timedelta(days=30)

            # ohlcv_bars.timestamp is TIMESTAMP WITHOUT TIME ZONE — asyncpg requires
            # naive (tz-stripped) datetimes for text() queries against this column type.
            # (Migration 086 converts to TIMESTAMPTZ but may not be applied in all envs.)
            reference_date_naive = reference_date.replace(tzinfo=None)
            cutoff_date_naive = cutoff_date.replace(tzinfo=None)

            # Use CTE to get both metrics and price history in single query
            merged_query = text("""
                WITH latest_metrics AS (
                    SELECT *
                    FROM market_metrics
                    WHERE market_id = :market_id
                      AND outcome_id = :outcome_id
                    ORDER BY timestamp DESC
                    LIMIT 1
                ),
                price_data AS (
                    SELECT timestamp, close
                    FROM ohlcv_bars
                    WHERE market_id = :market_id
                      AND outcome_id = :outcome_id
                      AND timestamp <= :reference_date
                      AND timestamp >= :cutoff_date
                    ORDER BY timestamp DESC
                )
                SELECT
                    (SELECT row_to_json(m) FROM latest_metrics m) as metrics,
                    (SELECT json_agg(row_to_json(p)) FROM price_data p) as price_history
            """)

            result = await self.session.execute(merged_query, {
                "market_id": market_id,
                "outcome_id": outcome_id,
                "reference_date": reference_date_naive,
                "cutoff_date": cutoff_date_naive,
            })
            row = result.fetchone()

            if row:
                # Parse metrics (JSON object)
                if row.metrics:
                    metrics_data = row.metrics
                    # Reconstruct MarketMetricsModel from JSON
                    # Phase 4 fix: Convert JSON dict to proper model object
                    data.market_metrics = _json_to_market_metrics(metrics_data)

                # Parse price history (JSON array)
                if row.price_history:
                    price_data = row.price_history
                    data.price_history = []
                    for item in price_data:
                        # Convert timestamp string to datetime object
                        ts_str = item['timestamp']
                        try:
                            if isinstance(ts_str, str):
                                # Handle PostgreSQL timestamp formats
                                ts = datetime.fromisoformat(ts_str.replace('Z', '+00:00'))
                            elif isinstance(ts_str, datetime):
                                ts = ts_str
                            else:
                                # Skip invalid timestamps
                                continue

                            data.price_history.append((ts, item['close']))
                        except (ValueError, KeyError):
                            # Skip rows with invalid timestamps
                            continue
                else:
                    data.price_history = []
        except Exception as e:
            await self.session.rollback()
            self.logger.debug("batch_load_merged_data_failed", market_id=market_id, error=str(e))
            data.price_history = []

        # Query 3: Combined trader data (smart money + whales in ONE query)
        # This replaces _calculate_smart_money_factor and _calculate_whale_activity_factor queries
        try:
            trader_query = text("""
                WITH trader_data AS (
                    SELECT
                        tp.trader_id,
                        tp.win_rate,
                        tp.total_pnl,
                        tp.trader_tier,
                        tp.total_volume_traded,
                        tp.avg_position_size,
                        tma.total_trades,
                        tma.total_volume as market_volume,
                        COALESCE(tma.total_volume / NULLIF(tma.total_trades, 0), 0) as avg_position_value,
                        tma.last_trade_timestamp
                    FROM trader_profiles tp
                    JOIN trader_market_activity tma ON tp.trader_id = tma.trader_id
                    WHERE tma.market_id = :market_id
                      AND tp.trader_tier IN ('whale', 'profitable')
                      AND tp.api_last_updated > NOW() - INTERVAL '7 days'
                      AND tp.total_trades >= 10
                ),
                whale_accuracy AS (
                    SELECT
                        COUNT(*) as total_snapshots,
                        AVG(CASE WHEN pnl_change > 0 THEN 1.0 ELSE 0.0 END) as win_rate
                    FROM (
                        SELECT
                            total_pnl - LAG(total_pnl) OVER (
                                PARTITION BY whale_address
                                ORDER BY snapshot_timestamp
                            ) as pnl_change
                        FROM (
                            SELECT
                                whale_address,
                                snapshot_timestamp,
                                SUM(unrealized_pnl) AS total_pnl
                            FROM whale_position_snapshots
                            WHERE whale_address IN (SELECT trader_id FROM trader_data)
                              AND snapshot_timestamp >= NOW() - INTERVAL '30 days'
                            GROUP BY whale_address, snapshot_timestamp
                        ) snapshots
                    ) changes
                    WHERE pnl_change IS NOT NULL
                )
                SELECT
                    td.*,
                    wa.total_snapshots as accuracy_snapshots,
                    wa.win_rate as accuracy_win_rate
                FROM trader_data td
                CROSS JOIN whale_accuracy wa
            """)

            result = await self.session.execute(trader_query, {"market_id": market_id})
            traders = result.fetchall()
            data.trader_data = traders

            # Extract historical accuracy from the query result
            if traders and len(traders) > 0:
                first_row = traders[0]
                if hasattr(first_row, 'accuracy_win_rate') and first_row.accuracy_win_rate is not None:
                    snapshots = first_row.accuracy_snapshots or 0
                    win_rate = float(first_row.accuracy_win_rate)
                    # Adjust for sample size
                    sample_weight = min(snapshots / 10.0, 1.0)
                    data.historical_accuracy = win_rate * sample_weight + 0.5 * (1 - sample_weight)
        except Exception as e:
            await self.session.rollback()
            self.logger.debug("batch_load_trader_data_failed", market_id=market_id, error=str(e))
            data.trader_data = []

        # Query 4: Market-level aggregates (success metrics, correlations, category momentum)
        try:
            market_query = text("""
                SELECT
                    msm.sharpe_ratio,
                    msm.win_rate_all_traders,
                    corr.avg_correlation,
                    cat_mom.avg_momentum
                FROM (SELECT 1) dummy
                LEFT JOIN LATERAL (
                    SELECT sharpe_ratio, win_rate_all_traders
                    FROM market_success_metrics
                    WHERE market_id = :market_id
                    LIMIT 1
                ) msm ON true
                LEFT JOIN LATERAL (
                    SELECT AVG(ABS(correlation_30d)) as avg_correlation
                    FROM (
                        SELECT correlation_30d FROM cross_market_correlations
                        WHERE market_id_1 = :market_id AND correlation_30d IS NOT NULL
                        UNION ALL
                        SELECT correlation_30d FROM cross_market_correlations
                        WHERE market_id_2 = :market_id AND correlation_30d IS NOT NULL
                    ) combined
                ) corr ON true
                LEFT JOIN LATERAL (
                    SELECT AVG(momentum_factor) as avg_momentum
                    FROM market_factor_scores mfs
                    JOIN markets m ON mfs.market_id = m.id
                    WHERE m.category = :category
                      AND mfs.momentum_factor IS NOT NULL
                      AND mfs.score_date > NOW() - INTERVAL '7 days'
                ) cat_mom ON true
            """)

            result = await self.session.execute(
                market_query,
                {"market_id": market_id, "category": category or ""}
            )
            row = result.fetchone()

            if row:
                # Store market success metrics
                if row.sharpe_ratio is not None:
                    data.market_success_metrics = {
                        "sharpe_ratio": float(row.sharpe_ratio),
                        "win_rate": float(row.win_rate_all_traders) if row.win_rate_all_traders else None
                    }
                data.avg_correlation = float(row.avg_correlation) if row.avg_correlation else None
                data.category_momentum = float(row.avg_momentum) if row.avg_momentum else None

        except Exception as e:
            await self.session.rollback()
            self.logger.debug("batch_load_market_data_failed", market_id=market_id, error=str(e))

        self.logger.debug(
            "batch_load_complete",
            market_id=market_id,
            has_metrics=data.market_metrics is not None,
            price_history_count=len(data.price_history) if data.price_history else 0,
            trader_count=len(data.trader_data) if data.trader_data else 0,
            has_success_metrics=data.market_success_metrics is not None,
        )

        return data

    async def calculate_factors(
        self,
        market: MarketModel,
        outcome_id: str,
        reference_date: Optional[datetime] = None,
        include_phase2_factors: bool = True,
        data_availability: Optional[MarketDataAvailability] = None,
        batch_whale_data: Optional[BatchWhaleData] = None,
    ) -> MarketFactors:
        """
        Calculate all factors for a market at a specific date.

        OPTIMIZED: Uses batch-loading to reduce database queries from ~17 to ~4.
        Phase 1 optimization: data_availability pre-screening skips expensive whale/flow/trade
        factor queries for markets that have no data in those tables.
        Phase 2 optimization: batch_whale_data provides pre-computed whale positions/changes,
        allowing crowding/sentiment/momentum to be computed in pure Python without per-market
        DB queries on the 8.9GB whale_position_snapshots table.

        Args:
            market: Market model from database
            outcome_id: Outcome ID to analyze
            reference_date: Date for factor calculation (default: now)
            include_phase2_factors: Whether to calculate Phase 2 factors (default: True)
            data_availability: Pre-screened data availability from batch queries.
                If None, all factors are calculated (backward compatible).
            batch_whale_data: Pre-computed whale positions and changes from batch queries.
                If provided, crowding/sentiment_divergence/smart_money_momentum use pure
                Python computation instead of per-market DB queries.

        Returns:
            MarketFactors with all calculated factors
        """
        if reference_date is None:
            reference_date = datetime.now(timezone.utc)

        # OPTIMIZATION: Batch-load all data needed for factor calculations
        # This replaces ~8 individual queries with 3-4 optimized queries
        batch_data = await self._batch_load_factor_data(
            market_id=market.id,
            outcome_id=outcome_id,
            reference_date=reference_date,
            category=market.category,
        )

        # Calculate basic factors using batch-loaded data
        liquidity_factor = self._calculate_liquidity_factor(market, batch_data.market_metrics)
        volume_factor = self._calculate_volume_factor(market)
        time_to_close_factor = self._calculate_time_to_close_factor(market, reference_date)

        # Category factors (one-hot encoding) - no DB query needed
        is_politics, is_crypto, is_sports = self._calculate_category_factors(market)

        # Calculate derived factors from batch-loaded price history
        price_history = batch_data.price_history or []
        momentum_factor = self._calculate_momentum(price_history, days=7)
        volatility_factor = self._calculate_volatility(price_history, days=7)

        # Initialize Phase 2 factors as None
        smart_money = None
        whale_activity = None
        market_profitability = None
        quality = None
        manipulation_risk = None
        flow_imbalance = None
        orderbook_pressure = None
        correlation = None
        category_momentum = None

        # Initialize Phase 3 professional whale factors as None
        sentiment_divergence = None
        crowding_risk = None
        smart_money_momentum = None
        tier_performance = None

        # Initialize Phase 5 Sharp Money Intelligence factors as None
        steam_move = None
        reverse_line = None

        # Calculate Phase 2+ factors using batch-loaded data where possible
        # For external services that can't use batch data, we still call them sequentially
        if include_phase2_factors:
            try:
                # Flag: set True when the underlying connection is known-dead.
                # Avoids cascading failures — once a connection dies, all
                # subsequent queries on the same session will fail. Skip them
                # immediately so the outer retry logic can use a fresh session.
                _session_dead = False

                async def safe_calc(coro) -> Optional[float]:
                    nonlocal _session_dead
                    if _session_dead:
                        return None  # Connection dead — skip, don't waste time
                    try:
                        return await coro
                    except Exception as e:
                        err_str = str(e).lower()
                        if any(phrase in err_str for phrase in (
                            "connection is closed",
                            "cannot switch to state",
                            "invalid transaction",
                            "terminating connection",
                        )):
                            _session_dead = True
                            self.logger.warning(
                                "factor_session_dead",
                                market_id=market.id,
                                trigger_error=str(e)[:200],
                            )
                        else:
                            try:
                                await self.session.rollback()
                            except Exception:
                                _session_dead = True
                        return None

                # Determine data availability for this market
                has_whale = data_availability is None or market.id in data_availability.whale_markets
                has_flow = data_availability is None or market.id in data_availability.flow_markets
                has_trades = data_availability is None or market.id in data_availability.trade_markets

                # Trading behavior factors - USE BATCH DATA (no additional queries!)
                smart_money = self._calculate_smart_money_from_batch(batch_data)
                whale_activity = self._calculate_whale_activity_from_batch(batch_data)
                market_profitability = self._calculate_profitability_from_batch(batch_data)

                # Cross-market factors - USE BATCH DATA (no additional queries!)
                correlation = batch_data.avg_correlation
                category_momentum = batch_data.category_momentum

                # Quality factors - still need external service (2 queries)
                quality = await safe_calc(self._calculate_quality_factor(market.id))
                manipulation_risk = await safe_calc(self._calculate_manipulation_risk_factor(market.id))

                # Flow factors — skip flow_imbalance if no flow_metrics data
                if has_flow:
                    flow_imbalance = await safe_calc(self._calculate_flow_imbalance_factor(market.id, outcome_id))
                # Orderbook pressure — always runs (LIMIT 1 on indexed table, fast)
                orderbook_pressure = await safe_calc(self._calculate_orderbook_pressure_factor(market.id, outcome_id))

                # Phase 3 professional whale factors — skip if no whale data
                # These are the most expensive queries (scan 8.9GB whale_position_snapshots)
                if has_whale:
                    if batch_whale_data:
                        # Use pre-computed batch data (pure Python, no DB per market)
                        crowding_risk = self._compute_crowding_from_batch(
                            market.id, batch_whale_data
                        )
                        sentiment_divergence = self._compute_sentiment_divergence_from_batch(
                            market.id, batch_whale_data
                        )
                        smart_money_momentum = self._compute_smart_money_momentum_from_batch(
                            market.id, batch_whale_data
                        )
                    else:
                        # Fallback: per-market DB queries (backward compatible)
                        sentiment_divergence = await safe_calc(self._calculate_sentiment_divergence_factor(market.id))
                        crowding_risk = await safe_calc(self._calculate_crowding_risk_factor(market.id))
                        smart_money_momentum = await safe_calc(self._calculate_smart_money_momentum_factor(market.id))
                # Tier performance — always runs (uses trader_profiles, relatively fast)
                tier_performance = await safe_calc(self._calculate_tier_performance_factor(market.id, market.category))

                # Phase 4 microstructure factors - run in thread pool (3 queries)
                price_impact_asym = await safe_calc(self._calculate_price_impact_asymmetry(market.id, outcome_id))
                liquidity_score_micro = await safe_calc(self._calculate_liquidity_score_microstructure(market.id, outcome_id))
                toxicity_score_micro = await safe_calc(self._calculate_toxicity_score_microstructure(market.id, outcome_id))

                # Phase 5 Sharp Money Intelligence factors — skip if no trade data
                if has_trades:
                    steam_move = await safe_calc(self._calculate_steam_move_factor(market.id, outcome_id))
                    reverse_line = await safe_calc(self._calculate_reverse_line_factor(market.id, outcome_id))

            except Exception as e:
                self.logger.warning(
                    "phase2_factors_calculation_failed",
                    market_id=market.id,
                    error=str(e)
                )
                # Set all factors to None if execution failed
                smart_money = whale_activity = market_profitability = None
                quality = manipulation_risk = None
                flow_imbalance = orderbook_pressure = None
                correlation = category_momentum = None
                sentiment_divergence = crowding_risk = smart_money_momentum = tier_performance = None
                price_impact_asym = liquidity_score_micro = toxicity_score_micro = None
                steam_move = reverse_line = None

        # Initialize microstructure factors as None if Phase 2 disabled
        else:
            price_impact_asym = None
            liquidity_score_micro = None
            toxicity_score_micro = None
        
        return MarketFactors(
            market_id=market.id,
            liquidity_factor=liquidity_factor,
            volume_factor=volume_factor,
            time_to_close_factor=time_to_close_factor,
            is_politics=is_politics,
            is_crypto=is_crypto,
            is_sports=is_sports,
            momentum_factor=momentum_factor,
            volatility_factor=volatility_factor,
            # Phase 2 factors
            smart_money_factor=smart_money,
            whale_activity_factor=whale_activity,
            market_profitability_factor=market_profitability,
            quality_factor=quality,
            manipulation_risk_factor=manipulation_risk,
            flow_imbalance_factor=flow_imbalance,
            orderbook_pressure_factor=orderbook_pressure,
            correlation_factor=correlation,
            category_momentum_factor=category_momentum,
            # Phase 3 professional whale factors
            sentiment_divergence_factor=sentiment_divergence,
            crowding_risk_factor=crowding_risk,
            smart_money_momentum_factor=smart_money_momentum,
            tier_performance_factor=tier_performance,
            # NEW: Phase 4 microstructure factors (Agent 15)
            price_impact_asymmetry=price_impact_asym if 'price_impact_asym' in locals() else None,
            liquidity_score=liquidity_score_micro if 'liquidity_score_micro' in locals() else None,
            toxicity_score=toxicity_score_micro if 'toxicity_score_micro' in locals() else None,
            # NEW: Phase 5 Sharp Money Intelligence factors (Cross-Domain Alpha)
            steam_move_factor=steam_move,
            reverse_line_factor=reverse_line,
            # Market structure factors
            market_age_factor=self._calculate_market_age_factor(market, reference_date or datetime.now(timezone.utc)),
        )

    def _compute_crowding_from_batch(
        self,
        market_id: str,
        batch_whale_data: BatchWhaleData,
    ) -> Optional[float]:
        """Compute crowding risk from pre-loaded batch whale positions.

        Uses CrowdingDetector.compute_from_positions() (pure Python, no DB).
        """
        positions = batch_whale_data.positions.get(market_id, [])
        if not positions:
            return None
        try:
            crowding = CrowdingDetector.compute_from_positions(positions)
            if crowding.whale_count < 3:
                return None
            return crowding.score
        except Exception as e:
            self.logger.warning(
                "batch_crowding_computation_failed",
                market_id=market_id,
                error=str(e)[:200],
            )
            return None

    def _compute_sentiment_divergence_from_batch(
        self,
        market_id: str,
        batch_whale_data: BatchWhaleData,
    ) -> Optional[float]:
        """Compute sentiment divergence from pre-loaded batch whale changes.

        Uses SentimentDivergenceCalculator.compute_from_changes() (pure Python, no DB).
        """
        changes = batch_whale_data.changes.get(market_id, [])
        if not changes:
            return None
        try:
            div = SentimentDivergenceCalculator.compute_from_changes(changes)
            if div.confidence < 0.2:
                return None
            return div.divergence * div.confidence
        except Exception as e:
            self.logger.warning(
                "batch_sentiment_divergence_failed",
                market_id=market_id,
                error=str(e)[:200],
            )
            return None

    def _compute_smart_money_momentum_from_batch(
        self,
        market_id: str,
        batch_whale_data: BatchWhaleData,
    ) -> Optional[float]:
        """Compute smart money momentum from pre-loaded batch whale changes.

        Uses SmartMoneyMomentumCalculator.compute_from_changes() (pure Python, no DB).
        Filters to whale/profitable tiers before computing.
        """
        all_changes = batch_whale_data.changes.get(market_id, [])
        if not all_changes:
            return None
        try:
            # Filter to smart money tiers only (same as original query)
            smart_money_tiers = {"whale", "profitable"}
            smart_changes = [
                c for c in all_changes if c.trader_tier in smart_money_tiers
            ]
            if not smart_changes:
                return None
            mom = SmartMoneyMomentumCalculator.compute_from_changes(smart_changes)
            if mom.confidence < 0.2:
                return None
            return mom.momentum * mom.confidence
        except Exception as e:
            self.logger.warning(
                "batch_smart_money_momentum_failed",
                market_id=market_id,
                error=str(e)[:200],
            )
            return None

    async def _get_market_metrics(
        self,
        market_id: str,
        outcome_id: str
    ) -> Optional[MarketMetricsModel]:
        """
        Fetch precomputed metrics from market_metrics table.
        
        This avoids duplicate calculations and leverages existing data pipeline.
        Returns the most recent metrics for the given market/outcome.
        """
        try:
            query = (
                select(MarketMetricsModel)
                .where(
                    MarketMetricsModel.market_id == market_id,
                    MarketMetricsModel.outcome_id == outcome_id
                )
                .order_by(MarketMetricsModel.timestamp.desc())
                .limit(1)
            )
            result = await self.session.execute(query)
            metrics = result.scalar_one_or_none()
            
            if metrics:
                self.logger.debug(
                    "market_metrics_found",
                    market_id=market_id,
                    liquidity_score=metrics.liquidity_score,
                    momentum_score=metrics.momentum_score,
                    volatility=metrics.volatility_30d
                )
            
            return metrics
        except Exception as e:
            self.logger.warning(
                "market_metrics_fetch_failed",
                market_id=market_id,
                error=str(e)
            )
            return None

    def _calculate_liquidity_factor(
        self,
        market: MarketModel,
        market_metrics: Optional[MarketMetricsModel] = None
    ) -> Optional[float]:
        """
        Calculate liquidity factor.
        
        Prefers pre-computed liquidity_score from market_metrics if available,
        otherwise falls back to log(liquidity + 1) calculation.
        
        Higher values indicate more liquid markets.
        """
        # Try using pre-computed metrics first (efficient)
        if market_metrics and market_metrics.liquidity_score is not None:
            # liquidity_score is already normalized 0-100
            # Convert to similar scale as log calculation for consistency
            return float(market_metrics.liquidity_score)
        
        # Fallback: Calculate from raw liquidity
        if market.liquidity is None or market.liquidity <= 0:
            return None
        
        return float(np.log(float(market.liquidity) + 1))

    def _calculate_volume_factor(self, market: MarketModel) -> Optional[float]:
        """
        Calculate volume factor: log(volume_24h + 1).
        
        Higher values indicate more active trading.
        """
        if market.volume_24h is None or market.volume_24h <= 0:
            return None
        
        return float(np.log(float(market.volume_24h) + 1))

    def _calculate_time_to_close_factor(
        self,
        market: MarketModel,
        reference_date: datetime,
    ) -> Optional[float]:
        """
        Calculate time-to-close factor: log(days_until_close).
        
        Higher values indicate markets with longer time horizons.
        
        Fallback logic:
        1. Use end_date if available
        2. Fall back to resolution_date if market is resolved
        3. Estimate from market description (look for date patterns)
        4. Return None only if no date info available
        
        Returns:
            log(days) factor or None if indeterminate
        """
        # Ensure timezone-aware for consistent comparison
        ref_date = reference_date.replace(tzinfo=timezone.utc) if not reference_date.tzinfo else reference_date

        target_date = None

        # Priority 1: Use end_date
        if market.end_date is not None:
            target_date = market.end_date
            target_date = target_date.replace(tzinfo=timezone.utc) if not target_date.tzinfo else target_date

        # Priority 2: Use resolution_date (for already resolved markets)
        elif hasattr(market, 'resolution_date') and market.resolution_date is not None:
            target_date = market.resolution_date
            target_date = target_date.replace(tzinfo=timezone.utc) if not target_date.tzinfo else target_date
        
        # Priority 3: Try to extract date from market question/description
        if target_date is None:
            target_date = self._extract_date_from_market_text(market)
        
        # If still no date, return a default based on market type
        if target_date is None:
            # Default estimate based on category
            category = (market.category or "").lower()
            if "daily" in category or "today" in (market.question or "").lower():
                # Short-term market estimate
                return float(np.log(1))  # log(1 day) = 0
            elif "weekly" in category or "week" in (market.question or "").lower():
                return float(np.log(7))  # ~1.95
            elif "monthly" in category:
                return float(np.log(30))  # ~3.4
            elif "election" in category or "2024" in (market.question or "") or "2025" in (market.question or ""):
                # Election markets tend to be longer term
                return float(np.log(180))  # ~5.2
            else:
                # Generic medium-term default
                return float(np.log(30))  # ~3.4
        
        # Calculate days until target
        days_until_close = (target_date - ref_date).total_seconds() / 86400
        
        # For already closed/resolved markets, return 0 (log(1) = 0)
        if days_until_close <= 0:
            # Market already closed - use small positive value
            return float(np.log(1))  # 0
        
        # Cap extremely long horizons (>5 years is probably data error)
        days_until_close = min(days_until_close, 1825)  # 5 years max
        
        return float(np.log(max(days_until_close, 1)))
    
    def _extract_date_from_market_text(
        self,
        market: MarketModel
    ) -> Optional[datetime]:
        """
        Try to extract target date from market question or description.
        
        Looks for patterns like:
        - "by December 31, 2024"
        - "before Jan 1 2025"
        - "in 2024"
        - "Q4 2024"
        
        Returns:
            Extracted datetime or None
        """
        import re
        from datetime import datetime
        
        text = f"{market.question or ''} {market.description or ''}".lower()
        
        # Pattern 1: Full date like "December 31, 2024" or "Jan 1 2025"
        month_pattern = r'(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+(\d{1,2}),?\s+(\d{4})'
        match = re.search(month_pattern, text)
        if match:
            try:
                month_str, day, year = match.groups()
                month_map = {
                    'january': 1, 'jan': 1, 'february': 2, 'feb': 2,
                    'march': 3, 'mar': 3, 'april': 4, 'apr': 4,
                    'may': 5, 'june': 6, 'jun': 6,
                    'july': 7, 'jul': 7, 'august': 8, 'aug': 8,
                    'september': 9, 'sep': 9, 'october': 10, 'oct': 10,
                    'november': 11, 'nov': 11, 'december': 12, 'dec': 12
                }
                month = month_map.get(month_str, 1)
                return datetime(int(year), month, int(day), tzinfo=timezone.utc)
            except (ValueError, KeyError):
                pass

        # Pattern 2: Quarter like "Q4 2024"
        quarter_pattern = r'q([1-4])\s*(\d{4})'
        match = re.search(quarter_pattern, text)
        if match:
            try:
                quarter, year = match.groups()
                # End of quarter
                quarter_end_months = {1: 3, 2: 6, 3: 9, 4: 12}
                month = quarter_end_months[int(quarter)]
                day = 31 if month in [3, 12] else 30
                return datetime(int(year), month, day, tzinfo=timezone.utc)
            except (ValueError, KeyError):
                pass

        # Pattern 3: Just year like "in 2025"
        year_pattern = r'(?:in|by|before|during)\s+(\d{4})'
        match = re.search(year_pattern, text)
        if match:
            try:
                year = int(match.group(1))
                if 2020 <= year <= 2030:
                    # Assume end of year
                    return datetime(year, 12, 31, tzinfo=timezone.utc)
            except ValueError:
                pass
        
        return None

    def _calculate_market_age_factor(
        self,
        market: MarketModel,
        reference_date: datetime,
    ) -> Optional[float]:
        """
        Calculate market age factor: log(hours_since_creation + 1).

        New markets (< 48h) have systematically wider spreads and more mispricing,
        making them structurally more attractive for alpha capture.

        Lower values = newer markets = more opportunity.
        The percentile ranking inverts this so that newer markets score higher.

        Uses start_date (market open) if available, otherwise created_at (ingestion).

        Args:
            market: Market model from database.
            reference_date: Reference date for age calculation.

        Returns:
            log(hours + 1) or None if no date information is available.
        """
        market_birth = None

        # Priority 1: start_date (when market opened for trading)
        if hasattr(market, "start_date") and market.start_date is not None:
            market_birth = market.start_date
        # Priority 2: created_at (when we ingested it)
        elif hasattr(market, "created_at") and market.created_at is not None:
            market_birth = market.created_at

        if market_birth is None:
            return None

        # Normalise timezone awareness for comparison
        ref = reference_date.replace(tzinfo=timezone.utc) if not reference_date.tzinfo else reference_date
        birth = market_birth.replace(tzinfo=timezone.utc) if not market_birth.tzinfo else market_birth

        hours_old = max((ref - birth).total_seconds() / 3600, 0)

        return float(np.log(hours_old + 1))

    def _calculate_category_factors(self, market: MarketModel) -> tuple[float, float, float]:
        """
        Calculate category factors (one-hot encoding).

        Returns:
            Tuple of (is_politics, is_crypto, is_sports)
        """
        category = (market.category or "").lower()
        
        is_politics = 1.0 if "polit" in category or "election" in category else 0.0
        is_crypto = 1.0 if "crypto" in category or "bitcoin" in category or "ethereum" in category else 0.0
        is_sports = 1.0 if "sport" in category or "nfl" in category or "nba" in category or "nhl" in category else 0.0
        
        return is_politics, is_crypto, is_sports

    async def _get_price_history(
        self,
        market_id: str,
        outcome_id: str,
        reference_date: datetime,
        days: int = 30,
    ) -> List[tuple[datetime, Decimal]]:
        """
        Get price history for a market outcome.
        
        Returns:
            List of (timestamp, close_price) tuples, sorted by timestamp DESC
        """
        cutoff_date = reference_date - timedelta(days=days)
        
        query = select(
            OHLCVBarModel.timestamp,
            OHLCVBarModel.close,
        ).where(
            OHLCVBarModel.market_id == market_id,
            OHLCVBarModel.outcome_id == outcome_id,
            OHLCVBarModel.timestamp <= reference_date,
            OHLCVBarModel.timestamp >= cutoff_date,
        ).order_by(OHLCVBarModel.timestamp.desc())
        
        result = await self.session.execute(query)
        rows = result.all()
        
        return [(row[0], row[1]) for row in rows]

    def _calculate_momentum(
        self,
        price_history: List[tuple[datetime, Decimal]],
        days: int = 7,
    ) -> Optional[float]:
        """
        Calculate momentum factor: percentage price change over last N days.
        
        Args:
            price_history: List of (timestamp, price) tuples, sorted DESC
            days: Lookback period
            
        Returns:
            Percentage price change (e.g., 5.0 for 5% gain)
        """
        if len(price_history) < 2:
            return None
        
        # Get most recent price and price N days ago
        current_price = float(price_history[0][1])
        
        # Find price closest to N days ago
        target_date = price_history[0][0] - timedelta(days=days)
        
        # Find closest price to target_date
        past_price = None
        min_diff = float('inf')
        
        for timestamp, price in price_history:
            diff = abs((timestamp - target_date).total_seconds())
            if diff < min_diff:
                min_diff = diff
                past_price = float(price)
        
        if past_price is None or past_price == 0:
            return None
        
        # Calculate percentage change
        return ((current_price - past_price) / past_price) * 100

    def _calculate_volatility(
        self,
        price_history: List[tuple[datetime, Decimal]],
        days: int = 7,
    ) -> Optional[float]:
        """
        Calculate volatility factor: annualized standard deviation of returns.
        
        Args:
            price_history: List of (timestamp, price) tuples, sorted DESC
            days: Lookback period
            
        Returns:
            Annualized volatility as percentage (e.g., 25.0 for 25% vol)
        """
        if len(price_history) < 3:
            return None
        
        # Calculate returns
        returns = []
        for i in range(len(price_history) - 1):
            current_price = float(price_history[i][1])
            previous_price = float(price_history[i + 1][1])
            
            if previous_price > 0:
                ret = np.log(current_price / previous_price)
                returns.append(ret)
        
        if len(returns) < 2:
            return None
        
        # Calculate standard deviation
        returns_array = np.array(returns)
        volatility = float(np.std(returns_array))
        
        # Annualize (assuming prices are roughly daily or more frequent)
        # For prediction markets, use sqrt(365) for annualization
        annualized_volatility = volatility * np.sqrt(365)
        
        return annualized_volatility * 100  # Convert to percentage

    async def calculate_all_factors(
        self,
        reference_date: Optional[datetime] = None,
        min_liquidity: float = 100.0,
    ) -> Dict[str, MarketFactors]:
        """
        Calculate factors for all active markets.
        
        Args:
            reference_date: Date for factor calculation (default: now)
            min_liquidity: Minimum liquidity threshold
            
        Returns:
            Dictionary mapping market_id to MarketFactors
        """
        if reference_date is None:
            reference_date = datetime.now(timezone.utc)
        
        # Get all active markets with sufficient liquidity
        # Use joinedload to eagerly load outcomes to prevent lazy loading issues in async context
        query = (
            select(MarketModel)
            .where(
                MarketModel.status == "open",
                MarketModel.liquidity >= min_liquidity,
            )
            .options(joinedload(MarketModel.outcomes))
        )

        result = await self.session.execute(query)
        markets = result.unique().scalars().all()
        
        self.logger.info(
            "calculating_factors",
            market_count=len(markets),
            reference_date=reference_date.isoformat(),
            min_liquidity=min_liquidity,
        )
        
        factors_dict = {}
        
        for market in markets:
            # Get primary outcome (first outcome)
            if not market.outcomes or len(market.outcomes) == 0:
                continue
            
            outcome_id = market.outcomes[0].id
            
            try:
                factors = await self.calculate_factors(market, outcome_id, reference_date)
                factors_dict[market.id] = factors
            except Exception as e:
                self.logger.warning(
                    "factor_calculation_failed",
                    market_id=market.id,
                    error=str(e),
                )
                continue
        
        # Calculate percentile rankings
        factors_dict = self._calculate_percentile_rankings(factors_dict)
        
        self.logger.info(
            "factors_calculated",
            markets_processed=len(factors_dict),
        )
        
        return factors_dict

    async def calculate_all_factors_parallel(
        self,
        reference_date: Optional[datetime] = None,
        min_liquidity: float = 100.0,
        max_concurrent: int = 10,
    ) -> Dict[str, MarketFactors]:
        """
        Calculate factors for all active markets IN PARALLEL.

        This is the optimized version that processes multiple markets concurrently
        using a semaphore to limit resource usage.

        Performance: ~10x faster than sequential calculate_all_factors for 100+ markets.

        Args:
            reference_date: Date for factor calculation (default: now)
            min_liquidity: Minimum liquidity threshold
            max_concurrent: Maximum concurrent market calculations (default: 10)

        Returns:
            Dictionary mapping market_id to MarketFactors
        """
        if reference_date is None:
            reference_date = datetime.now(timezone.utc)

        # Get all active markets with sufficient liquidity
        query = (
            select(MarketModel)
            .where(
                MarketModel.status == "open",
                MarketModel.liquidity >= min_liquidity,
            )
            .options(joinedload(MarketModel.outcomes))
        )

        result = await self.session.execute(query)
        markets = result.unique().scalars().all()

        self.logger.info(
            "calculating_factors_parallel",
            market_count=len(markets),
            reference_date=reference_date.isoformat(),
            min_liquidity=min_liquidity,
            max_concurrent=max_concurrent,
        )

        # Use semaphore to limit concurrent calculations
        semaphore = asyncio.Semaphore(max_concurrent)

        async def calc_with_limit(
            market: MarketModel,
        ) -> Tuple[str, Optional[MarketFactors]]:
            """Calculate factors for a single market with concurrency limit."""
            if not market.outcomes or len(market.outcomes) == 0:
                return (market.id, None)

            outcome_id = market.outcomes[0].id

            async with semaphore:
                try:
                    factors = await self.calculate_factors(
                        market, outcome_id, reference_date
                    )
                    return (market.id, factors)
                except Exception as e:
                    self.logger.warning(
                        "factor_calculation_failed",
                        market_id=market.id,
                        error=str(e),
                    )
                    return (market.id, None)

        # Run all market calculations in parallel
        tasks = [calc_with_limit(m) for m in markets]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Collect successful results
        factors_dict = {}
        for result in results:
            if isinstance(result, Exception):
                continue
            market_id, factors = result
            if factors is not None:
                factors_dict[market_id] = factors

        # Calculate percentile rankings
        factors_dict = self._calculate_percentile_rankings(factors_dict)

        self.logger.info(
            "factors_calculated_parallel",
            markets_processed=len(factors_dict),
            total_markets=len(markets),
        )

        return factors_dict

    def _calculate_percentile_rankings(
        self,
        factors_dict: Dict[str, MarketFactors],
    ) -> Dict[str, MarketFactors]:
        """
        Calculate percentile rankings and IC-weighted composite score.

        Percentile rankings are computed cross-sectionally for base factors.
        The composite score uses IC-validated weights from factor_analysis.yaml
        so that only factors with demonstrated predictive power contribute.

        Args:
            factors_dict: Dictionary of market_id -> MarketFactors

        Returns:
            Updated dictionary with percentile rankings and composite score filled in
        """
        if len(factors_dict) == 0:
            return factors_dict

        # Collect values for each factor
        liquidity_values = []
        volume_values = []
        momentum_values = []
        volatility_values = []
        time_to_close_values = []

        market_ids = []

        for market_id, factors in factors_dict.items():
            market_ids.append(market_id)
            liquidity_values.append(factors.liquidity_factor if factors.liquidity_factor is not None else np.nan)
            volume_values.append(factors.volume_factor if factors.volume_factor is not None else np.nan)
            momentum_values.append(factors.momentum_factor if factors.momentum_factor is not None else np.nan)
            volatility_values.append(factors.volatility_factor if factors.volatility_factor is not None else np.nan)
            time_to_close_values.append(factors.time_to_close_factor if factors.time_to_close_factor is not None else np.nan)

        # Collect additional factor values for composite
        smart_money_values = []
        whale_activity_values = []
        market_age_values = []
        for market_id in market_ids:
            factors = factors_dict[market_id]
            smart_money_values.append(factors.smart_money_factor if factors.smart_money_factor is not None else np.nan)
            whale_activity_values.append(factors.whale_activity_factor if factors.whale_activity_factor is not None else np.nan)
            market_age_values.append(factors.market_age_factor if factors.market_age_factor is not None else np.nan)

        # Calculate percentile ranks (higher value = higher percentile)
        liquidity_percentiles = self._rank_percentile(liquidity_values, higher_is_better=True)
        volume_percentiles = self._rank_percentile(volume_values, higher_is_better=True)
        momentum_percentiles = self._rank_percentile(momentum_values, higher_is_better=True)
        volatility_percentiles = self._rank_percentile(volatility_values, higher_is_better=False)  # Lower vol is better
        # IC = -0.203 (p<0.001): shorter time-to-close predicts better returns
        time_to_close_percentiles = self._rank_percentile(time_to_close_values, higher_is_better=False)
        smart_money_percentiles = self._rank_percentile(smart_money_values, higher_is_better=True)
        whale_activity_percentiles = self._rank_percentile(whale_activity_values, higher_is_better=True)
        # Lower age = newer = more mispricing opportunity, so higher_is_better=False
        market_age_percentiles = self._rank_percentile(market_age_values, higher_is_better=False)

        # Check factor correlations for orthogonality (log warnings for |r| > 0.7)
        self._check_factor_correlations({
            "momentum": momentum_values,
            "liquidity": liquidity_values,
            "volume": volume_values,
            "time_to_close": time_to_close_values,
            "smart_money": smart_money_values,
            "whale_activity": whale_activity_values,
            "market_age": market_age_values,
        })

        # Load IC-validated weights from config (single source of truth)
        config_weights = self._load_factor_weights(category=None)

        # Map config weight keys to percentile lists
        # Each entry: (config_key, percentile_list, default_weight)
        weighted_factors = [
            ("momentum", momentum_percentiles, 0.585),
            ("liquidity", liquidity_percentiles, 0.195),
            ("volume", volume_percentiles, 0.120),
            ("time_to_close", time_to_close_percentiles, 0.050),
            ("smart_money", smart_money_percentiles, 0.025),
            ("whale_activity", whale_activity_percentiles, 0.025),
            ("market_age", market_age_percentiles, 0.030),
        ]

        # Update factors with percentiles and compute weighted composite
        for i, market_id in enumerate(market_ids):
            factors_dict[market_id].liquidity_percentile = liquidity_percentiles[i]
            factors_dict[market_id].volume_percentile = volume_percentiles[i]
            factors_dict[market_id].momentum_percentile = momentum_percentiles[i]
            factors_dict[market_id].volatility_percentile = volatility_percentiles[i]

            # IC-weighted composite score with per-factor attribution
            weighted_sum = 0.0
            total_weight = 0.0
            contributions = {}

            for config_key, pctile_list, default_w in weighted_factors:
                w = config_weights.get(config_key, default_w)
                p = pctile_list[i]
                if w > 0 and p is not None and not np.isnan(p):
                    weighted_sum += w * p
                    total_weight += w
                    contributions[config_key] = w * p

            if total_weight > 0:
                factors_dict[market_id].composite_score = float(weighted_sum / total_weight)
                # Store each factor's percentage contribution to composite
                factors_dict[market_id].factor_contributions = {
                    k: round((v / weighted_sum) * 100, 1) for k, v in contributions.items()
                }

        return factors_dict

    def _rank_percentile(
        self,
        values: List[float],
        higher_is_better: bool = True,
    ) -> List[Optional[float]]:
        """
        Calculate percentile rank for a list of values.
        
        Args:
            values: List of values (can contain NaN)
            higher_is_better: If True, higher values get higher percentiles
            
        Returns:
            List of percentiles (0-100), with None for NaN values
        """
        # Filter out NaN values
        valid_indices = [i for i, v in enumerate(values) if not np.isnan(v)]
        valid_values = [values[i] for i in valid_indices]
        
        if len(valid_values) == 0:
            return [None] * len(values)
        
        # Sort values
        sorted_pairs = sorted(
            [(i, v) for i, v in zip(valid_indices, valid_values)],
            key=lambda x: x[1],
            reverse=not higher_is_better,
        )
        
        # Assign percentiles
        percentiles = [None] * len(values)
        n = len(sorted_pairs)
        
        for rank, (original_idx, value) in enumerate(sorted_pairs):
            # Percentile = rank / (n - 1) * 100
            percentile = (rank / (n - 1)) * 100 if n > 1 else 50.0
            percentiles[original_idx] = percentile
        
        return percentiles

    def _check_factor_correlations(
        self,
        factor_vectors: Dict[str, List[float]],
        threshold: float = 0.7,
    ) -> None:
        """
        Check pairwise Spearman correlations between active factors.

        Logs warnings when |correlation| exceeds the threshold, indicating
        redundant factors that may cause double-counting in the composite score.

        Args:
            factor_vectors: Dictionary of factor_name -> raw values list.
            threshold: Absolute correlation threshold for warnings.
        """
        from scipy import stats as scipy_stats

        # Filter to factors with enough valid (non-NaN) data
        valid_factors = {}
        for name, values in factor_vectors.items():
            clean = [v for v in values if not np.isnan(v)]
            if len(clean) >= 20:
                valid_factors[name] = values

        if len(valid_factors) < 2:
            return

        names = list(valid_factors.keys())
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a_name, b_name = names[i], names[j]
                a_vals = valid_factors[a_name]
                b_vals = valid_factors[b_name]

                # Build paired observations (both non-NaN)
                paired_a, paired_b = [], []
                for av, bv in zip(a_vals, b_vals):
                    if not np.isnan(av) and not np.isnan(bv):
                        paired_a.append(av)
                        paired_b.append(bv)

                if len(paired_a) < 20:
                    continue

                try:
                    rho, _ = scipy_stats.spearmanr(paired_a, paired_b)
                except Exception:
                    continue

                if abs(rho) > threshold and len(paired_a) >= 500:
                    self.logger.warning(
                        "factor_correlation_high",
                        factor_a=a_name,
                        factor_b=b_name,
                        spearman_rho=round(rho, 3),
                        threshold=threshold,
                        n_observations=len(paired_a),
                        action="consider_merging_or_dropping_one",
                    )
                elif abs(rho) > 0.5:
                    self.logger.info(
                        "factor_correlation_moderate",
                        factor_a=a_name,
                        factor_b=b_name,
                        spearman_rho=round(rho, 3),
                        n_observations=len(paired_a),
                    )

    # ========================================
    # BATCH-OPTIMIZED FACTOR CALCULATIONS
    # ========================================
    # These methods calculate factors from pre-loaded data without additional DB queries.
    # They replace the query-based methods when batch data is available.

    def _calculate_smart_money_from_batch(self, batch_data: MarketFactorData) -> Optional[float]:
        """
        Calculate smart money factor from batch-loaded trader data.

        This is the optimized version that uses pre-loaded data instead of querying.
        Replaces _calculate_smart_money_factor for batch processing.

        Returns:
            Smart money factor (0-1), or None if no data
        """
        traders = batch_data.trader_data
        if not traders:
            return 0.2  # Base score indicating no smart money presence

        try:
            # Filter for smart money traders (whale or profitable tier)
            smart_traders = [
                t for t in traders
                if hasattr(t, 'trader_tier') and t.trader_tier in ('whale', 'profitable')
            ]

            if not smart_traders:
                return 0.2

            # Calculate components (same logic as _calculate_smart_money_factor)
            # 1. Average win rate (30% weight)
            avg_win_rate = sum(float(t.win_rate or 0) for t in smart_traders) / len(smart_traders)

            # 2. Trader count score (25% weight) - 5+ whales = 1.0
            trader_count_score = min(len(smart_traders) / 5.0, 1.0)

            # 3. P&L weighted by volume (25% weight)
            total_volume = sum(float(t.market_volume or 0) for t in smart_traders)
            if total_volume > 0:
                weighted_pnl = sum(
                    float(t.total_pnl or 0) * (float(t.market_volume or 0) / total_volume)
                    for t in smart_traders
                )
                pnl_score = min(max(weighted_pnl / 10000, 0), 1.0)
            else:
                pnl_score = 0.0

            # 4. Historical accuracy (20% weight) - from batch data
            historical_accuracy = batch_data.historical_accuracy

            # Composite score
            smart_money_score = (
                avg_win_rate * 0.30 +
                trader_count_score * 0.25 +
                pnl_score * 0.25 +
                historical_accuracy * 0.20
            )

            return min(smart_money_score, 1.0)

        except Exception as e:
            self.logger.debug("smart_money_from_batch_failed", error=str(e))
            return None

    def _calculate_whale_activity_from_batch(self, batch_data: MarketFactorData) -> Optional[float]:
        """
        Calculate whale activity factor from batch-loaded trader data.

        This is the optimized version that uses pre-loaded data instead of querying.
        Replaces _calculate_whale_activity_factor for batch processing.

        Returns:
            Whale activity factor (0-1), or 0.0 if no whale activity
        """
        traders = batch_data.trader_data
        if not traders:
            return 0.0

        try:
            # Filter for actual whales only
            whales = [
                t for t in traders
                if hasattr(t, 'trader_tier') and t.trader_tier == 'whale'
            ]

            if not whales:
                return 0.0

            # Calculate components (same logic as _calculate_whale_activity_factor)
            # 1. Whale count score (40% weight) - 5+ whales = 1.0
            whale_count_score = min(len(whales) / 5.0, 1.0)

            # 2. Total volume score (30% weight) - normalize by $100k
            total_whale_volume = sum(float(w.market_volume or 0) for w in whales)
            volume_score = min(total_whale_volume / 100000, 1.0)

            # 3. Average position size score (30% weight) - normalize by $10k
            avg_whale_position = sum(float(w.avg_position_value or 0) for w in whales) / len(whales)
            position_score = min(avg_whale_position / 10000, 1.0)

            # Composite whale activity factor
            whale_factor = (
                whale_count_score * 0.4 +
                volume_score * 0.3 +
                position_score * 0.3
            )

            return min(whale_factor, 1.0)

        except Exception as e:
            self.logger.debug("whale_activity_from_batch_failed", error=str(e))
            return 0.0

    def _calculate_profitability_from_batch(self, batch_data: MarketFactorData) -> Optional[float]:
        """
        Calculate market profitability factor from batch-loaded data.

        This is the optimized version that uses pre-loaded data instead of querying.
        Replaces _calculate_market_profitability_factor for batch processing.

        Returns:
            Profitability factor (0-1), or None if no data
        """
        metrics = batch_data.market_success_metrics
        if not metrics:
            return None

        try:
            sharpe_ratio = metrics.get("sharpe_ratio")
            win_rate = metrics.get("win_rate")

            if sharpe_ratio is None:
                return None

            # Normalize Sharpe ratio to [0, 1] - Sharpe > 2.0 is excellent
            sharpe_normalized = min(max(sharpe_ratio / 2.0, 0.0), 1.0)

            # Blend with win rate if available
            if win_rate is not None:
                profitability = 0.7 * sharpe_normalized + 0.3 * win_rate
            else:
                profitability = sharpe_normalized

            return profitability

        except Exception as e:
            self.logger.debug("profitability_from_batch_failed", error=str(e))
            return None

    # ========================================
    # NEW PHASE 2 FACTOR CALCULATION METHODS
    # ========================================

    async def _calculate_smart_money_factor(self, market_id: str) -> Optional[float]:
        """
        Calculate smart money factor (0-1) using REAL trader data AND historical accuracy.
        
        Measures presence of profitable/whale traders in the market using
        actual win rates and P&L from the Polymarket API, weighted by their
        historical accuracy in similar markets.
        
        Higher values = more "smart money" activity with proven track record.
        
        ENHANCED: Now uses historical position snapshots to validate predictive accuracy!
        """
        try:
            # Get whales and profitable traders active in this market
            query = text("""
                SELECT 
                    tp.trader_id,
                    tp.win_rate,
                    tp.total_pnl,
                    tp.trader_tier,
                    tma.total_trades,
                    tma.total_volume
                FROM trader_profiles tp
                JOIN trader_market_activity tma ON tp.trader_id = tma.trader_id
                WHERE tma.market_id = :market_id
                  AND tp.trader_tier IN ('whale', 'profitable')
                  AND tp.api_last_updated > NOW() - INTERVAL '7 days'
                  AND tp.total_trades >= 10  -- Minimum credibility threshold
            """)
            
            result = await self.session.execute(query, {"market_id": market_id})
            traders = result.fetchall()
            
            if not traders:
                # No smart money detected - return low score
                return 0.2  # Base score indicating no smart money presence
            
            # Calculate smart money score from REAL API data
            # Components:
            # 1. Average win rate of smart traders (30% weight)
            # 2. Number of smart traders (25% weight)
            # 3. Average P&L weighted by volume (25% weight)
            # 4. Historical accuracy from snapshots (20% weight) - NEW!
            
            # Convert Decimals to floats for arithmetic
            avg_win_rate = float(sum(float(t.win_rate or 0) for t in traders) / len(traders))

            # Normalize trader count (5+ whales = 1.0)
            trader_count_score = min(len(traders) / 5.0, 1.0)

            # Weight P&L by trading volume (more volume = more conviction)
            total_volume = float(sum(float(t.total_volume or 0) for t in traders))
            if total_volume > 0:
                weighted_pnl = sum(
                    float(t.total_pnl or 0) * (float(t.total_volume or 0) / total_volume)
                    for t in traders
                )
                # Normalize P&L score (positive = good, cap at 1.0)
                pnl_score = min(max(weighted_pnl / 10000, 0), 1.0)  # $10k = 1.0
            else:
                pnl_score = 0.0
            
            # NEW: Historical accuracy score from snapshots
            # Check if these traders historically made money when they took positions
            historical_accuracy = await self._calculate_historical_whale_accuracy(market_id, [t.trader_id for t in traders])
            
            # Composite smart money factor (with historical weighting)
            smart_money_score = (
                avg_win_rate * 0.30 +
                trader_count_score * 0.25 +
                pnl_score * 0.25 +
                historical_accuracy * 0.20
            )
            
            self.logger.debug(
                "smart_money_calculated",
                market_id=market_id,
                traders=len(traders),
                avg_win_rate=avg_win_rate,
                historical_accuracy=historical_accuracy,
                score=smart_money_score
            )
            
            return min(smart_money_score, 1.0)
            
        except Exception as e:
            self.logger.warning("smart_money_calculation_failed", market_id=market_id, error=str(e))
            return None
    
    async def _calculate_historical_whale_accuracy(
        self,
        market_id: str,
        trader_ids: List[str]
    ) -> float:
        """
        Calculate historical accuracy of whale positions.
        
        Queries whale_position_snapshots (normalized schema) to analyze
        historical PnL trends for these traders.
        
        Args:
            market_id: Current market ID
            trader_ids: List of trader addresses to analyze
            
        Returns:
            Historical accuracy score (0-1), where 1.0 = always profitable
        """
        try:
            if not trader_ids:
                return 0.5  # Neutral if no traders
            
            # Query historical snapshots for these whales (normalized: aggregate by trader, timestamp)
            query = text("""
                WITH whale_snapshots AS (
                    SELECT
                        whale_address,
                        snapshot_timestamp,
                        SUM(unrealized_pnl) AS total_pnl,
                        COUNT(*) AS position_count
                    FROM whale_position_snapshots
                    WHERE whale_address = ANY(:trader_ids)
                      AND snapshot_timestamp >= NOW() - INTERVAL '30 days'
                    GROUP BY whale_address, snapshot_timestamp
                    HAVING COUNT(*) > 0
                    ORDER BY whale_address, snapshot_timestamp
                ),
                pnl_changes AS (
                    SELECT 
                        whale_address,
                        total_pnl - LAG(total_pnl) OVER (
                            PARTITION BY whale_address 
                            ORDER BY snapshot_timestamp
                        ) as pnl_change
                    FROM whale_snapshots
                )
                SELECT 
                    COUNT(*) as total_snapshots,
                    SUM(CASE WHEN pnl_change > 0 THEN 1 ELSE 0 END) as profitable_periods,
                    AVG(CASE WHEN pnl_change > 0 THEN 1.0 ELSE 0.0 END) as win_rate
                FROM pnl_changes
                WHERE pnl_change IS NOT NULL
            """)
            
            result = await self.session.execute(query, {"trader_ids": trader_ids})
            row = result.fetchone()
            
            if not row or not row.total_snapshots or row.total_snapshots < 3:
                # Not enough historical data, use neutral
                return 0.5
            
            # Historical accuracy = win rate on historical snapshots
            historical_win_rate = row.win_rate if row.win_rate is not None else 0.5
            
            # Adjust for sample size (more history = more confidence)
            sample_size_weight = min(row.total_snapshots / 10.0, 1.0)
            
            # Blend with neutral (0.5) based on sample size
            accuracy_score = historical_win_rate * sample_size_weight + 0.5 * (1 - sample_size_weight)
            
            self.logger.debug(
                "historical_accuracy_calculated",
                market_id=market_id,
                total_snapshots=row.total_snapshots,
                win_rate=historical_win_rate,
                accuracy_score=accuracy_score
            )
            
            return min(max(accuracy_score, 0.0), 1.0)
            
        except Exception as e:
            self.logger.warning(
                "historical_accuracy_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            return 0.5  # Return neutral if calculation fails
    
    async def _calculate_whale_activity_factor(self, market_id: str) -> Optional[float]:
        """
        Calculate whale activity factor (0-1) using REAL position data.
        
        Measures presence and activity level of whale traders using
        actual position sizes and trading volume from the API.
        
        Higher values = more whale interest and conviction.
        
        NEW: Uses real trader position data from whale tracking system!
        """
        try:
            # Get whales active in this market with actual position data
            query = text("""
                SELECT 
                    tp.trader_id,
                    tp.total_pnl,
                    tp.win_rate,
                    tp.total_volume_traded,
                    tp.avg_position_size,
                    tma.total_trades,
                    tma.total_volume as market_volume,
                    COALESCE(tma.total_volume / NULLIF(tma.total_trades, 0), 0) as avg_position_value,
                    tma.last_trade_timestamp as last_activity
                FROM trader_profiles tp
                JOIN trader_market_activity tma ON tp.trader_id = tma.trader_id
                WHERE tma.market_id = :market_id
                  AND tp.trader_tier = 'whale'  -- Only actual whales
                  AND tp.api_last_updated > NOW() - INTERVAL '7 days'
                  AND tma.last_trade_timestamp > NOW() - INTERVAL '30 days'
            """)
            
            result = await self.session.execute(query, {"market_id": market_id})
            whales = result.fetchall()
            
            if not whales:
                return 0.0  # No whale activity
            
            # Calculate whale activity score from REAL position data
            # Components:
            # 1. Number of whales (40% weight) - more whales = more interest
            # 2. Total whale volume (30% weight) - more $ = more conviction
            # 3. Average position size (30% weight) - larger positions = more confident
            
            # Component 1: Whale count (5+ whales = 1.0)
            whale_count_score = min(len(whales) / 5.0, 1.0)

            # Component 2: Total volume (normalize by $100k)
            # Convert Decimals to floats for arithmetic
            total_whale_volume = float(sum(float(w.market_volume or 0) for w in whales))
            volume_score = min(total_whale_volume / 100000, 1.0)

            # Component 3: Average position size (normalize by $10k)
            avg_whale_position = float(sum(float(w.avg_position_value or 0) for w in whales) / len(whales))
            position_score = min(avg_whale_position / 10000, 1.0)
            
            # Composite whale activity factor
            whale_factor = (
                whale_count_score * 0.4 +
                volume_score * 0.3 +
                position_score * 0.3
            )
            
            self.logger.debug(
                "whale_activity_calculated",
                market_id=market_id,
                whales=len(whales),
                total_volume=total_whale_volume,
                avg_position=avg_whale_position,
                score=whale_factor
            )
            
            return min(whale_factor, 1.0)
            
        except Exception as e:
            self.logger.warning("whale_activity_calculation_failed", market_id=market_id, error=str(e))
            return 0.0  # Return 0 instead of None to indicate no whale activity
    
    async def _calculate_market_profitability_factor(self, market_id: str) -> Optional[float]:
        """
        Calculate market profitability factor (Sharpe ratio normalized to 0-1).
        
        Measures historical edge in this market.
        Higher values = more profitable to trade historically.
        """
        try:
            query = text("""
                SELECT sharpe_ratio, win_rate_all_traders
                FROM market_success_metrics
                WHERE market_id = :market_id
            """)
            
            result = await self.session.execute(query, {"market_id": market_id})
            row = result.fetchone()
            
            if not row or row.sharpe_ratio is None:
                return None
            
            # Normalize Sharpe ratio to [0, 1]
            # Assume Sharpe > 2.0 is excellent (maps to 1.0)
            sharpe_normalized = min(max(row.sharpe_ratio / 2.0, 0.0), 1.0)
            
            # Blend with win rate if available
            if row.win_rate_all_traders:
                win_rate_normalized = row.win_rate_all_traders  # Already 0-1
                profitability = 0.7 * sharpe_normalized + 0.3 * win_rate_normalized
            else:
                profitability = sharpe_normalized
            
            return profitability
            
        except Exception as e:
            self.logger.warning("profitability_calculation_failed", market_id=market_id, error=str(e))
            return None
    
    async def _calculate_quality_factor(self, market_id: str) -> Optional[float]:
        """
        Calculate market quality factor (0-1).

        Measures resolution quality and trustworthiness.
        Higher values = cleaner resolution history.
        """
        try:
            return await self.quality_tracker.calculate_resolution_quality(market_id)
        except Exception as e:
            self.logger.warning("quality_calculation_failed", market_id=market_id, error=str(e))
            try:
                await self.session.rollback()
            except Exception:
                pass
            return None
    
    async def _calculate_manipulation_risk_factor(self, market_id: str) -> Optional[float]:
        """
        Calculate manipulation risk factor (0-1).

        Detects suspicious price/volume patterns.
        Higher values = more risky/suspicious.
        """
        try:
            manipulation_score = await self.quality_tracker.detect_manipulation_patterns(market_id)
            return float(manipulation_score)
        except Exception as e:
            self.logger.warning("manipulation_risk_calculation_failed", market_id=market_id, error=str(e))
            try:
                await self.session.rollback()
            except Exception:
                pass
            return None
    
    async def _calculate_flow_imbalance_factor(
        self,
        market_id: str,
        outcome_id: str,
        window_minutes: int = 60
    ) -> Optional[float]:
        """
        Calculate flow imbalance factor (-1 to 1).
        
        Measures buy vs sell pressure.
        Positive = buy pressure, Negative = sell pressure.
        """
        try:
            imbalance = await self.flow_tracker.calculate_flow_imbalance(
                market_id, outcome_id, window_minutes
            )
            return float(imbalance)
        except Exception as e:
            self.logger.warning("flow_imbalance_calculation_failed", market_id=market_id, error=str(e))
            try:
                await self.session.rollback()
            except Exception:
                pass
            return None
    
    async def _calculate_orderbook_pressure_factor(
        self,
        market_id: str,
        outcome_id: str
    ) -> Optional[float]:
        """
        Calculate orderbook pressure factor (-1 to 1).
        
        Measures bid vs ask depth imbalance.
        Positive = bid-heavy (bullish), Negative = ask-heavy (bearish).
        """
        try:
            pressure = await self.flow_tracker.analyze_orderbook_pressure(market_id, outcome_id)
            return pressure.imbalance
        except Exception as e:
            self.logger.warning("orderbook_pressure_calculation_failed", market_id=market_id, error=str(e))
            try:
                await self.session.rollback()
            except Exception:
                pass
            return None
    
    async def _calculate_correlation_factor(self, market_id: str) -> Optional[float]:
        """
        Calculate correlation factor.
        
        Average correlation to related markets (same category).
        Higher absolute values = more correlated to peers.
        """
        try:
            query = text("""
                SELECT AVG(ABS(correlation_30d)) as avg_correlation
                FROM (
                    SELECT correlation_30d FROM cross_market_correlations
                    WHERE market_id_1 = :market_id AND correlation_30d IS NOT NULL
                    UNION ALL
                    SELECT correlation_30d FROM cross_market_correlations
                    WHERE market_id_2 = :market_id AND correlation_30d IS NOT NULL
                ) combined
            """)
            
            result = await self.session.execute(query, {"market_id": market_id})
            row = result.fetchone()
            
            if not row or row.avg_correlation is None:
                return None
            
            return float(row.avg_correlation)
            
        except Exception as e:
            self.logger.warning("correlation_calculation_failed", market_id=market_id, error=str(e))
            return None
    
    async def _calculate_category_momentum_factor(self, category: str) -> Optional[float]:
        """
        Calculate category momentum factor.
        
        Average momentum of markets in the same category.
        Positive = category trending up, Negative = trending down.
        """
        try:
            query = text("""
                SELECT AVG(momentum_factor) as avg_momentum
                FROM market_factor_scores mfs
                JOIN markets m ON mfs.market_id = m.id
                WHERE m.category = :category
                  AND mfs.momentum_factor IS NOT NULL
                  AND mfs.score_date > NOW() - INTERVAL '7 days'
            """)
            
            result = await self.session.execute(query, {"category": category})
            row = result.fetchone()
            
            if not row or row.avg_momentum is None:
                return None
            
            return float(row.avg_momentum)
            
        except Exception as e:
            self.logger.warning("category_momentum_calculation_failed", category=category, error=str(e))
            return None
    
    # ========================================
    # END PHASE 2 FACTOR METHODS
    # ========================================
    
    # ========================================
    # PHASE 3 PROFESSIONAL WHALE FACTOR METHODS
    # ========================================
    
    async def _calculate_sentiment_divergence_factor(self, market_id: str) -> Optional[float]:
        """
        Calculate sentiment divergence factor (-1 to 1).

        Measures disagreement between whale/smart money and retail traders.
        Professional quant approach: Trade when smart money disagrees with crowd.

        Returns:
            +1: Whales buying, retail selling (bullish signal)
            -1: Whales selling, retail buying (bearish signal)
             0: Agreement (no edge)
        """
        try:
            return await self.sentiment_divergence.get_divergence_factor(
                market_id=market_id,
                lookback_hours=24
            )
        except Exception as e:
            self.logger.warning(
                "sentiment_divergence_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            try:
                await self.session.rollback()
            except Exception:
                pass
            return None
    
    async def _calculate_crowding_risk_factor(self, market_id: str) -> Optional[float]:
        """
        Calculate crowding risk factor (0-1).
        
        Measures position concentration risk - when too many whales in same trade.
        Professional quant risk management: Reduce size when crowded.
        
        Returns:
            0-1, higher = more crowded = higher risk
        """
        try:
            return await self.crowding_detector.get_crowding_factor(market_id)
        except Exception as e:
            self.logger.warning(
                "crowding_risk_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            try:
                await self.session.rollback()
            except Exception:
                pass
            return None

    async def _calculate_smart_money_momentum_factor(self, market_id: str) -> Optional[float]:
        """
        Calculate smart money momentum factor (-1 to 1).

        Measures recent changes in whale positioning - timing matters!
        Professional insight: Recent whale entry > stale positions.

        Returns:
            +1: Strong recent accumulation
            -1: Strong recent distribution
             0: No recent activity
        """
        try:
            return await self.smart_money_momentum.get_momentum_factor(
                market_id=market_id,
                lookback_hours=24
            )
        except Exception as e:
            self.logger.warning(
                "smart_money_momentum_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            try:
                await self.session.rollback()
            except Exception:
                pass
            return None

    async def _calculate_tier_performance_factor(
        self,
        market_id: Optional[str],
        category: Optional[str]
    ) -> Optional[float]:
        """
        Calculate tier performance factor (0-1).

        Returns whale win rate in this market/category.
        Professional insight: Follow whales only where they have proven edge.

        Returns:
            0-1, higher = whales more successful in this market/category
        """
        try:
            return await self.tier_performance.get_tier_performance_factor(
                market_id=market_id,
                category=category,
                lookback_days=90
            )
        except Exception as e:
            self.logger.warning(
                "tier_performance_calculation_failed",
                market_id=market_id,
                category=category,
                error=str(e)
            )
            try:
                await self.session.rollback()
            except Exception:
                pass
            return None
    
    # ========================================
    # END PHASE 3 FACTOR METHODS
    # ========================================

    def to_feature_vector(self, factors: MarketFactors) -> np.ndarray:
        """
        Convert factors to feature vector for regression.
        
        Args:
            factors: MarketFactors object
            
        Returns:
            NumPy array of feature values
        """
        return np.array([
            factors.liquidity_factor or 0.0,
            factors.volume_factor or 0.0,
            factors.time_to_close_factor or 0.0,
            factors.is_politics,
            factors.is_crypto,
            factors.is_sports,
            factors.momentum_factor or 0.0,
            factors.volatility_factor or 0.0,
            # Phase 2 factors
            factors.smart_money_factor or 0.0,
            factors.whale_activity_factor or 0.0,
            factors.market_profitability_factor or 0.0,
            factors.quality_factor or 0.0,
            factors.manipulation_risk_factor or 0.0,
            factors.flow_imbalance_factor or 0.0,
            factors.orderbook_pressure_factor or 0.0,
            factors.correlation_factor or 0.0,
            factors.category_momentum_factor or 0.0,
        ])

    # ========================================
    # MICROSTRUCTURE FACTOR CALCULATIONS (Agent 15)
    # ========================================
    
    async def _calculate_price_impact_asymmetry(
        self,
        market_id: str,
        outcome_id: str
    ) -> Optional[float]:
        """Calculate asymmetry between buy and sell price impact.

        A ratio > 1.0 means buying has more impact than selling.
        This can indicate:
        - Directional pressure
        - Asymmetric liquidity provision
        - Informed buying

        Returns:
            Impact ratio (1.0 = symmetric, >1.0 = buy-heavy impact).
        """
        import asyncio

        def _sync_calculate():
            """Run sync orderbook analysis in thread pool."""
            try:
                from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
                from polytrader.data.storage import get_database

                db = get_database()
                analyzer = OrderbookAnalyzer(database=db)
                snapshot = analyzer._get_latest_snapshot(market_id, outcome_id)

                if not snapshot:
                    return None

                # Estimate impact for $1000 on each side
                test_size = Decimal("1000")

                buy_impact = analyzer.estimate_market_impact(snapshot, test_size, "BUY", model="sqrt")
                sell_impact = analyzer.estimate_market_impact(snapshot, test_size, "SELL", model="sqrt")

                if sell_impact == 0:
                    return None

                return float(buy_impact / sell_impact)
            except Exception as e:
                return None

        try:
            # Run sync operations in thread pool to avoid MissingGreenlet errors
            return await asyncio.to_thread(_sync_calculate)
        except Exception as e:
            self.logger.error(
                "price_impact_asymmetry_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            return None
    
    async def _calculate_liquidity_score_microstructure(
        self,
        market_id: str,
        outcome_id: str
    ) -> Optional[float]:
        """Calculate overall liquidity quality score (0-1).

        Combines:
        - Total depth
        - Spread tightness
        - Balance

        Returns:
            Liquidity score (0-1, higher = better).
        """
        import asyncio

        def _sync_calculate():
            """Run sync orderbook analysis in thread pool."""
            try:
                from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
                from polytrader.data.storage import get_database

                db = get_database()
                analyzer = OrderbookAnalyzer(database=db)
                ob_signals = analyzer.analyze_order_book(market_id, outcome_id)

                if not ob_signals:
                    return None

                # Component scores (normalized to 0-1)

                # 1. Depth score
                depth = float(ob_signals.total_depth or 0)
                depth_score = min(depth / 10000.0, 1.0)  # $10k depth = perfect

                # 2. Spread score (inverted - lower spread = better)
                spread_pct = ob_signals.spread_pct
                spread_score = max(0.0, 1.0 - spread_pct / 5.0)  # 5% spread = 0

                # 3. Balance score (not too imbalanced)
                imbalance = ob_signals.imbalance_ratio
                balance_score = 1.0 / (1.0 + abs(np.log(imbalance)))  # Log scale

                # Weighted combination
                return (
                    depth_score * 0.45 +
                    spread_score * 0.35 +
                    balance_score * 0.20
                )
            except Exception as e:
                return None

        try:
            # Run sync operations in thread pool to avoid MissingGreenlet errors
            return await asyncio.to_thread(_sync_calculate)
        except Exception as e:
            self.logger.error(
                "liquidity_score_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            return None
    
    async def _calculate_toxicity_score_microstructure(
        self,
        market_id: str,
        outcome_id: str
    ) -> Optional[float]:
        """Calculate flow toxicity score (0-1).

        Uses OrderbookAnalyzer's flow toxicity calculation.

        Returns:
            Toxicity score (0-1, higher = more toxic/informed).
        """
        import asyncio

        def _sync_calculate():
            """Run sync orderbook analysis in thread pool."""
            try:
                from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
                from polytrader.data.storage import get_database

                db = get_database()
                analyzer = OrderbookAnalyzer(database=db)
                toxicity = analyzer.calculate_flow_toxicity(market_id, outcome_id)

                if not toxicity:
                    return None

                return toxicity.toxicity_score
            except Exception as e:
                return None

        try:
            # Run sync operations in thread pool to avoid MissingGreenlet errors
            return await asyncio.to_thread(_sync_calculate)
        except Exception as e:
            self.logger.error(
                "toxicity_score_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            return None

    # ========================================
    # PHASE 5 SHARP MONEY INTELLIGENCE FACTORS (Cross-Domain Alpha)
    # ========================================
    
    async def _calculate_steam_move_factor(
        self,
        market_id: str,
        outcome_id: str
    ) -> Optional[float]:
        """
        Calculate steam move factor (0-1).
        
        Detects rapid price movements indicating sharp money action,
        inspired by sports betting steam move detection.
        
        Higher values = more significant steam move activity.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            Factor score from 0 (no steam moves) to 1 (high intensity)
        """
        try:
            factor = await self.steam_move_detector.calculate_steam_move_factor(
                market_id=market_id,
                outcome_id=outcome_id
            )

            self.logger.debug(
                "steam_move_factor_calculated",
                market_id=market_id,
                outcome_id=outcome_id,
                factor=factor
            )

            return factor

        except Exception as e:
            self.logger.warning(
                "steam_move_factor_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            try:
                await self.session.rollback()
            except Exception:
                pass
            return None
    
    async def _calculate_reverse_line_factor(
        self,
        market_id: str,
        outcome_id: str
    ) -> Optional[float]:
        """
        Calculate reverse line movement factor (0-1).
        
        Detects when price moves opposite to public flow direction,
        indicating sharp/smart money action against the crowd.
        
        Inspired by sports betting Closing Line Value and reverse
        line movement analysis.
        
        Higher values = stronger divergence between price and public flow.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            Factor score from 0 (no reverse movement) to 1 (strong activity)
        """
        try:
            factor = await self.reverse_line_detector.calculate_reverse_line_factor(
                market_id=market_id,
                outcome_id=outcome_id
            )

            self.logger.debug(
                "reverse_line_factor_calculated",
                market_id=market_id,
                outcome_id=outcome_id,
                factor=factor
            )

            return factor

        except Exception as e:
            self.logger.warning(
                "reverse_line_factor_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            try:
                await self.session.rollback()
            except Exception:
                pass
            return None
    
    # ========================================
    # END PHASE 5 FACTOR METHODS
    # ========================================

    async def store_factors(
        self,
        factors_dict: Dict[str, MarketFactors],
        score_date: datetime,
    ) -> int:
        """
        Store calculated factors in the database.
        
        Args:
            factors_dict: Dictionary of market_id -> MarketFactors
            score_date: Date of factor calculation
            
        Returns:
            Number of records inserted
        """
        if len(factors_dict) == 0:
            return 0
        
        # Prepare bulk insert
        records = []
        for market_id, factors in factors_dict.items():
            records.append({
                "market_id": market_id,
                "score_date": score_date,
                # Basic factors (Phase 1)
                "liquidity_factor": factors.liquidity_factor,
                "volume_factor": factors.volume_factor,
                "time_to_close_factor": factors.time_to_close_factor,
                "category_politics": factors.is_politics,
                "category_crypto": factors.is_crypto,
                "category_sports": factors.is_sports,
                "momentum_factor": factors.momentum_factor,
                "volatility_factor": factors.volatility_factor,
                "liquidity_percentile": factors.liquidity_percentile,
                "volume_percentile": factors.volume_percentile,
                "momentum_percentile": factors.momentum_percentile,
                "volatility_percentile": factors.volatility_percentile,
                "composite_score": factors.composite_score,
                "universe_size": len(factors_dict),
                "calculation_version": "2.0",  # Updated for Phase 2 factors
                # Phase 2 Trading Behavior Factors
                "smart_money_factor": factors.smart_money_factor,
                "whale_activity_factor": factors.whale_activity_factor,
                "market_profitability_factor": factors.market_profitability_factor,
                # Phase 2 Quality Factors
                "quality_factor": factors.quality_factor,
                "manipulation_risk_factor": factors.manipulation_risk_factor,
                # Phase 2 Flow Factors
                "flow_imbalance_factor": factors.flow_imbalance_factor,
                "orderbook_pressure_factor": factors.orderbook_pressure_factor,
                # Phase 3 Professional Whale Factors
                "sentiment_divergence_factor": factors.sentiment_divergence_factor,
                "crowding_risk_factor": factors.crowding_risk_factor,
                "smart_money_momentum_factor": factors.smart_money_momentum_factor,
                "tier_performance_factor": factors.tier_performance_factor,
                # Market Structure Factors
                "market_age_factor": factors.market_age_factor,
            })
        
        # Insert using raw SQL for efficiency
        insert_query = text("""
            INSERT INTO market_factor_scores (
                market_id, score_date, liquidity_factor, volume_factor,
                time_to_close_factor, category_politics, category_crypto, category_sports,
                momentum_factor, volatility_factor,
                liquidity_percentile, volume_percentile, momentum_percentile, volatility_percentile,
                composite_score, universe_size, calculation_version,
                -- Phase 2 Trading Behavior Factors
                smart_money_factor, whale_activity_factor, market_profitability_factor,
                -- Phase 2 Quality Factors
                quality_factor, manipulation_risk_factor,
                -- Phase 2 Flow Factors
                flow_imbalance_factor, orderbook_pressure_factor,
                -- Phase 3 Professional Whale Factors
                sentiment_divergence_factor, crowding_risk_factor,
                smart_money_momentum_factor, tier_performance_factor,
                -- Market Structure Factors
                market_age_factor,
                created_at
            ) VALUES (
                :market_id, :score_date, :liquidity_factor, :volume_factor,
                :time_to_close_factor, :category_politics, :category_crypto, :category_sports,
                :momentum_factor, :volatility_factor,
                :liquidity_percentile, :volume_percentile, :momentum_percentile, :volatility_percentile,
                :composite_score, :universe_size, :calculation_version,
                -- Phase 2 Trading Behavior Factors
                :smart_money_factor, :whale_activity_factor, :market_profitability_factor,
                -- Phase 2 Quality Factors
                :quality_factor, :manipulation_risk_factor,
                -- Phase 2 Flow Factors
                :flow_imbalance_factor, :orderbook_pressure_factor,
                -- Phase 3 Professional Whale Factors
                :sentiment_divergence_factor, :crowding_risk_factor,
                :smart_money_momentum_factor, :tier_performance_factor,
                -- Market Structure Factors
                :market_age_factor,
                NOW()
            )
            ON CONFLICT (market_id, score_date)
            DO UPDATE SET
                liquidity_factor = EXCLUDED.liquidity_factor,
                volume_factor = EXCLUDED.volume_factor,
                time_to_close_factor = EXCLUDED.time_to_close_factor,
                category_politics = EXCLUDED.category_politics,
                category_crypto = EXCLUDED.category_crypto,
                category_sports = EXCLUDED.category_sports,
                momentum_factor = EXCLUDED.momentum_factor,
                volatility_factor = EXCLUDED.volatility_factor,
                liquidity_percentile = EXCLUDED.liquidity_percentile,
                volume_percentile = EXCLUDED.volume_percentile,
                momentum_percentile = EXCLUDED.momentum_percentile,
                volatility_percentile = EXCLUDED.volatility_percentile,
                composite_score = EXCLUDED.composite_score,
                universe_size = EXCLUDED.universe_size,
                -- Phase 2 Trading Behavior Factors
                smart_money_factor = EXCLUDED.smart_money_factor,
                whale_activity_factor = EXCLUDED.whale_activity_factor,
                market_profitability_factor = EXCLUDED.market_profitability_factor,
                -- Phase 2 Quality Factors
                quality_factor = EXCLUDED.quality_factor,
                manipulation_risk_factor = EXCLUDED.manipulation_risk_factor,
                -- Phase 2 Flow Factors
                flow_imbalance_factor = EXCLUDED.flow_imbalance_factor,
                orderbook_pressure_factor = EXCLUDED.orderbook_pressure_factor,
                -- Phase 3 Professional Whale Factors
                sentiment_divergence_factor = EXCLUDED.sentiment_divergence_factor,
                crowding_risk_factor = EXCLUDED.crowding_risk_factor,
                smart_money_momentum_factor = EXCLUDED.smart_money_momentum_factor,
                tier_performance_factor = EXCLUDED.tier_performance_factor,
                -- Market Structure Factors
                market_age_factor = EXCLUDED.market_age_factor,
                updated_at = NOW()
        """)
        
        for record in records:
            await self.session.execute(insert_query, record)
        
        await self.session.commit()
        
        self.logger.info(
            "factors_stored",
            count=len(records),
            score_date=score_date.isoformat(),
        )
        
        return len(records)
    
    def _load_factor_weights(self, category: Optional[str] = None) -> Dict[str, float]:
        """
        Load factor weights from config with category override.
        
        Args:
            category: Market category (e.g., 'crypto', 'sports')
        
        Returns:
            Dictionary of factor weights
        """
        # Get project root - factor_calculator.py is in src/polytrader/analytics/factors/
        # Need to go up to src, then up again to project root
        project_root = Path(__file__).parent.parent.parent.parent.parent
        config_path = project_root / 'config' / 'factor_analysis.yaml'
        
        try:
            with open(config_path) as f:
                config = yaml.safe_load(f)
        except Exception as e:
            self.logger.warning("failed_to_load_factor_weights", error=str(e))
            # Return default weights if config fails
            return {
                'momentum': 0.565,
                'liquidity': 0.190,
                'volume': 0.115,
                'time_to_close': 0.050,
                'smart_money': 0.025,
                'whale_activity': 0.025,
                'market_age': 0.030,
            }

        # Start with global weights
        weights = config.get('factor_weights', {}).get('global', {
            'momentum': 0.585,
            'liquidity': 0.195,
            'volume': 0.120,
            'time_to_close': 0.050,
            'smart_money': 0.025,
            'whale_activity': 0.025,
        }).copy()
        
        # Apply category override if exists
        if category:
            category_key = category.lower().replace(' ', '-').replace('_', '-')
            overrides = config.get('factor_weights', {}).get('category_overrides', {})
            if category_key in overrides:
                weights.update(overrides[category_key])
                self.logger.debug("applied_category_weights", category=category_key, weights=weights)
        
        return weights
    
    # Per-factor expected ranges for normalization.
    # Each factor has a different natural scale; the universal [-3, 3] clamp
    # was broken because momentum values (raw %) can be 5000+ and liquidity/
    # volume are log-transformed (0-20 range). These ranges map each factor
    # to [0, 1] using its actual value domain.
    FACTOR_RANGES: Dict[str, tuple] = {
        'momentum_factor': (-100.0, 100.0),    # 7-day percentage change
        'volatility_factor': (0.0, 200.0),     # annualized %
        'liquidity_factor': (0.0, 20.0),       # log(liquidity + 1)
        'volume_factor': (0.0, 20.0),          # log(volume_24h + 1)
        'time_to_close_factor': (0.0, 8.0),    # log(days_until_close)
        'market_age_factor': (0.0, 12.0),      # log(hours_since_creation + 1)
        'smart_money_factor': (0.0, 1.0),      # already bounded
        'whale_activity_factor': (0.0, 1.0),   # already bounded
    }

    def _normalize_factor(
        self,
        value: Optional[float],
        factor_name: Optional[str] = None,
        inverse: bool = False,
    ) -> float:
        """
        Normalize factor value to 0-1 scale using per-factor ranges.

        Args:
            value: Raw factor value
            factor_name: Factor name for range lookup (uses universal fallback if None)
            inverse: If True, invert the normalization (for contrarian factors)

        Returns:
            Normalized value (0-1)
        """
        if value is None:
            return 0.5  # Neutral value for missing data

        v = float(value)

        if factor_name and factor_name in self.FACTOR_RANGES:
            lo, hi = self.FACTOR_RANGES[factor_name]
            clamped = max(lo, min(hi, v))
            normalized = (clamped - lo) / (hi - lo) if hi > lo else 0.5
        else:
            # Legacy fallback for unknown factors
            clamped = max(-3.0, min(3.0, v))
            normalized = (clamped + 3.0) / 6.0

        if inverse:
            normalized = 1.0 - normalized

        return normalized

    def calculate_composite_score(
        self,
        factors: MarketFactors,
        category: Optional[str] = None,
        weights: Optional[Dict[str, float]] = None
    ) -> float:
        """
        Calculate composite factor score using configured weights.

        Uses all 7 configured factors (momentum, liquidity, volume,
        time_to_close, smart_money, whale_activity, market_age) with
        per-factor normalization ranges.

        Note: The production batch path uses ``_calculate_percentile_rankings``
        which applies cross-sectional percentile normalization instead. This
        method is for single-market ad-hoc scoring in offline scripts.

        Args:
            factors: Individual market factors
            category: Market category (for category-specific weights)
            weights: Optional weight override (uses config if None)

        Returns:
            Composite score (0-100, higher = more attractive)
        """
        if weights is None:
            weights = self._load_factor_weights(category)

        # Normalize all 7 factors with per-factor ranges
        # (config_key, factor_value, factor_name_for_range, inverse, default_weight)
        factor_specs = [
            ('momentum', factors.momentum_factor, 'momentum_factor', False, 0.565),
            ('liquidity', factors.liquidity_factor, 'liquidity_factor', True, 0.190),
            ('volume', factors.volume_factor, 'volume_factor', False, 0.115),
            ('time_to_close', factors.time_to_close_factor, 'time_to_close_factor', False, 0.080),
            ('smart_money', factors.smart_money_factor, 'smart_money_factor', False, 0.000),
            ('whale_activity', factors.whale_activity_factor, 'whale_activity_factor', False, 0.000),
            ('market_age', factors.market_age_factor, 'market_age_factor', True, 0.050),
        ]

        weighted_sum = 0.0
        total_weight = 0.0
        normalized_values = {}

        for config_key, raw_value, range_key, inverse, default_w in factor_specs:
            w = weights.get(config_key, default_w)
            if w <= 0:
                continue
            norm = self._normalize_factor(raw_value, factor_name=range_key, inverse=inverse)
            weighted_sum += w * norm
            total_weight += w
            normalized_values[config_key] = norm

        # Normalize by total weight (handles cases where some weights are 0)
        score = (weighted_sum / total_weight) if total_weight > 0 else 0.5
        composite = score * 100.0

        self.logger.debug(
            "composite_score_calculated",
            market_id=factors.market_id,
            category=category,
            normalized=normalized_values,
            weights={k: weights.get(k, 0) for k, _, _, _, _ in factor_specs},
            composite=composite
        )

        return composite