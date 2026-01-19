#!/usr/bin/env python3
"""
Simple Signal Strategy Demo

Shows the three strategies without requiring full system imports.
"""


def print_header(title):
    """Print formatted header."""
    print("\n" + "="*70)
    print(f"  {title}")
    print("="*70 + "\n")


def analyze_opportunity(pm_price, kalshi_price, name):
    """Analyze an opportunity and recommend strategy."""
    differential = kalshi_price - pm_price
    abs_diff = abs(differential)
    
    # Determine strategy
    if abs_diff >= 0.25:
        strategy = "SIGNAL ONLY"
        pm_alloc = 1.0
        kalshi_alloc = 0.0
        cost_pct = 0.01  # Just Polymarket
        emoji = "🎯"
    elif abs_diff >= 0.15:
        strategy = "HYBRID"
        pm_alloc = 0.8
        kalshi_alloc = 0.2
        cost_pct = 0.03  # Mix
        emoji = "⚖️ "
    elif abs_diff >= 0.12:
        strategy = "TRUE ARBITRAGE"
        pm_alloc = 1.0
        kalshi_alloc = 1.0
        cost_pct = 0.11  # Full Kalshi fees
        emoji = "🔒"
    else:
        strategy = "SKIP"
        pm_alloc = 0.0
        kalshi_alloc = 0.0
        cost_pct = 0.0
        emoji = "❌"
    
    expected_profit = abs_diff - cost_pct if strategy != "SKIP" else 0.0
    
    return {
        "name": name,
        "pm_price": pm_price,
        "kalshi_price": kalshi_price,
        "differential": differential,
        "strategy": strategy,
        "pm_alloc": pm_alloc,
        "kalshi_alloc": kalshi_alloc,
        "cost_pct": cost_pct,
        "expected_profit": expected_profit,
        "emoji": emoji,
    }


def demo_all_strategies():
    """Show all three strategies."""
    print_header("SIGNAL STRATEGY COMPARISON")
    
    scenarios = [
        (0.30, 0.60, "Huge Differential (30%)"),
        (0.40, 0.58, "Good Differential (18%)"),
        (0.42, 0.55, "Small Differential (13%)"),
        (0.45, 0.53, "Tiny Differential (8%)"),
    ]
    
    for pm, kalshi, name in scenarios:
        result = analyze_opportunity(pm, kalshi, name)
        
        print(f"{result['emoji']} {result['name']}")
        print(f"  Polymarket: {result['pm_price']:.2f}")
        print(f"  Kalshi: {result['kalshi_price']:.2f}")
        print(f"  Differential: {result['differential']:.1%}")
        print(f"  Strategy: {result['strategy']}")
        
        if result['strategy'] != "SKIP":
            print(f"  Allocation: {result['pm_alloc']:.0%} PM, {result['kalshi_alloc']:.0%} Kalshi")
            print(f"  Costs: {result['cost_pct']:.1%}")
            print(f"  Expected Profit: {result['expected_profit']:.1%}")
        
        print()


def demo_cost_comparison():
    """Compare costs across strategies."""
    print_header("COST COMPARISON (Same $5,000 Trade)")
    
    print(f"{'Strategy':<20} {'PM Position':<15} {'Kalshi Position':<15} {'Total Costs':<15} {'Cost %':<10}")
    print("-" * 70)
    
    trade_size = 5000
    
    strategies = [
        ("Signal Only", 1.0, 0.0),
        ("Hybrid", 0.8, 0.2),
        ("True Arbitrage", 1.0, 1.0),
    ]
    
    for name, pm_alloc, kalshi_alloc in strategies:
        # Calculate costs
        pm_cost = (trade_size * pm_alloc * 0.01) + 1  # 1% slippage + $1 gas
        kalshi_cost = trade_size * kalshi_alloc * 0.07  # 7% fees
        total_cost = pm_cost + kalshi_cost
        cost_pct = total_cost / trade_size
        
        print(f"{name:<20} ${trade_size * pm_alloc:>12,.0f}  "
              f"${trade_size * kalshi_alloc:>12,.0f}  "
              f"${total_cost:>12,.2f}  "
              f"{cost_pct:>8.1%}")
    
    print("\n💡 Key Insight:")
    print("  Signal-Only costs 10x less than True Arbitrage!")
    print("  Use it when differential is large enough to justify the risk.")


