#!/usr/bin/env python3
"""Calculate maker rebate potential for Agent 6."""

from decimal import Decimal
from polytrader.revenue.maker_rebates import MakerRebateTracker


def calculate_rebate_potential():
    """Calculate and display rebate potential at different volumes."""
    
    tracker = MakerRebateTracker()
    
    print("=" * 70)
    print("💰 MAKER REBATE POTENTIAL ANALYSIS")
    print("=" * 70)
    print()
    
    # Different volume scenarios
    volumes = [
        ("Conservative", Decimal("10000")),   # $10k/day
        ("Moderate", Decimal("50000")),       # $50k/day
        ("Aggressive", Decimal("100000")),    # $100k/day
        ("Very Aggressive", Decimal("500000")), # $500k/day
    ]
    
    for scenario_name, daily_volume in volumes:
        print(f"📊 {scenario_name} Trading Volume: ${daily_volume:,}/day")
        print("-" * 70)
        
        for tier_name, rebate_rate in tracker.rebate_rates.items():
            daily_rebate = daily_volume * rebate_rate
            monthly_rebate = daily_rebate * 30
            yearly_rebate = daily_rebate * 365
            
            print(f"  {tier_name.upper():15} ({rebate_rate * 10000:.1f} bps):")
            print(f"    Daily:   ${daily_rebate:>10,.2f}")
            print(f"    Monthly: ${monthly_rebate:>10,.2f}")
            print(f"    Yearly:  ${yearly_rebate:>10,.2f}")
        print()
    
    print("=" * 70)
    print("💡 KEY INSIGHTS")
    print("=" * 70)
    print("✅ Rebates = PURE ALPHA (paid by Polymarket, not counterparties)")
    print("✅ Stack with trading profits for better economics")
    print("✅ Higher tier markets = higher rebates")
    print("✅ Tier 1 markets give 2x rebates vs Tier 3")
    print()
    print("🎯 STRATEGY TIP:")
    print("   Focus on Tier 1 markets when possible!")
    print("   Even if spread is slightly tighter, rebates make up for it.")
    print()


if __name__ == "__main__":
    calculate_rebate_potential()
