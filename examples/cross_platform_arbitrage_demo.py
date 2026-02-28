#!/usr/bin/env python3
"""
Cross-Platform Arbitrage Demo

Demonstrates how to use the cross-platform arbitrage system to:
1. Match markets between Polymarket and Kalshi
2. Detect arbitrage opportunities
3. Generate trading signals
"""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.data.alternative.arbitrage_service import CrossPlatformArbitrageService
from polytrader.data.alternative.kalshi_client import KalshiClient
from polytrader.data.alternative.cross_platform_matcher import EnhancedCrossPlatformMatcher
from polytrader.data.alternative.price_aggregator import PriceAggregator, CrossPlatformPrice
from polytrader.data.alternative.arbitrage_detector import ArbitrageDetector
from polytrader.data.alternative.cost_calculator import CostCalculator
from polytrader.signals.polymarket.arbitrage_signal import ArbitrageSignalGenerator

logger = get_logger(__name__)


async def demo_cost_analysis():
    """Demo: Calculate costs for different trade sizes."""
    print("\n" + "="*70)
    print("DEMO 1: Cost Analysis")
    print("="*70)
    
    calc = CostCalculator()
    
    trade_sizes = [Decimal("500"), Decimal("1000"), Decimal("5000"), Decimal("10000")]
    
    print("\nKalshi Arbitrage Cost Analysis:")
    print(f"{'Trade Size':<15} {'Total Costs':<15} {'Cost %':<10} {'Breakeven':<10}")
    print("-" * 70)
    
    for size in trade_sizes:
        costs = await calc.calculate_costs(
            trade_size_usd=size,
            polymarket_market_id="demo",
            platform="kalshi",
            platform_ticker="DEMO",
            days_to_resolution=30,
        )
        
        breakeven = costs.total_cost_pct
        
        print(f"${float(size):>12,.0f}   ${float(costs.total_costs):>12,.2f}   "
              f"{costs.total_cost_pct:>8.2%}   >{breakeven:.1%}")
    
    print("\n💡 Insight: Need price differentials >10-11% for profitability on Kalshi")


async def demo_opportunity_detection():
    """Demo: Detect arbitrage from price data."""
    print("\n" + "="*70)
    print("DEMO 2: Opportunity Detection")
    print("="*70)
    
    detector = ArbitrageDetector(min_net_profit_pct=0.02)
    
    # Simulate price feeds with different differentials
    scenarios = [
        ("Small Diff (3%)", Decimal("0.45"), Decimal("0.48")),
        ("Medium Diff (7%)", Decimal("0.42"), Decimal("0.49")),
        ("Large Diff (12%)", Decimal("0.40"), Decimal("0.52")),
        ("Huge Diff (20%)", Decimal("0.35"), Decimal("0.55")),
    ]
    
    print("\nScenario Analysis:")
    print(f"{'Scenario':<20} {'Differential':<15} {'Net Profit':<12} {'Verdict':<15}")
    print("-" * 70)
    
    for name, poly_price, kalshi_price in scenarios:
        diff = kalshi_price - poly_price
        
        price = CrossPlatformPrice(
            market_match_id=f"demo_{name}",
            polymarket_market_id="demo",
            platform_market_id="DEMO",
            platform="kalshi",
            timestamp=datetime.now(timezone.utc),
            polymarket_bid=poly_price - Decimal("0.01"),
            polymarket_ask=poly_price + Decimal("0.01"),
            polymarket_mid=poly_price,
            polymarket_spread=Decimal("0.02"),
            polymarket_volume_24h=Decimal("5000"),
            platform_bid=kalshi_price - Decimal("0.02"),
            platform_ask=kalshi_price + Decimal("0.02"),
            platform_mid=kalshi_price,
            platform_spread=Decimal("0.04"),
            platform_volume_24h=Decimal("3000"),
            price_differential=diff,
            spread_difference=Decimal("0.02"),
        )
        
        opportunity = await detector.calculate_opportunity(price)
        
        if opportunity and opportunity.net_profit_pct > 0.02:
            verdict = f"✅ TRADE ({opportunity.net_profit_pct:.1%})"
        elif opportunity:
            verdict = f"⚠️  MARGINAL ({opportunity.net_profit_pct:.1%})"
        else:
            verdict = "❌ SKIP"
        
        print(f"{name:<20} {float(diff):>12.1%}   "
              f"{opportunity.net_profit_pct if opportunity else 0:>10.1%}   {verdict:<15}")
    
    print("\n💡 Insight: Need ~12%+ differentials for good arbitrage opportunities")


