#!/usr/bin/env python3
"""Scan for liquidity reward opportunities for Agent 6."""

from decimal import Decimal
from polytrader.revenue.liquidity_rewards import LiquidityRewardTracker


def scan_reward_opportunities():
    """Scan markets and identify potential reward opportunities."""
    
    print("=" * 70)
    print("🎁 LIQUIDITY REWARD OPPORTUNITIES SCANNER")
    print("=" * 70)
    print()
    
    tracker = LiquidityRewardTracker()
    
    # Show registered programs
    print("📋 REGISTERED REWARD PROGRAMS:")
    print("-" * 70)
    if tracker.active_programs:
        for market_id, program in tracker.active_programs.items():
            print(f"  Market: {market_id}")
            print(f"    Pool Size: ${program['reward_pool']:,.2f}")
            duration = (program['end_date'] - program['start_date']).days
            print(f"    Duration: {duration} days")
            print(f"    Min Liquidity Share: {program['min_liquidity_share']:.1%}")
            print()
    else:
        print("  ⚠️  No reward programs registered yet!")
        print()
        print("  💡 HOW TO ADD PROGRAMS:")
        print("     When you discover a liquidity reward program on Polymarket:")
        print("     1. Check Discord/Twitter for announcements")
        print("     2. Register it in LiquidityRewardTracker")
        print("     3. Run this script again to see calculations")
        print()
        print("  📚 Example Registration:")
        print("     tracker.register_reward_program(")
        print("         market_id='0x123...',")
        print("         reward_pool_size=50000,")
        print("         min_liquidity_usd=1000,")
        print("         duration_days=60")
        print("     )")
        print()
    
    # Show how to find high-potential markets
    print("=" * 70)
    print("🔍 HOW TO FIND REWARD OPPORTUNITIES")
    print("=" * 70)
    print()
    print("1. 📱 Monitor Polymarket Channels:")
    print("   - Discord: https://discord.gg/polymarket")
    print("   - Twitter: @PolymarketHQ")
    print("   - Blog: https://polymarket.com/blog")
    print()
    print("2. 🎯 Look for These Signals:")
    print("   - \"Liquidity mining\" announcements")
    print("   - \"Market maker incentives\"")
    print("   - \"Reward program\" launches")
    print()
    print("3. 📊 Target Market Characteristics:")
    print("   - High volume (>$50k/day)")
    print("   - Low liquidity (<$100k total)")
    print("   - Important/trending topics")
    print("   - Long duration until resolution")
    print()
    print("4. ⚡ Act Fast:")
    print("   - Early participants get higher share")
    print("   - Competition increases over time")
    print("   - First 24-48 hours are key")
    print()
    
    # Reward calculation examples
    print("=" * 70)
    print("💰 REWARD POTENTIAL EXAMPLES")
    print("=" * 70)
    print()
    
    # Example scenarios
    scenarios = [
        {
            "name": "Small Program",
            "pool": Decimal("5000"),
            "our_liquidity": Decimal("10000"),
            "total_liquidity": Decimal("50000"),
            "duration": 30,
        },
        {
            "name": "Medium Program",
            "pool": Decimal("25000"),
            "our_liquidity": Decimal("25000"),
            "total_liquidity": Decimal("100000"),
            "duration": 60,
        },
        {
            "name": "Large Program",
            "pool": Decimal("100000"),
            "our_liquidity": Decimal("50000"),
            "total_liquidity": Decimal("200000"),
            "duration": 90,
        },
    ]
    
    for scenario in scenarios:
        print(f"📊 {scenario['name']}:")
        print(f"   Reward Pool: ${scenario['pool']:,.0f}")
        print(f"   Our Liquidity: ${scenario['our_liquidity']:,.0f}")
        print(f"   Total Liquidity: ${scenario['total_liquidity']:,.0f}")
        print(f"   Duration: {scenario['duration']} days")
        
        # Calculate our share
        our_share = scenario['our_liquidity'] / scenario['total_liquidity']
        expected_reward = scenario['pool'] * our_share
        daily_reward = expected_reward / Decimal(str(scenario['duration']))
        apr = float(expected_reward / scenario['our_liquidity']) * (365 / scenario['duration']) * 100
        
        print(f"   → Our Share: {our_share:.1%}")
        print(f"   → Expected Reward: ${expected_reward:,.2f}")
        print(f"   → Daily Reward: ${daily_reward:,.2f}")
        print(f"   → Effective APR: {apr:.1f}%")
        print()
    
    print("=" * 70)
    print("💡 KEY INSIGHTS")
    print("=" * 70)
    print("✅ Rewards = FREE MONEY for providing liquidity you'd provide anyway")
    print("✅ Stack with spreads + rebates for triple alpha")
    print("✅ Early participation = higher share (less competition)")
    print("✅ APRs often 20-100%+ on locked capital")
    print()
    print("🎯 ACTION ITEMS:")
    print("   1. Monitor Polymarket Discord/Twitter for new programs")
    print("   2. Register programs in LiquidityRewardTracker")
    print("   3. Target these markets with LiquidityFarmingStrategy")
    print()


if __name__ == "__main__":
    scan_reward_opportunities()
