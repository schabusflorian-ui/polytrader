#!/usr/bin/env python3
"""
Backfill Trader Positions for Insider Pattern Analysis.

This script populates trader data by:
1. Discovering active traders from the Polymarket Data-API
2. Fetching their positions and trade history
3. Cross-referencing with resolved market outcomes
4. Building trader profiles for insider pattern detection

Note: The Polymarket subgraph deployment IDs are outdated, and the Data-API
/trades endpoint doesn't include wallet addresses. This script uses the
alternative approach of fetching positions by known wallet addresses.

Usage:
    # Discover and profile top traders
    python scripts/analysis/backfill_wallet_trades_from_subgraph.py
    
    # Process a specific number of wallets
    python scripts/analysis/backfill_wallet_trades_from_subgraph.py --limit 100
    
    # Dry run (don't insert, just show stats)
    python scripts/analysis/backfill_wallet_trades_from_subgraph.py --dry-run
"""

import argparse
import asyncio
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import List, Dict, Optional, Any

import httpx

sys.path.insert(0, str(Path(__file__).parents[2]))

from sqlalchemy import text
from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.config import get_settings
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


class SubgraphTradesFetcher:
    """Fetch trades from Polymarket Activity Subgraph."""
    
    def __init__(self):
        self.config = get_settings()
        self.base_url = self.config.subgraph_base_url
        self.api_key = self.config.subgraph_api_key
        self.activity_subgraph_id = self.config.subgraph_activity_id
        
        # Build full URL
        if self.api_key:
            self.url = f"{self.base_url}/{self.api_key}/subgraphs/id/{self.activity_subgraph_id}"
        else:
            # Fallback to direct subgraph endpoint (may have rate limits)
            self.url = f"https://api.thegraph.com/subgraphs/id/{self.activity_subgraph_id}"
        
        self.client = httpx.AsyncClient(timeout=30.0)
        
        logger.info(
            "subgraph_fetcher_initialized",
            url=self.url[:50] + "...",
            has_api_key=bool(self.api_key)
        )
    
    async def fetch_trades_for_market(
        self,
        condition_id: str,
        limit: int = 1000
    ) -> List[Dict]:
        """
        Fetch trades for a specific market from the Activity subgraph.
        
        The Activity subgraph stores trades with:
        - maker: address of the maker
        - taker: address of the taker
        - conditionId: the market condition
        - outcomeIndex: which outcome (0 or 1)
        - price: trade price
        - size: trade size in shares
        - timestamp: unix timestamp
        
        Args:
            condition_id: The market's condition ID
            limit: Maximum trades to fetch
            
        Returns:
            List of trade dictionaries
        """
        # GraphQL query for trades
        query = """
        query GetMarketTrades($conditionId: String!, $first: Int!, $skip: Int!) {
            trades(
                where: { conditionId: $conditionId }
                first: $first
                skip: $skip
                orderBy: timestamp
                orderDirection: desc
            ) {
                id
                maker
                taker
                conditionId
                outcomeIndex
                price
                size
                timestamp
                transactionHash
            }
        }
        """
        
        all_trades = []
        skip = 0
        page_size = min(limit, 1000)  # Subgraph limit is usually 1000
        
        while len(all_trades) < limit:
            try:
                response = await self.client.post(
                    self.url,
                    json={
                        "query": query,
                        "variables": {
                            "conditionId": condition_id,
                            "first": page_size,
                            "skip": skip
                        }
                    }
                )
                
                if response.status_code != 200:
                    logger.warning(
                        "subgraph_request_failed",
                        status=response.status_code,
                        condition_id=condition_id[:16]
                    )
                    break
                
                data = response.json()
                
                if "errors" in data:
                    logger.warning(
                        "subgraph_query_error",
                        errors=data["errors"][:100],
                        condition_id=condition_id[:16]
                    )
                    break
                
                trades = data.get("data", {}).get("trades", [])
                
                if not trades:
                    break  # No more trades
                
                all_trades.extend(trades)
                skip += len(trades)
                
                if len(trades) < page_size:
                    break  # Last page
                
            except Exception as e:
                logger.error(
                    "subgraph_fetch_error",
                    error=str(e),
                    condition_id=condition_id[:16]
                )
                break
        
        return all_trades[:limit]
    
    async def fetch_user_trades(
        self,
        user_address: str,
        limit: int = 1000
    ) -> List[Dict]:
        """
        Fetch all trades for a specific user.
        
        Args:
            user_address: The wallet address
            limit: Maximum trades to fetch
            
        Returns:
            List of trade dictionaries
        """
        query = """
        query GetUserTrades($user: String!, $first: Int!, $skip: Int!) {
            trades(
                where: { or: [{ maker: $user }, { taker: $user }] }
                first: $first
                skip: $skip
                orderBy: timestamp
                orderDirection: desc
            ) {
                id
                maker
                taker
                conditionId
                outcomeIndex
                price
                size
                timestamp
                transactionHash
            }
        }
        """
        
        all_trades = []
        skip = 0
        page_size = min(limit, 1000)
        
        while len(all_trades) < limit:
            try:
                response = await self.client.post(
                    self.url,
                    json={
                        "query": query,
                        "variables": {
                            "user": user_address.lower(),
                            "first": page_size,
                            "skip": skip
                        }
                    }
                )
                
                if response.status_code != 200:
                    break
                
                data = response.json()
                
                if "errors" in data:
                    break
                
                trades = data.get("data", {}).get("trades", [])
                
                if not trades:
                    break
                
                all_trades.extend(trades)
                skip += len(trades)
                
                if len(trades) < page_size:
                    break
                
            except Exception as e:
                logger.error("user_trades_fetch_error", error=str(e))
                break
        
        return all_trades[:limit]
    
    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()


