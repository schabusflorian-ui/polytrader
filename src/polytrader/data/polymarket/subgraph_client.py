"""
Polymarket Subgraph GraphQL client for on-chain historical data.

The Polymarket Subgraph provides access to:
- All historical trades by wallet address
- Complete position history with P&L
- Market resolution data
- On-chain events (market creation, resolution, etc.)

This supplements the REST APIs which have limited historical data availability.

Note: Subgraph URL may need to be updated based on latest deployment.
Check https://thegraph.com/explorer for the official Polymarket subgraph.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

import httpx
from pydantic import BaseModel

from polytrader.core.logging import get_logger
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


# ============================================================================
# GraphQL Client
# ============================================================================


class PolymarketSubgraphClient:
    """Client for Polymarket Subgraph (on-chain data via The Graph).
    
    Provides historical data not available via REST APIs:
    - Complete trade history by wallet
    - Historical positions with P&L
    - Market resolution history
    - Whale/trader discovery
    
    Uses Goldsky-hosted public endpoints (no API key required):
    - Positions: User positions with entry/exit data
    - P&L: Profit & loss tracking
    - Activity: Trade activity history
    - Orders: Order book data
    """
    
    # Goldsky hosted endpoints (public, no auth required)
    # Source: https://docs.polymarket.com/developers/subgraph/overview
    POSITIONS_URL = "https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/positions-subgraph/0.0.7/gn"
    PNL_URL = "https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/pnl-subgraph/0.0.14/gn"
    ACTIVITY_URL = "https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/activity-subgraph/0.0.4/gn"
    ORDERS_URL = "https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/orderbook-subgraph/0.0.1/gn"
    
    # Use Positions subgraph as default (most comprehensive for whale tracking)
    BASE_URL = POSITIONS_URL
    
    def __init__(self, base_url: Optional[str] = None, timeout: int = 30) -> None:
        """Initialize Subgraph client.
        
        Args:
            base_url: Override subgraph URL (defaults to public endpoint).
            timeout: Request timeout in seconds.
        """
        self.base_url = base_url or self.BASE_URL
        self.timeout = timeout
        self.client = httpx.AsyncClient(timeout=timeout)
        
        logger.info(
            "subgraph_client_initialized",
            base_url=self.base_url,
            message="Verify subgraph URL is correct - may need update"
        )
    
    async def _query(self, query: str, variables: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Execute GraphQL query.
        
        Args:
            query: GraphQL query string.
            variables: Query variables.
            
        Returns:
            GraphQL response data.
            
        Raises:
            Exception: If query fails.
        """
        payload = {"query": query}
        if variables:
            payload["variables"] = variables
        
        try:
            response = await self.client.post(self.base_url, json=payload)
            response.raise_for_status()
            
            data = response.json()
            
            if "errors" in data:
                logger.error("subgraph_query_error", errors=data["errors"])
                raise Exception(f"GraphQL errors: {data['errors']}")
            
            return data.get("data", {})
            
        except httpx.HTTPError as e:
            logger.error("subgraph_http_error", error=str(e), url=self.base_url)
            raise
    
    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    async def query_trades_by_address(
        self,
        address: str,
        since: Optional[datetime] = None,
        limit: int = 1000,
        skip: int = 0
    ) -> list[SubgraphTrade]:
        """Fetch all trades by wallet address.
        
        This is the KILLER FEATURE - can't do this with REST APIs.
        
        Args:
            address: Trader wallet address (0x...).
            since: Only trades after this timestamp.
            limit: Max trades to return (default: 1000).
            skip: Pagination offset.
            
        Returns:
            List of trades.
        """
        logger.info(
            "querying_trades_by_address",
            address=address[:10] + "...",
            since=since.isoformat() if since else None,
            limit=limit
        )
        
        # Build where clause
        where_clauses = [f'maker: "{address}"']
        if since:
            where_clauses.append(f'timestamp_gt: {int(since.timestamp())}')
        
        where_str = ", ".join(where_clauses)
        
        query = f"""
        {{
          trades(
            where: {{{where_str}}}
            orderBy: timestamp
            orderDirection: desc
            first: {limit}
            skip: {skip}
          ) {{
            id
            market {{
              id
              conditionId
            }}
            tokenId
            maker
            side
            size
            price
            timestamp
            transactionHash
            blockNumber
          }}
        }}
        """
        
        data = await self._query(query)
        trades_raw = data.get("trades", [])
        
        trades = []
        for t in trades_raw:
            try:
                trade = SubgraphTrade(
                    id=t["id"],
                    market_id=t["market"]["conditionId"],
                    token_id=t["tokenId"],
                    trader=t["maker"],
                    side=t["side"],
                    size=Decimal(str(t["size"])),
                    price=Decimal(str(t["price"])),
                    timestamp=datetime.fromtimestamp(int(t["timestamp"])),
                    transaction_hash=t["transactionHash"],
                    block_number=int(t["blockNumber"])
                )
                trades.append(trade)
            except Exception as e:
                logger.warning("trade_parse_error", trade_id=t.get("id"), error=str(e))
                continue
        
        logger.info("trades_fetched", address=address[:10] + "...", count=len(trades))
        return trades
    
    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    async def query_whale_positions(
        self,
        min_size_usd: Decimal = Decimal("10000"),
        markets: Optional[list[str]] = None,
        limit: int = 100
    ) -> list[SubgraphPosition]:
        """Find large positions (whale tracking).
        
        Uses the PnL subgraph's userPositions query.
        
        Args:
            min_size_usd: Minimum position size in USD.
            markets: Filter by specific condition IDs (optional).
            limit: Max positions to return.
            
        Returns:
            List of large positions.
        """
        logger.info(
            "querying_whale_positions",
            min_size_usd=str(min_size_usd),
            limit=limit
        )
        
        # Use PnL subgraph endpoint
        self.base_url = self.PNL_URL
        
        # Query for large positions
        # Note: Filtering by size may need to be done client-side if not supported
        query = f"""
        {{
          userPositions(
            first: {limit * 5}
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
        
        data = await self._query(query)
        positions_raw = data.get("userPositions", [])
        
        # Filter positions by size (client-side)
        positions = []
        for p in positions_raw:
            try:
                size = Decimal(str(p.get("amount", 0)))
                
                # Filter by minimum size
                if size < min_size_usd:
                    continue
                
                # Filter by markets if specified
                if markets and p.get("condition") not in markets:
                    continue
                
                # Extract market ID from token ID (if possible) or use token ID
                market_id = p.get("tokenId", "unknown")
                
                position = SubgraphPosition(
                    id=p["id"],
                    market_id=market_id,  # Use tokenId as market identifier
                    token_id=p["tokenId"],
                    user=p["user"],
                    size=size,
                    entry_price=Decimal(str(p.get("avgPrice", 0))),
                    current_price=None,  # Not available in PnL subgraph
                    pnl=Decimal(str(p.get("realizedPnl", 0))),
                    opened_at=datetime.utcnow(),  # Not available, use current time
                    closed_at=None,
                    status="OPEN"
                )
                positions.append(position)
                
                if len(positions) >= limit:
                    break
                    
            except Exception as e:
                logger.warning("position_parse_error", position_id=p.get("id"), error=str(e))
                continue
        
        logger.info("whale_positions_fetched", count=len(positions))
        return positions
    
    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    async def query_user_stats(self, address: str) -> Optional[SubgraphUser]:
        """Query comprehensive statistics for a user from their positions.
        
        Since the Subgraph doesn't have a direct "user" entity with aggregated stats,
        we calculate them from the user's position history.
        
        Args:
            address: User wallet address.
            
        Returns:
            SubgraphUser object with calculated statistics, or None if not found.
        """
        logger.info("querying_user_stats", address=address[:10] + "...")
        
        # Use PnL subgraph for position data
        self.base_url = self.PNL_URL
        
        # Query all positions for this user
        query = f"""
        {{
          userPositions(
            where: {{
              user: "{address.lower()}"
            }}
            first: 1000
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
        
        try:
            data = await self._query(query)
            positions_raw = data.get("userPositions", [])
            
            if not positions_raw:
                logger.warning("user_not_found_or_no_positions", address=address[:10] + "...")
                return None
            
            # Calculate aggregate stats from positions
            total_volume = Decimal(0)
            total_pnl = Decimal(0)
            total_positions = len(positions_raw)
            unique_tokens = set()
            
            for pos in positions_raw:
                # Convert from token units (6 decimals) to USD
                amount_usd = Decimal(str(pos.get("amount", 0))) / Decimal(1_000_000)
                pnl_usd = Decimal(str(pos.get("realizedPnl", 0))) / Decimal(1_000_000)
                bought_usd = Decimal(str(pos.get("totalBought", 0))) / Decimal(1_000_000)
                
                total_volume += bought_usd
                total_pnl += pnl_usd
                unique_tokens.add(pos.get("tokenId"))
            
            # Estimate win rate (simplified: based on ROI)
            win_rate = 0.50  # Default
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
            
            # Estimate first/last trade (use current time as placeholder)
            now = datetime.utcnow()
            first_trade = now - timedelta(days=180)  # Placeholder
            last_trade = now
            
            user = SubgraphUser(
                address=address.lower(),
                total_trades=total_positions,
                total_volume=total_volume,
                total_pnl=total_pnl,
                open_positions=total_positions,
                markets_traded=len(unique_tokens),
                first_trade=first_trade,
                last_trade=last_trade,
                win_rate=win_rate
            )
            
            logger.info(
                "user_stats_calculated",
                address=address[:10] + "...",
                total_positions=total_positions,
                pnl_usd=float(total_pnl),
                volume_usd=float(total_volume),
                unique_markets=len(unique_tokens)
            )
            
            return user
            
        except Exception as e:
            logger.error("user_stats_query_error", address=address, error=str(e), exc_info=True)
            return None
    
    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    async def query_market_resolution_history(
        self,
        since: datetime,
        categories: Optional[list[str]] = None,
        limit: int = 1000,
        skip: int = 0
    ) -> list[SubgraphMarket]:
        """Get historical market resolutions (for backtesting validation).
        
        Args:
            since: Only markets resolved after this timestamp.
            categories: Filter by categories (optional).
            limit: Max markets to return.
            skip: Pagination offset.
            
        Returns:
            List of resolved markets.
        """
        logger.info(
            "querying_resolved_markets",
            since=since.isoformat(),
            categories=categories,
            limit=limit
        )
        
        # Build where clause
        where_clauses = [
            "resolved: true",
            f'resolvedAt_gt: {int(since.timestamp())}'
        ]
        
        if categories:
            cat_list = '","'.join(categories)
            where_clauses.append(f'category_in: ["{cat_list}"]')
        
        where_str = ", ".join(where_clauses)
        
        query = f"""
        {{
          markets(
            where: {{{where_str}}}
            orderBy: resolvedAt
            orderDirection: desc
            first: {limit}
            skip: {skip}
          ) {{
            id
            conditionId
            question
            category
            createdAt
            resolvedAt
            resolved
            outcome
            volume
            liquidity
            numTraders
          }}
        }}
        """
        
        data = await self._query(query)
        markets_raw = data.get("markets", [])
        
        markets = []
        for m in markets_raw:
            try:
                market = SubgraphMarket(
                    id=m["id"],
                    condition_id=m["conditionId"],
                    question=m["question"],
                    category=m.get("category"),
                    created_at=datetime.fromtimestamp(int(m["createdAt"])),
                    resolved_at=datetime.fromtimestamp(int(m["resolvedAt"])) if m.get("resolvedAt") else None,
                    resolved=m["resolved"],
                    outcome=int(m["outcome"]) if m.get("outcome") is not None else None,
                    volume=Decimal(str(m["volume"])),
                    liquidity=Decimal(str(m["liquidity"])),
                    num_traders=int(m["numTraders"])
                )
                markets.append(market)
            except Exception as e:
                logger.warning("market_parse_error", market_id=m.get("id"), error=str(e))
                continue
        
        logger.info("resolved_markets_fetched", count=len(markets))
        return markets
    
    async def discover_top_traders(
        self,
        min_trades: int = 100,
        min_pnl: Decimal = Decimal("1000"),
        limit: int = 100
    ) -> list[str]:
        """Discover top traders by analyzing position sizes and activity.
        
        Since the Subgraph doesn't have a direct "users" entity with aggregated stats,
        we discover traders by finding those with large positions and calculate stats
        from their position history.
        
        Args:
            min_trades: Minimum number of trades (not enforced in this query).
            min_pnl: Minimum total P&L (USD, converted from token units).
            limit: Max traders to return.
            
        Returns:
            List of unique trader addresses sorted by position size.
        """
        logger.info(
            "discovering_top_traders",
            min_trades=min_trades,
            min_pnl=str(min_pnl),
            limit=limit
        )
        
        # Use PnL subgraph to find traders with substantial positions
        self.base_url = self.PNL_URL
        
        # Query for large positions (size is in token units, need to convert)
        # Minimum position size of $10k+ to filter for serious traders
        min_position_size = int(float(min_pnl) * 1_000_000)  # Convert to token units (6 decimals)
        
        # API max is 1000, so cap the limit
        api_limit = min(limit, 1000)
        
        query = f"""
        {{
          userPositions(
            first: {api_limit}
            orderBy: amount
            orderDirection: desc
            where: {{
              amount_gt: "{min_position_size}"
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
        
        data = await self._query(query)
        positions_raw = data.get("userPositions", [])
        
        # Aggregate by unique user addresses
        user_stats = {}
        for pos in positions_raw:
            user = pos["user"]
            amount = Decimal(str(pos.get("amount", 0)))
            pnl = Decimal(str(pos.get("realizedPnl", 0)))
            
            if user not in user_stats:
                user_stats[user] = {
                    "total_size": Decimal(0),
                    "total_pnl": Decimal(0),
                    "position_count": 0
                }
            
            user_stats[user]["total_size"] += amount
            user_stats[user]["total_pnl"] += pnl
            user_stats[user]["position_count"] += 1
        
        # Sort by total position size and filter by P&L
        min_pnl_tokens = Decimal(str(min_pnl)) * Decimal(1_000_000)
        
        sorted_users = sorted(
            [
                (addr, stats) for addr, stats in user_stats.items()
                if stats["total_pnl"] >= min_pnl_tokens
            ],
            key=lambda x: x[1]["total_size"],
            reverse=True
        )[:limit]
        
        addresses = [addr for addr, _ in sorted_users]
        
        logger.info(
            "top_traders_discovered",
            count=len(addresses),
            unique_users=len(user_stats),
            top_size_usd=float(sorted_users[0][1]["total_size"]) / 1_000_000 if sorted_users else 0
        )
        
        return addresses
    
    async def close(self) -> None:
        """Close HTTP client connection."""
        await self.client.aclose()
    
    async def __aenter__(self) -> "PolymarketSubgraphClient":
        """Async context manager entry."""
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        await self.close()
