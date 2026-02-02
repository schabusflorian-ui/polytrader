#!/usr/bin/env python3
"""
Whale Discovery Pipeline: Identify Top Performing Traders

This script uses the Polymarket Subgraph to discover and rank
the most successful traders on the platform based on:

1. Win rate (% of profitable trades)
2. Total P&L (absolute returns)
3. ROI (return on investment)
4. Trade volume & frequency
5. Market diversity
6. Consistency over time

Usage:
    # Discover top 100 whales
    python scripts/discover_whales.py --limit 100
    
    # Filter by minimum performance
    python scripts/discover_whales.py --min-trades 500 --min-pnl 50000
    
    # Save to database
    python scripts/discover_whales.py --limit 500 --save-to-db
"""

import argparse
import asyncio
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import List, Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.polymarket.subgraph_client import (
    PolymarketSubgraphClient,
    SubgraphUser
)
from polytrader.data.storage import get_database, TraderRepository

setup_logging()
logger = get_logger(__name__)


class WhaleDiscovery:
    """Discover and rank top-performing traders."""
    
    def __init__(self, subgraph_client: Optional[PolymarketSubgraphClient] = None):
        """Initialize whale discovery pipeline.
        
        Args:
            subgraph_client: Polymarket Subgraph client (creates new if None).
        """
        self.subgraph_client = subgraph_client or PolymarketSubgraphClient()
        self.database = get_database()
    
    async def discover_top_traders(
        self,
        min_trades: int = 100,
        min_pnl: Decimal = Decimal("1000"),
        limit: int = 100
    ) -> List[str]:
        """Discover top traders from Subgraph.
        
        Args:
            min_trades: Minimum number of trades.
            min_pnl: Minimum total P&L (USD).
            limit: Max traders to return.
            
        Returns:
            List of trader wallet addresses.
        """
        logger.info(
            "discovering_top_traders",
            min_trades=min_trades,
            min_pnl=str(min_pnl),
            limit=limit
        )
        
        addresses = await self.subgraph_client.discover_top_traders(
            min_trades=min_trades,
            min_pnl=min_pnl,
            limit=limit
        )
        
        return addresses
    
    async def get_trader_details(
        self,
        addresses: List[str]
    ) -> List[SubgraphUser]:
        """Fetch detailed stats for each trader.
        
        Args:
            addresses: List of trader wallet addresses.
            
        Returns:
            List of SubgraphUser objects with full stats.
        """
        logger.info("fetching_trader_details", count=len(addresses))
        
        traders = []
        for i, address in enumerate(addresses, 1):
            try:
                user = await self.subgraph_client.query_user_stats(address)
                if user:
                    traders.append(user)
                
                if i % 10 == 0:
                    logger.info(f"Progress: {i}/{len(addresses)} traders fetched")
                
                # Rate limiting
                await asyncio.sleep(0.1)
                
            except Exception as e:
                logger.warning(
                    "trader_fetch_failed",
                    address=address[:10] + "...",
                    error=str(e)
                )
                continue
        
        logger.info("trader_details_fetched", count=len(traders))
        return traders
    
    def calculate_quality_score(self, trader: SubgraphUser) -> float:
        """Calculate trader quality score (0.0 to 1.0).
        
        Factors:
        - Win rate (40%): Higher is better
        - ROI (30%): Return on investment
        - Volume (15%): Total trading volume
        - Consistency (15%): Time span and trade frequency
        
        Args:
            trader: SubgraphUser object.
            
        Returns:
            Quality score between 0.0 and 1.0.
        """
        score = 0.0
        
        # Win rate component (40% weight)
        if trader.win_rate:
            # 55% win rate = 0.5, 70% = 1.0
            win_rate_score = min((trader.win_rate - 0.50) / 0.20, 1.0)
            score += 0.40 * max(0.0, win_rate_score)
        
        # ROI component (30% weight)
        if trader.total_volume > 0:
            roi = float(trader.total_pnl / trader.total_volume)
            # 20% ROI = 0.5, 50% ROI = 1.0
            roi_score = min((roi - 0.10) / 0.40, 1.0)
            score += 0.30 * max(0.0, roi_score)
        
        # Volume component (15% weight)
        # $10k = 0.2, $100k = 1.0
        volume_usd = float(trader.total_volume)
        volume_score = min((volume_usd - 5000) / 95000, 1.0)
        score += 0.15 * max(0.0, volume_score)
        
        # Consistency component (15% weight)
        days_active = (trader.last_trade - trader.first_trade).days
        if days_active > 0:
            trades_per_day = trader.total_trades / days_active
            # 2+ trades/day = 1.0
            consistency_score = min(trades_per_day / 2.0, 1.0)
            score += 0.15 * consistency_score
        
        return min(score, 1.0)
    
    def classify_trader_tier(self, trader: SubgraphUser, quality_score: float) -> str:
        """Classify trader into tier based on performance.
        
        Tiers:
        - whale: Top performers (quality > 0.7, volume > $50k)
        - profitable: Consistent winners (quality > 0.5, PnL > 0)
        - active: High volume traders (volume > $10k)
        - retail: Everyone else
        
        Args:
            trader: SubgraphUser object.
            quality_score: Calculated quality score.
            
        Returns:
            Tier string.
        """
        volume_usd = float(trader.total_volume)
        pnl_usd = float(trader.total_pnl)
        
        if quality_score >= 0.7 and volume_usd >= 50000:
            return "whale"
        elif quality_score >= 0.5 and pnl_usd > 0:
            return "profitable"
        elif volume_usd >= 10000:
            return "active"
        else:
            return "retail"
    
    async def save_traders_to_db(self, traders: List[SubgraphUser]):
        """Save discovered traders to database.
        
        Args:
            traders: List of SubgraphUser objects.
        """
        logger.info("saving_traders_to_db", count=len(traders))
        
        with self.database.session() as session:
            trader_repo = TraderRepository(session)
            
            for trader in traders:
                try:
                    quality_score = self.calculate_quality_score(trader)
                    tier = self.classify_trader_tier(trader, quality_score)
                    
                    trader_repo.upsert_trader_profile(
                        trader_id=trader.address,
                        total_trades=trader.total_trades,
                        total_volume=trader.total_volume,
                        win_rate=trader.win_rate or 0.5,
                        total_pnl=trader.total_pnl,
                        trader_tier=tier,
                        last_trade_date=trader.last_trade,
                        quality_score=quality_score
                    )
                    
                except Exception as e:
                    logger.warning(
                        "trader_save_failed",
                        address=trader.address[:10] + "...",
                        error=str(e)
                    )
                    continue
            
            session.commit()
        
        logger.info("traders_saved_to_db", count=len(traders))
    
    async def run(
        self,
        min_trades: int = 100,
        min_pnl: Decimal = Decimal("1000"),
        limit: int = 100,
        save_to_db: bool = False
    ):
        """Run whale discovery pipeline.
        
        Args:
            min_trades: Minimum number of trades.
            min_pnl: Minimum total P&L.
            limit: Max traders to discover.
            save_to_db: Whether to save results to database.
        """
        print(f"\n{'='*70}")
        print("WHALE DISCOVERY PIPELINE")
        print(f"{'='*70}")
        print(f"Min Trades: {min_trades}")
        print(f"Min P&L: ${min_pnl:,.2f}")
        print(f"Limit: {limit}")
        print(f"Save to DB: {save_to_db}")
        print(f"{'='*70}\n")
        
        # Step 1: Discover top trader addresses
        print("Step 1: Discovering top traders from Subgraph...")
        addresses = await self.discover_top_traders(
            min_trades=min_trades,
            min_pnl=min_pnl,
            limit=limit
        )
        print(f"✓ Found {len(addresses)} candidate traders\n")
        
        # Step 2: Fetch detailed stats
        print("Step 2: Fetching detailed trader statistics...")
        traders = await self.get_trader_details(addresses)
        print(f"✓ Fetched details for {len(traders)} traders\n")
        
        # Step 3: Calculate scores and classify
        print("Step 3: Calculating quality scores and tiers...")
        scored_traders = []
        for trader in traders:
            quality_score = self.calculate_quality_score(trader)
            tier = self.classify_trader_tier(trader, quality_score)
            scored_traders.append((trader, quality_score, tier))
        
        # Sort by quality score
        scored_traders.sort(key=lambda x: x[1], reverse=True)
        
        # Print top 20
        print(f"\n{'='*70}")
        print("TOP 20 TRADERS")
        print(f"{'='*70}")
        print(f"{'Rank':<6} {'Address':<44} {'Tier':<12} {'Score':<8} {'Win%':<8} {'PnL':<12}")
        print(f"{'-'*70}")
        
        for i, (trader, score, tier) in enumerate(scored_traders[:20], 1):
            win_rate = trader.win_rate or 0.0
            print(
                f"{i:<6} {trader.address[:42]:<44} {tier:<12} {score:>6.3f}   "
                f"{win_rate*100:>5.1f}%  ${float(trader.total_pnl):>10,.0f}"
            )
        
        print(f"{'='*70}\n")
        
        # Step 4: Save to database if requested
        if save_to_db:
            print("Step 4: Saving traders to database...")
            await self.save_traders_to_db([t for t, _, _ in scored_traders])
            print("✓ Traders saved to database\n")
        
        # Summary
        tiers = {}
        for _, _, tier in scored_traders:
            tiers[tier] = tiers.get(tier, 0) + 1
        
        print("TIER DISTRIBUTION:")
        for tier, count in sorted(tiers.items()):
            print(f"  {tier:<15}: {count:>5} traders")
        
        print(f"\n{'='*70}\n")


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Discover and rank top Polymarket traders",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    parser.add_argument(
        "--min-trades",
        type=int,
        default=100,
        help="Minimum number of trades (default: 100)"
    )
    parser.add_argument(
        "--min-pnl",
        type=float,
        default=1000,
        help="Minimum total P&L in USD (default: 1000)"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Max traders to discover (default: 100)"
    )
    parser.add_argument(
        "--save-to-db",
        action="store_true",
        help="Save discovered traders to database"
    )
    
    args = parser.parse_args()
    
    # Create pipeline
    pipeline = WhaleDiscovery()
    
    try:
        await pipeline.run(
            min_trades=args.min_trades,
            min_pnl=Decimal(str(args.min_pnl)),
            limit=args.limit,
            save_to_db=args.save_to_db
        )
    except KeyboardInterrupt:
        print("\n\n⚠️  Discovery interrupted by user\n")
        sys.exit(1)
    except Exception as e:
        logger.error("whale_discovery_failed", error=str(e), exc_info=True)
        print(f"\n❌ Discovery failed: {e}\n")
        sys.exit(1)
    finally:
        await pipeline.subgraph_client.close()


if __name__ == "__main__":
    asyncio.run(main())