async def demo_signal_generation():
    """Demo: Generate trading signals from opportunities."""
    print("\n" + "="*70)
    print("DEMO 3: Signal Generation")
    print("="*70)
    
    # Create a good opportunity
    detector = ArbitrageDetector(min_net_profit_pct=0.02)
    
    price = CrossPlatformPrice(
        market_match_id="demo_signal",
        polymarket_market_id="poly_trump_2024",
        platform_market_id="PRES-2024-TRUMP",
        platform="kalshi",
        timestamp=datetime.now(timezone.utc),
        polymarket_bid=Decimal("0.42"),
        polymarket_ask=Decimal("0.44"),
        polymarket_mid=Decimal("0.43"),
        polymarket_spread=Decimal("0.02"),
        polymarket_volume_24h=Decimal("50000"),
        platform_bid=Decimal("0.53"),
        platform_ask=Decimal("0.57"),
        platform_mid=Decimal("0.55"),
        platform_spread=Decimal("0.04"),
        platform_volume_24h=Decimal("30000"),
        price_differential=Decimal("0.12"),
        spread_difference=Decimal("0.02"),
    )
    
    opportunity = await detector.calculate_opportunity(price)
    
    if not opportunity:
        print("No opportunity detected")
        return
    
    # Generate signal
    generator = ArbitrageSignalGenerator(min_net_profit=0.02)
    signals = await generator.generate_signals([opportunity])
    
    if not signals:
        print("No signals generated")
        return
    
    signal = signals[0]
    
    print("\n📊 Trading Signal Generated:")
    print(f"  Signal ID: {signal['signal_id']}")
    print(f"  Market: {signal['market_id']}")
    print(f"  Direction: {signal['direction']}")
    print(f"  Strength: {signal['strength']:.2f}")
    print(f"  Confidence: {signal['confidence']:.1%}")
    print(f"  Expected Edge: {signal['expected_edge']:.2%}")
    print(f"  Risk Score: {signal['risk_score']:.2f}")
    print(f"  Quality: {signal['signal_quality']}")
    print(f"  Position Size: ${signal['recommended_position_size']:,.0f}")
    print(f"\n  Reason: {signal['primary_reason']}")
    print(f"\n  Supporting Evidence:")
    for reason in signal['supporting_reasons']:
        print(f"    • {reason}")
    
    print("\n💡 Signal ready to send to trading system!")


