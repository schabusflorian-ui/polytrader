#!/usr/bin/env python3
"""
Verify whale configuration and test data collection (non-interactive).
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.analytics.factors.curated_whales import get_all_whale_addresses, get_whale_info
from polytrader.data.polymarket.data_client import DataClient
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def main():
    """Main entry point."""
    print()
    print("=" * 80)
    print("🐋 VERIFYING WHALE CONFIGURATION")
    print("=" * 80)
    print()
    
    # Get whale addresses
    addresses = get_all_whale_addresses()
    real_addresses = [addr for addr in addresses if not addr.startswith("0x123456789")]
    
    print(f"✅ Found {len(real_addresses)} real whale addresses:")
    print()
    
    for i, addr in enumerate(real_addresses, 1):
        info = get_whale_info(addr)
        if info:
            print(f"{i}. {info.name}")
            print(f"   Address: {addr}")
            print(f"   Source: {info.source}")
            if info.estimated_volume:
                print(f"   Volume: ${info.estimated_volume:,.0f}")
            print(f"   Notes: {info.notes[:100]}...")
            print()
    
    # Test API with one whale
    if real_addresses:
        print("=" * 80)
        print("📡 TESTING API WITH THEO4 (RANK #1)")
        print("=" * 80)
        print()
        
        test_addr = "0x56687bf447db6ffa42ffe2204a05edaa20f55839"
        
        try:
            client = DataClient()
            positions = client.get_user_positions(user=test_addr, limit=5)
            
            if positions:
                print(f"✅ Successfully fetched {len(positions)} positions!")
                print()
                print("Sample positions:")
                for i, pos in enumerate(positions[:3], 1):
                    title = pos.get('title', 'Unknown')
                    pnl = float(pos.get('cashPnl', 0))
                    print(f"{i}. {title[:60]}")
                    print(f"   P&L: ${pnl:,.2f}")
                print()
            else:
                print("⚠️  No positions found (might be normal)")
                print()
                
        except Exception as e:
            print(f"❌ API Error: {e}")
            print()
    
    print("=" * 80)
    print("📋 NEXT STEPS TO ADD MORE WHALES")
    print("=" * 80)
    print()
    print("🎯 EASY METHOD - Visit leaderboard profiles:")
    print()
    print("1. Go to: https://polymarket.com/leaderboard/overall/all/profit")
    print()
    print("2. Click on any top trader (e.g., 'Fredi9999', 'Len9311238')")
    print()
    print("3. Copy their wallet address from the profile URL or page")
    print()
    print("4. Add to: src/polytrader/analytics/factors/curated_whales.py")
    print("   (Search for 'TO ADD:' section)")
    print()
    print("5. Run: python3 scripts/collect_whale_data.py")
    print()
    print("=" * 80)
    print("🏆 TOP PRIORITY WHALES TO ADD (BY PROFIT):")
    print("=" * 80)
    print()
    print("RANK #2: Fredi9999 - +$16.6M profit, $76M volume")
    print("RANK #3: Len9311238 - +$8.7M profit, $16M volume")
    print("RANK #4: zxgngl - +$7.8M profit, $40M volume")
    print("RANK #5: RepTrump - +$7.5M profit, $13M volume")
    print("RANK #6: kch123 - +$6.7M profit, $194M volume ⚡ MEGA VOLUME")
    print()
    print("=" * 80)
    print("🔥 TOP PRIORITY WHALES TO ADD (BY VOLUME):")
    print("=" * 80)
    print()
    print("RANK #20: gmanas - +$3.1M profit, $302M volume 🚀 HIGHEST VOLUME!")
    print("RANK #15: swisstony - +$3.9M profit, $265M volume")
    print("RANK #6: kch123 - +$6.7M profit, $194M volume")
    print("RANK #17: RN1 - +$3.8M profit, $144M volume (ALREADY ADDED ✅)")
    print()
    print("💡 TIP: High volume traders are valuable for flow analysis!")
    print()
    print("=" * 80)
    print(f"✅ SYSTEM READY - Currently tracking {len(real_addresses)} whales")
    print("=" * 80)
    print()


if __name__ == "__main__":
    main()
