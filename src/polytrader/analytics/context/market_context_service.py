"""
Market Context Service - Unified Service Layer for Market Context.

This is the main entry point for all market context operations:
- Get current context for a market
- Get historical context (for backtesting)
- Scheduled batch calculations
- Cache management

Features:
- Tiered calculation frequency (15min/60min/daily)
- In-memory caching with TTL
- Database persistence for backtesting
- Integration with StrategyContext
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timedelta
from typing import Dict, List, Optional, TYPE_CHECKING

from polytrader.core.logging import get_logger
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


class LRUCache:
    """Simple LRU cache with TTL support."""
    
    def __init__(self, max_size: int = 1000, ttl_seconds: int = 300):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self._cache: OrderedDict[str, tuple[MarketContext, datetime]] = OrderedDict()
    
    def get(self, key: str) -> Optional[MarketContext]:
        """Get item from cache if not expired."""
        if key not in self._cache:
            return None
        
        ctx, timestamp = self._cache[key]
        if (datetime.utcnow() - timestamp).total_seconds() > self.ttl_seconds:
            del self._cache[key]
            return None
        
        # Move to end (most recently used)
        self._cache.move_to_end(key)
        return ctx
    
    def set(self, key: str, ctx: MarketContext) -> None:
        """Add item to cache."""
        if key in self._cache:
            del self._cache[key]
        
        self._cache[key] = (ctx, datetime.utcnow())
        
        # Evict oldest if over capacity
        while len(self._cache) > self.max_size:
            self._cache.popitem(last=False)
    
    def invalidate(self, key: str) -> None:
        """Remove item from cache."""
        self._cache.pop(key, None)
    
    def clear(self) -> None:
        """Clear entire cache."""
        self._cache.clear()
    
    def size(self) -> int:
        """Get cache size."""
        return len(self._cache)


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
        cache_max_size: int = 1000,
        cache_ttl_seconds: int = 300,
        tier1_market_count: int = 100,
    ):
        """
        Initialize MarketContextService.
        
        Args:
            database: Database instance
            cache_max_size: Maximum cache entries
            cache_ttl_seconds: Cache TTL in seconds (default 5 min)
            tier1_market_count: Number of top markets for tier 1
        """
        self.database = database
        self.tier1_market_count = tier1_market_count
        
        # Components
        self.calculator = ContextCalculator(database)
        self.storage = ContextStorage(database)
        self.cache = LRUCache(max_size=cache_max_size, ttl_seconds=cache_ttl_seconds)
        
        # State
        self._initialized = False
        self._last_tier1_calculation: Optional[datetime] = None
        self._last_tier2_calculation: Optional[datetime] = None
        
        self.logger = logger
    
    async def initialize(self) -> None:
        """Initialize the service."""
        if self._initialized:
            return
        
        self._initialized = True
        self.logger.info(
            "market_context_service_initialized",
            cache_max_size=self.cache.max_size,
            cache_ttl_seconds=self.cache.ttl_seconds,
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
        1. In-memory cache
        2. Database (latest)
        
        Args:
            market_id: Market ID
            outcome_id: Optional outcome ID
            use_cache: Whether to use cache (default True)
            
        Returns:
            MarketContext or None
        """
        cache_key = f"{market_id}:{outcome_id or 'market'}"
        
        # Check cache first
        if use_cache:
            cached = self.cache.get(cache_key)
            if cached:
                return cached
        
        # Fetch from database
        ctx = await self.storage.get_latest(market_id, outcome_id)
        
        if ctx:
            # Update cache
            self.cache.set(cache_key, ctx)
        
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
        
        Args:
            market_ids: List of market IDs
            use_cache: Whether to use cache
            
        Returns:
            Dict of market_id -> MarketContext
        """
        result = {}
        missing_ids = []
        
        # Check cache first
        if use_cache:
            for market_id in market_ids:
                cache_key = f"{market_id}:market"
                cached = self.cache.get(cache_key)
                if cached:
                    result[market_id] = cached
                else:
                    missing_ids.append(market_id)
        else:
            missing_ids = market_ids
        
        # Fetch missing from database
        if missing_ids:
            db_contexts = await self.storage.get_batch_latest(missing_ids)
            
            for market_id, ctx in db_contexts.items():
                result[market_id] = ctx
                # Update cache
                self.cache.set(f"{market_id}:market", ctx)
        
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
        
        # Update cache
        cache_key = f"{market.id}:{outcome_id or 'market'}"
        self.cache.set(cache_key, ctx)
        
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
        
        # Update cache
        for ctx in contexts:
            cache_key = f"{ctx.market_id}:market"
            self.cache.set(cache_key, ctx)
        
        self._last_tier1_calculation = datetime.utcnow()
        
        self.logger.info(
            "tier1_context_calculated",
            markets_processed=len(contexts),
            records_saved=count,
        )
        
        return len(contexts)
    
    async def calculate_tier2_markets(self) -> int:
        """
        Calculate context for all active markets (Tier 2 - every 60 min).
        
        Returns:
            Number of markets processed
        """
        markets = await self._get_active_markets()
        
        if not markets:
            self.logger.warning("no_active_markets_found")
            return 0
        
        contexts = await self.calculator.calculate_batch(
            markets, tier=ContextCalculationTier.STANDARD
        )
        
        # Store all
        count = await self.storage.save_batch(contexts)
        
        # Update cache
        for ctx in contexts:
            cache_key = f"{ctx.market_id}:market"
            self.cache.set(cache_key, ctx)
        
        self._last_tier2_calculation = datetime.utcnow()
        
        self.logger.info(
            "tier2_context_calculated",
            markets_processed=len(contexts),
            records_saved=count,
        )
        
        return len(contexts)
    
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
        cache_key = f"{market_id}:{outcome_id or 'market'}"
        self.cache.invalidate(cache_key)
    
    def clear_cache(self) -> None:
        """Clear entire cache."""
        self.cache.clear()
        self.logger.info("context_cache_cleared")
    
    def get_cache_stats(self) -> Dict:
        """Get cache statistics."""
        return {
            "size": self.cache.size(),
            "max_size": self.cache.max_size,
            "ttl_seconds": self.cache.ttl_seconds,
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
                WHERE m.closed_at IS NULL
                  AND m.resolved_at IS NULL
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
    
    async def _get_active_markets(self) -> List["Market"]:
        """Get all active markets for tier 2 calculation."""
        from sqlalchemy import text
        
        async with self.database.async_session() as session:
            query = text("""
                SELECT m.*
                FROM markets m
                WHERE m.closed_at IS NULL
                  AND m.resolved_at IS NULL
                ORDER BY COALESCE(m.volume_24h, 0) DESC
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
