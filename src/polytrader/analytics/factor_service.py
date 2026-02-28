"""
Factor Service - Provides easy access to factor analysis for trading flow.

This service wraps the FactorCalculator and provides caching, batch operations,
and async interfaces for integration into the trading loop.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.analytics.factors.factor_calculator import FactorCalculator, MarketFactors
from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


class FactorService:
    """
    Service for accessing factor analysis in the trading flow.
    
    Features:
    - Caching of factor scores
    - Batch calculation for multiple markets
    - Async/sync interfaces
    - Graceful degradation (returns None if calculation fails)
    """
    
    def __init__(
        self,
        database: Optional[Database] = None,
        enable_caching: bool = True,
        cache_ttl_minutes: int = 60,
        include_phase2_factors: bool = True,
    ):
        """Initialize factor service.
        
        Args:
            database: Database instance.
            enable_caching: Enable factor score caching.
            cache_ttl_minutes: Cache TTL in minutes.
            include_phase2_factors: Include Phase 2 factors (whale tracking, smart money).
        """
        self.database = database or get_database()
        self.enable_caching = enable_caching
        self.cache_ttl = timedelta(minutes=cache_ttl_minutes)
        self.include_phase2_factors = include_phase2_factors

        # In-memory cache with max size limit to prevent memory leak
        self._cache: dict[str, tuple[MarketFactors, datetime]] = {}
        self._cache_max_size = 5000  # Max entries before cleanup
        self._cache_cleanup_threshold = 4000  # Cleanup when exceeding max, keep this many

        logger.info(
            "factor_service_initialized",
            caching=enable_caching,
            cache_ttl_minutes=cache_ttl_minutes,
            phase2_factors=include_phase2_factors,
        )
    
    async def get_factors_async(
        self,
        market: Market,
        outcome_id: str,
        reference_date: Optional[datetime] = None,
    ) -> Optional[MarketFactors]:
        """Get factor scores for a market (async).
        
        Args:
            market: Market to analyze.
            outcome_id: Outcome ID.
            reference_date: Reference date (default: now).
        
        Returns:
            MarketFactors or None if calculation fails.
        """
        if reference_date is None:
            reference_date = datetime.now(timezone.utc)
        
        # Check cache
        if self.enable_caching:
            cache_key = f"{market.id}:{outcome_id}"
            if cache_key in self._cache:
                cached_factors, cached_time = self._cache[cache_key]
                if datetime.now(timezone.utc) - cached_time < self.cache_ttl:
                    logger.debug(
                        "factor_cache_hit",
                        market_id=market.id,
                        age_seconds=(datetime.now(timezone.utc) - cached_time).seconds,
                    )
                    return cached_factors
        
        # Calculate factors
        try:
            # CRITICAL FIX: Use async_session() instead of session() for async context
            async with self.database.async_session() as session:
                calculator = FactorCalculator(session)
                factors = await calculator.calculate_factors(
                    market=market,
                    outcome_id=outcome_id,
                    reference_date=reference_date,
                    include_phase2_factors=self.include_phase2_factors,
                )
                
                # Update cache
                if self.enable_caching:
                    cache_key = f"{market.id}:{outcome_id}"
                    self._cache[cache_key] = (factors, datetime.now(timezone.utc))
                    # Cleanup cache if too large
                    self._maybe_cleanup_cache()
                
                logger.debug(
                    "factors_calculated",
                    market_id=market.id,
                    smart_money=factors.smart_money_factor,
                    whale_activity=factors.whale_activity_factor,
                    quality=factors.quality_factor,
                )
                
                return factors
        
        except Exception as e:
            logger.warning(
                "factor_calculation_failed",
                market_id=market.id,
                error=str(e),
            )
            return None
    
    def get_factors_sync(
        self,
        market: Market,
        outcome_id: str,
        reference_date: Optional[datetime] = None,
    ) -> Optional[MarketFactors]:
        """Get factor scores for a market (sync).
        
        Args:
            market: Market to analyze.
            outcome_id: Outcome ID.
            reference_date: Reference date (default: now).
        
        Returns:
            MarketFactors or None if calculation fails.
        """
        # Run async method in event loop
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # If loop is already running, create task
                # This is for compatibility with existing sync code
                # TIMEOUT: Reduced to 2s - if factors aren't computed quickly,
                # use graceful degradation instead of blocking signal generation
                return asyncio.run_coroutine_threadsafe(
                    self.get_factors_async(market, outcome_id, reference_date),
                    loop,
                ).result(timeout=2.0)
            else:
                # Create new loop
                return loop.run_until_complete(
                    self.get_factors_async(market, outcome_id, reference_date)
                )
        except Exception as e:
            logger.warning(
                "factor_sync_calculation_failed",
                market_id=market.id,
                error=str(e),
            )
            return None
    
    async def get_factors_batch(
        self,
        markets: list[tuple[Market, str]],
        reference_date: Optional[datetime] = None,
    ) -> dict[str, MarketFactors]:
        """Get factor scores for multiple markets (async batch).
        
        Args:
            markets: List of (Market, outcome_id) tuples.
            reference_date: Reference date (default: now).
        
        Returns:
            Dictionary mapping market_id to MarketFactors.
        """
        # Create tasks for parallel execution
        tasks = []
        market_ids = []
        for market, outcome_id in markets:
            task = self.get_factors_async(market, outcome_id, reference_date)
            tasks.append(task)
            market_ids.append(market.id)

        # Run all tasks in parallel using asyncio.gather
        task_results = await asyncio.gather(*tasks, return_exceptions=True)

        # Map results back to market IDs
        results = {}
        for market_id, result in zip(market_ids, task_results):
            if isinstance(result, Exception):
                logger.warning(
                    "batch_factor_calculation_failed",
                    market_id=market_id,
                    error=str(result),
                )
            elif result:
                results[market_id] = result
        
        logger.info(
            "batch_factors_calculated",
            requested=len(markets),
            succeeded=len(results),
            failed=len(markets) - len(results),
        )
        
        return results
    
    def clear_cache(self):
        """Clear factor score cache."""
        self._cache.clear()
        logger.debug("factor_cache_cleared")

    def _maybe_cleanup_cache(self) -> None:
        """Cleanup cache if it exceeds max size.

        Removes expired entries first, then oldest entries if still over limit.
        """
        if len(self._cache) <= self._cache_max_size:
            return

        now = datetime.now(timezone.utc)

        # First, remove expired entries
        expired_keys = [
            key for key, (_, cached_time) in self._cache.items()
            if now - cached_time >= self.cache_ttl
        ]
        for key in expired_keys:
            del self._cache[key]

        # If still over threshold, remove oldest entries
        if len(self._cache) > self._cache_cleanup_threshold:
            # Sort by timestamp and keep only the newest entries
            sorted_entries = sorted(
                self._cache.items(),
                key=lambda x: x[1][1],  # Sort by cached_time
                reverse=True  # Newest first
            )
            self._cache = dict(sorted_entries[:self._cache_cleanup_threshold])
            logger.info(
                "factor_cache_cleaned",
                expired_removed=len(expired_keys),
                final_size=len(self._cache),
            )

    def get_cache_stats(self) -> dict:
        """Get cache statistics.
        
        Returns:
            Dictionary with cache stats.
        """
        now = datetime.now(timezone.utc)
        valid = sum(
            1 for _, (_, cached_time) in self._cache.items()
            if now - cached_time < self.cache_ttl
        )
        
        return {
            "total_entries": len(self._cache),
            "valid_entries": valid,
            "expired_entries": len(self._cache) - valid,
            "cache_ttl_minutes": self.cache_ttl.seconds // 60,
        }
