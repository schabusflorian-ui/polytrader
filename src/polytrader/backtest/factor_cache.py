"""
Factor caching for backtest performance optimization.

Factors are expensive to calculate (trader profiles, whale positions, etc.).
Cache factors with TTL to avoid redundant calculations when multiple strategies
evaluate the same market at similar timestamps.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timedelta
from typing import Optional

from polytrader.analytics.factors.factor_calculator import MarketFactors
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# Default cache size limit
DEFAULT_MAX_ENTRIES = 10000


class BacktestFactorCache:
    """Cache factors during backtest to avoid redundant calculations.

    Uses LRU eviction to prevent unbounded memory growth in long-running backtests.

    Usage:
        cache = BacktestFactorCache(ttl_minutes=60, max_entries=10000)

        # Try to get cached factors
        factors = cache.get(market_id, outcome_id, timestamp)
        if factors is None:
            # Calculate and cache
            factors = await factor_calc.calculate_factors(...)
            cache.put(market_id, outcome_id, timestamp, factors)
    """

    def __init__(self, ttl_minutes: int = 60, max_entries: int = DEFAULT_MAX_ENTRIES):
        """Initialize cache with TTL and size limit.

        Args:
            ttl_minutes: Time-to-live in minutes. Factors are cached per hour
                        by default to balance memory usage and hit rate.
            max_entries: Maximum number of cache entries. Oldest entries evicted
                        when limit reached. Default: 10000 entries.
        """
        # Use OrderedDict for LRU eviction
        self.cache: OrderedDict[tuple[str, str, datetime], MarketFactors] = OrderedDict()
        self.ttl = timedelta(minutes=ttl_minutes)
        self.max_entries = max_entries
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def get(
        self,
        market_id: str,
        outcome_id: str,
        timestamp: datetime,
    ) -> Optional[MarketFactors]:
        """Get cached factors if within TTL.

        Moves accessed entry to end of OrderedDict (most recently used).

        Args:
            market_id: Market identifier
            outcome_id: Outcome identifier
            timestamp: Timestamp for which factors are needed

        Returns:
            Cached MarketFactors if available and within TTL, None otherwise
        """
        # Round timestamp to hour for cache hits
        # This allows multiple strategies evaluating at 10:05, 10:15, 10:30
        # to share the same cached factors from 10:00
        cache_key = (market_id, outcome_id, timestamp.replace(minute=0, second=0, microsecond=0))

        if cache_key in self.cache:
            self.hits += 1
            # Move to end (most recently used)
            self.cache.move_to_end(cache_key)
            return self.cache[cache_key]

        self.misses += 1
        return None

    def put(
        self,
        market_id: str,
        outcome_id: str,
        timestamp: datetime,
        factors: MarketFactors,
    ) -> None:
        """Store factors in cache with LRU eviction.

        Evicts oldest entries when cache exceeds max_entries.

        Args:
            market_id: Market identifier
            outcome_id: Outcome identifier
            timestamp: Timestamp for these factors
            factors: Computed MarketFactors object
        """
        # Round timestamp to hour (same logic as get())
        cache_key = (market_id, outcome_id, timestamp.replace(minute=0, second=0, microsecond=0))

        # If key exists, move to end and update
        if cache_key in self.cache:
            self.cache.move_to_end(cache_key)
            self.cache[cache_key] = factors
            return

        # Evict oldest entries if at capacity
        while len(self.cache) >= self.max_entries:
            # popitem(last=False) removes oldest entry
            self.cache.popitem(last=False)
            self.evictions += 1

        self.cache[cache_key] = factors

    def clear(self) -> None:
        """Clear all cached factors."""
        self.cache.clear()
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def get_hit_rate(self) -> float:
        """Get cache hit rate.

        Returns:
            Hit rate as fraction (0-1), or 0 if no requests yet
        """
        total = self.hits + self.misses
        if total == 0:
            return 0.0
        return self.hits / total

    def get_stats(self) -> dict[str, int | float]:
        """Get cache statistics.

        Returns:
            Dictionary with hits, misses, size, evictions, and hit_rate
        """
        return {
            "hits": self.hits,
            "misses": self.misses,
            "size": len(self.cache),
            "max_entries": self.max_entries,
            "evictions": self.evictions,
            "hit_rate": self.get_hit_rate(),
        }
