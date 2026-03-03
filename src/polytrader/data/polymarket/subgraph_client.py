"""
Polymarket Subgraph GraphQL client for on-chain historical data.

The Polymarket Subgraph provides access to:
- All historical trades by wallet address
- Complete position history with P&L
- Market resolution data
- Open Interest data
- On-chain events (market creation, resolution, etc.)

Supports both Goldsky (public, no auth) and The Graph Network (API key required).

References:
- https://docs.polymarket.com/developers/subgraph/overview
- https://thegraph.com/docs/en/subgraphs/guides/polymarket/
"""

from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from functools import lru_cache
from typing import Any, Optional

import httpx
from pydantic import BaseModel, Field

from polytrader.core.circuit_breaker import CircuitBreaker, CircuitBreakerConfig, get_circuit_breaker
from polytrader.core.exceptions import DataError
from polytrader.core.logging import get_logger, sampled_error
from polytrader.core.retry import retry_api_call

logger = get_logger(__name__)


# ============================================================================
# Data Models
# ============================================================================


class SubgraphTrade(BaseModel):
    """Trade from Polymarket Subgraph."""
    
    id: str
    market_id: str
    token_id: str
    trader: str  # wallet address
    side: str  # "BUY" or "SELL"
    size: Decimal
    price: Decimal
    timestamp: datetime
    transaction_hash: str
    block_number: int


class SubgraphPosition(BaseModel):
    """Position from Polymarket Subgraph."""
    
    id: str
    market_id: str
    token_id: str
    user: str  # wallet address
    size: Decimal
    entry_price: Decimal
    current_price: Optional[Decimal] = None
    pnl: Optional[Decimal] = None
    opened_at: datetime
    closed_at: Optional[datetime] = None
    status: str  # "OPEN", "CLOSED", "RESOLVED"


class SubgraphMarket(BaseModel):
    """Market from Polymarket Subgraph."""
    
    id: str
    condition_id: str
    question: str
    category: Optional[str] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None
    resolved: bool
    outcome: Optional[int] = None
    volume: Decimal
    liquidity: Decimal
    num_traders: int


class SubgraphUser(BaseModel):
    """User statistics from Polymarket Subgraph."""
    
    address: str
    total_trades: int
    total_volume: Decimal
    total_pnl: Decimal
    open_positions: int
    markets_traded: int
    first_trade: datetime
    last_trade: datetime
    win_rate: Optional[float] = None


class OrderFilledEvent(BaseModel):
    """On-chain order filled event from orderbook subgraph.
    
    This is the key data for accurate backtest fill simulation.
    """
    
    id: str  # tx_hash + order_hash
    transaction_hash: str
    timestamp: datetime
    order_hash: str
    maker: str  # wallet address
    taker: str  # wallet address
    maker_asset_id: str  # token ID
    taker_asset_id: str  # token ID (USDC for buys, outcome token for sells)
    maker_amount_filled: Decimal  # in token units
    taker_amount_filled: Decimal  # in token units
    fee: Decimal  # in token units


class OrdersMatchedEvent(BaseModel):
    """On-chain orders matched event."""
    
    id: str  # transaction hash
    timestamp: datetime
    maker_asset_id: str
    taker_asset_id: str
    maker_amount_filled: Decimal
    taker_amount_filled: Decimal


class MarketOpenInterest(BaseModel):
    """Open interest for a market/condition."""
    
    condition_id: str
    amount: Decimal  # in token units (6 decimals for USDC)
    amount_usd: Decimal  # converted to USD


class GlobalOpenInterest(BaseModel):
    """Platform-wide open interest."""
    
    amount: Decimal
    amount_usd: Decimal


class UserPositionPnL(BaseModel):
    """User position with P&L data from PnL subgraph."""
    
    id: str  # user_address + token_id
    user: str
    token_id: str
    amount: Decimal  # current position size
    avg_price: Decimal  # average entry price
    realized_pnl: Decimal  # realized profit/loss
    total_bought: Decimal  # lifetime buy volume