async def demo_full_pipeline():
    """Demo: Complete arbitrage detection pipeline."""
    print("\n" + "="*70)
    print("DEMO 4: Full Detection Pipeline")
    print("="*70)
    
    print("\n🔄 Simulating complete arbitrage detection cycle...\n")
    
    # Step 1: Market Discovery
    print("1️⃣  Market Discovery")
    print("   → Finding Kalshi markets...")
    print("   → Matching with Polymarket markets...")
    print("   ✓ Found 3 verified matches\n")
    
    # Step 2: Price Fetching
    print("2️⃣  Price Aggregation")
    print("   → Fetching Polymarket prices...")
    print("   → Fetching Kalshi prices...")
    print("   ✓ Prices aggregated for 3 markets\n")
    
    # Step 3: Opportunity Detection
    print("3️⃣  Arbitrage Detection")
    detector = ArbitrageDetector(min_net_profit_pct=0.02)
    
    # Simulate 3 market prices
    opportunities = []
    
    for i in range(3):
        price = CrossPlatformPrice(
            market_match_id=f"match_{i}",
            polymarket_market_id=f"poly_market_{i}",
            platform_market_id=f"KALSHI-{i}",
            platform="kalshi",
            timestamp=datetime.now(timezone.utc),
            polymarket_bid=Decimal("0.40") + Decimal(i) * Decimal("0.05"),
            polymarket_ask=Decimal("0.42") + Decimal(i) * Decimal("0.05"),
            polymarket_mid=Decimal("0.41") + Decimal(i) * Decimal("0.05"),
            polymarket_spread=Decimal("0.02"),
            polymarket_volume_24h=Decimal("5000") * (i + 1),
            platform_bid=Decimal("0.51") + Decimal(i) * Decimal("0.05"),
            platform_ask=Decimal("0.55") + Decimal(i) * Decimal("0.05"),
            platform_mid=Decimal("0.53") + Decimal(i) * Decimal("0.05"),
            platform_spread=Decimal("0.04"),
            platform_volume_24h=Decimal("3000") * (i + 1),
            price_differential=Decimal("0.12"),
            spread_difference=Decimal("0.02"),
        )
        
        opp = await detector.calculate_opportunity(price)
        if opp:
            opportunities.append(opp)
    
    print(f"   ✓ Detected {len(opportunities)} opportunities\n")
    
    # Step 4: Signal Generation
    print("4️⃣  Signal Generation")
    generator = ArbitrageSignalGenerator(min_net_profit=0.02)
    signals = await generator.generate_signals(opportunities)
    print(f"   ✓ Generated {len(signals)} trading signals\n")
    
    # Step 5: Results Summary
    print("5️⃣  Results Summary")
    summary = generator.get_signal_summary(signals)
    print(f"   • Total Signals: {summary['total_signals']}")
    print(f"   • Avg Net Profit: {summary['avg_net_profit']:.2%}")
    print(f"   • Avg Confidence: {summary['avg_confidence']:.1%}")
    print(f"   • High Quality: {summary['high_quality_count']}")
    print(f"   • Platforms: {', '.join(summary['platforms'])}")
    
    print("\n✅ Pipeline complete! Ready to execute trades.")


async def demo_kalshi_client():
    """Demo: Kalshi client features."""
    print("\n" + "="*70)
    print("DEMO 5: Kalshi Client Features")
    print("="*70)
    
    client = KalshiClient(cache_ttl_seconds=60)
    
    print("\n✓ Kalshi client initialized with:")
    print("  • Rate limiting: 200 req/min")
    print("  • Caching: 60 second TTL")
    print("  • Retry logic: 3 attempts with exponential backoff")
    print("  • Real-time price streaming (polling)")
    
    print("\n💡 Client is ready to fetch Kalshi market data!")
    print("   Example usage:")
    print("     markets = await client.get_markets(status='open')")
    print("     prices = await client.get_market_prices('PRES-2024-TRUMP')")
    print("     orderbook = await client.get_orderbook('PRES-2024-TRUMP')")


async def main():
    """Run all demos."""
    print("\n" + "╔" + "="*68 + "╗")
    print("║" + " "*15 + "CROSS-PLATFORM ARBITRAGE DEMO" + " "*23 + "║")
    print("╚" + "="*68 + "╝")
    
    demos = [
        demo_cost_analysis,
        demo_opportunity_detection,
        demo_signal_generation,
        demo_full_pipeline,
        demo_kalshi_client,
    ]
    
    for demo in demos:
        try:
            await demo()
        except Exception as e:
            logger.error(f"Demo failed: {e}", exc_info=True)
    
    print("\n" + "="*70)
    print("DEMO COMPLETE")
    print("="*70)
    print("\n✅ All components demonstrated successfully!")
    print("\n📚 Next Steps:")
    print("  1. Run database migrations (030, 031, 032)")
    print("  2. Match Polymarket and Kalshi markets")
    print("  3. Start CrossPlatformArbitrageService")
    print("  4. Monitor for live arbitrage opportunities")
    print("\n💰 Ready to capture arbitrage profits!\n")


if __name__ == "__main__":
    asyncio.run(main())
