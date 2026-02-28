"""
Intelligence cache for fast access to market intelligence data.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from polytrader.core.logging import get_logger
from polytrader.data.intelligence.models import (
    MarketIntelligence,
    MarketQualityScore,
    TradingOpportunity,
)

logger = get_logger(__name__)


class IntelligenceCache:
    """Thread-safe in-memory cache for market intelligence."""

    def __init__(self, ttl_seconds: int = 300, max_markets: int = 5000):
        """Initialize intelligence cache.

        Args:
            ttl_seconds: Time-to-live for cache entries in seconds.
            max_markets: Maximum number of markets to cache.
        """
        self.ttl_seconds = ttl_seconds
        self.max_markets = max_markets
        self._lock = threading.RLock()

        # Cache storage
        self._intelligence: dict[str, tuple[MarketIntelligence, datetime]] = {}
        self._quality_scores: dict[str, tuple[MarketQualityScore, datetime]] = {}
        self._opportunities: dict[str, tuple[list[TradingOpportunity], datetime]] = {}
        self._market_rankings: dict[str, tuple[list[str], datetime]] = {}

        logger.info(
            "intelligence_cache_initialized",
            ttl_seconds=ttl_seconds,
            max_markets=max_markets,
        )

    def get_intelligence(self, market_id: str) -> Optional[MarketIntelligence]:
        """Get market intelligence from cache.

        Args:
            market_id: Market ID.

        Returns:
            MarketIntelligence or None if not cached or expired.
        """
        with self._lock:
            if market_id not in self._intelligence:
                return None

            intelligence, cached_at = self._intelligence[market_id]
            if self._is_expired(cached_at):
                del self._intelligence[market_id]
                return None

            return intelligence

    def set_intelligence(
        self, market_id: str, intelligence: MarketIntelligence
    ) -> None:
        """Cache market intelligence.

        Args:
            market_id: Market ID.
            intelligence: Market intelligence to cache.
        """
        with self._lock:
            # Evict old entries if at capacity
            if (
                len(self._intelligence) >= self.max_markets
                and market_id not in self._intelligence
            ):
                self._evict_oldest(self._intelligence)

            self._intelligence[market_id] = (intelligence, datetime.now(timezone.utc))

    def get_quality_score(self, market_id: str) -> Optional[MarketQualityScore]:
        """Get market quality score from cache.

        Args:
            market_id: Market ID.

        Returns:
            MarketQualityScore or None if not cached or expired.
        """
        with self._lock:
            if market_id not in self._quality_scores:
                return None

            score, cached_at = self._quality_scores[market_id]
            if self._is_expired(cached_at):
                del self._quality_scores[market_id]
                return None

            return score

    def set_quality_score(
        self, market_id: str, quality_score: MarketQualityScore
    ) -> None:
        """Cache market quality score.

        Args:
            market_id: Market ID.
            quality_score: Quality score to cache.
        """
        with self._lock:
            if (
                len(self._quality_scores) >= self.max_markets
                and market_id not in self._quality_scores
            ):
                self._evict_oldest(self._quality_scores)

            self._quality_scores[market_id] = (quality_score, datetime.now(timezone.utc))

    def get_opportunities(self, market_id: str) -> Optional[list[TradingOpportunity]]:
        """Get trading opportunities for a market from cache.

        Args:
            market_id: Market ID.

        Returns:
            List of opportunities or None if not cached or expired.
        """
        with self._lock:
            if market_id not in self._opportunities:
                return None

            opportunities, cached_at = self._opportunities[market_id]
            if self._is_expired(cached_at):
                del self._opportunities[market_id]
                return None

            return opportunities

    def set_opportunities(
        self, market_id: str, opportunities: list[TradingOpportunity]
    ) -> None:
        """Cache trading opportunities for a market.

        Args:
            market_id: Market ID.
            opportunities: List of opportunities to cache.
        """
        with self._lock:
            if (
                len(self._opportunities) >= self.max_markets
                and market_id not in self._opportunities
            ):
                self._evict_oldest(self._opportunities)

            self._opportunities[market_id] = (opportunities, datetime.now(timezone.utc))

    def get_market_ranking(self, criteria: str) -> Optional[list[str]]:
        """Get ranked market IDs by criteria from cache.

        Args:
            criteria: Ranking criteria (e.g., "quality", "liquidity", "volume").

        Returns:
            List of market IDs or None if not cached or expired.
        """
        with self._lock:
            if criteria not in self._market_rankings:
                return None

            ranking, cached_at = self._market_rankings[criteria]
            if self._is_expired(cached_at):
                del self._market_rankings[criteria]
                return None

            return ranking

    def set_market_ranking(self, criteria: str, market_ids: list[str]) -> None:
        """Cache market ranking by criteria.

        Args:
            criteria: Ranking criteria.
            market_ids: Ranked list of market IDs.
        """
        with self._lock:
            self._market_rankings[criteria] = (market_ids, datetime.now(timezone.utc))

    def invalidate_market(self, market_id: str) -> None:
        """Invalidate all cache entries for a market.

        Args:
            market_id: Market ID to invalidate.
        """
        with self._lock:
            self._intelligence.pop(market_id, None)
            self._quality_scores.pop(market_id, None)
            self._opportunities.pop(market_id, None)
            # Invalidate rankings as they may include this market
            self._market_rankings.clear()

    def clear(self) -> None:
        """Clear all cache entries."""
        with self._lock:
            self._intelligence.clear()
            self._quality_scores.clear()
            self._opportunities.clear()
            self._market_rankings.clear()
            logger.info("intelligence_cache_cleared")

    def get_stats(self) -> dict[str, Any]:
        """Get cache statistics.

        Returns:
            Dictionary with cache statistics.
        """
        with self._lock:
            return {
                "intelligence_entries": len(self._intelligence),
                "quality_score_entries": len(self._quality_scores),
                "opportunity_entries": len(self._opportunities),
                "ranking_entries": len(self._market_rankings),
                "ttl_seconds": self.ttl_seconds,
                "max_markets": self.max_markets,
            }

    def _is_expired(self, cached_at: datetime) -> bool:
        """Check if a cache entry is expired.

        Args:
            cached_at: When the entry was cached.

        Returns:
            True if expired, False otherwise.
        """
        return datetime.now(timezone.utc) - cached_at > timedelta(seconds=self.ttl_seconds)

    def _evict_oldest(self, cache_dict: dict[str, tuple[Any, datetime]]) -> None:
        """Evict oldest entry from cache.

        Args:
            cache_dict: Cache dictionary to evict from.
        """
        if not cache_dict:
            return

        # Find oldest entry
        oldest_key = min(cache_dict.items(), key=lambda x: x[1][1])[0]
        del cache_dict[oldest_key]
        logger.debug("cache_entry_evicted", key=oldest_key)


# Global cache instance
_cache: Optional[IntelligenceCache] = None


def get_intelligence_cache() -> IntelligenceCache:
    """Get or create global intelligence cache.

    Returns:
        Global IntelligenceCache instance.
    """
    global _cache
    if _cache is None:
        from polytrader.core.config import get_settings

        settings = get_settings()
        _cache = IntelligenceCache(
            ttl_seconds=settings.intelligence_cache_ttl_seconds,
            max_markets=settings.max_cached_markets,
        )
    return _cache