class SubgraphProvider(str, Enum):
    """Subgraph data provider."""
    GOLDSKY = "goldsky"
    THE_GRAPH = "thegraph"


# ============================================================================
# GraphQL Client
# ============================================================================


class PolymarketSubgraphClient:
    """Client for Polymarket Subgraph (on-chain data via The Graph or Goldsky).
    
    Provides historical data not available via REST APIs:
    - Complete trade history by wallet
    - Historical positions with P&L
    - Market resolution history
    - Whale/trader discovery
    - Open Interest data
    - Order filled events for backtesting
    
    Supports two providers:
    1. Goldsky (public, no auth required) - default
    2. The Graph Network (API key required) - recommended for production
    """
    
    # Goldsky hosted endpoints (public, no auth required)
    GOLDSKY_POSITIONS_URL = "https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/positions-subgraph/0.0.7/gn"
    GOLDSKY_PNL_URL = "https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/pnl-subgraph/0.0.14/gn"
    GOLDSKY_ACTIVITY_URL = "https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/activity-subgraph/0.0.4/gn"
    GOLDSKY_ORDERS_URL = "https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/orderbook-subgraph/0.0.1/gn"
    GOLDSKY_OI_URL = "https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/oi-subgraph/0.0.6/gn"
    
    # The Graph Network subgraph IDs
    THEGRAPH_BASE_URL = "https://gateway.thegraph.com/api"
    THEGRAPH_ACTIVITY_ID = "Bx1W4S7kDVxs9gC3s2G6DS8kdNBJNVhMviCtin2DiBp"
    THEGRAPH_PNL_ID = "6c58N5U4MtQE2Y8njfVrrAfRykzfqajMGeTMEvMmskVz"
    THEGRAPH_OI_ID = "ELaW6RtkbmYNmMMU6hEPsghG9Ko3EXSmiRkH855M4qfF"
    THEGRAPH_MAIN_ID = "81Dm16JjuFSrqz813HysXoUPvzTwE7fsfPk2RTf66nyC"
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        provider: SubgraphProvider = SubgraphProvider.GOLDSKY,
        timeout: int = 30,
        max_retries: int = 3,
    ) -> None:
        """Initialize Subgraph client.

        Args:
            api_key: The Graph API key (required for TheGraph provider).
            provider: Which subgraph provider to use.
            timeout: Request timeout in seconds.
            max_retries: Max retries for failed queries.
        """
        self.api_key = api_key
        self.provider = provider
        self.timeout = timeout
        self.max_retries = max_retries

        # Configure connection pooling for better performance
        # Reuse connections to reduce TLS handshake overhead
        limits = httpx.Limits(
            max_connections=50,
            max_keepalive_connections=10,
            keepalive_expiry=60.0,
        )
        self.client = httpx.AsyncClient(timeout=timeout, limits=limits)

        # Query cache (simple in-memory)
        self._cache: dict[str, tuple[datetime, Any]] = {}
        self._cache_ttl = timedelta(seconds=60)

        # Per-endpoint circuit breakers to prevent one flaky subgraph
        # (e.g. OI) from cascading failures to all subgraph access
        self._circuit_breakers: dict[str, CircuitBreaker] = {}
        for sg_type in ["pnl", "orders", "oi", "positions", "activity"]:
            self._circuit_breakers[sg_type] = get_circuit_breaker(
                f"subgraph_{sg_type}",
                config=CircuitBreakerConfig(
                    failure_threshold=5,
                    timeout_seconds=120,
                    expected_exception=(httpx.HTTPError, DataError),
                ),
            )

        # If API key provided, use The Graph
        if api_key and provider == SubgraphProvider.GOLDSKY:
            self.provider = SubgraphProvider.THE_GRAPH
            logger.info("subgraph_provider_upgraded", reason="API key provided")

        logger.info(
            "subgraph_client_initialized",
            provider=self.provider.value,
            has_api_key=bool(api_key),
        )
    
    @classmethod
    def from_settings(cls) -> "PolymarketSubgraphClient":
        """Create client from application settings.
        
        Returns:
            Configured SubgraphClient instance.
        """
        from polytrader.core.config import get_settings
        
        settings = get_settings()
        
        provider = SubgraphProvider.THE_GRAPH if settings.subgraph_api_key else SubgraphProvider.GOLDSKY
        
        return cls(
            api_key=settings.subgraph_api_key or None,
            provider=provider,
            timeout=settings.subgraph_request_timeout_seconds,
            max_retries=settings.subgraph_max_retries,
        )
    
    def _get_endpoint(self, subgraph_type: str) -> str:
        """Get endpoint URL for subgraph type."""
        if self.provider == SubgraphProvider.THE_GRAPH and self.api_key:
            subgraph_ids = {
                "activity": self.THEGRAPH_ACTIVITY_ID,
                "pnl": self.THEGRAPH_PNL_ID,
                "oi": self.THEGRAPH_OI_ID,
                "main": self.THEGRAPH_MAIN_ID,
                "orders": self.THEGRAPH_ACTIVITY_ID,
                "positions": self.THEGRAPH_PNL_ID,
            }
            subgraph_id = subgraph_ids.get(subgraph_type, self.THEGRAPH_ACTIVITY_ID)
            return f"{self.THEGRAPH_BASE_URL}/{self.api_key}/subgraphs/id/{subgraph_id}"
        else:
            endpoints = {
                "activity": self.GOLDSKY_ACTIVITY_URL,
                "pnl": self.GOLDSKY_PNL_URL,
                "oi": self.GOLDSKY_OI_URL,
                "orders": self.GOLDSKY_ORDERS_URL,
                "positions": self.GOLDSKY_POSITIONS_URL,
                "main": self.GOLDSKY_ACTIVITY_URL,
            }
            return endpoints.get(subgraph_type, self.GOLDSKY_PNL_URL)
    
    def _get_cache_key(self, query: str, endpoint: str) -> str:
        """Generate cache key for query."""
        import hashlib
        return hashlib.md5(f"{endpoint}:{query}".encode()).hexdigest()
    
    def _get_from_cache(self, cache_key: str) -> Optional[Any]:
        """Get cached result if still valid."""
        if cache_key in self._cache:
            cached_at, data = self._cache[cache_key]
            if datetime.now(timezone.utc) - cached_at < self._cache_ttl:
                return data
            else:
                del self._cache[cache_key]
        return None
    
    def _set_cache(self, cache_key: str, data: Any) -> None:
        """Cache query result."""
        self._cache[cache_key] = (datetime.now(timezone.utc), data)
        if len(self._cache) > 1000:
            sorted_keys = sorted(self._cache.keys(), key=lambda k: self._cache[k][0])
            for key in sorted_keys[:100]:
                del self._cache[key]
    
    async def _query(
        self,
        query: str,
        subgraph_type: str = "pnl",
        variables: Optional[dict[str, Any]] = None,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        """Execute GraphQL query with circuit breaker protection."""
        endpoint = self._get_endpoint(subgraph_type)

        if use_cache:
            cache_key = self._get_cache_key(query + str(variables), endpoint)
            cached = self._get_from_cache(cache_key)
            if cached is not None:
                logger.debug("subgraph_cache_hit", subgraph=subgraph_type)
                return cached

        payload = {"query": query}
        if variables:
            payload["variables"] = variables

        async def _execute_query(_is_wal_retry: bool = False):
            """Inner async function to execute query with circuit breaker."""
            try:
                response = await self.client.post(endpoint, json=payload)
                response.raise_for_status()

                data = response.json()

                if "errors" in data:
                    error_msg = str(data["errors"])
                    # WAL conflicts are transient — retry once after short delay
                    # before counting against the circuit breaker
                    if "conflict with recovery" in error_msg and not _is_wal_retry:
                        await asyncio.sleep(0.2 + random.random() * 0.3)
                        return await _execute_query(_is_wal_retry=True)
                    sampled_error(logger, "subgraph_query_error", errors=data["errors"], subgraph=subgraph_type)
                    raise DataError(f"GraphQL errors: {data['errors']}")

                return data.get("data", {})

            except httpx.HTTPStatusError as e:
                # Check for 502/503/504 errors - these are retryable server errors
                if e.response.status_code in (502, 503, 504):
                    sampled_error(
                        logger, "subgraph_server_error",
                        status_code=e.response.status_code,
                        url=endpoint,
                        subgraph=subgraph_type,
                        error=str(e)[:200],  # Truncate to avoid log bloat
                    )
                    # Wrap in DataError to make it retryable
                    raise DataError(f"Subgraph server error {e.response.status_code}: {str(e)[:100]}") from e
                else:
                    logger.error("subgraph_http_error", error=str(e), url=endpoint, subgraph=subgraph_type)
                    raise

            except httpx.HTTPError as e:
                logger.error("subgraph_http_error", error=str(e), url=endpoint, subgraph=subgraph_type)
                # Wrap in DataError to make connection/timeout errors retryable
                raise DataError(f"Subgraph HTTP error: {str(e)[:100]}") from e

        try:
            # Use per-endpoint circuit breaker (OI failures won't block whale/orders)
            breaker = self._circuit_breakers.get(subgraph_type, self._circuit_breakers["pnl"])
            result = await breaker.call_async(_execute_query)

            if use_cache:
                self._set_cache(cache_key, result)

            return result

        except Exception as e:
            # If circuit is open and we have The Graph API key, try fallback
            if self.provider == SubgraphProvider.GOLDSKY and self.api_key:
                logger.warning(
                    "attempting_thegraph_fallback",
                    subgraph=subgraph_type,
                    reason=str(e)[:100],
                )
                # Temporarily switch to The Graph
                original_provider = self.provider
                try:
                    self.provider = SubgraphProvider.THE_GRAPH
                    endpoint = self._get_endpoint(subgraph_type)
                    payload = {"query": query}
                    if variables:
                        payload["variables"] = variables

                    response = await self.client.post(endpoint, json=payload)
                    response.raise_for_status()
                    data = response.json()

                    if "errors" in data:
                        raise DataError(f"GraphQL errors: {data['errors']}")

                    result = data.get("data", {})
                    logger.info(
                        "thegraph_fallback_success",
                        subgraph=subgraph_type,
                    )

                    if use_cache:
                        self._set_cache(cache_key, result)

                    return result
                except Exception as fallback_error:
                    logger.error(
                        "thegraph_fallback_failed",
                        subgraph=subgraph_type,
                        error=str(fallback_error)[:100],
                    )
                    # Restore original provider and re-raise original error
                    self.provider = original_provider
                    raise e from fallback_error
                finally:
                    # Always restore original provider
                    self.provider = original_provider

            # No fallback available or fallback failed, re-raise
            raise

    
    # ========================================================================
    # Trade Queries
    # ========================================================================
    
    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    async def query_trades_by_address(
        self,
        address: str,
        since: Optional[datetime] = None,
        limit: int = 1000,
        skip: int = 0
    ) -> list[SubgraphTrade]:
        """Fetch all trades by wallet address."""
        logger.info(
            "querying_trades_by_address",
            address=address[:10] + "...",
            since=since.isoformat() if since else None,
            limit=limit
        )
        
        where_clauses = [f"maker: \"{address.lower()}\""]
        if since:
            where_clauses.append(f"timestamp_gt: {int(since.timestamp())}")
        
        where_str = ", ".join(where_clauses)
        
        query = f"""
        {{
          orderFilledEvents(
            where: {{{where_str}}}
            orderBy: timestamp
            orderDirection: desc
            first: {limit}
            skip: {skip}
          ) {{
            id
            transactionHash
            timestamp
            orderHash
            maker
            taker
            makerAssetId
            takerAssetId
            makerAmountFilled
            takerAmountFilled
            fee
          }}
        }}
        """
        
        data = await self._query(query, subgraph_type="orders")
        events_raw = data.get("orderFilledEvents", [])
        
        trades = []
        for e in events_raw:
            try:
                maker_asset = e["makerAssetId"]
                taker_asset = e["takerAssetId"]
                is_sell = maker_asset != "0"
                
                maker_amount = Decimal(str(e["makerAmountFilled"])) / Decimal(1_000_000)
                taker_amount = Decimal(str(e["takerAmountFilled"])) / Decimal(1_000_000)
                
                if is_sell:
                    size = maker_amount
                    price = taker_amount / maker_amount if maker_amount > 0 else Decimal(0)
                else:
                    size = taker_amount
                    price = maker_amount / taker_amount if taker_amount > 0 else Decimal(0)
                
                trade = SubgraphTrade(
                    id=e["id"],
                    market_id=maker_asset if is_sell else taker_asset,
                    token_id=maker_asset if is_sell else taker_asset,
                    trader=e["maker"],
                    side="SELL" if is_sell else "BUY",
                    size=size,
                    price=price,
                    timestamp=datetime.fromtimestamp(int(e["timestamp"]), tz=timezone.utc),
                    transaction_hash=e["transactionHash"],
                    block_number=0
                )
                trades.append(trade)
            except Exception as ex:
                logger.warning("trade_parse_error", event_id=e.get("id"), error=str(ex))
                continue
        
        logger.info("trades_fetched", address=address[:10] + "...", count=len(trades))
        return trades
    
    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    async def query_order_filled_events(
        self,
        token_id: Optional[str] = None,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
        limit: int = 1000,
        skip: int = 0,
    ) -> list[OrderFilledEvent]:
        """Fetch order filled events for backtesting."""
        logger.info(
            "querying_order_filled_events",
            token_id=token_id[:10] + "..." if token_id else None,
            since=since.isoformat() if since else None,
            until=until.isoformat() if until else None,
            limit=limit
        )
        
        where_clauses = []
        if token_id:
            where_clauses.append(f"makerAssetId: \"{token_id}\"")
        if since:
            where_clauses.append(f"timestamp_gte: {int(since.timestamp())}")
        if until:
            where_clauses.append(f"timestamp_lte: {int(until.timestamp())}")
        
        where_str = ", ".join(where_clauses) if where_clauses else ""
        where_block = f"where: {{{where_str}}}" if where_str else ""
        
        query = f"""
        {{
          orderFilledEvents(
            {where_block}
            orderBy: timestamp
            orderDirection: asc
            first: {limit}
            skip: {skip}
          ) {{
            id
            transactionHash
            timestamp
            orderHash
            maker
            taker
            makerAssetId
            takerAssetId
            makerAmountFilled
            takerAmountFilled
            fee
          }}
        }}
        """
        
        data = await self._query(query, subgraph_type="orders")
        events_raw = data.get("orderFilledEvents", [])
        
        events = []
        for e in events_raw:
            try:
                event = OrderFilledEvent(
                    id=e["id"],
                    transaction_hash=e["transactionHash"],
                    timestamp=datetime.fromtimestamp(int(e["timestamp"]), tz=timezone.utc),
                    order_hash=e["orderHash"],
                    maker=e["maker"],
                    taker=e["taker"],
                    maker_asset_id=e["makerAssetId"],
                    taker_asset_id=e["takerAssetId"],
                    maker_amount_filled=Decimal(str(e["makerAmountFilled"])),
                    taker_amount_filled=Decimal(str(e["takerAmountFilled"])),
                    fee=Decimal(str(e.get("fee", 0))),
                )
                events.append(event)
            except Exception as ex:
                logger.warning("order_filled_parse_error", event_id=e.get("id"), error=str(ex))
                continue
        
        logger.info("order_filled_events_fetched", count=len(events))
        return events

    
    # ========================================================================
    # Position & P&L Queries
    # ========================================================================
    
    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    async def query_whale_positions(
        self,
        min_size_usd: Decimal = Decimal("10000"),
        status: str = "OPEN",
        limit: int = 100
    ) -> list[SubgraphPosition]:
        """Find large positions (whale tracking)."""
        logger.info("querying_whale_positions", min_size_usd=str(min_size_usd), limit=limit)
        
        min_size_tokens = int(float(min_size_usd) * 1_000_000)
        
        query = f"""
        {{
          userPositions(
            first: {limit}
            orderBy: amount
            orderDirection: desc
            where: {{
              amount_gt: "{min_size_tokens}"
            }}
          ) {{
            id
            user
            tokenId
            amount
            avgPrice
            realizedPnl
            totalBought
          }}
        }}
        """
        
        data = await self._query(query, subgraph_type="pnl")
        positions_raw = data.get("userPositions", [])
        
        positions = []
        for p in positions_raw:
            try:
                size_usd = Decimal(str(p.get("amount", 0))) / Decimal(1_000_000)
                avg_price = Decimal(str(p.get("avgPrice", 0))) / Decimal(1_000_000)
                pnl = Decimal(str(p.get("realizedPnl", 0))) / Decimal(1_000_000)
                
                position = SubgraphPosition(
                    id=p["id"],
                    market_id=p.get("tokenId", ""),
                    token_id=p.get("tokenId", ""),
                    user=p["user"],
                    size=size_usd,
                    entry_price=avg_price,
                    current_price=None,
                    pnl=pnl,
                    opened_at=datetime.now(timezone.utc),
                    closed_at=None,
                    status="OPEN" if size_usd > 0 else "CLOSED",
                )
                positions.append(position)
            except Exception as ex:
                logger.warning("position_parse_error", position_id=p.get("id"), error=str(ex))
                continue
        
        logger.info("whale_positions_fetched", count=len(positions))
        return positions
    
    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    async def query_user_positions(
        self,
        address: str,
        limit: int = 1000,
    ) -> list[UserPositionPnL]:
        """Get all positions for a user with P&L data."""
        logger.info("querying_user_positions", address=address[:10] + "...")
        
        query = f"""
        {{
          userPositions(
            where: {{
              user: "{address.lower()}"
            }}
            first: {limit}
            orderBy: amount
            orderDirection: desc
          ) {{
            id
            user
            tokenId
            amount
            avgPrice
            realizedPnl
            totalBought
          }}
        }}
        """
        
        data = await self._query(query, subgraph_type="pnl")
        positions_raw = data.get("userPositions", [])
        
        positions = []
        for p in positions_raw:
            try:
                position = UserPositionPnL(
                    id=p["id"],
                    user=p["user"],
                    token_id=p["tokenId"],
                    amount=Decimal(str(p.get("amount", 0))) / Decimal(1_000_000),
                    avg_price=Decimal(str(p.get("avgPrice", 0))) / Decimal(1_000_000),
                    realized_pnl=Decimal(str(p.get("realizedPnl", 0))) / Decimal(1_000_000),
                    total_bought=Decimal(str(p.get("totalBought", 0))) / Decimal(1_000_000),
                )
                positions.append(position)
            except Exception as ex:
                logger.warning("user_position_parse_error", error=str(ex))
                continue
        
        logger.info("user_positions_fetched", address=address[:10] + "...", count=len(positions))
        return positions
    
    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    async def query_user_stats(self, address: str) -> Optional[SubgraphUser]:
        """Get aggregated statistics for a user."""
        logger.info("querying_user_stats", address=address[:10] + "...")
        
        positions = await self.query_user_positions(address)
        
        if not positions:
            logger.warning("user_not_found_or_no_positions", address=address[:10] + "...")
            return None
        
        total_volume = sum(p.total_bought for p in positions)
        total_pnl = sum(p.realized_pnl for p in positions)
        open_positions = sum(1 for p in positions if p.amount > 0)
        unique_tokens = len(set(p.token_id for p in positions))
        
        win_rate = 0.50
        if total_volume > 0:
            roi = float(total_pnl / total_volume)
            if roi > 0.5:
                win_rate = 0.75
            elif roi > 0.2:
                win_rate = 0.65
            elif roi > 0:
                win_rate = 0.55
            else:
                win_rate = 0.45
        
        now = datetime.now(timezone.utc)
        
        user = SubgraphUser(
            address=address.lower(),
            total_trades=len(positions),
            total_volume=total_volume,
            total_pnl=total_pnl,
            open_positions=open_positions,
            markets_traded=unique_tokens,
            first_trade=now - timedelta(days=180),
            last_trade=now,
            win_rate=win_rate
        )
        
        logger.info(
            "user_stats_calculated",
            address=address[:10] + "...",
            total_positions=len(positions),
            pnl_usd=float(total_pnl),
            volume_usd=float(total_volume),
        )
        
        return user

    
    # ========================================================================
    # Open Interest Queries
    # ========================================================================
    
    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    async def query_market_open_interest(
        self,
        condition_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[MarketOpenInterest]:
        """Get open interest for markets."""
        logger.info(
            "querying_market_open_interest",
            condition_id=condition_id[:10] + "..." if condition_id else None,
            limit=limit
        )
        
        where_block = ""
        if condition_id:
            where_block = f"where: {{ id: \"{condition_id}\" }}"
        
        query = f"""
        {{
          marketOpenInterests(
            {where_block}
            first: {limit}
            orderBy: amount
            orderDirection: desc
          ) {{
            id
            amount
          }}
        }}
        """
        
        data = await self._query(query, subgraph_type="oi")
        oi_raw = data.get("marketOpenInterests", [])
        
        results = []
        for oi in oi_raw:
            try:
                amount_tokens = Decimal(str(oi.get("amount", 0)))
                amount_usd = amount_tokens / Decimal(1_000_000)
                
                result = MarketOpenInterest(
                    condition_id=oi["id"],
                    amount=amount_tokens,
                    amount_usd=amount_usd,
                )
                results.append(result)
            except Exception as ex:
                logger.warning("oi_parse_error", condition_id=oi.get("id"), error=str(ex))
                continue
        
        logger.info("market_oi_fetched", count=len(results))
        return results
    
    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    async def query_global_open_interest(self) -> Optional[GlobalOpenInterest]:
        """Get platform-wide open interest."""
        logger.info("querying_global_open_interest")
        
        query = """
        {
          globalOpenInterests(first: 1) {
            id
            amount
          }
        }
        """
        
        data = await self._query(query, subgraph_type="oi")
        oi_raw = data.get("globalOpenInterests", [])
        
        if not oi_raw:
            logger.warning("global_oi_not_found")
            return None
        
        oi = oi_raw[0]
        amount_tokens = Decimal(str(oi.get("amount", 0)))
        amount_usd = amount_tokens / Decimal(1_000_000)
        
        result = GlobalOpenInterest(
            amount=amount_tokens,
            amount_usd=amount_usd,
        )
        
        logger.info("global_oi_fetched", amount_usd=float(amount_usd))
        return result
    
    # ========================================================================
    # Discovery Queries
    # ========================================================================
    
    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    async def discover_top_traders(
        self,
        min_trades: int = 50,
        min_pnl: Decimal = Decimal("5000"),
        limit: int = 500
    ) -> list[str]:
        """Discover top traders by analyzing position sizes and P&L."""
        logger.info(
            "discovering_top_traders",
            min_trades=min_trades,
            min_pnl=str(min_pnl),
            limit=limit
        )
        
        min_pnl_tokens = int(float(min_pnl) * 1_000_000)
        
        query = f"""
        {{
          userPositions(
            first: 1000
            orderBy: realizedPnl
            orderDirection: desc
            where: {{
              realizedPnl_gt: "{min_pnl_tokens}"
            }}
          ) {{
            id
            user
            amount
            realizedPnl
            totalBought
          }}
        }}
        """
        
        data = await self._query(query, subgraph_type="pnl")
        positions_raw = data.get("userPositions", [])
        
        user_stats: dict[str, dict] = {}
        for pos in positions_raw:
            user = pos["user"]
            if user not in user_stats:
                user_stats[user] = {
                    "total_pnl": Decimal(0),
                    "total_volume": Decimal(0),
                    "position_count": 0
                }
            
            user_stats[user]["total_pnl"] += Decimal(str(pos.get("realizedPnl", 0)))
            user_stats[user]["total_volume"] += Decimal(str(pos.get("totalBought", 0)))
            user_stats[user]["position_count"] += 1
        
        sorted_users = sorted(
            [
                (addr, stats) for addr, stats in user_stats.items()
                if stats["position_count"] >= min_trades
            ],
            key=lambda x: x[1]["total_pnl"],
            reverse=True
        )[:limit]
        
        addresses = [addr for addr, _ in sorted_users]
        
        logger.info(
            "top_traders_discovered",
            count=len(addresses),
            unique_users=len(user_stats),
        )
        
        return addresses
    
    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    async def query_market_resolution_history(
        self,
        since: datetime,
        categories: Optional[list[str]] = None,
        limit: int = 1000,
        skip: int = 0
    ) -> list[SubgraphMarket]:
        """Get historical market resolutions."""
        logger.info("querying_resolved_markets", since=since.isoformat(), limit=limit)
        
        query = f"""
        {{
          redemptions(
            where: {{
              timestamp_gt: {int(since.timestamp())}
            }}
            orderBy: timestamp
            orderDirection: desc
            first: {limit}
            skip: {skip}
          ) {{
            id
            timestamp
            redeemer
            condition
            payout
          }}
        }}
        """
        
        data = await self._query(query, subgraph_type="activity")
        redemptions_raw = data.get("redemptions", [])
        
        conditions = {}
        for r in redemptions_raw:
            condition = r.get("condition")
            if condition and condition not in conditions:
                conditions[condition] = {
                    "resolved_at": datetime.fromtimestamp(int(r["timestamp"]), tz=timezone.utc),
                    "total_payout": Decimal(str(r.get("payout", 0))),
                }
        
        markets = []
        for condition_id, info in conditions.items():
            market = SubgraphMarket(
                id=condition_id,
                condition_id=condition_id,
                question="",
                category=None,
                created_at=info["resolved_at"] - timedelta(days=30),
                resolved_at=info["resolved_at"],
                resolved=True,
                outcome=None,
                volume=info["total_payout"],
                liquidity=Decimal(0),
                num_traders=0,
            )
            markets.append(market)
        
        logger.info("resolved_markets_fetched", count=len(markets))
        return markets
    
    # ========================================================================
    # Lifecycle
    # ========================================================================
    
    async def close(self) -> None:
        """Close HTTP client connection."""
        await self.client.aclose()
    
    async def __aenter__(self) -> "PolymarketSubgraphClient":
        """Async context manager entry."""
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        await self.close()


# ============================================================================
# Convenience Functions
# ============================================================================


def get_subgraph_client() -> PolymarketSubgraphClient:
    """Get a configured subgraph client from settings.
    
    Returns:
        PolymarketSubgraphClient instance.
    """
    return PolymarketSubgraphClient.from_settings()
