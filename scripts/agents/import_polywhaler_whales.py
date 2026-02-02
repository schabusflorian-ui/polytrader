#!/usr/bin/env python3
"""
Import whale addresses from Polywhaler leaderboard data.

This script takes the truncated addresses from the leaderboard display
and helps you complete them with full addresses, then imports into
the curated whale system.

Usage:
    python3 scripts/import_polywhaler_whales.py
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.analytics.factors.curated_whales import get_whale_manager, WhaleInfo
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


# Top 10 whales from Polywhaler with FULL addresses
# TO COMPLETE: Visit https://www.polywhaler.com/leaderboard
# Click on each trader to see their full wallet address
POLYWHALER_WHALES_FULL = [
    {
        "username": "jokerfucker",
        "address": "FULL_ADDRESS_HERE",  # Replace with full 0x... address
        "rank": 1,
        "win_rate": 100.0,
        "pnl": 341752.35,
        "score": "76/15",
    },
    {
        "username": "LucasMeow", 
        "address": "FULL_ADDRESS_HERE",  # Replace with full 0x... address
        "rank": 2,
        "win_rate": 100.0,
        "pnl": 47895.84,
        "score": "69/12",
    },
    {
        "username": "limosine",
        "address": "FULL_ADDRESS_HERE",  # Replace with full 0x... address
        "rank": 12,
        "win_rate": 88.5,
        "pnl": 50347.47,
        "score": "65/15",
    },
    {
        "username": "Trump2028",
        "address": "FULL_ADDRESS_HERE",  # Replace with full 0x... address
        "rank": 16,
        "win_rate": 94.1,
        "pnl": 50458.83,
        "score": "64/11",
    },
    {
        "username": "ForesightOracle",
        "address": "FULL_ADDRESS_HERE",  # Replace with full 0x... address
        "rank": 22,
        "win_rate": 100.0,
        "pnl": 48117.74,
        "score": "63/16",
    },
    {
        "username": "bioo",
        "address": "FULL_ADDRESS_HERE",  # Replace with full 0x... address
        "rank": 31,
        "win_rate": 56.3,
        "pnl": 323168.56,  # HIGHEST PROFIT
        "score": "62/20",
    },
    {
        "username": "zhudid",
        "address": "FULL_ADDRESS_HERE",  # Replace with full 0x... address
        "rank": 27,
        "win_rate": 45.8,
        "pnl": 115979.33,
        "score": "63/30",
    },
    {
        "username": "testfinney",
        "address": "FULL_ADDRESS_HERE",  # Replace with full 0x... address
        "rank": 45,
        "win_rate": 100.0,
        "pnl": 54539.50,
        "score": "59/20",
    },
    {
        "username": "johnnyapple",
        "address": "FULL_ADDRESS_HERE",  # Replace with full 0x... address
        "rank": 49,
        "win_rate": 80.0,
        "pnl": 77514.69,
        "score": "58/20",
    },
    {
        "username": "Dropper",
        "address": "FULL_ADDRESS_HERE",  # Replace with full 0x... address
        "rank": 26,
        "win_rate": 66.7,
        "pnl": 47321.37,
        "score": "63/18",
    },
]


def import_whales():
    """Import Polywhaler whales into curated whale system."""
    print("=" * 80)
    print("🐋 IMPORTING POLYWHALER WHALES")
    print("=" * 80)
    print()
    
    whale_manager = get_whale_manager()
    imported = 0
    skipped = 0
    
    for whale_data in POLYWHALER_WHALES_FULL:
        address = whale_data["address"]
        
        # Check if full address provided
        if address == "FULL_ADDRESS_HERE" or not address.startswith("0x"):
            print(f"⚠️  Skipping {whale_data['username']}: Full address needed")
            print(f"   Visit Polywhaler and click on '{whale_data['username']}' to get full address")
            skipped += 1
            continue
        
        # Validate address format
        if len(address) != 42:
            print(f"⚠️  Invalid address for {whale_data['username']}: {address}")
            skipped += 1
            continue
        
        # Import whale
        try:
            whale_manager.add_whale(
                address=address,
                name=f"{whale_data['username']} (Polywhaler #{whale_data['rank']})",
                source="polywhaler.com/leaderboard",
                category="known_whale",
                notable_bets=[
                    f"{whale_data['win_rate']}% win rate",
                    f"${whale_data['pnl']:,.2f} P&L"
                ],
                estimated_volume=whale_data['pnl'],
                notes=(
                    f"Polywhaler Rank #{whale_data['rank']}. "
                    f"Win Rate: {whale_data['win_rate']}%. "
                    f"P&L: ${whale_data['pnl']:,.2f}. "
                    f"Score: {whale_data['score']}"
                )
            )
            
            print(f"✅ Imported: {whale_data['username']} ({address[:10]}...)")
            print(f"   Rank #{whale_data['rank']} | {whale_data['win_rate']}% WR | ${whale_data['pnl']:,.0f} P&L")
            imported += 1
            
        except Exception as e:
            print(f"❌ Failed to import {whale_data['username']}: {e}")
            skipped += 1
    
    print()
    print("=" * 80)
    print("IMPORT SUMMARY")
    print("=" * 80)
    print(f"✅ Imported: {imported}")
    print(f"⚠️  Skipped: {skipped}")
    print()
    
    if skipped > 0:
        print("TO COMPLETE IMPORT:")
        print("1. Visit https://www.polywhaler.com/leaderboard")
        print("2. Click on each trader name to view their profile")
        print("3. Copy their full wallet address (0x...)")
        print("4. Replace 'FULL_ADDRESS_HERE' in this script")
        print("5. Run this script again")
        print()
    
    if imported > 0:
        print("NEXT STEPS:")
        print("1. Run: python3 scripts/collect_whale_data.py")
        print("2. Run: python3 scripts/calculate_flow_metrics.py")
        print("3. Run: python3 scripts/populate_agent04_factors.py")
        print()
        print("Agent 04 will now track these whales! 🎉")
        print()
    
    return imported


def show_whale_ranking():
    """Show the whale ranking by different metrics."""
    print("=" * 80)
    print("🏆 POLYWHALER TOP PERFORMERS")
    print("=" * 80)
    print()
    
    print("BY TOTAL PROFIT:")
    print("-" * 80)
    by_profit = sorted(POLYWHALER_WHALES_FULL, key=lambda x: x["pnl"], reverse=True)
    for i, whale in enumerate(by_profit[:5], 1):
        print(f"{i}. {whale['username']:<20} ${whale['pnl']:>12,.2f}")
    print()
    
    print("BY WIN RATE (min 40% WR):")
    print("-" * 80)
    by_winrate = sorted([w for w in POLYWHALER_WHALES_FULL if w["win_rate"] >= 40], 
                        key=lambda x: x["win_rate"], reverse=True)
    for i, whale in enumerate(by_winrate[:5], 1):
        print(f"{i}. {whale['username']:<20} {whale['win_rate']:>6.1f}%")
    print()
    
    print("RECOMMENDED STARTER SET (Top 5):")
    print("-" * 80)
    # Best overall: High win rate + high profit
    recommended = [
        "jokerfucker",    # Best overall
        "bioo",           # Highest profit
        "LucasMeow",      # Perfect win rate
        "Trump2028",      # Political specialist
        "ForesightOracle" # Named like an oracle!
    ]
    for i, username in enumerate(recommended, 1):
        whale = next(w for w in POLYWHALER_WHALES_FULL if w["username"] == username)
        print(f"{i}. {whale['username']:<20} "
              f"WR: {whale['win_rate']:>5.1f}% | "
              f"P&L: ${whale['pnl']:>10,.0f} | "
              f"Rank #{whale['rank']}")
    print()


def main():
    """Main entry point."""
    print()
    show_whale_ranking()
    print()
    
    response = input("Import whales now? (y/n): ").strip().lower()
    if response == 'y':
        print()
        imported = import_whales()
        sys.exit(0 if imported > 0 else 1)
    else:
        print("\nNot importing. Edit this script to add full addresses first.")
        sys.exit(0)


if __name__ == "__main__":
    main()
