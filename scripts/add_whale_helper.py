#!/usr/bin/env python3
"""
Interactive helper to add new whales to curated_whales.py

Makes it super easy to add whales by generating the code for you!
"""

import sys


def generate_whale_entry(
    address: str,
    name: str,
    rank: int,
    profit: float,
    volume: float,
    source: str = "polymarket.com/leaderboard",
    win_rate: float = None,
    notes: str = None
):
    """Generate WhaleInfo entry code."""
    
    # Format profit and volume in millions
    profit_m = profit / 1_000_000
    volume_m = volume / 1_000_000
    
    # Build notable bets
    notable_bets = [f"Rank #{rank} trader"]
    if win_rate:
        notable_bets.append(f"Win rate: {win_rate}%")
    notable_bets.append(f"+${profit_m:.1f}M profit")
    
    # Build notes
    if notes is None:
        notes = f"RANK #{rank}. Total P&L: +${profit:,.0f}. Volume: ${volume:,.0f}."
        if win_rate:
            notes += f" Win Rate: {win_rate}%."
    
    # Format notable_bets for code
    notable_bets_str = ",\n            ".join(f'"{bet}"' for bet in notable_bets)
    
    # Generate code
    code = f'''    "{address}": WhaleInfo(
        address="{address}",
        name="{name}",
        source="{source}",
        notable_bets=[
            {notable_bets_str}
        ],
        estimated_volume={int(volume)},
        notes="{notes}"
    ),'''
    
    return code


def show_instructions():
    """Show instructions for adding whales."""
    print("\n" + "=" * 80)
    print("🐋 WHALE ADDITION HELPER")
    print("=" * 80)
    print()
    print("This helper generates the code to add whales to curated_whales.py")
    print()
    print("=" * 80)
    print("📋 QUICK COPY-PASTE WHALES (Already formatted for you!)")
    print("=" * 80)
    print()
    print("Just visit https://polymarket.com/leaderboard/overall/all/profit")
    print("Click on these traders, copy their addresses, then paste the code below!")
    print()


def generate_top_whales():
    """Generate entries for known top whales (just need addresses!)."""
    
    # Top whales we know about from the leaderboard
    top_whales = [
        {
            "name": "Fredi9999 (Rank #2)",
            "rank": 2,
            "profit": 16_600_000,
            "volume": 76_000_000,
            "address": "PASTE_ADDRESS_HERE"
        },
        {
            "name": "Len9311238 (Rank #3)",
            "rank": 3,
            "profit": 8_700_000,
            "volume": 16_000_000,
            "address": "PASTE_ADDRESS_HERE"
        },
        {
            "name": "zxgngl (Rank #4)",
            "rank": 4,
            "profit": 7_800_000,
            "volume": 40_000_000,
            "address": "PASTE_ADDRESS_HERE"
        },
        {
            "name": "RepTrump (Rank #5)",
            "rank": 5,
            "profit": 7_500_000,
            "volume": 13_000_000,
            "address": "PASTE_ADDRESS_HERE"
        },
        {
            "name": "kch123 (Rank #6)",
            "rank": 6,
            "profit": 6_700_000,
            "volume": 194_000_000,
            "address": "PASTE_ADDRESS_HERE"
        },
        {
            "name": "PrincessCaro (Rank #7)",
            "rank": 7,
            "profit": 6_000_000,
            "volume": 23_000_000,
            "address": "PASTE_ADDRESS_HERE"
        },
        {
            "name": "walletmobile (Rank #8)",
            "rank": 8,
            "profit": 5_900_000,
            "volume": 32_000_000,
            "address": "PASTE_ADDRESS_HERE"
        },
        {
            "name": "BetTom42 (Rank #9)",
            "rank": 9,
            "profit": 5_600_000,
            "volume": 11_000_000,
            "address": "PASTE_ADDRESS_HERE"
        },
        {
            "name": "mikatrade77 (Rank #10)",
            "rank": 10,
            "profit": 5_100_000,
            "volume": 10_000_000,
            "address": "PASTE_ADDRESS_HERE"
        },
    ]
    
    print("🔥 TOP 10 BY PROFIT (Ranks #2-#10)")
    print("=" * 80)
    print()
    print("1. Visit: https://polymarket.com/leaderboard/overall/all/profit")
    print("2. Click on each trader name below")
    print("3. Copy their wallet address")
    print("4. Replace 'PASTE_ADDRESS_HERE' below")
    print("5. Copy the entire block into KNOWN_WHALES in curated_whales.py")
    print()
    print("-" * 80)
    print()
    
    for whale in top_whales:
        code = generate_whale_entry(
            address=whale["address"],
            name=whale["name"],
            rank=whale["rank"],
            profit=whale["profit"],
            volume=whale["volume"]
        )
        print(code)
        print()
    
    print("-" * 80)
    print()