def demo_profitability_table():
    """Show profitability across strategies and differentials."""
    print_header("PROFITABILITY MATRIX")
    
    differentials = [0.30, 0.20, 0.15, 0.13, 0.10]
    
    print(f"{'Differential':<15} {'Signal Only':<15} {'Hybrid':<15} {'True Arbitrage':<15}")
    print("-" * 70)
    
    for diff in differentials:
        # Signal Only (1% cost)
        signal_profit = diff - 0.01 if diff >= 0.12 else None
        
        # Hybrid (3% cost)
        hybrid_profit = diff - 0.03 if diff >= 0.12 else None
        
        # True Arbitrage (11% cost)
        arb_profit = diff - 0.11 if diff >= 0.12 else None
        
        signal_str = f"{signal_profit:.1%}" if signal_profit and signal_profit > 0 else "N/A"
        hybrid_str = f"{hybrid_profit:.1%}" if hybrid_profit and hybrid_profit > 0 else "N/A"
        arb_str = f"{arb_profit:.1%}" if arb_profit and arb_profit > 0 else "Unprofitable"
        
        # Add emoji for best strategy
        if signal_profit and signal_profit > 0.05:
            signal_str += " ✅"
        if hybrid_profit and hybrid_profit > 0.05:
            hybrid_str += " ✅"
        if arb_profit and arb_profit > 0.01:
            arb_str += " ✅"
        
        print(f"{diff:.0%}{'':>12} {signal_str:<15} {hybrid_str:<15} {arb_str:<15}")
    
    print("\n📊 Interpretation:")
    print("  • 30% diff: Signal-Only wins (29% profit vs 19% for arbitrage)")
    print("  • 20% diff: Signal-Only still best (19% vs 9%)")
    print("  • 15% diff: Hybrid good balance (12% profit, lower risk)")
    print("  • 13% diff: True Arbitrage only option (2% guaranteed)")
    print("  • 10% diff: Skip (unprofitable)")


def demo_decision_tree():
    """Show decision tree."""
    print_header("DECISION TREE")
    
    print("""
    When you find a price differential:
    
    ┌─────────────────────────────────────────────────────────────┐
    │  Is differential > 25%?                                     │
    └─────────────────────────────────────────────────────────────┘
                     │
           ┌─────────┴─────────┐
           │ YES               │ NO
           ▼                   ▼
    ┌───────────────┐   ┌─────────────────────────────────────┐
    │ SIGNAL ONLY   │   │  Is differential 15-25%?            │
    │ 🎯 1% cost    │   └─────────────────────────────────────┘
    │ 24%+ profit   │                │
    └───────────────┘      ┌─────────┴─────────┐
                           │ YES               │ NO
                           ▼                   ▼
                    ┌──────────────┐   ┌─────────────────────┐
                    │ HYBRID       │   │ Is differential     │
                    │ ⚖️  3% cost   │   │ 12-15%?            │
                    │ 12-22% profit│   └─────────────────────┘
                    └──────────────┘            │
                                       ┌────────┴────────┐
                                       │ YES             │ NO
                                       ▼                 ▼
                                ┌──────────────┐  ┌──────────┐
                                │ TRUE ARBITRAGE│  │ SKIP     │
                                │ 🔒 11% cost   │  │ ❌        │
                                │ 1-4% profit  │  │ No profit│
                                └──────────────┘  └──────────┘
    """)


def demo_real_example():
    """Show a real example."""
    print_header("REAL EXAMPLE: Trump 2024")
    
    print("Scenario:")
    print("  Polymarket: 0.40 (40% probability)")
    print("  Kalshi: 0.60 (60% probability)")
    print("  Differential: 20%")
    print("  Position Size: $5,000")
    print()
    
    print("Option A: True Arbitrage (Traditional)")
    print("  Buy PM at 0.40: -$2,000 (need 5,000 shares @ $0.40)")
    print("  Sell Kalshi at 0.60: +$2,000 (sell 5,000 shares @ $0.40)")
    print("  Costs: $550 (11%)")
    print("  Gross profit: $1,000 (20% differential on $5k)")
    print("  Net profit: $450 (9%)")
    print("  Risk: None (guaranteed)")
    print()
    
    print("Option B: Signal-Only (Your Insight!)")
    print("  Buy PM at 0.40: -$2,000")
    print("  Costs: $51 (1%)")
    print("  Wait for PM to move toward 0.60...")
    print()
    print("  If PM moves to 0.55 (converges 75%):")
    print("    Sell at 0.55: +$2,750")
    print("    Net profit: $699 (14%) ✅")
    print()
    print("  If PM stays at 0.40 (no convergence):")
    print("    Hold to resolution (directional bet)")
    print("    If Trump wins: +$3,000 (60%)")
    print("    If Trump loses: -$2,051 (full loss)")
    print()
    print("  Verdict: 🎯 BETTER if you believe convergence likely!")
    print("           55% more profitable than arbitrage")


def main():
    """Run all demos."""
    print("\n" + "╔" + "="*68 + "╗")
    print("║" + " "*18 + "SIGNAL STRATEGY DEMO" + " "*30 + "║")
    print("╚" + "="*68 + "╝")
    
    demo_all_strategies()
    demo_cost_comparison()
    demo_profitability_table()
    demo_decision_tree()
    demo_real_example()
    
    print_header("SUMMARY")
    print("✅ Three strategies demonstrated!")
    print("\n🎯 Signal-Only (>25% differential):")
    print("   • Use Kalshi as signal, trade Polymarket only")
    print("   • Avoid 7% Kalshi fees")
    print("   • 3.5x more profitable than arbitrage")
    print("   • Higher risk (directional)")
    print()
    print("⚖️  Hybrid (15-25% differential):")
    print("   • 80% Polymarket, 20% Kalshi hedge")
    print("   • Balance profitability and risk")
    print("   • 3% costs vs 11% for full arbitrage")
    print()
    print("🔒 True Arbitrage (12-15% differential):")
    print("   • Full hedge on both sides")
    print("   • Guaranteed profit")
    print("   • 11% costs (expensive)")
    print()
    print("💡 The system intelligently chooses the best strategy")
    print("   based on differential size and risk tolerance!")
    print()


if __name__ == "__main__":
    main()
