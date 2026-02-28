#!/usr/bin/env python3
"""
Backfill Historical Whale Positions from Polymarket Subgraph.

This script fetches historical whale position data from the PnL subgraph
and stores it in the database for:
- Historical whale behavior analysis
- Better quality score calculation
- Whale following strategy backtesting

Usage:
    python scripts/data/backfill/backfill_whale_positions.py --whales 100 --dry-run
    python scripts/data/backfill/backfill_whale_positions.py --whales 500
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import text

from polytrader.core.logging import get_logger, configure_logging
from polytrader.data.polymarket.subgraph_client import (
    PolymarketSubgraphClient,
    UserPositionPnL,
    get_subgraph_client,
)
from polytrader.data.storage import get_database, Database

logger = get_logger(__name__)


class WhalePositionBackfiller:
    """Backfill historical whale positions from subgraph."""
    
    def __init__(
        self,
        database: Optional[Database] = None,
        subgraph_client: Optional[PolymarketSubgraphClient] = None,
    ):
        self.database = database or get_database()
        self.subgraph = subgraph_client or get_subgraph_client()
        self.whales_processed = 0
        self.positions_saved = 0
        self.errors = 0
    
    async def discover_whales(
        self,
        min_pnl: Decimal = Decimal("5000"),
        min_positions: int = 10,
        limit: int = 500,
    ) -> list[str]:
        logger.info("discovering_whales", min_pnl=str(min_pnl), limit=limit)
        addresses = await self.subgraph.discover_top_traders(
            min_trades=min_positions, min_pnl=min_pnl, limit=limit
        )
        logger.info("discovered_whales", count=len(addresses))
        return addresses
    
    async def fetch_whale_positions(self, address: str) -> list[UserPositionPnL]:
        return await self.subgraph.query_user_positions(address, limit=1000)
    
    def save_position_snapshot(self, session, address: str, positions: list[UserPositionPnL], snapshot_time: datetime):
        snapshot_data = {
            "positions": [
                {"token_id": p.token_id, "amount_usd": float(p.amount), 
                 "avg_price": float(p.avg_price), "realized_pnl": float(p.realized_pnl),
                 "total_bought": float(p.total_bought)} for p in positions
            ],
            "total_pnl": float(sum(p.realized_pnl for p in positions)),
            "total_volume": float(sum(p.total_bought for p in positions)),
        }
        session.execute(
            text("""INSERT INTO whale_position_snapshots (trader_id, snapshot_time, positions_data)
                VALUES (:trader_id, :snapshot_time, :positions_data)
                ON CONFLICT (trader_id, snapshot_time) DO UPDATE SET positions_data = EXCLUDED.positions_data"""),
            {"trader_id": address, "snapshot_time": snapshot_time, "positions_data": json.dumps(snapshot_data)}
        )
    
    def update_trader_profile(self, session, address: str, positions: list[UserPositionPnL]):
        total_pnl = sum(p.realized_pnl for p in positions)
        total_volume = sum(p.total_bought for p in positions)
        num_positions = len(positions)
        roi = float(total_pnl / total_volume) if total_volume > 0 else 0
        win_rate = 0.75 if roi > 0.5 else 0.65 if roi > 0.2 else 0.55 if roi > 0 else 0.45
        
        roi_score = min(max(roi + 0.5, 0), 1)
        quality_score = round(roi_score * 0.4 + win_rate * 0.3 + min(num_positions/100, 1) * 0.3, 4)
        tier = "whale" if total_volume >= 100000 and quality_score >= 0.6 else \
               "profitable" if total_pnl > 0 and quality_score >= 0.5 else \
               "active" if total_volume >= 10000 else "retail"
        
        session.execute(
            text("""INSERT INTO trader_profiles (trader_id, total_trades, total_volume_traded, win_rate, 
                total_pnl, trader_tier, quality_score, last_trade_date, updated_at)
                VALUES (:trader_id, :total_trades, :total_volume, :win_rate, :total_pnl, :tier, :quality_score, :last_trade, :updated_at)
                ON CONFLICT (trader_id) DO UPDATE SET total_trades=EXCLUDED.total_trades, total_volume_traded=EXCLUDED.total_volume_traded,
                win_rate=EXCLUDED.win_rate, total_pnl=EXCLUDED.total_pnl, trader_tier=EXCLUDED.trader_tier,
                quality_score=EXCLUDED.quality_score, last_trade_date=EXCLUDED.last_trade_date, updated_at=EXCLUDED.updated_at"""),
            {"trader_id": address, "total_trades": num_positions, "total_volume": float(total_volume),
             "win_rate": win_rate, "total_pnl": float(total_pnl), "tier": tier, "quality_score": quality_score,
             "last_trade": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc)}
        )
    
    async def backfill(self, whale_limit: int = 500, min_pnl: Decimal = Decimal("5000"),
                      min_positions: int = 10, dry_run: bool = False) -> dict:
        logger.info("starting_whale_backfill", whale_limit=whale_limit, dry_run=dry_run)
        addresses = await self.discover_whales(min_pnl, min_positions, whale_limit)
        snapshot_time = datetime.now(timezone.utc)
        
        with self.database.session() as session:
            for i, address in enumerate(addresses, 1):
                try:
                    positions = await self.fetch_whale_positions(address)
                    if not positions: continue
                    if not dry_run:
                        self.save_position_snapshot(session, address, positions, snapshot_time)
                        self.update_trader_profile(session, address, positions)
                    self.whales_processed += 1
                    self.positions_saved += len(positions)
                    if i % 50 == 0:
                        logger.info("backfill_progress", processed=i, total=len(addresses))
                        if not dry_run: session.commit()
                    await asyncio.sleep(0.2)
                except Exception as e:
                    self.errors += 1
                    logger.warning("whale_backfill_error", address=address[:10], error=str(e))
            if not dry_run: session.commit()
        
        stats = {"whales_processed": self.whales_processed, "positions_saved": self.positions_saved, 
                 "errors": self.errors, "dry_run": dry_run}
        logger.info("backfill_complete", **stats)
        return stats
    
    async def close(self):
        await self.subgraph.close()


async def main():
    parser = argparse.ArgumentParser(description="Backfill whale positions from subgraph")
    parser.add_argument("--whales", type=int, default=100)
    parser.add_argument("--min-pnl", type=float, default=5000)
    parser.add_argument("--min-positions", type=int, default=10)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    
    configure_logging(level="DEBUG" if args.verbose else "INFO")
    backfiller = WhalePositionBackfiller()
    try:
        stats = await backfiller.backfill(args.whales, Decimal(str(args.min_pnl)), args.min_positions, args.dry_run)
        print(f"\nBackfill Complete: {stats['whales_processed']} whales, {stats['positions_saved']} positions")
    finally:
        await backfiller.close()

if __name__ == "__main__":
    asyncio.run(main())