def generate_volume_whales():
    """Generate entries for high-volume whales."""
    
    volume_whales = [
        {
            "name": "gmanas (Rank #20)",
            "rank": 20,
            "profit": 3_100_000,
            "volume": 302_000_000,
            "address": "PASTE_ADDRESS_HERE"
        },
        {
            "name": "swisstony (Rank #15)",
            "rank": 15,
            "profit": 3_900_000,
            "volume": 265_000_000,
            "address": "PASTE_ADDRESS_HERE"
        },
    ]
    
    print()
    print("🚀 TOP VOLUME TRADERS (For flow analysis)")
    print("=" * 80)
    print()
    print("These traders have massive volume = excellent for order flow analysis!")
    print()
    print("-" * 80)
    print()
    
    for whale in volume_whales:
        code = generate_whale_entry(
            address=whale["address"],
            name=whale["name"],
            rank=whale["rank"],
            profit=whale["profit"],
            volume=whale["volume"]
        )
        print(code)
        print()
    
    print("-" * 80)
    print()


def show_custom_entry():
    """Show how to create custom entry."""
    print()
    print("📝 CUSTOM ENTRY TEMPLATE")
    print("=" * 80)
    print()
    print("If you find a whale not listed above, use this template:")
    print()
    print('''    "0xYOUR_ADDRESS_HERE": WhaleInfo(
        address="0xYOUR_ADDRESS_HERE",
        name="TraderName (Rank #X or description)",
        source="polymarket.com/leaderboard",  # or "polywhaler.com"
        notable_bets=[
            "Description of their strategy",
            "Notable wins or characteristics"
        ],
        estimated_volume=VOLUME_NUMBER,  # Total volume traded
        notes="Any additional context. Rank, P&L, win rate, etc."
    ),''')
    print()


def show_instructions_after():
    """Show what to do after generating code."""
    print()
    print("=" * 80)
    print("✅ AFTER ADDING WHALES")
    print("=" * 80)
    print()
    print("1. Open: src/polytrader/analytics/factors/curated_whales.py")
    print()
    print("2. Find the KNOWN_WHALES dictionary")
    print()
    print("3. Paste the generated whale entries (with real addresses!)")
    print()
    print("4. Save the file")
    print()
    print("5. Run: python3 scripts/collect_whale_data.py")
    print()
    print("6. Run: python3 scripts/test_agent04_with_real_data.py")
    print()
    print("Done! 🎉")
    print()


def main():
    """Main entry point."""
    show_instructions()
    generate_top_whales()
    generate_volume_whales()
    show_custom_entry()
    show_instructions_after()
    
    print("=" * 80)
    print("💡 PRO TIP")
    print("=" * 80)
    print()
    print("Start with Ranks #2, #3, #4 (Fredi9999, Len9311238, zxgngl)")
    print("These are the most profitable after Theo4 (who we already have!)")
    print()
    print("Total time: ~15 minutes to add 3 whales")
    print("Total benefit: +$33M profit coverage, 6 whales total! 🚀")
    print()
    print("=" * 80)


if __name__ == "__main__":
    main()
