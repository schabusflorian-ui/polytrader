"""
Cached repository for orderbook spread percentile calculations with Redis caching.

Provides cache-aside pattern for spread percentile lookups with automatic
fallback to database on cache miss or Redis failure. Designed for
high-throughput factor calculation where spread percentile queries are expensive.

Performance characteristics:
- Cache hit: ~1-5ms (Redis GET)
- Cache miss: ~50ms (DB query with top-of-book optimization)
- Write-through: Spread percentiles cached on-demand with 15-min TTL
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from polytrader.core.cache import Cache, get_cache, is_redis_cache
from polytrader.core.logging import get_logger
from polytrader.data.storage.repositories.market_repository import OrderbookSnapshotRepository

logger = get_logger(__name__)


class OrderbookCacheStats:
    """Thread-safe statistics for orderbook cache operations.

    Tracks cache hit/miss rates for observability via /health/orderbook-cache endpoint.
    """

    def __init__(self) -> None:
        """Initialize statistics counters."""
        self._lock = threading.Lock()
        self.total_requests = 0
        self.cache_hits = 0
        self.cache_misses = 0
        self.db_queries = 0
        self.db_found = 0

    def record_lookup(self, hit: bool, db_found: bool = False) -> None:
        """Record a spread percentile lookup.

        Args:
            hit: Whether cache hit occurred.
            db_found: Whether DB returned a result (on miss).
        """
        with self._lock:
            self.total_requests += 1
            if hit:
                self.cache_hits += 1
            else:
                self.cache_misses += 1
                self.db_queries += 1
                if db_found:
                    self.db_found += 1

    def to_dict(self) -> dict:
        """Get statistics as dictionary for health endpoint.

        Returns:
            Dictionary with all stats including hit rate.
        """
        with self._lock:
            hit_rate = self.cache_hits / self.total_requests if self.total_requests > 0 else 0.0
            return {
                "enabled": True,  # Assume enabled if stats are being tracked
                "total_requests": self.total_requests,
                "cache_hits": self.cache_hits,
                "cache_misses": self.cache_misses,
                "hit_rate_pct": round(hit_rate * 100, 2),
                "db_queries": self.db_queries,
                "db_queries_saved": self.cache_hits,
                "db_found": self.db_found,
            }

    def reset(self) -> None:
        """Reset all counters (for testing)."""
        with self._lock:
            self.total_requests = 0
            self.cache_hits = 0
            self.cache_misses = 0
            self.db_queries = 0
            self.db_found = 0


# Global stats instance
_orderbook_cache_stats = OrderbookCacheStats()


def get_orderbook_cache_stats() -> dict:
    """Get global orderbook cache statistics.

    Returns:
        Dictionary with cache statistics for /health/orderbook-cache endpoint.
    """
    return _orderbook_cache_stats.to_dict()


class CachedOrderbookRepository:
    """Cache-aside wrapper for orderbook spread percentile calculations.

    Provides Redis caching for spread percentile lookups with automatic
    fallback to database on cache miss or Redis failure.

    Usage:
        ```python
        with database.session() as session:
            cached_repo = CachedOrderbookRepository(session)
            percentile = cached_repo.get_spread_percentile(
                market_id="market1",
                outcome_id="outcome1",
                current_spread=Decimal("0.05"),
                lookback_hours=1.0,
            )
        ```

    Cache Strategy:
        - Key schema: spread_percentile:{market_id}:{outcome_id}
        - TTL: 900 seconds (15 minutes, aligns with Tier 1 cycle)
        - Write-through: Cache result on-demand
        - Fallback: DB query on cache miss or Redis failure
    """

    CACHE_KEY_PREFIX = "spread_percentile:"
    CACHE_TTL_SECONDS = 900  # 15 minutes (aligns with Tier 1 refresh cycle)

    def __init__(
        self,
        session: Session,
        cache: Optional[Cache] = None,
        enabled: bool = True,
    ) -> None:
        """Initialize cached orderbook repository.

        Args:
            session: Database session for fallback queries.
            cache: Cache instance (defaults to global cache).
            enabled: Whether caching is enabled (for feature flag).
        """
        self._session = session
        self._cache = cache if cache is not None else get_cache()
        self._enabled = enabled and is_redis_cache()
        self._stats = _orderbook_cache_stats

    def get_spread_percentile(
        self,
        market_id: str,
        outcome_id: str,
        current_spread: Decimal,
        lookback_hours: float = 1.0,
    ) -> Optional[float]:
        """Get spread percentile with Redis caching.

        Calculates what percentile the current spread is relative to historical
        spreads over the lookback period. Uses Redis caching to avoid redundant
        DB queries for the same market/outcome within the TTL window.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            current_spread: Current spread to calculate percentile for.
            lookback_hours: Hours of historical data to analyze.

        Returns:
            Percentile (0.0-1.0) or None if insufficient data.
            0.0 = current spread is lowest in history
            1.0 = current spread is highest in history
        """
        cache_key = f"{self.CACHE_KEY_PREFIX}{market_id}:{outcome_id}"

        # Try cache first (if Redis enabled)
        if self._enabled:
            try:
                cached = self._cache.get(cache_key)
                if cached is not None:
                    self._stats.record_lookup(hit=True)
                    logger.debug(
                        "spread_percentile_cache_hit",
                        market_id=market_id,
                        outcome_id=outcome_id,
                        percentile=cached,
                    )
                    return cached
            except Exception as e:
                logger.warning(
                    "spread_percentile_cache_get_failed",
                    market_id=market_id,
                    error=str(e),
                )

        # Compute on cache miss or cache disabled
        percentile = self._compute_spread_percentile(
            market_id,
            outcome_id,
            current_spread,
            lookback_hours,
        )

        # Record stats
        self._stats.record_lookup(hit=False, db_found=(percentile is not None))

        # Backfill cache (if enabled and result is valid)
        if percentile is not None and self._enabled:
            try:
                self._cache.set(cache_key, percentile, ttl=self.CACHE_TTL_SECONDS)
                logger.debug(
                    "spread_percentile_cache_set",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    percentile=percentile,
                    ttl=self.CACHE_TTL_SECONDS,
                )
            except Exception as e:
                logger.warning(
                    "spread_percentile_cache_set_failed",
                    market_id=market_id,
                    error=str(e),
                )

        return percentile

    def _compute_spread_percentile(
        self,
        market_id: str,
        outcome_id: str,
        current_spread: Decimal,
        lookback_hours: float,
    ) -> Optional[float]:
        """Compute spread percentile from database.

        This is the actual calculation logic moved from orderbook_analyzer.py.
        Uses Phase 2 optimization (get_recent_top_of_book) for efficient queries.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            current_spread: Current spread to calculate percentile for.
            lookback_hours: Hours of historical data to analyze.

        Returns:
            Percentile (0.0-1.0) or None if insufficient data (<10 samples).
        """
        repo = OrderbookSnapshotRepository(self._session)
        since = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)

        # CRITICAL: Use Phase 2 optimized method (only fetches spread field, not JSONB)
        # This was deployed in commit 7ed8cad - 90% data transfer reduction
        historical = repo.get_recent_top_of_book(
            market_id, outcome_id, limit=100, since=since
        )

        # Need at least 10 samples for meaningful percentile
        if len(historical) < 10:
            logger.debug(
                "spread_percentile_insufficient_data",
                market_id=market_id,
                outcome_id=outcome_id,
                samples=len(historical),
            )
            return None

        # Extract spreads (filter out None values)
        spreads = [s.spread for s in historical if s.spread is not None]

        if not spreads:
            logger.debug(
                "spread_percentile_no_valid_spreads",
                market_id=market_id,
                outcome_id=outcome_id,
                historical_count=len(historical),
            )
            return None

        # Calculate percentile: count spreads below current / total spreads
        below_count = sum(1 for s in spreads if s < current_spread)
        percentile = below_count / len(spreads)

        logger.debug(
            "spread_percentile_computed",
            market_id=market_id,
            outcome_id=outcome_id,
            current_spread=float(current_spread),
            percentile=percentile,
            samples=len(spreads),
            lookback_hours=lookback_hours,
        )

        return percentile
