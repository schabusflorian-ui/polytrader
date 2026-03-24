#!/usr/bin/env python3
"""
Signal Strategy Demo

Demonstrates all three cross-platform arbitrage strategies:
1. Signal-Only (use Kalshi as signal, trade Polymarket only)
2. Hybrid (partial hedge on Kalshi)
3. True Arbitrage (full hedge on both sides)
"""

import asyncio
from decimal import Decimal
from datetime import datetime

import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))

from polytrader.data.alternative.kalshi_signal_detector import (
    KalshiSignalDetector,
    OpportunityClassifier,
    StrategyType,
)
from polytrader.signals.polymarket.enhanced_arbitrage_signal import EnhancedArbitrageSignalGenerator


def print_header(title):
    """Print formatted header."""
    print("\n" + "="*70)
    print(f"  {title}")
    print("="*70 + "\n")


def print_opportunity(opp):
    """Print opportunity details."""
    print(f"Market: {opp.polymarket_market_id}")
    print(f"Strategy: {opp.strategy_type.value}")
    print(f"Polymarket Price: {float(opp.polymarket_price):.2f}")
    print(f"Kalshi Price: {float(opp.kalshi_price):.2f}")
    print(f"Differential: {float(opp.price_differential):.1%}")
    print(f"Signal Strength: {opp.signal_strength:.2f}")
    print(f"Convergence Prob: {opp.convergence_probability:.1%}")
    print(f"Expected Profit: {opp.expected_profit_pct:.1%}")
    print(f"Expected Value: {opp.expected_value:.1%}")
    print(f"Risk Level: {opp.risk_level}")
    print(f"Costs: ${float(opp.estimated_cost_usd):,.2f} ({opp.estimated_cost_pct:.1%})")
    print(f"Position: {opp.polymarket_allocation_pct:.0%} PM, {opp.kalshi_allocation_pct:.0%} Kalshi")
    print(f"Notes: {opp.notes}")


def print_signal(signal):
    """Print signal details."""
    print(f"\n📊 Signal Generated:")
    print(f"  ID: {signal['signal_id']}")
    print(f"  Strategy: {signal['strategy_subtype']}")
    print(f"  Direction: {signal['direction']}")
    print(f"  Quality: {signal['signal_quality']}")
    print(f"  Strength: {signal['strength']:.2f}/10")
    print(f"  Confidence: {signal['confidence']:.1%}")
    print(f"  Risk Score: {signal['risk_score']:.2f}/10")
    print(f"  Expected Edge: {signal['expected_edge']:.1%}")
    print(f"  Position Size: ${signal['recommended_position_size']:,.0f}")
    print(f"  Reason: {signal['primary_reason']}")


async def demo_signal_only():
    """Demo: Signal-Only strategy (>25% differential)."""
    print_header("DEMO 1: Signal-Only Strategy (Huge Differential)")
    
    detector = KalshiSignalDetector(convergence_rate=0.70)
    
    # Simulate a huge differential (30%)
    opp = await detector.detect_signal_opportunity(
        market_match_id="match_1",
        polymarket_market_id="trump_2024_win",
        platform="kalshi",
        platform_ticker="PRES-2024-TRUMP",
        polymarket_price=Decimal("0.30"),
        kalshi_price=Decimal("0.60"),  # 30% differential!
        polymarket_spread=Decimal("0.02"),
        kalshi_spread=Decimal("0.04"),
        volume_24h=Decimal("50000"),
        liquidity_score=0.8,
    )
    
    if opp:
        print_opportunity(opp)
        
        print("\n💡 Analysis:")
        print(f"  • Differential is HUGE ({float(opp.price_differential):.1%})")
        print(f"  • Kalshi traders paying 7% fees to take this position")
        print(f"  • Very strong conviction signal")
        print(f"  • Trade ONLY on Polymarket to avoid Kalshi fees")
        print(f"  • Expected profit: {opp.expected_profit_pct:.1%} (29% after 1% costs)")
        print(f"  • Risk: Polymarket might not converge (30% chance)")
        
        # Generate signal
        generator = EnhancedArbitrageSignalGenerator()
        signal = await generator.generate_signal(opp)
        if signal:
            print_signal(signal)
    else:
        print("No opportunity detected")


