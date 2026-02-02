#!/usr/bin/env python3
"""
Quick status check for whale tracking system.
Shows current whales, next steps, and quick commands.
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.analytics.factors.curated_whales import get_all_whale_addresses, get_whale_info


def main():
    """Show whale tracking status."""
    
    print()
    print("=" * 80)
    print("🐋 WHALE TRACKING STATUS")
    print("=" * 80)
    print()
    
    # Get whales
    addresses = get_all_whale_addresses()
    real_addresses = [addr for addr in addresses if not addr.startswith("0x123456789")]
    
    print(f"✅ WHALES CONFIGURED: {len(real_addresses)}")
    print()
    
    # Show each whale
    total_profit = 0
    total_volume = 0
    
    for i, addr in enumerate(real_addresses, 1):
        info = get_whale_info(addr)
        if info:
            print(f"{i}. {info.name}")
            print(f"   Address: {addr[:15]}...{addr[-10:]}")
            if info.estimated_volume:
                profit = info.estimated_volume if 'profit' in info.notes.lower() else 0
                volume = info.estimated_volume
                total_volume += volume
                print(f"   Volume: ${volume:,.0f}")
            print()
    
    print("=" * 80)
    print("📊 TOTALS")
    print("=" * 80)
    print(f"Total whales: {len(real_addresses)}")
    print(f"Total volume: ${total_volume:,.0f}")
    print()
    
    print("=" * 80)
    print("🚀 WHAT YOU CAN DO NOW")
    print("=" * 80)
    print()
    
    if len(real_addresses) < 6:
        print("📌 RECOMMENDED: Add 3 more whales (Ranks #2, #3, #4)")
        print()
        print("   Quick guide:")
        print("   → Read: QUICK_START_WHALES.md")
        print("   → Run: python3 scripts/add_whale_helper.py")
        print()
        print("   Time: 10 minutes")
        print("   Benefit: 2X signal strength! 🔥")
        print()
    
    print("📌 START TRACKING NOW:")
    print()
    print("   # Collect whale data")
    print("   python3 scripts/collect_whale_data.py")
    print()
    print("   # Calculate flow metrics")
    print("   python3 scripts/calculate_flow_metrics.py")
    print()
    print("   # Generate Agent 04 factors")
    print("   python3 scripts/populate_agent04_factors.py")
    print()
    print("   # Test Agent 04")
    print("   python3 scripts/test_agent04_with_real_data.py")
    print()
    
    print("=" * 80)
    print("📚 HELPFUL DOCS")
    print("=" * 80)
    print()
    print("   QUICK_START_WHALES.md        → Add 3 whales in 10 min")
    print("   WHALE_TRACKING_READY.md       → Complete guide")
    print("   WHALES_ADDED_SUMMARY.md       → What we just did")
    print()
    
    print("=" * 80)
    print("✅ SYSTEM READY!")
    print("=" * 80)
    print()
    
    if len(real_addresses) >= 3:
        print("🎉 You have whales configured! Start collecting data or add more whales.")
    else:
        print("⚠️  Add more whales to improve signal quality!")
    
    print()


if __name__ == "__main__":
    main()
