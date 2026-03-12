"""
Cached repository for factor scores with Redis caching.

Provides cache-aside pattern for factor score lookups with automatic
fallback to database on cache miss or Redis failure. Designed for
high-throughput signal generation where factor lookups are a hot path.

Performance characteristics:
- Cache hit: ~1-5ms (Redis MGET)
- Cache miss: ~50-100ms (DB query + Redis backfill)
- Write-through: Factors cached after Tier 2 completion (~68k markets)
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from sqlalchemy.orm import Session

from polytrader.core.cache import Cache, get_cache, is_redis_cache
from polytrader.core.logging import get_logger
from polytrader.data.storage.factor_models import MarketFactorScoreModel
from polytrader.data.storage.repositories.factor_repository import FactorRepository

if TYPE_CHECKING:
    from polytrader.analytics.factors.factor_calculator import MarketFactors

logger = get_logger(__name__)


class FactorCacheStats:
    """Thread-safe statistics for factor cache operations.

    Tracks cache hit/miss rates, DB lookups, and warm cache calls
    for observability via /health/cache endpoint.
    """

    def __init__(self) -> None:
        """Initialize statistics counters."""
        self._lock = threading.Lock()
        self.total_requests = 0
        self.cache_hits = 0
        self.cache_misses = 0
        self.db_lookups = 0
        self.db_found = 0
        self.warm_cache_calls = 0
        self.warm_cache_items = 0

    def record_single(self, hit: bool, db_found: bool = False) -> None:
        """Record a single market lookup.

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
                self.db_lookups += 1
                if db_found:
                    self.db_found += 1

    def record_batch(self, requested: int, hits: int, db_found: int) -> None:
        """Record a batch lookup operation.

        Args:
            requested: Number of markets requested.
            hits: Number of cache hits.
            db_found: Number of results found in DB (for misses).
        """
        with self._lock:
            self.total_requests += requested
            self.cache_hits += hits
            self.cache_misses += (requested - hits)
            self.db_lookups += (requested - hits)
            self.db_found += db_found

    def record_warm(self, items: int) -> None:
        """Record a cache warm operation.

        Args:
            items: Number of items warmed.
        """
        with self._lock:
            self.warm_cache_calls += 1
            self.warm_cache_items += items

    def to_dict(self) -> dict:
        """Get statistics as dictionary for health endpoint.

        Returns:
            Dictionary with all stats including hit rate.
        """
        with self._lock:
            hit_rate = self.cache_hits / self.total_requests if self.total_requests > 0 else 0.0
            return {
                "total_requests": self.total_requests,
                "cache_hits": self.cache_hits,
                "cache_misses": self.cache_misses,
                "hit_rate": round(hit_rate, 4),
                "db_lookups": self.db_lookups,
                "db_found": self.db_found,
                "warm_cache_calls": self.warm_cache_calls,
                "warm_cache_items": self.warm_cache_items,
            }

    def reset(self) -> None:
        """Reset all counters (for testing)."""
        with self._lock:
            self.total_requests = 0
            self.cache_hits = 0
            self.cache_misses = 0
            self.db_lookups = 0
            self.db_found = 0
            self.warm_cache_calls = 0
            self.warm_cache_items = 0


# Global stats instance
_factor_cache_stats = FactorCacheStats()


def get_factor_cache_stats() -> dict:
    """Get global factor cache statistics.

    Returns:
        Dictionary with cache statistics for /health/cache endpoint.
    """
    return _factor_cache_stats.to_dict()


