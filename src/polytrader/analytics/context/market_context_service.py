"""
Market Context Service - Unified Service Layer for Market Context.

This is the main entry point for all market context operations:
- Get current context for a market
- Get historical context (for backtesting)
- Scheduled batch calculations
- Cache management

Features:
- Tiered calculation frequency (15min/60min/daily)
- Redis/In-memory caching via global cache infrastructure
- Database persistence for backtesting
- Integration with StrategyContext
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional, TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.core.cache import get_cache, Cache, RedisCache, is_redis_cache
from polytrader.analytics.context.models import (
    MarketContext,
    ContextCalculationTier,
)
from polytrader.analytics.context.context_calculator import ContextCalculator
from polytrader.analytics.context.context_storage import ContextStorage

if TYPE_CHECKING:
    from polytrader.data.storage import Database
    from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)

# Cache key prefix for market context
CACHE_KEY_PREFIX = "market_context:"


class MarketContextService:
    """
    Unified service for market context management.
    
    This service provides:
    1. Context retrieval (cached + database)
    2. Scheduled batch calculations
    3. Point-in-time queries for backtesting
    4. Cache management
    
    Usage:
        # Initialize
        service = MarketContextService(database)
        await service.initialize()
        
        # Get current context
        ctx = await service.get_context(market_id)
        
        # Get historical context (backtesting)
        ctx = await service.get_context_as_of(market_id, None, as_of_time)
        
        # Batch calculation (called by scheduler)
        await service.calculate_tier1_markets()
    """
    
    def __init__(
        self,
        database: "Database",
        cache_ttl_seconds: int = 300,
        tier1_market_count: int = 100,
    ):
        """
        Initialize MarketContextService.

        Uses the global cache infrastructure (Redis if configured, else in-memory).
        This enables shared caching across service instances when using Redis.

        Args:
            database: Database instance
            cache_ttl_seconds: Cache TTL in seconds (default 5 min)
            tier1_market_count: Number of top markets for tier 1
        """
        self.database = database
        self.tier1_market_count = tier1_market_count
        self.cache_ttl_seconds = cache_ttl_seconds

        # Components
        self.calculator = ContextCalculator(database)
        self.storage = ContextStorage(database)

        # Use global cache infrastructure (Redis if configured, else in-memory)
        self._cache: Cache = get_cache()

        # State
        self._initialized = False
        self._last_tier1_calculation: Optional[datetime] = None
        self._last_tier2_calculation: Optional[datetime] = None

        self.logger = logger
    
    def _make_cache_key(self, market_id: str, outcome_id: Optional[str] = None) -> str:
        """Generate cache key for market context.

        Args:
            market_id: Market ID
            outcome_id: Optional outcome ID

        Returns:
            Cache key with proper namespace prefix
        """
        return f"{CACHE_KEY_PREFIX}{market_id}:{outcome_id or 'market'}"

    async def initialize(self) -> None:
        """Initialize the service."""
        if self._initialized:
            return

        self._initialized = True
        self.logger.info(
            "market_context_service_initialized",
            cache_type="redis" if is_redis_cache() else "memory",
            cache_ttl_seconds=self.cache_ttl_seconds,
        )
    
    def is_initialized(self) -> bool:
        """Check if service is initialized."""
        return self._initialized
    
    # =========================================
    # Context Retrieval
    # =========================================
    
    async def get_context(
        self,
        market_id: str,
        outcome_id: Optional[str] = None,
        use_cache: bool = True,
    ) -> Optional[MarketContext]:
        """
        Get current context for a market.

        Lookup order:
        1. Cache (Redis if configured, else in-memory)
        2. Database (latest)

        Args:
            market_id: Market ID
            outcome_id: Optional outcome ID
            use_cache: Whether to use cache (default True)

        Returns:
            MarketContext or None
        """
        cache_key = self._make_cache_key(market_id, outcome_id)

        # Check cache first
        if use_cache:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached

        # Fetch from database
        ctx = await self.storage.get_latest(market_id, outcome_id)

        if ctx:
            # Update cache with TTL
            self._cache.set(cache_key, ctx, ttl=self.cache_ttl_seconds)

        return ctx
    
    async def get_context_as_of(
        self,
        market_id: str,
        outcome_id: Optional[str],
        as_of: datetime,
    ) -> Optional[MarketContext]:
        """
        Get context as it was at a specific point in time.
        
        For backtesting - does NOT use cache.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            as_of: Point in time
            
        Returns:
            MarketContext as of specified time, or None
        """
        return await self.storage.get_as_of(market_id, outcome_id, as_of)
    
    async def get_batch_context(
        self,
        market_ids: List[str],
        use_cache: bool = True,
    ) -> Dict[str, MarketContext]:
        """
        Get context for multiple markets efficiently.

        Uses batch cache operations when Redis is available for better performance.

        Args:
            market_ids: List of market IDs
            use_cache: Whether to use cache

        Returns:
            Dict of market_id -> MarketContext
        """
        result: Dict[str, MarketContext] = {}
        missing_ids: List[str] = []

        # Check cache first
        if use_cache:
            cache_keys = [self._make_cache_key(mid) for mid in market_ids]

            # Use batch operations if Redis
            if isinstance(self._cache, RedisCache):
                # Batch get from Redis
                cached_items = self._cache.get_many(cache_keys)
                for market_id, cache_key in zip(market_ids, cache_keys):
                    if cache_key in cached_items:
                        result[market_id] = cached_items[cache_key]
                    else:
                        missing_ids.append(market_id)
            else:
                # Individual gets for in-memory cache
                for market_id, cache_key in zip(market_ids, cache_keys):
                    cached = self._cache.get(cache_key)
                    if cached is not None:
                        result[market_id] = cached
                    else:
                        missing_ids.append(market_id)
        else:
            missing_ids = list(market_ids)

        # Fetch missing from database
        if missing_ids:
            db_contexts = await self.storage.get_batch_latest(missing_ids)

            # Update cache with fetched contexts
            if isinstance(self._cache, RedisCache) and db_contexts:
                # Batch set for Redis
                cache_items = {
                    self._make_cache_key(mid): ctx
                    for mid, ctx in db_contexts.items()
                }
                self._cache.set_many(cache_items, ttl=self.cache_ttl_seconds)
            else:
                # Individual sets for in-memory cache
                for market_id, ctx in db_contexts.items():
                    self._cache.set(
                        self._make_cache_key(market_id),
                        ctx,
                        ttl=self.cache_ttl_seconds,
                    )

            result.update(db_contexts)

        return result
    
    # =========================================
    # Context Calculation (Scheduled)
    # =========================================
    
    async def calculate_and_store(
        self,
        market: "Market",
        outcome_id: Optional[str] = None,
        tier: ContextCalculationTier = ContextCalculationTier.STANDARD,
    ) -> MarketContext:
        """
        Calculate and store context for a single market.

        Args:
            market: Market object
            outcome_id: Optional outcome ID
            tier: Calculation tier

        Returns:
            Calculated MarketContext
        """
        ctx = await self.calculator.calculate(market, outcome_id, tier=tier)

        # Store in database
        await self.storage.save_batch([ctx])

        # Update cache with TTL
        cache_key = self._make_cache_key(market.id, outcome_id)
        self._cache.set(cache_key, ctx, ttl=self.cache_ttl_seconds)

        return ctx
    
    async def calculate_tier1_markets(self) -> int:
        """
        Calculate context for top markets (Tier 1 - every 15 min).

        Returns:
            Number of markets processed
        """
        markets = await self._get_tier1_markets()

        if not markets:
            self.logger.warning("no_tier1_markets_found")
            return 0

        contexts = await self.calculator.calculate_batch(
            markets, tier=ContextCalculationTier.HIGH_FREQ
        )

        # Store all
        count = await self.storage.save_batch(contexts)

        # Update cache (batch if Redis, individual if memory)
        if isinstance(self._cache, RedisCache) and contexts:
            cache_items = {
                self._make_cache_key(ctx.market_id): ctx
                for ctx in contexts
            }
            self._cache.set_many(cache_items, ttl=self.cache_ttl_seconds)
        else:
            for ctx in contexts:
                cache_key = self._make_cache_key(ctx.market_id)
                self._cache.set(cache_key, ctx, ttl=self.cache_ttl_seconds)

        self._last_tier1_calculation = datetime.now(timezone.utc)

        self.logger.info(
            "tier1_context_calculated",
            markets_processed=len(contexts),
            records_saved=count,
        )

        return len(contexts)
    
    # Configuration for Tier2 processing
    TIER2_SOFT_TIMEOUT_SECONDS = 300.0  # 5 minute soft timeout
    TIER2_CHUNK_SIZE = 50  # Markets per chunk for incremental save

    async def calculate_tier2_markets(
        self,
        timeout_seconds: Optional[float] = None,
        chunk_size: Optional[int] = None,
    ) -> int:
        """
        Calculate context for active markets (Tier 2 - every 60 min).

        Features:
        - Priority-based processing (positions > activity > volume)
        - Incremental save after each chunk (no work lost on timeout)
        - Soft timeout with graceful exit (partial results preserved)
        - STANDARD tier for full calculations including exploitability

        Args:
            timeout_seconds: Soft timeout in seconds (default: 300s / 5 min)
            chunk_size: Markets per chunk for incremental save (default: 50)

        Returns:
            Number of markets successfully processed
        """
        timeout = timeout_seconds or self.TIER2_SOFT_TIMEOUT_SECONDS
        chunk_sz = chunk_size or self.TIER2_CHUNK_SIZE

        # Get all active markets ordered by trading priority
        # No limit - chunked processing with soft timeout handles large sets
        markets = await self._get_active_markets()

        if not markets:
            self.logger.warning("no_active_markets_found")
            return 0

        self.logger.info(
            "tier2_calculation_starting",
            total_markets=len(markets),
            chunk_size=chunk_sz,
            timeout_seconds=timeout,
        )

        start_time = datetime.now(timezone.utc)
        total_processed = 0
        total_saved = 0

        # Process in chunks with incremental save
        for i in range(0, len(markets), chunk_sz):
            chunk = markets[i:i + chunk_sz]
            chunk_num = i // chunk_sz + 1

            # Check time budget before processing chunk
            elapsed = (datetime.now(timezone.utc) - start_time).total_seconds()
            if elapsed > timeout:
                self.logger.warning(
                    "tier2_soft_timeout",
                    processed=total_processed,
                    remaining=len(markets) - total_processed,
                    elapsed_seconds=elapsed,
                    timeout_seconds=timeout,
                )
                break  # Exit gracefully, partial results already saved

            # Calculate context for this chunk
            contexts = await self.calculator.calculate_batch(
                chunk, tier=ContextCalculationTier.STANDARD
            )

            if contexts:
                # Save immediately - ensures no work is lost on timeout
                count = await self.storage.save_batch(contexts)
                total_processed += len(contexts)
                total_saved += count

                # Update cache (batch if Redis, individual if memory)
                if isinstance(self._cache, RedisCache):
                    cache_items = {
                        self._make_cache_key(ctx.market_id): ctx
                        for ctx in contexts
                    }
                    self._cache.set_many(cache_items, ttl=self.cache_ttl_seconds)
                else:
                    for ctx in contexts:
                        cache_key = self._make_cache_key(ctx.market_id)
                        self._cache.set(cache_key, ctx, ttl=self.cache_ttl_seconds)

                self.logger.debug(
                    "tier2_chunk_saved",
                    chunk=chunk_num,
                    markets_in_chunk=len(contexts),
                    total_processed=total_processed,
                    total_markets=len(markets),
                    elapsed_seconds=(datetime.now(timezone.utc) - start_time).total_seconds(),
                )

        self._last_tier2_calculation = datetime.now(timezone.utc)
        duration = (datetime.now(timezone.utc) - start_time).total_seconds()

        self.logger.info(
            "tier2_context_calculated",
            markets_processed=total_processed,
            records_saved=total_saved,
            total_markets=len(markets),
            duration_seconds=duration,
            markets_per_second=total_processed / duration if duration > 0 else 0,
        )

        return total_processed
    
    # =========================================
    # Discovery Methods
    # =========================================
    
    async def get_high_exploitability_markets(
        self,
        min_score: float = 50.0,
        limit: int = 100,
    ) -> List[MarketContext]:
        """
        Get markets with high exploitability scores.
        
        Args:
            min_score: Minimum exploitability score
            limit: Maximum results
            
        Returns:
            List of MarketContext sorted by exploitability
        """
        return await self.storage.get_high_exploitability(min_score, limit)
    
    async def get_active_cascades(
        self,
        limit: int = 50,
    ) -> List[MarketContext]:
        """
        Get markets with active information cascades.
        
        Args:
            limit: Maximum results
            
        Returns:
            List of MarketContext with active cascades
        """
        return await self.storage.get_active_cascades(limit)
    
    # =========================================
    # Cache Management
    # =========================================

    def invalidate_cache(self, market_id: str, outcome_id: Optional[str] = None) -> None:
        """Invalidate cache for a market."""
        cache_key = self._make_cache_key(market_id, outcome_id)
        self._cache.delete(cache_key)

    def clear_cache(self) -> None:
        """Clear entire cache.

        Note: For Redis, this clears ALL keys with the market_context: prefix.
        For in-memory, this clears the entire cache.
        """
        self._cache.clear()
        self.logger.info("context_cache_cleared")

    def get_cache_stats(self) -> Dict:
        """Get cache statistics."""
        if isinstance(self._cache, RedisCache):
            stats = self._cache.get_stats()
            return {
                "type": "redis",
                "healthy": stats.get("healthy", False),
                "used_memory": stats.get("used_memory", "unknown"),
                "keyspace_hits": stats.get("keyspace_hits", 0),
                "keyspace_misses": stats.get("keyspace_misses", 0),
                "ttl_seconds": self.cache_ttl_seconds,
            }
        else:
            # In-memory cache
            return {
                "type": "memory",
                "ttl_seconds": self.cache_ttl_seconds,
            }
    
    # =========================================
    # Maintenance
    # =========================================
    
    async def cleanup_old_records(self, retention_days: int = 90) -> int:
        """Clean up old context records."""
        count = await self.storage.cleanup_old_records(retention_days)
        self.logger.info("context_cleanup_completed", records_deleted=count)
        return count
    
    def get_status(self) -> Dict:
        """Get service status."""
        return {
            "initialized": self._initialized,
            "cache_type": "redis" if isinstance(self._cache, RedisCache) else "memory",
            "last_tier1_calculation": self._last_tier1_calculation.isoformat() if self._last_tier1_calculation else None,
            "last_tier2_calculation": self._last_tier2_calculation.isoformat() if self._last_tier2_calculation else None,
            "cache_stats": self.get_cache_stats(),
        }
    
    # =========================================
    # Private Methods
    # =========================================
    
    async def _get_tier1_markets(self) -> List["Market"]:
        """Get top markets by volume for tier 1 calculation."""
        from sqlalchemy import text
        
        async with self.database.async_session() as session:
            query = text("""
                SELECT m.*
                FROM markets m
                WHERE m.resolved_outcome_id IS NULL
                  AND m.id NOT LIKE '0x%'
                ORDER BY COALESCE(m.volume_24h, 0) DESC
                LIMIT :limit
            """)
            
            result = await session.execute(query, {"limit": self.tier1_market_count})
            rows = result.fetchall()
            
            # Convert to Market objects
            from polytrader.data.storage.models import MarketModel
            
            markets = []
            for row in rows:
                # Create market object from row
                market = self._row_to_market(row)
                if market:
                    markets.append(market)
            
            return markets
    
    async def _get_active_markets(self, limit: Optional[int] = None) -> List["Market"]:
        """Get active markets for Tier 2 calculation, ordered by trading priority.

        Priority scoring ensures the most important markets are processed first:
        1. Markets with open positions (highest priority - we NEED fresh context)
        2. Recent trading activity (last 4 hours indicates actionable markets)
        3. Volume as tiebreaker

        This way, if we hit the soft timeout, we've at least processed
        the markets that matter most.

        Uses LEFT JOINs instead of correlated subqueries for better performance
        on large datasets.

        Args:
            limit: Maximum number of markets to return (None = no limit).
        """
        from sqlalchemy import text

        async with self.database.async_session() as session:
            # Priority ordering: positions > recent activity > volume
            # Uses LEFT JOINs for efficiency (vs correlated subqueries)
            limit_clause = f"LIMIT {limit}" if limit else ""
            query = text(f"""
                WITH position_markets AS (
                    -- Markets with open positions (pre-aggregated)
                    SELECT DISTINCT market_id
                    FROM positions
                    WHERE quantity != 0
                ),
                recent_activity AS (
                    -- Trade counts in last 4 hours (pre-aggregated)
                    SELECT market_id, COUNT(*) as trade_count
                    FROM trades
                    WHERE timestamp >= NOW() - INTERVAL '4 hours'
                    GROUP BY market_id
                )
                SELECT m.*,
                    -- Priority score components:
                    -- 1. Markets with open positions get +1000 priority
                    CASE WHEN pm.market_id IS NOT NULL THEN 1000 ELSE 0 END +
                    -- 2. Recent trading activity * 10
                    COALESCE(ra.trade_count, 0) * 10 +
                    -- 3. Volume as baseline priority (normalized to 0-100 range)
                    LEAST(COALESCE(m.volume_24h, 0) / 10000.0, 100)
                    AS priority_score
                FROM markets m
                LEFT JOIN position_markets pm ON m.id = pm.market_id
                LEFT JOIN recent_activity ra ON m.id = ra.market_id
                WHERE m.resolved_outcome_id IS NULL
                  AND m.id NOT LIKE '0x%'
                ORDER BY priority_score DESC, COALESCE(m.volume_24h, 0) DESC
                {limit_clause}
            """)

            result = await session.execute(query)
            rows = result.fetchall()

            markets = []
            for row in rows:
                market = self._row_to_market(row)
                if market:
                    markets.append(market)

            return markets
    
    def _row_to_market(self, row) -> Optional["Market"]:
        """Convert database row to Market object."""
        try:
            from polytrader.core.models_polymarket import Market, Outcome
            
            # Handle different row types
            if hasattr(row, "_mapping"):
                data = dict(row._mapping)
            else:
                data = dict(row)
            
            # Create minimal Market object
            market = Market(
                id=data["id"],
                question=data.get("question", ""),
                description=data.get("description", ""),
                category=data.get("category"),
                volume_24h=data.get("volume_24h"),
                liquidity=data.get("liquidity"),
                close_time=data.get("close_time") or data.get("closed_at"),
                outcomes=[],  # Will be populated if needed
            )
            
            return market
        except Exception as e:
            self.logger.warning("market_conversion_failed", error=str(e))
            return None


def create_market_context_service(
    database: "Database",
    cache_ttl_seconds: int = 300,
    tier1_market_count: int = 100,
) -> MarketContextService:
    """
    Factory function to create MarketContextService.

    The service automatically uses Redis caching if CACHE_TYPE=redis is configured,
    otherwise falls back to in-memory caching.

    Args:
        database: Database instance
        cache_ttl_seconds: Cache TTL
        tier1_market_count: Number of top markets

    Returns:
        Configured MarketContextService
    """
    return MarketContextService(
        database=database,
        cache_ttl_seconds=cache_ttl_seconds,
        tier1_market_count=tier1_market_count,
    )