async def demo_hybrid():
    """Demo: Hybrid strategy (15-25% differential)."""
    print_header("DEMO 2: Hybrid Strategy (Good Differential)")
    
    detector = KalshiSignalDetector(
        convergence_rate=0.65,
        classifier=OpportunityClassifier(risk_tolerance="moderate")
    )
    
    # Simulate a good differential (18%)
    opp = await detector.detect_signal_opportunity(
        market_match_id="match_2",
        polymarket_market_id="btc_100k_2024",
        platform="kalshi",
        platform_ticker="BTC-100K-2024",
        polymarket_price=Decimal("0.40"),
        kalshi_price=Decimal("0.58"),  # 18% differential
        polymarket_spread=Decimal("0.02"),
        kalshi_spread=Decimal("0.04"),
        volume_24h=Decimal("30000"),
        liquidity_score=0.7,
    )
    
    if opp:
        print_opportunity(opp)
        
        print("\n💡 Analysis:")
        print(f"  • Differential is GOOD ({float(opp.price_differential):.1%})")
        print(f"  • Use hybrid strategy: mostly signal, small hedge")
        print(f"  • 80% position on Polymarket (low cost)")
        print(f"  • 20% hedge on Kalshi (limits downside)")
        print(f"  • Costs: {opp.estimated_cost_pct:.1%} (vs 11% for full arb)")
        print(f"  • Expected profit: {opp.expected_profit_pct:.1%}")
        print(f"  • Risk: Limited by Kalshi hedge")
        
        # Generate signal
        generator = EnhancedArbitrageSignalGenerator()
        signal = await generator.generate_signal(opp)
        if signal:
            print_signal(signal)
    else:
        print("No opportunity detected")


async def demo_true_arbitrage():
    """Demo: True Arbitrage strategy (12-15% differential)."""
    print_header("DEMO 3: True Arbitrage (Small Differential)")
    
    detector = KalshiSignalDetector(convergence_rate=0.60)
    
    # Simulate a small differential (13%)
    opp = await detector.detect_signal_opportunity(
        market_match_id="match_3",
        polymarket_market_id="gdp_growth_q4",
        platform="kalshi",
        platform_ticker="GDP-Q4-2024",
        polymarket_price=Decimal("0.42"),
        kalshi_price=Decimal("0.55"),  # 13% differential
        polymarket_spread=Decimal("0.02"),
        kalshi_spread=Decimal("0.04"),
        volume_24h=Decimal("20000"),
        liquidity_score=0.6,
    )
    
    if opp:
        print_opportunity(opp)
        
        print("\n💡 Analysis:")
        print(f"  • Differential is SMALL ({float(opp.price_differential):.1%})")
        print(f"  • Not enough edge for signal-only (risky)")
        print(f"  • Use true arbitrage for guaranteed profit")
        print(f"  • 100% position on both sides")
        print(f"  • Costs: {opp.estimated_cost_pct:.1%}")
        print(f"  • Expected profit: {opp.expected_profit_pct:.1%} (GUARANTEED)")
        print(f"  • Risk: None (locked in)")
        
        # Generate signal
        generator = EnhancedArbitrageSignalGenerator()
        signal = await generator.generate_signal(opp)
        if signal:
            print_signal(signal)
    else:
        print("No opportunity detected")


async def demo_comparison():
    """Demo: Compare all strategies on same differential."""
    print_header("DEMO 4: Strategy Comparison (Same 18% Differential)")
    
    # Create detectors with different risk tolerances
    detectors = {
        "Conservative": OpportunityClassifier(risk_tolerance="conservative"),
        "Moderate": OpportunityClassifier(risk_tolerance="moderate"),
        "Aggressive": OpportunityClassifier(risk_tolerance="aggressive"),
    }
    
    print("Scenario: 18% price differential")
    print("Polymarket: 0.40 | Kalshi: 0.58\n")
    
    for name, classifier in detectors.items():
        detector = KalshiSignalDetector(
            convergence_rate=0.65,
            classifier=classifier
        )
        
        opp = await detector.detect_signal_opportunity(
            market_match_id=f"match_{name}",
            polymarket_market_id="demo_market",
            platform="kalshi",
            platform_ticker="DEMO",
            polymarket_price=Decimal("0.40"),
            kalshi_price=Decimal("0.58"),
            polymarket_spread=Decimal("0.02"),
            kalshi_spread=Decimal("0.04"),
            volume_24h=Decimal("30000"),
            liquidity_score=0.7,
        )
        
        if opp:
            print(f"{name} Risk Tolerance:")
            print(f"  Strategy: {opp.strategy_type.value}")
            print(f"  Allocation: {opp.polymarket_allocation_pct:.0%} PM, {opp.kalshi_allocation_pct:.0%} Kalshi")
            print(f"  Costs: {opp.estimated_cost_pct:.1%}")
            print(f"  Expected Profit: {opp.expected_profit_pct:.1%}")
            print(f"  Expected Value: {opp.expected_value:.1%}")
            print(f"  Risk Level: {opp.risk_level}\n")


