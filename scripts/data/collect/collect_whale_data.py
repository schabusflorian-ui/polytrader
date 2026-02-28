#!/usr/bin/env python3
"""
Whale Data Collection Script (Sync Version)

Synchronous script to collect whale data using the tracking system.
Run with: python scripts/collect_whale_data.py
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.data.storage import get_database
from polytrader.data.polymarket.data_client import DataClient
from polytrader.analytics.factors.curated_whales import get_all_whale_addresses
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def collect_whale_profiles():
    """Collect profiles for all known whales."""
    print("=" * 80)
    print("🐋 WHALE PROFILE COLLECTION")
    print("=" * 80)
    print()
    
    whales = get_all_whale_addresses()
    print(f"Found {len(whales)} whales to profile")
    print()
    
    data_client = DataClient()
    database = get_database()
    
    profiles_collected = 0
    profiles_failed = 0
    
    for i, whale_address in enumerate(whales, 1):
        print(f"[{i}/{len(whales)}] Profiling {whale_address[:10]}...")
        
        try:
            # Fetch positions
            positions = data_client.get_user_positions(
                user=whale_address,
                limit=500,
                sort_by="CASHPNL",
                sort_direction="DESC"
            )
            
            if not positions:
                print(f"  ⚠️  No positions found")
                profiles_failed += 1
                continue
            
            # Calculate metrics
            from decimal import Decimal
            
            total_pnl = sum(Decimal(str(p.get('cashPnl', 0))) for p in positions)
            profitable_positions = len([p for p in positions if Decimal(str(p.get('cashPnl', 0))) > 0])
            win_rate = (profitable_positions / len(positions)) * 100 if positions else 0
            total_volume = sum(Decimal(str(p.get('totalBought', 0))) for p in positions)
            
            print(f"  ✓ Positions: {len(positions)}")
            print(f"    Win Rate: {win_rate:.1f}%")
            print(f"    Total P&L: ${total_pnl:.2f}")
            print(f"    Volume: ${total_volume:.2f}")
            
            # Store in database
            with database.session() as session:
                from sqlalchemy import text
                from datetime import datetime, timezone
                
                # Determine tier
                tier = "novice"
                if total_volume > Decimal("100000"):
                    tier = "whale"
                elif win_rate > 55 and total_pnl > 0:
                    tier = "profitable"
                elif total_volume > Decimal("10000"):
                    tier = "active"
                
                query = text("""
                    INSERT INTO trader_profiles (
                        trader_id, total_trades, profitable_trades, losing_trades,
                        win_rate, total_pnl, realized_pnl, unrealized_pnl,
                        avg_position_size, max_position_size, total_volume_traded,
                        trader_tier, api_last_updated, created_at, updated_at
                    ) VALUES (
                        :trader_id, :total_trades, :profitable_trades, :losing_trades,
                        :win_rate, :total_pnl, :realized_pnl, :unrealized_pnl,
                        :avg_position_size, :max_position_size, :total_volume_traded,
                        :trader_tier, :api_last_updated, :created_at, :updated_at
                    )
                    ON CONFLICT (trader_id) DO UPDATE SET
                        total_trades = EXCLUDED.total_trades,
                        profitable_trades = EXCLUDED.profitable_trades,
                        losing_trades = EXCLUDED.losing_trades,
                        win_rate = EXCLUDED.win_rate,
                        total_pnl = EXCLUDED.total_pnl,
                        realized_pnl = EXCLUDED.realized_pnl,
                        unrealized_pnl = EXCLUDED.unrealized_pnl,
                        avg_position_size = EXCLUDED.avg_position_size,
                        max_position_size = EXCLUDED.max_position_size,
                        total_volume_traded = EXCLUDED.total_volume_traded,
                        trader_tier = EXCLUDED.trader_tier,
                        api_last_updated = EXCLUDED.api_last_updated,
                        updated_at = EXCLUDED.updated_at
                """)
                
                avg_position_size = total_volume / len(positions) if positions else Decimal("0")
                max_position_size = max((Decimal(str(p.get('size', 0))) for p in positions), default=Decimal("0"))
                realized_pnl = sum(Decimal(str(p.get('realizedPnl', 0))) for p in positions)
                unrealized_pnl = total_pnl - realized_pnl
                
                session.execute(query, {
                    "trader_id": whale_address,
                    "total_trades": len(positions),
                    "profitable_trades": profitable_positions,
                    "losing_trades": len(positions) - profitable_positions,
                    "win_rate": Decimal(str(win_rate / 100)),  # Store as 0-1
                    "total_pnl": total_pnl,
                    "realized_pnl": realized_pnl,
                    "unrealized_pnl": unrealized_pnl,
                    "avg_position_size": avg_position_size,
                    "max_position_size": max_position_size,
                    "total_volume_traded": total_volume,
                    "trader_tier": tier,
                    "api_last_updated": datetime.now(timezone.utc),
                    "created_at": datetime.now(timezone.utc),
                    "updated_at": datetime.now(timezone.utc)
                })
                session.commit()
            
            print(f"  💾 Saved to database (tier: {tier})")
            profiles_collected += 1
            
        except Exception as e:
            print(f"  ✗ Error: {e}")
            profiles_failed += 1
        
        print()
    
    # Summary
    print("=" * 80)
    print("📊 COLLECTION SUMMARY")
    print("=" * 80)
    print(f"✅ Profiles Collected: {profiles_collected}")
    print(f"❌ Failed: {profiles_failed}")
    print(f"📊 Success Rate: {(profiles_collected / len(whales) * 100):.1f}%" if whales else "N/A")
    print()
    
    # Show leaderboard
    if profiles_collected > 0:
        print("🏆 TOP PERFORMERS:")
        print("-" * 80)
        
        with database.session() as session:
            from sqlalchemy import text
            
            query = text("""
                SELECT 
                    trader_id,
                    total_pnl,
                    win_rate,
                    total_volume_traded,
                    trader_tier
                FROM trader_profiles
                WHERE api_last_updated > NOW() - INTERVAL '1 hour'
                ORDER BY total_pnl DESC
                LIMIT 10
            """)
            
            result = session.execute(query)
            rows = result.fetchall()
            
            for i, row in enumerate(rows, 1):
                print(f"{i:2d}. {row.trader_id[:10]}... "
                      f"P&L: ${row.total_pnl:>10,.2f} | "
                      f"Win Rate: {row.win_rate * 100:>5.1f}% | "
                      f"Tier: {row.trader_tier}")
        
        print()
    
    print("=" * 80)
    print("✨ Collection complete!")
    print()
    print("📝 Next Steps:")
    print("   1. Run this script hourly to keep profiles updated")
    print("   2. Query trader_profiles table for whale data")
    print("   3. Use FactorCalculator to compute market factors")
    print("=" * 80)
    print()


def main():
    """Main entry point."""
    try:
        collect_whale_profiles()
        return 0
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\n\n⚠️  Collection interrupted by user")
        sys.exit(1)
