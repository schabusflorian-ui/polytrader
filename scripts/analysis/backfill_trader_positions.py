#!/usr/bin/env python3
"""
Backfill Trader Positions for Insider Pattern Analysis.

This script populates trader_profiles with position data from known traders,
enabling retrospective insider pattern analysis.

Strategy:
1. Use curated whale addresses from the existing database
2. Fetch their historical positions using the DataClient
3. Cross-reference with resolved market outcomes to calculate win rates
4. Update trader_profiles with performance metrics

This approach works because:
- We have 236k resolved markets with known outcomes
- We have curated whale addresses from leaderboards
- The DataClient can fetch positions per wallet address

Usage:
    python scripts/analysis/backfill_trader_positions.py
    python scripts/analysis/backfill_trader_positions.py --limit 50
    python scripts/analysis/backfill_trader_positions.py --dry-run
"""

import argparse
import asyncio
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import List, Dict, Optional

sys.path.insert(0, str(Path(__file__).parents[2]))

from sqlalchemy import text
from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.analytics.factors.curated_whales import get_all_whale_addresses

setup_logging()
logger = get_logger(__name__)


class TraderPositionBackfiller:
    """Backfill trader profiles from position data."""
    
    def __init__(self, dry_run: bool = False):
        self.db = get_database()
        self.dry_run = dry_run
        
        # Stats
        self.traders_processed = 0
        self.traders_updated = 0
        self.positions_analyzed = 0
        self.errors = 0
    
    def get_whale_addresses(self, limit: Optional[int] = None) -> List[str]:
        """Get whale addresses from curated list."""
        addresses = get_all_whale_addresses()
        
        if limit:
            addresses = addresses[:limit]
        
        return addresses
    
    def fetch_trader_positions(self, address: str) -> List[Dict]:
        """
        Fetch positions for a trader from the Data-API.
        
        Uses the DataClient.get_user_positions() method.
        """
        try:
            from polytrader.data.polymarket.data_client import DataClient
            
            client = DataClient()
            positions = client.get_user_positions(
                user=address,
                limit=500,  # Get up to 500 positions
                sort_by="CASHPNL",
                sort_direction="DESC"
            )
            
            return positions or []
            
        except Exception as e:
            logger.error(f"Failed to fetch positions for {address[:10]}...: {e}")
            return []
    
    def calculate_trader_metrics(
        self,
        address: str,
        positions: List[Dict]
    ) -> Dict:
        """
        Calculate trading metrics from positions.
        
        Returns dict with:
        - total_trades
        - total_volume
        - total_pnl
        - win_rate
        - profitable_count
        """
        if not positions:
            return None
        
        total_volume = Decimal("0")
        total_pnl = Decimal("0")
        profitable_count = 0
        total_resolved = 0
        
        for pos in positions:
            try:
                # Get position values
                bought = Decimal(str(pos.get("totalBought", 0) or 0))
                sold = Decimal(str(pos.get("totalSold", 0) or 0))
                cash_pnl = Decimal(str(pos.get("cashPnl", 0) or 0))
                
                total_volume += bought + sold
                total_pnl += cash_pnl
                
                # Count wins (positions with positive PnL)
                if cash_pnl > 0:
                    profitable_count += 1
                    total_resolved += 1
                elif cash_pnl < 0:
                    total_resolved += 1
                # cash_pnl == 0 means position still open or no movement
                
            except Exception as e:
                logger.warning(f"Error processing position: {e}")
                continue
        
        win_rate = profitable_count / total_resolved if total_resolved > 0 else None
        
        return {
            "total_trades": len(positions),
            "total_volume": total_volume,
            "total_pnl": total_pnl,
            "win_rate": win_rate,
            "profitable_count": profitable_count,
            "resolved_positions": total_resolved,
        }
    
    def update_trader_profile(self, address: str, metrics: Dict) -> bool:
        """
        Update or create trader profile in database.
        """
        if self.dry_run:
            logger.info(
                f"DRY RUN: Would update {address[:10]}... - "
                f"Win rate: {metrics['win_rate']:.1%}, "
                f"PnL: ${float(metrics['total_pnl']):,.2f}"
            )
            return True
        
        try:
            with self.db.session() as session:
                # Upsert trader profile
                query = text("""
                    INSERT INTO trader_profiles (
                        trader_id,
                        total_trades,
                        total_volume_traded,
                        total_pnl,
                        win_rate,
                        trader_tier,
                        created_at,
                        updated_at
                    ) VALUES (
                        :trader_id,
                        :total_trades,
                        :total_volume,
                        :total_pnl,
                        :win_rate,
                        :tier,
                        NOW(),
                        NOW()
                    )
                    ON CONFLICT (trader_id) DO UPDATE SET
                        total_trades = EXCLUDED.total_trades,
                        total_volume_traded = EXCLUDED.total_volume_traded,
                        total_pnl = EXCLUDED.total_pnl,
                        win_rate = EXCLUDED.win_rate,
                        trader_tier = EXCLUDED.trader_tier,
                        updated_at = NOW()
                """)
                
                # Determine tier based on metrics
                if float(metrics["total_volume"]) >= 100000 or float(metrics["total_pnl"]) >= 10000:
                    tier = "whale"
                elif metrics["win_rate"] and metrics["win_rate"] > 0.55 and metrics["total_pnl"] > 0:
                    tier = "profitable"
                else:
                    tier = "active"
                
                session.execute(query, {
                    "trader_id": address.lower(),
                    "total_trades": metrics["total_trades"],
                    "total_volume": float(metrics["total_volume"]),
                    "total_pnl": float(metrics["total_pnl"]),
                    "win_rate": float(metrics["win_rate"]) if metrics["win_rate"] else None,
                    "tier": tier,
                })
                
                session.commit()
                return True
                
        except Exception as e:
            logger.error(f"Failed to update profile for {address[:10]}...: {e}")
            return False
    
    async def run(self, limit: Optional[int] = None):
        """Run the backfill process."""
        
        print("\n" + "=" * 70)
        print("TRADER POSITION BACKFILL")
        print(f"Mode: {'DRY RUN' if self.dry_run else 'LIVE'}")
        print("=" * 70)
        
        # Get whale addresses
        print("\nFetching whale addresses...")
        addresses = self.get_whale_addresses(limit=limit)
        print(f"Found {len(addresses)} whale addresses to process")
        
        if not addresses:
            print("No addresses found. Exiting.")
            return
        
        # Process each address
        print("\nProcessing traders...")
        
        for i, address in enumerate(addresses, 1):
            self.traders_processed += 1
            
            try:
                # Fetch positions
                positions = self.fetch_trader_positions(address)
                
                if not positions:
                    logger.debug(f"No positions for {address[:10]}...")
                    continue
                
                self.positions_analyzed += len(positions)
                
                # Calculate metrics
                metrics = self.calculate_trader_metrics(address, positions)
                
                if not metrics:
                    continue
                
                # Update profile
                if self.update_trader_profile(address, metrics):
                    self.traders_updated += 1
                
                if i % 10 == 0 or i == len(addresses):
                    print(
                        f"  [{i}/{len(addresses)}] "
                        f"Updated: {self.traders_updated} | "
                        f"Positions: {self.positions_analyzed:,} | "
                        f"Errors: {self.errors}"
                    )
                
                # Rate limiting
                await asyncio.sleep(0.5)
                
            except Exception as e:
                logger.error(f"Error processing {address[:10]}...: {e}")
                self.errors += 1
        
        # Summary
        print("\n" + "=" * 70)
        print("BACKFILL COMPLETE")
        print("=" * 70)
        print(f"  Traders processed:  {self.traders_processed}")
        print(f"  Traders updated:    {self.traders_updated}")
        print(f"  Positions analyzed: {self.positions_analyzed:,}")
        print(f"  Errors:             {self.errors}")
        print("=" * 70 + "\n")


async def main():
    parser = argparse.ArgumentParser(description="Backfill trader profiles from positions")
    parser.add_argument("--limit", type=int, help="Max traders to process")
    parser.add_argument("--dry-run", action="store_true", help="Don't insert, just show stats")
    args = parser.parse_args()
    
    backfiller = TraderPositionBackfiller(dry_run=args.dry_run)
    await backfiller.run(limit=args.limit)


if __name__ == "__main__":
    asyncio.run(main())