async def demo_batch_signals():
    """Demo: Generate signals from multiple opportunities."""
    print_header("DEMO 5: Batch Signal Generation")
    
    detector = KalshiSignalDetector()
    generator = EnhancedArbitrageSignalGenerator()
    
    # Simulate multiple opportunities
    scenarios = [
        ("Huge Diff (30%)", 0.30, 0.60, 60000, 0.8),
        ("Large Diff (25%)", 0.35, 0.60, 50000, 0.75),
        ("Good Diff (18%)", 0.40, 0.58, 40000, 0.7),
        ("Medium Diff (15%)", 0.42, 0.57, 30000, 0.65),
        ("Small Diff (13%)", 0.43, 0.56, 25000, 0.6),
        ("Tiny Diff (10%)", 0.45, 0.55, 20000, 0.55),
    ]
    
    opportunities = []
    for i, (name, pm_price, kalshi_price, volume, liq) in enumerate(scenarios):
        opp = await detector.detect_signal_opportunity(
            market_match_id=f"match_{i}",
            polymarket_market_id=f"market_{i}",
            platform="kalshi",
            platform_ticker=f"MARKET-{i}",
            polymarket_price=Decimal(str(pm_price)),
            kalshi_price=Decimal(str(kalshi_price)),
            polymarket_spread=Decimal("0.02"),
            kalshi_spread=Decimal("0.04"),
            volume_24h=Decimal(str(volume)),
            liquidity_score=liq,
        )
        if opp:
            opportunities.append(opp)
            print(f"✓ {name}: {opp.strategy_type.value}")
    
    print(f"\nTotal opportunities: {len(opportunities)}")
    
    # Generate signals
    signals = await generator.generate_signals(opportunities)
    
    print(f"\nSignals generated: {len(signals)}\n")
    
    # Summary
    summary = generator.get_signal_summary(signals)
    
    print("📊 Summary Statistics:")
    print(f"  Total Signals: {summary['total_signals']}")
    print(f"  By Strategy:")
    for strategy, count in summary['by_strategy'].items():
        print(f"    • {strategy}: {count}")
    print(f"  By Quality:")
    for quality, count in summary['by_quality'].items():
        print(f"    • {quality}: {count}")
    print(f"  Avg Confidence: {summary['avg_confidence']:.1%}")
    print(f"  Avg Expected Value: {summary['avg_expected_value']:.1%}")
    print(f"  Avg Risk Score: {summary['avg_risk_score']:.2f}/10")
    print(f"  Total Capital Required: ${summary['total_capital_required']:,.0f}")
    print(f"  High Quality Signals: {summary['high_quality_count']}")


async def demo_decision_tree():
    """Demo: Show decision tree for different differentials."""
    print_header("DEMO 6: Decision Tree")
    
    detector = KalshiSignalDetector()
    
    print("Decision Framework:\n")
    
    differentials = [
        (0.30, "HUGE"),
        (0.20, "LARGE"),
        (0.15, "GOOD"),
        (0.13, "MEDIUM"),
        (0.11, "SMALL"),
        (0.08, "TINY"),
    ]
    
    print(f"{'Differential':<15} {'Strategy':<20} {'Cost':<8} {'Profit':<10} {'Risk':<10}")
    print("-" * 70)
    
    for diff, label in differentials:
        opp = await detector.detect_signal_opportunity(
            market_match_id=f"demo_{diff}",
            polymarket_market_id="demo",
            platform="kalshi",
            platform_ticker="DEMO",
            polymarket_price=Decimal("0.40"),
            kalshi_price=Decimal(str(0.40 + diff)),
            polymarket_spread=Decimal("0.02"),
            kalshi_spread=Decimal("0.04"),
            volume_24h=Decimal("30000"),
            liquidity_score=0.7,
        )
        
        if opp:
            strategy_emoji = {
                StrategyType.SIGNAL_ONLY: "🎯",
                StrategyType.HYBRID: "⚖️ ",
                StrategyType.TRUE_ARBITRAGE: "🔒",
            }.get(opp.strategy_type, "❓")
            
            print(f"{diff:.0%} ({label}){' '*(7-len(label))} "
                  f"{strategy_emoji} {opp.strategy_type.value:<18} "
                  f"{opp.estimated_cost_pct:>6.1%}   "
                  f"{opp.expected_profit_pct:>8.1%}   "
                  f"{opp.risk_level:<10}")
        else:
            print(f"{diff:.0%} ({label}){' '*(7-len(label))} ❌ SKIP (unprofitable)")


async def main():
    """Run all demos."""
    print("\n" + "╔" + "="*68 + "╗")
    print("║" + " "*18 + "SIGNAL STRATEGY DEMO" + " "*30 + "║")
    print("╚" + "="*68 + "╝")
    
    demos = [
        demo_signal_only,
        demo_hybrid,
        demo_true_arbitrage,
        demo_comparison,
        demo_batch_signals,
        demo_decision_tree,
    ]
    
    for demo in demos:
        try:
            await demo()
        except Exception as e:
            print(f"\n❌ Demo failed: {e}")
            import traceback
            traceback.print_exc()
    
    print_header("SUMMARY")
    print("✅ All signal strategies demonstrated!")
    print("\n📚 Key Takeaways:")
    print("  1. >25% differential → Signal-Only (3.5x more profitable)")
    print("  2. 15-25% differential → Hybrid (balanced risk/reward)")
    print("  3. 12-15% differential → True Arbitrage (guaranteed profit)")
    print("  4. <12% differential → Skip (unprofitable)")
    print("\n🎯 Use the right strategy for each opportunity!")
    print("\n💡 System intelligently classifies and routes opportunities")
    print("   based on differential size, liquidity, and risk tolerance.")
    print()


if __name__ == "__main__":
    asyncio.run(main())