class WalletTradesBackfiller:
    """Backfill wallet_trades table from subgraph data."""
    
    def __init__(self, dry_run: bool = False):
        self.db = get_database()
        self.fetcher = SubgraphTradesFetcher()
        self.dry_run = dry_run
        
        # Stats
        self.markets_processed = 0
        self.trades_inserted = 0
        self.errors = 0
    
    async def get_resolved_markets_with_ohlcv(self, limit: int = 1000) -> List[Dict]:
        """
        Get resolved markets that have OHLCV data.
        
        These markets are the best candidates for insider analysis because:
        1. They have known outcomes (we know who won)
        2. They have price history (we can analyze entry timing)
        """
        with self.db.session() as session:
            # First get resolved markets with OHLCV data
            result = session.execute(text("""
                SELECT DISTINCT
                    m.id as market_id,
                    m.question,
                    m.category,
                    m.condition_id,
                    m.end_date,
                    m.status,
                    COUNT(ob.id) as bar_count
                FROM markets m
                JOIN ohlcv_bars ob ON m.id = ob.market_id
                WHERE m.status = 'resolved'
                GROUP BY m.id, m.question, m.category, m.condition_id, m.end_date, m.status
                HAVING COUNT(ob.id) >= 10
                ORDER BY COUNT(ob.id) DESC
                LIMIT :limit
            """), {"limit": limit})
            
            markets = []
            for row in result:
                # Get the clob_token_ids from outcomes table
                outcomes_result = session.execute(text("""
                    SELECT clob_token_id FROM outcomes
                    WHERE market_id = :market_id AND clob_token_id IS NOT NULL
                """), {"market_id": row.market_id})
                
                clob_token_ids = [r.clob_token_id for r in outcomes_result if r.clob_token_id]
                
                markets.append({
                    "market_id": row.market_id,
                    "question": row.question[:100] if row.question else "",
                    "category": row.category,
                    "condition_id": row.condition_id,
                    "clob_token_ids": clob_token_ids,
                    "end_date": row.end_date,
                    "bar_count": row.bar_count
                })
            
            return markets
    
    async def backfill_market(self, market: Dict) -> int:
        """
        Backfill trades for a single market.
        
        Args:
            market: Market dictionary with clob_token_ids
            
        Returns:
            Number of trades inserted
        """
        inserted = 0
        
        # Use clob_token_ids for subgraph queries, or fall back to condition_id
        token_ids = market.get("clob_token_ids", [])
        if not token_ids and market.get("condition_id"):
            token_ids = [market["condition_id"]]
        
        for condition_id in token_ids:
            try:
                # Fetch trades from subgraph
                trades = await self.fetcher.fetch_trades_for_market(
                    condition_id=condition_id,
                    limit=5000  # Get up to 5000 trades per market
                )
                
                if not trades:
                    continue
                
                logger.info(
                    "fetched_trades",
                    market_id=market["market_id"][:16],
                    condition_id=condition_id[:16],
                    trade_count=len(trades)
                )
                
                # Insert trades
                for trade in trades:
                    if await self._insert_trade(trade, market):
                        inserted += 1
                
            except Exception as e:
                logger.error(
                    "market_backfill_error",
                    market_id=market["market_id"][:16],
                    error=str(e)
                )
                self.errors += 1
        
        return inserted
    
    async def _insert_trade(self, trade: Dict, market: Dict) -> bool:
        """
        Insert a single trade into wallet_trades.
        
        Args:
            trade: Trade data from subgraph
            market: Market metadata
            
        Returns:
            True if inserted, False if skipped/error
        """
        if self.dry_run:
            return True
        
        try:
            # Determine trader address and side
            # In Polymarket, taker is usually the initiator
            trader_address = trade.get("taker") or trade.get("maker")
            
            if not trader_address:
                return False
            
            # Calculate trade value
            price = float(trade.get("price", 0))
            size = float(trade.get("size", 0))
            
            # Size is in shares, need to convert to USD
            # Value = size * price (approximately, as shares settle to $1)
            size_usd = size * price
            
            # Determine side (buy vs sell for the taker)
            # If price > 0.5, buying YES; if < 0.5, buying NO
            side = "buy" if price > 0 else "sell"
            
            timestamp = datetime.fromtimestamp(int(trade.get("timestamp", 0)))
            
            with self.db.session() as session:
                # Check if trade already exists
                check_query = text("""
                    SELECT 1 FROM wallet_trades
                    WHERE trader_address = :address
                      AND market_id = :market_id
                      AND timestamp = :timestamp
                    LIMIT 1
                """)
                
                exists = session.execute(check_query, {
                    "address": trader_address.lower(),
                    "market_id": market["market_id"],
                    "timestamp": timestamp
                }).fetchone()
                
                if exists:
                    return False  # Already exists
                
                # Get market context
                liquidity_query = text("""
                    SELECT liquidity, volume_24h
                    FROM markets
                    WHERE id = :market_id
                """)
                mkt = session.execute(liquidity_query, {"market_id": market["market_id"]}).fetchone()
                liquidity = float(mkt.liquidity or 0) if mkt else 0
                volume_24h = float(mkt.volume_24h or 0) if mkt else 0
                
                # Check if first trade for this wallet
                first_trade_query = text("""
                    SELECT COUNT(*) FROM wallet_trades
                    WHERE trader_address = :address
                """)
                trade_count = session.execute(first_trade_query, {
                    "address": trader_address.lower()
                }).scalar() or 0
                
                is_first_trade = trade_count == 0
                is_large_trade = size_usd >= 5000
                
                # Insert trade
                insert_query = text("""
                    INSERT INTO wallet_trades (
                        trader_address,
                        market_id,
                        outcome_id,
                        side,
                        size_usd,
                        quantity,
                        price,
                        timestamp,
                        is_first_trade,
                        is_first_market_trade,
                        is_large_trade,
                        market_volume_24h,
                        market_liquidity,
                        position_pct_of_liquidity,
                        source
                    ) VALUES (
                        :trader_address,
                        :market_id,
                        :outcome_id,
                        :side,
                        :size_usd,
                        :quantity,
                        :price,
                        :timestamp,
                        :is_first_trade,
                        TRUE,  -- First in this market since we're backfilling
                        :is_large_trade,
                        :volume_24h,
                        :liquidity,
                        :liquidity_pct,
                        'subgraph_backfill'
                    )
                """)
                
                session.execute(insert_query, {
                    "trader_address": trader_address.lower(),
                    "market_id": market["market_id"],
                    "outcome_id": trade.get("conditionId", ""),
                    "side": side,
                    "size_usd": size_usd,
                    "quantity": size,
                    "price": price,
                    "timestamp": timestamp,
                    "is_first_trade": is_first_trade,
                    "is_large_trade": is_large_trade,
                    "volume_24h": volume_24h,
                    "liquidity": liquidity,
                    "liquidity_pct": (size_usd / liquidity) if liquidity > 0 else None
                })
                
                session.commit()
                return True
                
        except Exception as e:
            logger.error("insert_trade_error", error=str(e))
            return False
    
    async def run(self, limit: int = 1000):
        """
        Run the backfill process.
        
        Args:
            limit: Maximum markets to process
        """
        print("\n" + "=" * 70)
        print("WALLET TRADES BACKFILL FROM SUBGRAPH")
        print(f"Mode: {'DRY RUN' if self.dry_run else 'LIVE'}")
        print(f"Market Limit: {limit}")
        print("=" * 70)
        
        # Get markets to backfill
        print("\nFetching resolved markets with OHLCV data...")
        markets = await self.get_resolved_markets_with_ohlcv(limit=limit)
        print(f"Found {len(markets)} markets to process")
        
        if not markets:
            print("No markets found. Exiting.")
            return
        
        # Process markets
        print("\nProcessing markets...")
        
        for i, market in enumerate(markets, 1):
            self.markets_processed += 1
            
            inserted = await self.backfill_market(market)
            self.trades_inserted += inserted
            
            if i % 10 == 0 or i == len(markets):
                print(
                    f"  [{i}/{len(markets)}] "
                    f"Trades inserted: {self.trades_inserted:,} | "
                    f"Errors: {self.errors}"
                )
            
            # Rate limiting
            await asyncio.sleep(0.5)
        
        # Summary
        print("\n" + "=" * 70)
        print("BACKFILL COMPLETE")
        print("=" * 70)
        print(f"  Markets processed:  {self.markets_processed:,}")
        print(f"  Trades inserted:    {self.trades_inserted:,}")
        print(f"  Errors:             {self.errors}")
        print("=" * 70 + "\n")
        
        await self.fetcher.close()


async def main():
    parser = argparse.ArgumentParser(description="Backfill wallet trades from subgraph")
    parser.add_argument("--limit", type=int, default=100, help="Max markets to process")
    parser.add_argument("--dry-run", action="store_true", help="Don't insert, just show stats")
    args = parser.parse_args()
    
    backfiller = WalletTradesBackfiller(dry_run=args.dry_run)
    await backfiller.run(limit=args.limit)


if __name__ == "__main__":
    asyncio.run(main())
