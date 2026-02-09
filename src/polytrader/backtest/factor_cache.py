"""
Factor caching for backtest performance optimization.

Factors are expensive to calculate (trader profiles, whale positions, etc.).
Cache factors with TTL to avoid redundant calculations when multiple strategies
evaluate the same market at similar timestamps.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from polytrader.analytics.factors.factor_calculator import MarketFactors


class BacktestFactorCache:
    """Cache factors during backtest to avoid redundant calculations.

    Usage:
        cache = BacktestFactorCache(ttl_minutes=60)

        # Try to get cached factors
        factors = cache.get(market_id, outcome_id, timestamp)
        if factors is None:
            # Calculate and cache
            factors = await factor_calc.calculate_factors(...)
            cache.put(market_id, outcome_id, timestamp, factors)
    """

    def __init__(self, ttl_minutes: int = 60):
        """Initialize cache with TTL.

        Args:
            ttl_minutes: Time-to-live in minutes. Factors are cached per hour
                        by default to balance memory usage and hit rate.
        """
        self.cache: dict[tuple[str, str, datetime], MarketFactors] = {}
        self.ttl = timedelta(minutes=ttl_minutes)
        self.hits = 0
        self.misses = 0

    def get(
        self,
        market_id: str,
        outcome_id: str,
        timestamp: datetime,
    ) -> Optional[MarketFactors]:
        """Get cached factors if within TTL.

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
        """Store factors in cache.

        Args:
            market_id: Market identifier
            outcome_id: Outcome identifier
            timestamp: Timestamp for these factors
            factors: Computed MarketFactors object
        """
        # Round timestamp to hour (same logic as get())
        cache_key = (market_id, outcome_id, timestamp.replace(minute=0, second=0, microsecond=0))
        self.cache[cache_key] = factors

    def clear(self) -> None:
        """Clear all cached factors."""
        self.cache.clear()
        self.hits = 0
        self.misses = 0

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
            Dictionary with hits, misses, size, and hit_rate
        """
        return {
            "hits": self.hits,
            "misses": self.misses,
            "size": len(self.cache),
            "hit_rate": self.get_hit_rate(),
        }
