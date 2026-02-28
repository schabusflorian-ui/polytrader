"""
Universe screener for large-scale backtesting campaigns.

Provides fast pre-filtering of 190K+ markets using daily bars to narrow
the universe to actionable markets per strategy type. This is Stage 1
of the funnel architecture, reducing computational load by 10-100x
before detailed backtesting begins.

The screener computes lightweight metrics (volatility, volume profile,
price activity, time-to-resolution) using daily bars only, then matches
markets to strategies based on their registered preferences and
factor-based scoring.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.core.types import Timeframe
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


class ScreeningTier(str, Enum):
    """Tier classification for screened markets."""

    TIER_1 = "tier_1"  # High quality: active, liquid, volatile — run full backtest
    TIER_2 = "tier_2"  # Moderate: some activity — run hourly backtest
    TIER_3 = "tier_3"  # Low quality: thin, flat, or near-dead — skip or daily only
    EXCLUDED = "excluded"  # No data, resolved, or fails quality checks


@dataclass(frozen=True)
class MarketScreeningResult:
    """Lightweight screening metrics for a single market."""

    market_id: str
    category: Optional[str]
    status: str
    tier: ScreeningTier

    # Price activity metrics (from daily bars)
    daily_bar_count: int = 0
    price_range: float = 0.0  # max(high) - min(low) over period
    avg_daily_volume: float = 0.0
    volatility_daily: float = 0.0  # Std dev of daily returns
    last_bar_age_hours: float = float("inf")  # Hours since last bar

    # Market characteristics
    liquidity: float = 0.0
    volume_total: float = 0.0
    days_to_resolution: Optional[float] = None
    outcome_count: int = 0

    # Scores (0-1 scale)
    activity_score: float = 0.0  # Composite of volume + volatility + recency
    data_quality_score: float = 0.0  # Coverage, gaps, consistency


@dataclass
class ScreeningConfig:
    """Configuration for universe screening."""

    # Date range for screening analysis
    start_date: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc) - timedelta(days=90)
    )
    end_date: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Tier thresholds
    tier_1_min_bars: int = 30  # At least 30 daily bars
    tier_1_min_volume: float = 500.0  # $500 avg daily volume
    tier_1_min_volatility: float = 0.005  # 0.5% daily vol
    tier_1_max_bar_age_hours: float = 72.0  # Last bar within 3 days

    tier_2_min_bars: int = 10
    tier_2_min_volume: float = 50.0
    tier_2_max_bar_age_hours: float = 168.0  # 7 days

    # Batch processing
    chunk_size: int = 5000  # Process markets in chunks
    max_markets_per_strategy: int = 5000  # Cap per strategy

    # Strategy matching
    use_registry_preferences: bool = True


@dataclass
class UniverseScreeningReport:
    """Report from a universe screening run."""

    total_markets: int = 0
    tier_1_count: int = 0
    tier_2_count: int = 0
    tier_3_count: int = 0
    excluded_count: int = 0

    # Results indexed by market_id
    results: dict[str, MarketScreeningResult] = field(default_factory=dict)

    # Strategy assignments: strategy_name → list of (market_id, score)
    strategy_assignments: dict[str, list[tuple[str, float]]] = field(
        default_factory=dict
    )

    screening_duration_seconds: float = 0.0
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def tier_1_markets(self) -> list[MarketScreeningResult]:
        """Get all Tier 1 markets."""
        return [r for r in self.results.values() if r.tier == ScreeningTier.TIER_1]

    @property
    def tier_2_markets(self) -> list[MarketScreeningResult]:
        """Get all Tier 2 markets."""
        return [r for r in self.results.values() if r.tier == ScreeningTier.TIER_2]

    def get_markets_for_strategy(self, strategy_name: str) -> list[str]:
        """Get assigned market IDs for a strategy, sorted by score descending."""
        assignments = self.strategy_assignments.get(strategy_name, [])
        return [market_id for market_id, _ in sorted(assignments, key=lambda x: -x[1])]


class UniverseScreener:
    """
    Fast pre-filter for large market universes.

    Uses daily bars and market metadata to classify markets into tiers
    and assign them to strategies based on factor profiles. Designed to
    process 190K+ markets in minutes, not hours.

    The screener runs SQL aggregations directly on the database rather than
    loading individual bars into Python, keeping memory usage constant
    regardless of universe size.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        config: Optional[ScreeningConfig] = None,
    ) -> None:
        self.database = database or get_database()
        self.config = config or ScreeningConfig()

    def screen_universe(
        self,
        strategy_names: Optional[list[str]] = None,
        category_filter: Optional[list[str]] = None,
        status_filter: Optional[list[str]] = None,
    ) -> UniverseScreeningReport:
        """
        Screen the full market universe and assign markets to strategies.

        This is the main entry point. It:
        1. Loads market metadata in bulk (no OHLCV yet)
        2. Computes daily-bar aggregate metrics via SQL
        3. Classifies markets into tiers
        4. Assigns markets to strategies based on preferences + scores

        Args:
            strategy_names: Specific strategies to assign (None = all registered).
            category_filter: Only include these categories (None = all).
            status_filter: Only include these statuses (None = all non-excluded).

        Returns:
            UniverseScreeningReport with tier classifications and assignments.
        """
        import time

        start_time = time.monotonic()
        report = UniverseScreeningReport()

        logger.info(
            "universe_screening_started",
            start_date=self.config.start_date.isoformat(),
            end_date=self.config.end_date.isoformat(),
        )

        # Step 1: Load market metadata + daily bar aggregates in one pass
        market_metrics = self._load_market_metrics_bulk(
            category_filter=category_filter,
            status_filter=status_filter,
        )
        report.total_markets = len(market_metrics)

        logger.info(
            "market_metrics_loaded",
            total_markets=report.total_markets,
        )

        # Step 2: Classify each market into a tier
        for market_id, metrics in market_metrics.items():
            result = self._classify_market(market_id, metrics)
            report.results[market_id] = result

            if result.tier == ScreeningTier.TIER_1:
                report.tier_1_count += 1
            elif result.tier == ScreeningTier.TIER_2:
                report.tier_2_count += 1
            elif result.tier == ScreeningTier.TIER_3:
                report.tier_3_count += 1
            else:
                report.excluded_count += 1

        # Step 3: Assign markets to strategies
        report.strategy_assignments = self._assign_markets_to_strategies(
            report.results, strategy_names
        )

        report.screening_duration_seconds = time.monotonic() - start_time

        logger.info(
            "universe_screening_completed",
            total_markets=report.total_markets,
            tier_1=report.tier_1_count,
            tier_2=report.tier_2_count,
            tier_3=report.tier_3_count,
            excluded=report.excluded_count,
            strategies_assigned=len(report.strategy_assignments),
            duration_seconds=round(report.screening_duration_seconds, 2),
        )

        return report

    def _load_market_metrics_bulk(
        self,
        category_filter: Optional[list[str]] = None,
        status_filter: Optional[list[str]] = None,
    ) -> dict[str, dict]:
        """
        Load market metadata + daily bar aggregates using SQL.

        Executes a single SQL query that joins markets with aggregated
        OHLCV metrics. This avoids loading individual bars into Python.

        Returns:
            Dict of market_id → {metadata + aggregate metrics}.
        """
        from polytrader.data.storage import (
            MarketRepository,
            OHLCVBarRepository,
            OutcomeRepository,
        )

        results: dict[str, dict] = {}

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)
            outcome_repo = OutcomeRepository(session)

            # Load all markets with basic filtering
            from polytrader.data.storage.models import MarketModel, OHLCVBarModel, OutcomeModel
            from sqlalchemy import func, case, and_

            # Build market query with filters
            market_query = session.query(MarketModel)
            if category_filter:
                market_query = market_query.filter(
                    MarketModel.category.in_(category_filter)
                )
            if status_filter:
                market_query = market_query.filter(
                    MarketModel.status.in_(status_filter)
                )

            markets = market_query.all()

            # Build a map of market_id → market metadata
            for m in markets:
                results[m.id] = {
                    "category": m.category,
                    "status": m.status,
                    "liquidity": float(m.liquidity or 0),
                    "volume_total": float(m.volume_total or 0),
                    "volume_24h": float(m.volume_24h or 0),
                    "end_date": m.end_date,
                    "resolution_date": m.resolution_date,
                    "resolved_outcome_id": m.resolved_outcome_id,
                }

            if not results:
                return results

            # Count outcomes per market
            outcome_counts = (
                session.query(
                    OutcomeModel.market_id,
                    func.count(OutcomeModel.id).label("outcome_count"),
                )
                .filter(OutcomeModel.market_id.in_(list(results.keys())))
                .group_by(OutcomeModel.market_id)
                .all()
            )
            for market_id, count in outcome_counts:
                if market_id in results:
                    results[market_id]["outcome_count"] = count

            # Aggregate daily OHLCV metrics per market using SQL
            # This is the key optimization: one query for all markets
            market_ids = list(results.keys())

            # Process in chunks to avoid massive IN clauses
            for chunk_start in range(0, len(market_ids), self.config.chunk_size):
                chunk_ids = market_ids[
                    chunk_start: chunk_start + self.config.chunk_size
                ]

                ohlcv_agg = (
                    session.query(
                        OHLCVBarModel.market_id,
                        func.count(OHLCVBarModel.id).label("bar_count"),
                        func.min(OHLCVBarModel.low).label("min_low"),
                        func.max(OHLCVBarModel.high).label("max_high"),
                        func.avg(OHLCVBarModel.volume).label("avg_volume"),
                        func.max(OHLCVBarModel.timestamp).label("last_bar_time"),
                        func.stddev(OHLCVBarModel.close).label("price_stddev"),
                        func.avg(OHLCVBarModel.close).label("avg_close"),
                    )
                    .filter(
                        OHLCVBarModel.market_id.in_(chunk_ids),
                        OHLCVBarModel.timeframe == str(Timeframe.DAY_1),
                        OHLCVBarModel.timestamp >= self.config.start_date,
                        OHLCVBarModel.timestamp <= self.config.end_date,
                    )
                    .group_by(OHLCVBarModel.market_id)
                    .all()
                )

                now = datetime.now(timezone.utc)
                for row in ohlcv_agg:
                    market_id = row.market_id
                    if market_id not in results:
                        continue

                    avg_close = float(row.avg_close or 0)
                    price_stddev = float(row.price_stddev or 0)

                    # Daily return volatility approximation
                    daily_vol = (
                        price_stddev / avg_close if avg_close > 0 else 0.0
                    )

                    last_bar_time = row.last_bar_time
                    bar_age_hours = (
                        (now - last_bar_time).total_seconds() / 3600.0
                        if last_bar_time
                        else float("inf")
                    )

                    results[market_id].update(
                        {
                            "daily_bar_count": int(row.bar_count or 0),
                            "price_range": float(
                                (row.max_high or 0) - (row.min_low or 0)
                            ),
                            "avg_daily_volume": float(row.avg_volume or 0),
                            "volatility_daily": daily_vol,
                            "last_bar_age_hours": bar_age_hours,
                        }
                    )

            # If a market has no daily bars, try hourly bars as fallback
            # (some markets may only have hourly data)
            markets_without_daily = [
                mid
                for mid in results
                if results[mid].get("daily_bar_count", 0) == 0
            ]

            if markets_without_daily:
                for chunk_start in range(
                    0, len(markets_without_daily), self.config.chunk_size
                ):
                    chunk_ids = markets_without_daily[
                        chunk_start: chunk_start + self.config.chunk_size
                    ]

                    hourly_agg = (
                        session.query(
                            OHLCVBarModel.market_id,
                            func.count(OHLCVBarModel.id).label("bar_count"),
                            func.min(OHLCVBarModel.low).label("min_low"),
                            func.max(OHLCVBarModel.high).label("max_high"),
                            func.avg(OHLCVBarModel.volume).label("avg_volume"),
                            func.max(OHLCVBarModel.timestamp).label(
                                "last_bar_time"
                            ),
                            func.stddev(OHLCVBarModel.close).label(
                                "price_stddev"
                            ),
                            func.avg(OHLCVBarModel.close).label("avg_close"),
                        )
                        .filter(
                            OHLCVBarModel.market_id.in_(chunk_ids),
                            OHLCVBarModel.timeframe == str(Timeframe.HOUR_1),
                            OHLCVBarModel.timestamp >= self.config.start_date,
                            OHLCVBarModel.timestamp <= self.config.end_date,
                        )
                        .group_by(OHLCVBarModel.market_id)
                        .all()
                    )

                    now = datetime.now(timezone.utc)
                    for row in hourly_agg:
                        market_id = row.market_id
                        if market_id not in results:
                            continue

                        avg_close = float(row.avg_close or 0)
                        price_stddev = float(row.price_stddev or 0)
                        # Convert hourly stats to approximate daily equivalents
                        daily_vol = (
                            (price_stddev / avg_close) * np.sqrt(24)
                            if avg_close > 0
                            else 0.0
                        )

                        last_bar_time = row.last_bar_time
                        bar_age_hours = (
                            (now - last_bar_time).total_seconds() / 3600.0
                            if last_bar_time
                            else float("inf")
                        )

                        # Convert hourly bar count to approximate daily equivalent
                        results[market_id].update(
                            {
                                "daily_bar_count": max(
                                    1, int((row.bar_count or 0) / 24)
                                ),
                                "price_range": float(
                                    (row.max_high or 0) - (row.min_low or 0)
                                ),
                                "avg_daily_volume": float(
                                    (row.avg_volume or 0) * 24
                                ),
                                "volatility_daily": daily_vol,
                                "last_bar_age_hours": bar_age_hours,
                            }
                        )

        return results

    def _classify_market(
        self, market_id: str, metrics: dict
    ) -> MarketScreeningResult:
        """Classify a single market into a screening tier."""
        bar_count = metrics.get("daily_bar_count", 0)
        avg_volume = metrics.get("avg_daily_volume", 0.0)
        volatility = metrics.get("volatility_daily", 0.0)
        bar_age = metrics.get("last_bar_age_hours", float("inf"))
        liquidity = metrics.get("liquidity", 0.0)
        volume_total = metrics.get("volume_total", 0.0)

        # Calculate days to resolution
        end_date = metrics.get("end_date")
        days_to_resolution = None
        if end_date and isinstance(end_date, datetime):
            delta = (end_date - datetime.now(timezone.utc)).total_seconds() / 86400.0
            days_to_resolution = max(0.0, delta)

        # Activity score: composite of volume, volatility, recency
        volume_score = min(1.0, avg_volume / 5000.0)  # Saturates at $5k/day
        vol_score = min(1.0, volatility / 0.05)  # Saturates at 5% daily vol
        recency_score = max(0.0, 1.0 - (bar_age / 720.0))  # Decays over 30 days
        activity_score = (
            0.4 * volume_score + 0.3 * vol_score + 0.3 * recency_score
        )

        # Data quality score
        expected_bars = max(
            1,
            (self.config.end_date - self.config.start_date).days,
        )
        coverage = min(1.0, bar_count / expected_bars) if expected_bars > 0 else 0.0
        data_quality_score = coverage

        # Tier classification
        cfg = self.config
        if (
            bar_count >= cfg.tier_1_min_bars
            and avg_volume >= cfg.tier_1_min_volume
            and volatility >= cfg.tier_1_min_volatility
            and bar_age <= cfg.tier_1_max_bar_age_hours
        ):
            tier = ScreeningTier.TIER_1
        elif (
            bar_count >= cfg.tier_2_min_bars
            and avg_volume >= cfg.tier_2_min_volume
            and bar_age <= cfg.tier_2_max_bar_age_hours
        ):
            tier = ScreeningTier.TIER_2
        elif bar_count > 0:
            tier = ScreeningTier.TIER_3
        else:
            tier = ScreeningTier.EXCLUDED

        return MarketScreeningResult(
            market_id=market_id,
            category=metrics.get("category"),
            status=metrics.get("status", "unknown"),
            tier=tier,
            daily_bar_count=bar_count,
            price_range=metrics.get("price_range", 0.0),
            avg_daily_volume=avg_volume,
            volatility_daily=volatility,
            last_bar_age_hours=bar_age,
            liquidity=liquidity,
            volume_total=volume_total,
            days_to_resolution=days_to_resolution,
            outcome_count=metrics.get("outcome_count", 0),
            activity_score=activity_score,
            data_quality_score=data_quality_score,
        )

    def _assign_markets_to_strategies(
        self,
        screening_results: dict[str, MarketScreeningResult],
        strategy_names: Optional[list[str]] = None,
    ) -> dict[str, list[tuple[str, float]]]:
        """
        Assign screened markets to strategies based on preferences.

        Uses strategy registry metadata (preferred categories, liquidity
        requirements, time horizon) combined with screening scores to
        produce ranked lists of markets per strategy.

        Args:
            screening_results: Pre-screened market results.
            strategy_names: Specific strategies (None = all registered).

        Returns:
            Dict of strategy_name → list of (market_id, score) tuples.
        """
        assignments: dict[str, list[tuple[str, float]]] = {}

        # Load strategy preferences from registry
        strategy_preferences = self._load_strategy_preferences(strategy_names)

        # Only consider Tier 1 and Tier 2 markets for assignment
        eligible_markets = {
            mid: result
            for mid, result in screening_results.items()
            if result.tier in (ScreeningTier.TIER_1, ScreeningTier.TIER_2)
        }

        for strategy_name, prefs in strategy_preferences.items():
            scored_markets: list[tuple[str, float]] = []

            for market_id, result in eligible_markets.items():
                score = self._score_market_for_strategy(result, prefs)
                if score > 0:
                    scored_markets.append((market_id, score))

            # Sort by score descending and cap
            scored_markets.sort(key=lambda x: -x[1])
            assignments[strategy_name] = scored_markets[
                : self.config.max_markets_per_strategy
            ]

        return assignments

    def _load_strategy_preferences(
        self, strategy_names: Optional[list[str]] = None
    ) -> dict[str, dict]:
        """
        Load strategy preferences from the strategy registry.

        Falls back to generic preferences if registry is unavailable.
        """
        preferences: dict[str, dict] = {}

        if self.config.use_registry_preferences:
            try:
                from polytrader.signals.polymarket.strategies.strategy_registry import (
                    StrategyRegistry,
                )

                registry = StrategyRegistry()
                # Auto-register strategies
                try:
                    from polytrader.signals.polymarket.strategies.auto_register import (
                        auto_register_all_strategies,
                    )
                    auto_register_all_strategies(registry)
                except (ImportError, RuntimeError, AttributeError):
                    pass

                available = strategy_names or registry.list_all()
                for name in available:
                    metadata = registry.get_metadata(name)
                    if metadata:
                        preferences[name] = {
                            "categories_preferred": metadata.categories_preferred or [],
                            "categories_excluded": metadata.categories_excluded or [],
                            "min_liquidity": float(metadata.min_liquidity or 0),
                            "min_volume_24h": float(metadata.min_volume_24h or 0),
                            "max_time_to_close_hours": metadata.max_time_to_close_hours,
                            "min_time_to_close_hours": metadata.min_time_to_close_hours,
                        }
                    else:
                        # Strategy exists but no metadata — use defaults
                        preferences[name] = self._default_preferences()
            except Exception as e:
                logger.warning(
                    "strategy_registry_load_failed",
                    error=str(e),
                )
                # Use generic defaults for requested strategies
                names = strategy_names or []
                for name in names:
                    preferences[name] = self._default_preferences()
        else:
            names = strategy_names or []
            for name in names:
                preferences[name] = self._default_preferences()

        return preferences

    @staticmethod
    def _default_preferences() -> dict:
        """Default strategy preferences when registry is unavailable."""
        return {
            "categories_preferred": [],
            "categories_excluded": [],
            "min_liquidity": 0,
            "min_volume_24h": 0,
            "max_time_to_close_hours": None,
            "min_time_to_close_hours": None,
        }

    @staticmethod
    def _score_market_for_strategy(
        result: MarketScreeningResult, prefs: dict
    ) -> float:
        """
        Score a market's suitability for a strategy (0.0 to 1.0).

        Combines:
        - Category match (hard filter + preference bonus)
        - Liquidity/volume requirements (hard filter)
        - Time horizon match
        - Activity and data quality scores
        """
        # Hard exclusions
        if prefs["categories_excluded"] and result.category in prefs["categories_excluded"]:
            return 0.0

        if prefs["min_liquidity"] > 0 and result.liquidity < prefs["min_liquidity"]:
            return 0.0

        if prefs["min_volume_24h"] > 0 and result.avg_daily_volume < prefs["min_volume_24h"]:
            return 0.0

        # Time horizon check
        if result.days_to_resolution is not None:
            hours_to_close = result.days_to_resolution * 24
            if (
                prefs["max_time_to_close_hours"] is not None
                and hours_to_close > prefs["max_time_to_close_hours"]
            ):
                return 0.0
            if (
                prefs["min_time_to_close_hours"] is not None
                and hours_to_close < prefs["min_time_to_close_hours"]
            ):
                return 0.0

        # Base score from activity + data quality
        score = 0.5 * result.activity_score + 0.3 * result.data_quality_score

        # Tier bonus
        if result.tier == ScreeningTier.TIER_1:
            score += 0.15
        elif result.tier == ScreeningTier.TIER_2:
            score += 0.05

        # Category preference bonus
        if prefs["categories_preferred"] and result.category in prefs["categories_preferred"]:
            score += 0.1

        return min(1.0, score)
