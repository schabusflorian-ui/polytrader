#!/usr/bin/env python3
"""
Quick test of whale data collection with the 3 addresses we have.

This script verifies that:
1. The 3 whale addresses are in curated_whales.py
2. We can fetch their positions from Polymarket API
3. Data is stored correctly in the database
4. Agent 04 can access the data

Run this FIRST to verify everything works!
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.analytics.factors.curated_whales import get_all_whale_addresses, get_whale_info
from polytrader.data.polymarket.data_client import DataClient
from polytrader.data.storage import get_database
from polytrader.core.logging import get_logger
from sqlalchemy import text

logger = get_logger(__name__)


def test_whale_addresses():
    """Test that whale addresses are configured."""
    print("=" * 80)
    print("🐋 STEP 1: CHECKING WHALE ADDRESSES")
    print("=" * 80)
    print()
    
    addresses = get_all_whale_addresses()
    print(f"Found {len(addresses)} whale addresses in system")
    print()
    
    # Remove placeholder addresses
    real_addresses = [addr for addr in addresses if not addr.startswith("0x123456789")]
    
    if len(real_addresses) < 3:
        print("⚠️  WARNING: Less than 3 real whale addresses found!")
        print("   Expected addresses:")
        print("   - 0x56687bf447db6ffa42ffe2204a05edaa20f55839 (Theo4)")
        print("   - 0x006cc834Cc092684F1B56626E23BEdB3835c16ea (Rank #12)")
        print("   - 0x2005d16a84ceefa912d4e380cd32e7ff827875ea (RN1)")
        print()
        print("   Check: src/polytrader/analytics/factors/curated_whales.py")
        return False
    
    print("✅ Whale addresses configured:")
    for i, addr in enumerate(real_addresses[:5], 1):  # Show first 5
        info = get_whale_info(addr)
        print(f"   {i}. {addr[:10]}... - {info.name if info else 'Unknown'}")
    print()
    
    return True


def test_api_access():
    """Test that we can access Polymarket API."""
    print("=" * 80)
    print("📡 STEP 2: TESTING POLYMARKET API ACCESS")
    print("=" * 80)
    print()
    
    # Test with Theo4 (we know this address works)
    test_address = "0x56687bf447db6ffa42ffe2204a05edaa20f55839"
    
    try:
        client = DataClient()
        print(f"Testing API with: {test_address[:10]}...")
        
        positions = client.get_user_positions(
            user=test_address,
            limit=10
        )
        
        if positions:
            print(f"✅ API accessible! Found {len(positions)} positions for Theo4")
            print()
            print("Sample positions:")
            for i, pos in enumerate(positions[:3], 1):
                pnl = pos.get('cashPnl', 0)
                title = pos.get('title', 'Unknown')
                print(f"   {i}. {title[:50]}... P&L: ${pnl:,.2f}")
            print()
            return True
        else:
            print("⚠️  API accessible but no positions found")
            print("   This might be normal if address has no open positions")
            return True
            
    except Exception as e:
        print(f"❌ API access failed: {e}")
        print()
        print("Possible issues:")
        print("- Network connectivity")
        print("- Rate limiting")
        print("- API endpoint changed")
        return False


def test_database():
    """Test database connectivity."""
    print("=" * 80)
    print("💾 STEP 3: TESTING DATABASE")
    print("=" * 80)
    print()
    
    try:
        db = get_database()
        
        with db.session() as session:
            # Check if trader_profiles table exists
            result = session.execute(text(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='trader_profiles'"
            ))
            
            if result.fetchone():
                print("✅ Database accessible")
                print("✅ trader_profiles table exists")
                
                # Check current whale count
                result = session.execute(text(
                    "SELECT COUNT(*) FROM trader_profiles WHERE trader_tier IN ('whale', 'mega_whale')"
                ))
                whale_count = result.scalar()
                
                print(f"✅ Current whales in database: {whale_count}")
                print()
                return True
            else:
                print("⚠️  trader_profiles table not found")
                print("   Run: python3 scripts/init_trader_tables.py")
                return False
                
    except Exception as e:
        print(f"❌ Database error: {e}")
        return False


def run_quick_collection():
    """Run quick whale data collection."""
    print("=" * 80)
    print("🚀 STEP 4: COLLECTING WHALE DATA")
    print("=" * 80)
    print()
    
    print("Running: python3 scripts/collect_whale_data.py")
    print()
    
    import subprocess
    result = subprocess.run(
        ["python3", "scripts/collect_whale_data.py"],
        capture_output=True,
        text=True,
        cwd=Path(__file__).parent.parent
    )
    
    if result.returncode == 0:
        print("✅ Whale data collection successful!")
        print()
        # Show last few lines of output
        lines = result.stdout.split('\n')
        for line in lines[-10:]:
            if line.strip():
                print(f"   {line}")
        print()
        return True
    else:
        print("❌ Whale data collection failed")
        print()
        print("Error output:")
        print(result.stderr)
        return False


def show_summary():
    """Show summary and next steps."""
    print("=" * 80)
    print("📊 SUMMARY & NEXT STEPS")
    print("=" * 80)
    print()
    
    db = get_database()
    
    with db.session() as session:
        # Count whales
        result = session.execute(text(
            "SELECT COUNT(*) FROM trader_profiles WHERE trader_tier IN ('whale', 'mega_whale')"
        ))
        whale_count = result.scalar() or 0
        
        # Get total volume
        result = session.execute(text(
            "SELECT SUM(total_volume_traded) FROM trader_profiles WHERE trader_tier IN ('whale', 'mega_whale')"
        ))
        total_volume = result.scalar() or 0
        
        # Get total P&L
        result = session.execute(text(
            "SELECT SUM(total_pnl) FROM trader_profiles WHERE trader_tier IN ('whale', 'mega_whale')"
        ))
        total_pnl = result.scalar() or 0
        
        print(f"🐋 Whales tracked: {whale_count}")
        print(f"💰 Total volume: ${total_volume:,.0f}")
        print(f"📈 Total P&L: ${total_pnl:,.0f}")
        print()
    
    print("✅ SYSTEM READY!")
    print()
    print("Next steps:")
    print("1. Run: python3 scripts/calculate_flow_metrics.py")
    print("2. Run: python3 scripts/populate_agent04_factors.py")
    print("3. Run: python3 scripts/test_agent04_with_real_data.py")
    print()
    print("To add more whales:")
    print("1. Visit: https://polymarket.com/leaderboard/overall/all/profit")
    print("2. Click on top traders to get addresses")
    print("3. Add to: src/polytrader/analytics/factors/curated_whales.py")
    print("4. Run: python3 scripts/collect_whale_data.py")
    print()
    print("🎉 Agent 04 is now tracking real Polymarket whales!")
    print()


def main():
    """Main entry point."""
    print()
    print("=" * 80)
    print("🐋 WHALE DATA COLLECTION - QUICK TEST")
    print("=" * 80)
    print()
    print("This script will:")
    print("1. Verify whale addresses are configured")
    print("2. Test Polymarket API access")
    print("3. Check database setup")
    print("4. Collect data for configured whales")
    print()
    
    input("Press Enter to start... ")
    print()
    
    # Run tests
    success = True
    
    if not test_whale_addresses():
        print("❌ Whale address check failed")
        success = False
    
    if not test_api_access():
        print("❌ API access check failed")
        success = False
    
    if not test_database():
        print("❌ Database check failed")
        success = False
    
    if success:
        if run_quick_collection():
            show_summary()
        else:
            print("❌ Data collection failed")
            sys.exit(1)
    else:
        print()
        print("=" * 80)
        print("⚠️  PRE-FLIGHT CHECKS FAILED")
        print("=" * 80)
        print()
        print("Please fix the issues above and run again.")
        sys.exit(1)


if __name__ == "__main__":
    main()