class CachedFactorRepository:
    """Cache-aside wrapper for FactorRepository.

    Provides Redis caching for factor score lookups with automatic
    fallback to database on cache miss or Redis failure.

    Usage:
        ```python
        with database.session() as session:
            repo = CachedFactorRepository(session)
            factors = repo.get_latest_market_factors_batch(
                market_ids=["market1", "market2"],
                max_age_hours=2.0,
            )
        ```

    Cache Strategy:
        - Key schema: factors:market:{market_id}
        - TTL: 90 minutes (covers Tier 2 cycle + buffer)
        - Write-through: Warm cache after Tier 2 completion
        - Fallback: DB query on cache miss or Redis failure
    """

    CACHE_KEY_PREFIX = "factors:market:"
    CACHE_TTL_SECONDS = 5400  # 90 minutes

    def __init__(
        self,
        session: Session,
        cache: Optional[Cache] = None,
        enabled: bool = True,
    ) -> None:
        """Initialize cached factor repository.

        Args:
            session: Database session for fallback queries.
            cache: Cache instance (defaults to global cache).
            enabled: Whether caching is enabled (for feature flag).
        """
        self._repo = FactorRepository(session)
        self._cache = cache if cache is not None else get_cache()
        self._enabled = enabled and is_redis_cache()

    def _make_cache_key(self, market_id: str) -> str:
        """Create cache key for a market."""
        return f"{self.CACHE_KEY_PREFIX}{market_id}"

    def _extract_market_id(self, cache_key: str) -> str:
        """Extract market ID from cache key."""
        return cache_key.replace(self.CACHE_KEY_PREFIX, "")

    def get_latest_market_factors(
        self,
        market_id: str,
        max_age_hours: float = 2.0,
    ) -> Optional[MarketFactorScoreModel]:
        """Get latest factor scores for a single market with caching.

        Args:
            market_id: Market ID to query.
            max_age_hours: Maximum age in hours (default 2.0).

        Returns:
            MarketFactorScoreModel if found and fresh, else None.
        """
        if not self._enabled:
            return self._repo.get_latest_market_factors(market_id, max_age_hours)

        # Try cache first
        cache_key = self._make_cache_key(market_id)
        try:
            cached = self._cache.get(cache_key)
            if cached is not None:
                # Validate freshness (cache may be stale if TTL > max_age)
                if self._is_fresh(cached, max_age_hours):
                    _factor_cache_stats.record_single(hit=True)
                    return cached
                # Stale in cache, need to refresh
        except Exception as e:
            logger.debug("factor_cache_get_error", market_id=market_id, error=str(e))

        # Cache miss or stale - query DB
        result = self._repo.get_latest_market_factors(market_id, max_age_hours)

        # Record stats
        _factor_cache_stats.record_single(hit=False, db_found=(result is not None))

        # Backfill cache if found
        if result is not None:
            try:
                self._cache.set(cache_key, result, ttl=self.CACHE_TTL_SECONDS)
            except Exception as e:
                logger.debug("factor_cache_set_error", market_id=market_id, error=str(e))

        return result

    def get_latest_market_factors_batch(
        self,
        market_ids: List[str],
        max_age_hours: float = 2.0,
    ) -> Dict[str, MarketFactorScoreModel]:
        """Batch lookup for factor scores with Redis caching.

        Optimized for high-throughput signal generation:
        1. MGET from Redis for all market_ids
        2. Query DB only for cache misses
        3. Backfill cache with DB results

        Args:
            market_ids: List of market IDs to query.
            max_age_hours: Maximum age in hours (default 2.0).

        Returns:
            Dictionary mapping market_id to MarketFactorScoreModel.
        """
        if not market_ids:
            return {}

        if not self._enabled:
            return self._repo.get_latest_market_factors_batch(market_ids, max_age_hours)

        # Step 1: Try Redis MGET
        cache_keys = [self._make_cache_key(mid) for mid in market_ids]
        cached_results: Dict[str, Any] = {}

        try:
            if hasattr(self._cache, "get_many"):
                cached_results = self._cache.get_many(cache_keys)
            else:
                # Fallback to individual gets (less efficient)
                for key in cache_keys:
                    val = self._cache.get(key)
                    if val is not None:
                        cached_results[key] = val
        except Exception as e:
            logger.warning("factor_cache_mget_error", error=str(e))
            cached_results = {}

        # Step 2: Extract hits and identify misses
        hits: Dict[str, MarketFactorScoreModel] = {}
        for key, value in cached_results.items():
            market_id = self._extract_market_id(key)
            # Validate freshness
            if self._is_fresh(value, max_age_hours):
                hits[market_id] = value

        misses = [mid for mid in market_ids if mid not in hits]

        # Step 3: Query DB for misses only
        db_results: Dict[str, MarketFactorScoreModel] = {}
        if misses:
            db_results = self._repo.get_latest_market_factors_batch(misses, max_age_hours)

            # Step 4: Backfill cache with DB results
            if db_results:
                try:
                    if hasattr(self._cache, "set_many"):
                        cache_items = {
                            self._make_cache_key(mid): model
                            for mid, model in db_results.items()
                        }
                        self._cache.set_many(cache_items, ttl=self.CACHE_TTL_SECONDS)
                    else:
                        # Fallback to individual sets
                        for mid, model in db_results.items():
                            self._cache.set(
                                self._make_cache_key(mid),
                                model,
                                ttl=self.CACHE_TTL_SECONDS,
                            )
                except Exception as e:
                    logger.warning("factor_cache_backfill_error", error=str(e))

        # Merge results
        all_results = {**hits, **db_results}

        # Log cache performance
        hit_count = len(hits)
        miss_count = len(misses)
        total = len(market_ids)
        hit_rate = hit_count / total if total > 0 else 0.0

        # Record batch stats
        _factor_cache_stats.record_batch(
            requested=total,
            hits=hit_count,
            db_found=len(db_results),
        )

        logger.debug(
            "factor_cache_batch_lookup",
            requested=total,
            cache_hits=hit_count,
            cache_misses=miss_count,
            db_found=len(db_results),
            hit_rate=round(hit_rate, 3),
        )

        return all_results

    def _is_fresh(
        self,
        model: Any,
        max_age_hours: float,
    ) -> bool:
        """Check if a cached factor score is still fresh.

        Supports both MarketFactorScoreModel (ORM, has score_date) and
        MarketFactors (dataclass, has computed_at). The Redis cache stores
        MarketFactors via warm_cache(), while DB backfill stores ORM models.

        Args:
            model: Cached factor score model or MarketFactors dataclass.
            max_age_hours: Maximum allowed age in hours.

        Returns:
            True if model is fresh (within max_age_hours).
        """
        if model is None:
            return False

        try:
            # Support both ORM model (score_date) and dataclass (computed_at)
            timestamp = getattr(model, "score_date", None) or getattr(model, "computed_at", None)
            if timestamp is None:
                return False

            # Ensure timezone-aware comparison
            now = datetime.now(timezone.utc)
            if hasattr(timestamp, "tzinfo") and timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)

            age = now - timestamp
            return age <= timedelta(hours=max_age_hours)
        except Exception:
            return False

    @classmethod
    def warm_cache(
        cls,
        factors_dict: Dict[str, "MarketFactors"],
        cache: Optional[Cache] = None,
        score_date: Optional[datetime] = None,
    ) -> int:
        """Bulk warm cache after factor calculation completion.

        Called after Tier 2 completion to pre-populate Redis with all
        computed factor scores. This ensures subsequent signal generation
        cycles hit the cache instead of DB.

        Args:
            factors_dict: Dictionary of market_id -> MarketFactors.
            cache: Cache instance (defaults to global cache).
            score_date: Score date for the factors (defaults to now).

        Returns:
            Number of items cached.
        """
        if not factors_dict:
            return 0

        _cache = cache if cache is not None else get_cache()

        # Check if Redis is available
        if not is_redis_cache():
            logger.debug("factor_cache_warm_skipped", reason="not_redis")
            return 0

        if not hasattr(_cache, "set_many"):
            logger.debug("factor_cache_warm_skipped", reason="no_set_many")
            return 0

        # Convert MarketFactors to cache items
        # Note: We cache the MarketFactors dataclass directly (not ORM model)
        # Consumers will get MarketFactors from cache, ORM model from DB
        cache_items = {
            f"{cls.CACHE_KEY_PREFIX}{mid}": factors
            for mid, factors in factors_dict.items()
        }

        try:
            _cache.set_many(cache_items, ttl=cls.CACHE_TTL_SECONDS)
            _factor_cache_stats.record_warm(len(cache_items))
            logger.info(
                "factor_cache_warmed",
                count=len(cache_items),
                ttl_seconds=cls.CACHE_TTL_SECONDS,
            )
            return len(cache_items)
        except Exception as e:
            logger.warning("factor_cache_warm_error", error=str(e))
            return 0

    @classmethod
    def refresh_cache_ttl(
        cls,
        market_ids: List[str],
        cache: Optional[Cache] = None,
    ) -> int:
        """Refresh TTL on existing cached factor entries for skipped markets.

        When the factor service verifies a market's data is still fresh and
        skips recalculation, the DB updated_at gets touched but the Redis
        entry's TTL keeps counting down. Without refreshing, skipped markets
        eventually fall out of Redis and force DB fallback in the trading loop.

        Implementation: read existing entries via MGET, re-write with fresh TTL.

        Args:
            market_ids: Markets whose cache TTL should be refreshed.
            cache: Cache instance (defaults to global cache).

        Returns:
            Number of entries refreshed.
        """
        if not market_ids:
            return 0

        _cache = cache if cache is not None else get_cache()

        if not is_redis_cache():
            return 0

        if not hasattr(_cache, "get_many") or not hasattr(_cache, "set_many"):
            return 0

        try:
            cache_keys = [f"{cls.CACHE_KEY_PREFIX}{mid}" for mid in market_ids]
            existing = _cache.get_many(cache_keys)
            if not existing:
                return 0

            # Update computed_at on the cached MarketFactors to reflect
            # that the factor service just verified they are still fresh.
            now = datetime.now(timezone.utc)
            for key, value in existing.items():
                if hasattr(value, "computed_at"):
                    value.computed_at = now

            _cache.set_many(existing, ttl=cls.CACHE_TTL_SECONDS)
            return len(existing)
        except Exception as e:
            logger.debug("factor_cache_ttl_refresh_error", error=str(e))
            return 0

    @classmethod
    def invalidate_market(cls, market_id: str, cache: Optional[Cache] = None) -> bool:
        """Invalidate cached factors for a specific market.

        Args:
            market_id: Market ID to invalidate.
            cache: Cache instance (defaults to global cache).

        Returns:
            True if invalidation was attempted, False if cache unavailable.
        """
        _cache = cache if cache is not None else get_cache()

        if not is_redis_cache():
            return False

        try:
            cache_key = f"{cls.CACHE_KEY_PREFIX}{market_id}"
            _cache.delete(cache_key)
            return True
        except Exception as e:
            logger.debug("factor_cache_invalidate_error", market_id=market_id, error=str(e))
            return False
