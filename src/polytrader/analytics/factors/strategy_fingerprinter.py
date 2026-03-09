"""
Strategy Fingerprinter — Classify wallets by trading strategy archetype.

Analyzes wallet_trades history to identify what strategy each participant
is running. This enables:
- Strategy concentration monitoring (crowding detection)
- Counter-signal generation against predictable behavior
- Enhanced exploitability scoring

Classification archetypes:
- MOMENTUM: Buys into rallies, sells into dips (corr > 0.5)
- MEAN_REVERSION: Buys dips, sells rallies (corr < -0.5)
- SPREAD_CAPTURE: Buys both YES and NO in same market (both_sides > 0.3)
- WHALE_COPY: Trades within 60min of known whales (follow_rate > 0.4)
- INSIDER: Flagged by InsiderDetector (score > 0.5)
- MARKET_MAKER: Both sides + high frequency (both_sides > 0.5, interval < 60s)
- ACCUMULATOR: Single-direction, patient, informed
- UNKNOWN: Insufficient data or no clear pattern

Data source: wallet_trades (TimescaleDB hypertable, raw SQL only — no ORM model).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class StrategyArchetype(str, Enum):
    """Canonical strategy types detectable from trade patterns."""

    MOMENTUM = "momentum"
    MEAN_REVERSION = "mean_reversion"
    SPREAD_CAPTURE = "spread_capture"
    WHALE_COPY = "whale_copy"
    INSIDER = "insider"
    MARKET_MAKER = "market_maker"
    ACCUMULATOR = "accumulator"
    UNKNOWN = "unknown"


@dataclass
class StrategyFingerprint:
    """Strategy classification for a single wallet."""

    wallet_address: str
    archetype: StrategyArchetype
    confidence: float  # 0-1, based on pattern clarity + sample size
    sample_size: int  # Number of trades analyzed

    # Archetype-specific metrics
    direction_price_correlation: float  # +1 = momentum, -1 = mean reversion
    both_sides_rate: float  # % of markets with YES and NO trades
    whale_follow_rate: float  # % of trades within 60min of whale
    avg_trade_interval_seconds: float
    price_precision_rate: float  # % of orders with 3+ decimal places

    last_updated: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class StrategyFingerprinter:
    """
    Classifies wallets by strategy archetype using wallet_trades history.

    Minimum data: 10 trades in lookback window for any classification.
    Results cached with 1-hour TTL to avoid expensive repeated queries.
    """

    # Classification thresholds
    MOMENTUM_CORR_THRESHOLD = 0.5
    MEAN_REVERSION_CORR_THRESHOLD = -0.5
    SPREAD_CAPTURE_THRESHOLD = 0.3
    WHALE_FOLLOW_THRESHOLD = 0.4
    MARKET_MAKER_BOTH_SIDES_THRESHOLD = 0.5
    MARKET_MAKER_INTERVAL_THRESHOLD = 60.0  # seconds
    MIN_TRADES = 10

    # Whale follow window (minutes) — matches EnhancedInsiderDetector
    WHALE_FOLLOW_WINDOW_MINUTES = 60

    # Cache settings
    CACHE_TTL_SECONDS = 3600  # 1 hour

    def __init__(self, session: AsyncSession):
        """Initialize the StrategyFingerprinter.

        Args:
            session: Async database session for wallet_trades queries.
        """
        self.session = session

        # In-memory caches
        self._wallet_cache: dict[
            tuple[str, int], tuple[datetime, StrategyFingerprint]
        ] = {}
        self._market_cache: dict[
            str, tuple[datetime, dict[StrategyArchetype, float]]
        ] = {}

    async def fingerprint_wallet(
        self, wallet_address: str, lookback_days: int = 30
    ) -> StrategyFingerprint:
        """Classify a single wallet's trading strategy.

        Args:
            wallet_address: Wallet address to classify.
            lookback_days: Days of trade history to analyze.

        Returns:
            StrategyFingerprint with classification and metrics.
        """
        cache_key = (wallet_address, lookback_days)

        # Check cache
        if cache_key in self._wallet_cache:
            cached_time, cached_fp = self._wallet_cache[cache_key]
            age = (datetime.now(timezone.utc) - cached_time).total_seconds()
            if age < self.CACHE_TTL_SECONDS:
                return cached_fp

        # Compute metrics
        metrics = await self._compute_wallet_metrics(
            wallet_address, lookback_days
        )

        # Classify based on metrics
        fingerprint = self._classify(wallet_address, metrics)

        # Cache result
        self._wallet_cache[cache_key] = (
            datetime.now(timezone.utc),
            fingerprint,
        )

        logger.debug(
            "wallet_fingerprinted",
            address=wallet_address[:10],
            archetype=fingerprint.archetype.value,
            confidence=f"{fingerprint.confidence:.2f}",
            sample_size=fingerprint.sample_size,
        )

        return fingerprint

    async def fingerprint_market_participants(
        self, market_id: str, lookback_days: int = 7
    ) -> list[StrategyFingerprint]:
        """Classify all active wallets in a specific market.

        Args:
            market_id: Market to analyze.
            lookback_days: Days of history to consider.

        Returns:
            List of StrategyFingerprint for each active wallet.
        """
        # Get distinct traders in this market
        query = text("""
            SELECT DISTINCT trader_address
            FROM wallet_trades
            WHERE market_id = :market_id
              AND timestamp > NOW() - INTERVAL :lookback || ' days'
            LIMIT 200
        """)

        try:
            result = await self.session.execute(
                query,
                {"market_id": market_id, "lookback": str(lookback_days)},
            )
            addresses = [row.trader_address for row in result.fetchall()]
        except Exception as e:
            logger.warning(
                "market_participants_query_failed",
                market_id=market_id[:10],
                error=str(e),
            )
            return []

        fingerprints = []
        for address in addresses:
            try:
                fp = await self.fingerprint_wallet(address, lookback_days)
                fingerprints.append(fp)
            except Exception as e:
                logger.debug(
                    "wallet_fingerprint_failed",
                    address=address[:10],
                    error=str(e),
                )

        return fingerprints

    async def get_market_strategy_distribution(
        self, market_id: str, lookback_days: int = 7
    ) -> dict[StrategyArchetype, float]:
        """Returns volume-weighted % from each archetype in this market.

        Args:
            market_id: Market to analyze.
            lookback_days: Days of history to consider.

        Returns:
            Dict mapping archetype to share of volume (sums to ~1.0).
            Example: {"momentum": 0.35, "spread_capture": 0.25, "unknown": 0.40}
        """
        # Check cache
        if market_id in self._market_cache:
            cached_time, cached_dist = self._market_cache[market_id]
            age = (datetime.now(timezone.utc) - cached_time).total_seconds()
            if age < self.CACHE_TTL_SECONDS:
                return cached_dist

        # Get volume per trader in this market
        volume_query = text("""
            SELECT
                trader_address,
                SUM(size_usd) as total_volume
            FROM wallet_trades
            WHERE market_id = :market_id
              AND timestamp > NOW() - INTERVAL :lookback || ' days'
            GROUP BY trader_address
            HAVING COUNT(*) >= :min_trades
            ORDER BY total_volume DESC
            LIMIT 200
        """)

        try:
            result = await self.session.execute(
                volume_query,
                {
                    "market_id": market_id,
                    "lookback": str(lookback_days),
                    "min_trades": self.MIN_TRADES,
                },
            )
            rows = result.fetchall()
        except Exception as e:
            logger.warning(
                "market_volume_query_failed",
                market_id=market_id[:10],
                error=str(e),
            )
            return {StrategyArchetype.UNKNOWN: 1.0}

        if not rows:
            return {StrategyArchetype.UNKNOWN: 1.0}

        # Fingerprint each trader and weight by volume
        archetype_volume: dict[StrategyArchetype, float] = {}
        total_volume = 0.0

        for row in rows:
            try:
                fp = await self.fingerprint_wallet(
                    row.trader_address, lookback_days
                )
                vol = float(row.total_volume)
                archetype_volume[fp.archetype] = (
                    archetype_volume.get(fp.archetype, 0.0) + vol
                )
                total_volume += vol
            except Exception:
                vol = float(row.total_volume)
                archetype_volume[StrategyArchetype.UNKNOWN] = (
                    archetype_volume.get(StrategyArchetype.UNKNOWN, 0.0) + vol
                )
                total_volume += vol

        # Normalize to percentages
        if total_volume > 0:
            distribution = {
                k: v / total_volume for k, v in archetype_volume.items()
            }
        else:
            distribution = {StrategyArchetype.UNKNOWN: 1.0}

        # Cache
        self._market_cache[market_id] = (
            datetime.now(timezone.utc),
            distribution,
        )

        logger.info(
            "market_strategy_distribution_calculated",
            market_id=market_id[:10],
            archetypes={k.value: f"{v:.2f}" for k, v in distribution.items()},
            total_traders=len(rows),
        )

        return distribution

    async def _compute_wallet_metrics(
        self, wallet_address: str, lookback_days: int
    ) -> dict:
        """Compute all classification metrics for a wallet.

        Returns dict with keys: sample_size, direction_price_correlation,
        both_sides_rate, whale_follow_rate, avg_trade_interval_seconds,
        price_precision_rate, is_known_insider, is_known_bot, is_known_mm.
        """
        metrics: dict = {
            "sample_size": 0,
            "direction_price_correlation": 0.0,
            "both_sides_rate": 0.0,
            "whale_follow_rate": 0.0,
            "avg_trade_interval_seconds": float("inf"),
            "price_precision_rate": 0.0,
            "is_known_insider": False,
            "is_known_bot": False,
            "is_known_mm": False,
        }

        # Check trader_profiles for existing flags (fast-path)
        profile_metrics = await self._check_trader_profile(wallet_address)
        metrics.update(profile_metrics)

        # Get trade count
        count_query = text("""
            SELECT COUNT(*) as cnt
            FROM wallet_trades
            WHERE trader_address = :address
              AND timestamp > NOW() - INTERVAL :lookback || ' days'
        """)

        try:
            result = await self.session.execute(
                count_query,
                {"address": wallet_address, "lookback": str(lookback_days)},
            )
            row = result.fetchone()
            metrics["sample_size"] = row.cnt if row else 0
        except Exception as e:
            logger.debug(
                "trade_count_query_failed",
                address=wallet_address[:10],
                error=str(e),
            )
            return metrics

        if metrics["sample_size"] < self.MIN_TRADES:
            return metrics

        # Run metric queries in sequence (share same session)
        metrics["direction_price_correlation"] = (
            await self._calc_direction_price_correlation(
                wallet_address, lookback_days
            )
        )
        metrics["both_sides_rate"] = await self._calc_both_sides_rate(
            wallet_address, lookback_days
        )
        metrics["whale_follow_rate"] = await self._calc_whale_follow_rate(
            wallet_address, lookback_days
        )
        metrics["avg_trade_interval_seconds"] = (
            await self._calc_avg_trade_interval(wallet_address, lookback_days)
        )
        metrics["price_precision_rate"] = (
            await self._calc_price_precision_rate(
                wallet_address, lookback_days
            )
        )
        metrics["is_known_insider"] = await self._check_insider_status(
            wallet_address
        )

        return metrics

    async def _check_trader_profile(self, wallet_address: str) -> dict:
        """Check trader_profiles for existing bot/MM flags."""
        query = text("""
            SELECT
                is_suspected_bot,
                is_suspected_arbitrageur,
                is_market_maker
            FROM trader_profiles
            WHERE trader_id = :address
        """)

        try:
            result = await self.session.execute(
                query, {"address": wallet_address}
            )
            row = result.fetchone()
            if row:
                return {
                    "is_known_bot": bool(row.is_suspected_bot),
                    "is_known_mm": bool(row.is_market_maker),
                }
        except Exception:
            pass

        return {"is_known_bot": False, "is_known_mm": False}

    async def _calc_direction_price_correlation(
        self, wallet_address: str, lookback_days: int
    ) -> float:
        """Calculate correlation between trade direction and prior price move.

        +1 = momentum (buys into rallies, sells into dips)
        -1 = mean reversion (buys dips, sells rallies)
        """
        query = text("""
            WITH wallet_history AS (
                SELECT
                    side,
                    timestamp,
                    market_id,
                    price,
                    LAG(price) OVER (
                        PARTITION BY market_id
                        ORDER BY timestamp
                    ) as prev_price
                FROM wallet_trades
                WHERE trader_address = :address
                  AND timestamp > NOW() - INTERVAL :lookback || ' days'
                ORDER BY timestamp
            )
            SELECT
                CORR(
                    CASE WHEN side = 'buy' THEN 1 ELSE -1 END,
                    CASE WHEN price > prev_price THEN 1
                         WHEN price < prev_price THEN -1
                         ELSE 0 END
                ) as direction_price_correlation,
                COUNT(*) as trade_count
            FROM wallet_history
            WHERE prev_price IS NOT NULL
        """)

        try:
            result = await self.session.execute(
                query,
                {"address": wallet_address, "lookback": str(lookback_days)},
            )
            row = result.fetchone()
            if row and row.direction_price_correlation is not None:
                return float(row.direction_price_correlation)
        except Exception as e:
            logger.debug(
                "direction_corr_query_failed",
                address=wallet_address[:10],
                error=str(e),
            )

        return 0.0

    async def _calc_both_sides_rate(
        self, wallet_address: str, lookback_days: int
    ) -> float:
        """Calculate fraction of markets where wallet trades both YES and NO."""
        query = text("""
            WITH market_sides AS (
                SELECT
                    market_id,
                    COUNT(DISTINCT side) as distinct_sides,
                    COUNT(*) as trade_count
                FROM wallet_trades
                WHERE trader_address = :address
                  AND timestamp > NOW() - INTERVAL :lookback || ' days'
                GROUP BY market_id
            )
            SELECT
                COUNT(CASE WHEN distinct_sides > 1 THEN 1 END) as both_sides_markets,
                COUNT(*) as total_markets
            FROM market_sides
        """)

        try:
            result = await self.session.execute(
                query,
                {"address": wallet_address, "lookback": str(lookback_days)},
            )
            row = result.fetchone()
            if row and row.total_markets and row.total_markets > 0:
                return float(row.both_sides_markets) / float(
                    row.total_markets
                )
        except Exception as e:
            logger.debug(
                "both_sides_query_failed",
                address=wallet_address[:10],
                error=str(e),
            )

        return 0.0

    async def _calc_whale_follow_rate(
        self, wallet_address: str, lookback_days: int
    ) -> float:
        """Calculate fraction of trades that follow whale trades within window.

        Reuses detection pattern from EnhancedInsiderDetector._check_whale_following().
        """
        query = text("""
            WITH trader_trades AS (
                SELECT market_id, outcome_id, side, timestamp
                FROM wallet_trades
                WHERE trader_address = :address
                  AND timestamp > NOW() - INTERVAL :lookback || ' days'
            ),
            whale_trades AS (
                SELECT wt.market_id, wt.outcome_id, wt.side, wt.timestamp
                FROM wallet_trades wt
                JOIN trader_profiles tp ON wt.trader_address = tp.trader_id
                WHERE tp.trader_tier = 'whale'
                  AND wt.timestamp > NOW() - INTERVAL :lookback || ' days'
            ),
            follows AS (
                SELECT tt.market_id
                FROM trader_trades tt
                JOIN whale_trades wht ON
                    tt.market_id = wht.market_id
                    AND tt.outcome_id = wht.outcome_id
                    AND tt.side = wht.side
                    AND tt.timestamp > wht.timestamp
                    AND tt.timestamp < wht.timestamp + INTERVAL :window || ' minutes'
            )
            SELECT
                COUNT(DISTINCT follows.market_id) as follow_count,
                (SELECT COUNT(*) FROM trader_trades) as total_trades
            FROM follows
        """)

        try:
            result = await self.session.execute(
                query,
                {
                    "address": wallet_address,
                    "lookback": str(lookback_days),
                    "window": str(self.WHALE_FOLLOW_WINDOW_MINUTES),
                },
            )
            row = result.fetchone()
            if row and row.total_trades and row.total_trades > 0:
                return float(row.follow_count) / float(row.total_trades)
        except Exception as e:
            logger.debug(
                "whale_follow_query_failed",
                address=wallet_address[:10],
                error=str(e),
            )

        return 0.0

    async def _calc_avg_trade_interval(
        self, wallet_address: str, lookback_days: int
    ) -> float:
        """Calculate average time between consecutive trades in seconds."""
        query = text("""
            WITH intervals AS (
                SELECT
                    EXTRACT(EPOCH FROM (
                        timestamp - LAG(timestamp) OVER (ORDER BY timestamp)
                    )) as interval_seconds
                FROM wallet_trades
                WHERE trader_address = :address
                  AND timestamp > NOW() - INTERVAL :lookback || ' days'
                ORDER BY timestamp
            )
            SELECT AVG(interval_seconds) as avg_interval
            FROM intervals
            WHERE interval_seconds IS NOT NULL
              AND interval_seconds > 0
        """)

        try:
            result = await self.session.execute(
                query,
                {"address": wallet_address, "lookback": str(lookback_days)},
            )
            row = result.fetchone()
            if row and row.avg_interval is not None:
                return float(row.avg_interval)
        except Exception as e:
            logger.debug(
                "avg_interval_query_failed",
                address=wallet_address[:10],
                error=str(e),
            )

        return float("inf")

    async def _calc_price_precision_rate(
        self, wallet_address: str, lookback_days: int
    ) -> float:
        """Calculate fraction of trades with 3+ decimal places (algorithmic pricing)."""
        query = text("""
            SELECT
                COUNT(CASE
                    WHEN price != ROUND(price::numeric, 2) THEN 1
                END) as precise_count,
                COUNT(*) as total_count
            FROM wallet_trades
            WHERE trader_address = :address
              AND timestamp > NOW() - INTERVAL :lookback || ' days'
        """)

        try:
            result = await self.session.execute(
                query,
                {"address": wallet_address, "lookback": str(lookback_days)},
            )
            row = result.fetchone()
            if row and row.total_count and row.total_count > 0:
                return float(row.precise_count) / float(row.total_count)
        except Exception as e:
            logger.debug(
                "precision_query_failed",
                address=wallet_address[:10],
                error=str(e),
            )

        return 0.0

    async def _check_insider_status(self, wallet_address: str) -> bool:
        """Check if wallet has active insider signals."""
        query = text("""
            SELECT COUNT(*) as cnt
            FROM insider_trading_signals
            WHERE market_id IN (
                SELECT DISTINCT market_id
                FROM wallet_trades
                WHERE trader_address = :address
                  AND timestamp > NOW() - INTERVAL '30 days'
            )
            AND status = 'active'
            AND strength > 0.5
        """)

        try:
            result = await self.session.execute(
                query, {"address": wallet_address}
            )
            row = result.fetchone()
            return bool(row and row.cnt and row.cnt > 0)
        except Exception:
            return False

    def _classify(
        self, wallet_address: str, metrics: dict
    ) -> StrategyFingerprint:
        """Classify wallet into strategy archetype based on computed metrics.

        Classification priority (highest to lowest):
        INSIDER > MARKET_MAKER > SPREAD_CAPTURE > WHALE_COPY >
        MOMENTUM/MEAN_REVERSION > ACCUMULATOR > UNKNOWN
        """
        sample_size = metrics["sample_size"]
        corr = metrics["direction_price_correlation"]
        both_sides = metrics["both_sides_rate"]
        whale_follow = metrics["whale_follow_rate"]
        avg_interval = metrics["avg_trade_interval_seconds"]
        precision = metrics["price_precision_rate"]

        # Default
        archetype = StrategyArchetype.UNKNOWN
        confidence = 0.0

        if sample_size < self.MIN_TRADES:
            return StrategyFingerprint(
                wallet_address=wallet_address,
                archetype=StrategyArchetype.UNKNOWN,
                confidence=0.0,
                sample_size=sample_size,
                direction_price_correlation=corr,
                both_sides_rate=both_sides,
                whale_follow_rate=whale_follow,
                avg_trade_interval_seconds=avg_interval,
                price_precision_rate=precision,
            )

        # Priority 1: INSIDER (from InsiderDetector)
        if metrics.get("is_known_insider"):
            archetype = StrategyArchetype.INSIDER
            confidence = 0.8

        # Priority 2: MARKET_MAKER (both sides + high frequency)
        elif metrics.get("is_known_mm") or (
            both_sides > self.MARKET_MAKER_BOTH_SIDES_THRESHOLD
            and avg_interval < self.MARKET_MAKER_INTERVAL_THRESHOLD
        ):
            archetype = StrategyArchetype.MARKET_MAKER
            confidence = min(
                both_sides * 0.6
                + (1.0 - min(avg_interval / 60.0, 1.0)) * 0.4,
                1.0,
            )

        # Priority 3: SPREAD_CAPTURE (both sides, not high frequency)
        elif both_sides > self.SPREAD_CAPTURE_THRESHOLD:
            archetype = StrategyArchetype.SPREAD_CAPTURE
            confidence = min(both_sides, 1.0)

        # Priority 4: WHALE_COPY
        elif whale_follow > self.WHALE_FOLLOW_THRESHOLD:
            archetype = StrategyArchetype.WHALE_COPY
            confidence = min(whale_follow, 1.0)

        # Priority 5: MOMENTUM
        elif corr > self.MOMENTUM_CORR_THRESHOLD:
            archetype = StrategyArchetype.MOMENTUM
            confidence = min(abs(corr), 1.0)

        # Priority 6: MEAN_REVERSION
        elif corr < self.MEAN_REVERSION_CORR_THRESHOLD:
            archetype = StrategyArchetype.MEAN_REVERSION
            confidence = min(abs(corr), 1.0)

        # Priority 7: ACCUMULATOR (single direction, patient)
        elif (
            abs(corr) < 0.3
            and both_sides < 0.1
            and avg_interval > 3600  # > 1 hour between trades
        ):
            archetype = StrategyArchetype.ACCUMULATOR
            confidence = 0.5

        # Bot flag from profile lowers confidence in non-bot classifications
        if metrics.get("is_known_bot") and archetype not in (
            StrategyArchetype.MARKET_MAKER,
            StrategyArchetype.SPREAD_CAPTURE,
        ):
            confidence *= 0.7

        # Boost confidence with sample size (more data = more reliable)
        sample_boost = min(sample_size / 100.0, 1.0)
        confidence = confidence * (0.6 + 0.4 * sample_boost)

        return StrategyFingerprint(
            wallet_address=wallet_address,
            archetype=archetype,
            confidence=round(confidence, 4),
            sample_size=sample_size,
            direction_price_correlation=round(corr, 4),
            both_sides_rate=round(both_sides, 4),
            whale_follow_rate=round(whale_follow, 4),
            avg_trade_interval_seconds=round(avg_interval, 2),
            price_precision_rate=round(precision, 4),
        )

    def clear_cache(self) -> None:
        """Clear all caches (useful for testing)."""
        self._wallet_cache.clear()
        self._market_cache.clear()
        logger.debug("fingerprinter_cache_cleared")
