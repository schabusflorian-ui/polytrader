"""
Token ID to Market Information Resolver.

Maps Polymarket CLOB token IDs (asset IDs from on-chain events) to
human-readable market information including market name, category,
and current price.

Usage:
    resolver = TokenResolver(session)
    await resolver.initialize()  # Warm up cache
    
    info = await resolver.resolve(token_id="12345...")
    if info:
        print(f"Market: {info.market_question}")
        print(f"Outcome: {info.outcome_name}")
        print(f"Category: {info.category}")
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, Optional, List
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class TokenInfo:
    """Information about a token/outcome."""
    
    # Token identification
    token_id: str
    outcome_id: str
    market_id: str
    
    # Human-readable info
    market_question: str
    market_slug: Optional[str]
    outcome_name: str  # 'YES', 'NO', or multi-outcome name
    
    # Market metadata
    category: Optional[str]
    market_type: Optional[str]  # 'binary', 'multi'
    status: str  # 'open', 'closed', 'resolved'
    
    # Price info
    current_price: Decimal
    
    # Timing
    end_date: Optional[datetime]
    created_at: Optional[datetime]
    
    # Cache metadata
    resolved_at: datetime
    
    def is_yes_token(self) -> bool:
        """Check if this is a YES token."""
        return self.outcome_name.upper() == "YES"
    
    def is_no_token(self) -> bool:
        """Check if this is a NO token."""
        return self.outcome_name.upper() == "NO"
    
    def time_to_resolution(self) -> Optional[timedelta]:
        """Get time remaining until market end date."""
        if self.end_date:
            return self.end_date - datetime.now(timezone.utc)
        return None
    
    def short_description(self) -> str:
        """Get a short description for logging."""
        question = self.market_question[:50] + "..." if len(self.market_question) > 50 else self.market_question
        return f"{question} [{self.outcome_name}]"


class TokenResolver:
    """
    Resolves token IDs to market information.
    
    Uses a multi-level cache:
    1. In-memory LRU cache (fast)
    2. Database lookup (persistent)
    
    The resolver can handle:
    - CLOB token IDs (long numeric strings)
    - Outcome IDs
    - Market IDs (returns all outcomes)
    """
    
    def __init__(
        self,
        session: AsyncSession,
        cache_size: int = 10000,
        cache_ttl_seconds: int = 3600,
    ):
        """
        Initialize the token resolver.
        
        Args:
            session: Database session
            cache_size: Maximum cache entries
            cache_ttl_seconds: Cache TTL in seconds
        """
        self.session = session
        self.cache_size = cache_size
        self.cache_ttl = timedelta(seconds=cache_ttl_seconds)
        
        # In-memory cache: token_id -> (TokenInfo, timestamp)
        self._cache: Dict[str, tuple[TokenInfo, datetime]] = {}
        
        # Stats
        self.stats = {
            "cache_hits": 0,
            "cache_misses": 0,
            "db_lookups": 0,
            "not_found": 0,
        }
        
        self.logger = logger
    
    async def initialize(self, preload_active: bool = True) -> int:
        """
        Initialize the resolver, optionally preloading active markets.
        
        Args:
            preload_active: If True, preload all active market tokens
            
        Returns:
            Number of tokens preloaded
        """
        if preload_active:
            return await self._preload_active_tokens()
        return 0
    
    async def _preload_active_tokens(self) -> int:
        """Preload tokens from all active markets into cache."""
        query = text("""
            SELECT 
                o.clob_token_id as token_id,
                o.id as outcome_id,
                o.market_id,
                o.name as outcome_name,
                o.price as current_price,
                m.question as market_question,
                m.slug as market_slug,
                m.category,
                m.market_type,
                m.status,
                m.end_date,
                m.created_at
            FROM outcomes o
            JOIN markets m ON o.market_id = m.id
            WHERE o.clob_token_id IS NOT NULL
              AND m.status IN ('open', 'active')
            ORDER BY m.created_at DESC
            LIMIT :limit
        """)
        
        try:
            result = await self.session.execute(query, {"limit": self.cache_size})
            rows = result.fetchall()
            
            count = 0
            for row in rows:
                if row.token_id:
                    info = TokenInfo(
                        token_id=row.token_id,
                        outcome_id=row.outcome_id,
                        market_id=row.market_id,
                        market_question=row.market_question or "",
                        market_slug=row.market_slug,
                        outcome_name=row.outcome_name or "",
                        category=row.category,
                        market_type=row.market_type,
                        status=row.status or "unknown",
                        current_price=Decimal(str(row.current_price)) if row.current_price else Decimal("0"),
                        end_date=row.end_date,
                        created_at=row.created_at,
                        resolved_at=datetime.now(timezone.utc),
                    )
                    self._cache[row.token_id] = (info, datetime.now(timezone.utc))
                    count += 1
            
            self.logger.info(
                "token_resolver_preloaded",
                tokens_cached=count,
            )
            return count
            
        except Exception as e:
            self.logger.error("preload_tokens_failed", error=str(e))
            return 0
    
    async def resolve(self, token_id: str) -> Optional[TokenInfo]:
        """
        Resolve a token ID to market information.
        
        Args:
            token_id: CLOB token ID or outcome ID
            
        Returns:
            TokenInfo if found, None otherwise
        """
        if not token_id:
            return None
        
        # Normalize token ID (remove leading zeros, etc.)
        token_id = str(token_id).strip()
        
        # Check cache first
        cached = self._get_from_cache(token_id)
        if cached:
            self.stats["cache_hits"] += 1
            return cached
        
        self.stats["cache_misses"] += 1
        
        # Database lookup
        info = await self._lookup_from_db(token_id)
        
        if info:
            self._add_to_cache(token_id, info)
            return info
        
        self.stats["not_found"] += 1
        return None
    
    async def resolve_batch(self, token_ids: List[str]) -> Dict[str, TokenInfo]:
        """
        Resolve multiple token IDs efficiently.
        
        Args:
            token_ids: List of token IDs
            
        Returns:
            Dictionary mapping token_id -> TokenInfo
        """
        results = {}
        to_lookup = []
        
        # Check cache first
        for token_id in token_ids:
            if not token_id:
                continue
            cached = self._get_from_cache(token_id)
            if cached:
                results[token_id] = cached
                self.stats["cache_hits"] += 1
            else:
                to_lookup.append(token_id)
        
        if not to_lookup:
            return results
        
        self.stats["cache_misses"] += len(to_lookup)
        
        # Batch database lookup
        query = text("""
            SELECT 
                o.clob_token_id as token_id,
                o.id as outcome_id,
                o.market_id,
                o.name as outcome_name,
                o.price as current_price,
                m.question as market_question,
                m.slug as market_slug,
                m.category,
                m.market_type,
                m.status,
                m.end_date,
                m.created_at
            FROM outcomes o
            JOIN markets m ON o.market_id = m.id
            WHERE o.clob_token_id = ANY(:token_ids)
        """)
        
        try:
            self.stats["db_lookups"] += 1
            result = await self.session.execute(query, {"token_ids": to_lookup})
            
            for row in result.fetchall():
                if row.token_id:
                    info = TokenInfo(
                        token_id=row.token_id,
                        outcome_id=row.outcome_id,
                        market_id=row.market_id,
                        market_question=row.market_question or "",
                        market_slug=row.market_slug,
                        outcome_name=row.outcome_name or "",
                        category=row.category,
                        market_type=row.market_type,
                        status=row.status or "unknown",
                        current_price=Decimal(str(row.current_price)) if row.current_price else Decimal("0"),
                        end_date=row.end_date,
                        created_at=row.created_at,
                        resolved_at=datetime.now(timezone.utc),
                    )
                    results[row.token_id] = info
                    self._add_to_cache(row.token_id, info)
            
        except Exception as e:
            self.logger.error("batch_resolve_failed", error=str(e))
        
        # Track not found
        for token_id in to_lookup:
            if token_id not in results:
                self.stats["not_found"] += 1
        
        return results
    
    def _get_from_cache(self, token_id: str) -> Optional[TokenInfo]:
        """Get token info from cache if not expired."""
        if token_id in self._cache:
            info, timestamp = self._cache[token_id]
            if datetime.now(timezone.utc) - timestamp < self.cache_ttl:
                return info
            else:
                # Expired - remove
                del self._cache[token_id]
        return None
    
    def _add_to_cache(self, token_id: str, info: TokenInfo) -> None:
        """Add token info to cache, evicting if necessary."""
        # Simple LRU-like eviction
        if len(self._cache) >= self.cache_size:
            # Remove oldest entries
            sorted_items = sorted(
                self._cache.items(),
                key=lambda x: x[1][1]  # Sort by timestamp
            )
            for key, _ in sorted_items[:len(self._cache) // 4]:
                del self._cache[key]
        
        self._cache[token_id] = (info, datetime.now(timezone.utc))
    
    async def _lookup_from_db(self, token_id: str) -> Optional[TokenInfo]:
        """Look up token info from database."""
        query = text("""
            SELECT 
                o.clob_token_id as token_id,
                o.id as outcome_id,
                o.market_id,
                o.name as outcome_name,
                o.price as current_price,
                m.question as market_question,
                m.slug as market_slug,
                m.category,
                m.market_type,
                m.status,
                m.end_date,
                m.created_at
            FROM outcomes o
            JOIN markets m ON o.market_id = m.id
            WHERE o.clob_token_id = :token_id
               OR o.id = :token_id
            LIMIT 1
        """)
        
        try:
            self.stats["db_lookups"] += 1
            result = await self.session.execute(query, {"token_id": token_id})
            row = result.fetchone()
            
            if row:
                return TokenInfo(
                    token_id=row.token_id or token_id,
                    outcome_id=row.outcome_id,
                    market_id=row.market_id,
                    market_question=row.market_question or "",
                    market_slug=row.market_slug,
                    outcome_name=row.outcome_name or "",
                    category=row.category,
                    market_type=row.market_type,
                    status=row.status or "unknown",
                    current_price=Decimal(str(row.current_price)) if row.current_price else Decimal("0"),
                    end_date=row.end_date,
                    created_at=row.created_at,
                    resolved_at=datetime.now(timezone.utc),
                )
            
            return None
            
        except Exception as e:
            self.logger.error("db_lookup_failed", token_id=token_id[:20], error=str(e))
            return None
    
    def get_stats(self) -> Dict:
        """Get resolver statistics."""
        return {
            **self.stats,
            "cache_size": len(self._cache),
            "cache_hit_rate": (
                self.stats["cache_hits"] / max(self.stats["cache_hits"] + self.stats["cache_misses"], 1)
            ),
        }
    
    def clear_cache(self) -> None:
        """Clear the token cache."""
        self._cache.clear()
        self.logger.info("token_cache_cleared")


# Singleton instance for reuse
_resolver: Optional[TokenResolver] = None


async def get_token_resolver(session: AsyncSession) -> TokenResolver:
    """Get or create the global token resolver."""
    global _resolver
    if _resolver is None:
        _resolver = TokenResolver(session)
        await _resolver.initialize(preload_active=True)
    return _resolver
