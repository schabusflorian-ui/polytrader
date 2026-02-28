#!/usr/bin/env python3
"""
Standalone verification script for cross-platform arbitrage implementation.
Can be run directly without pytest.
"""

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


async def test_cost_calculator():
    """Test CostCalculator."""
    print("\n" + "="*70)
    print("TEST 1: Cost Calculator")
    print("="*70)
    
    from polytrader.data.alternative.cost_calculator import CostCalculator
    
    calc = CostCalculator()
    print("✓ CostCalculator initialized")
    
    costs = await calc.calculate_costs(
        trade_size_usd=Decimal("1000"),
        polymarket_market_id="test_market",
        platform="kalshi",
        platform_ticker="TEST-TICKER",
        days_to_resolution=30,
    )
    
    print(f"\nCost Analysis for $1,000 trade:")
    print(f"  • Platform Fees: ${float(costs.platform_trading_fee + costs.platform_settlement_fee):,.2f}")
    print(f"  • Slippage: ${float(costs.polymarket_slippage + costs.platform_slippage):,.2f}")
    print(f"  • Gas: ${float(costs.gas_cost):,.2f}")
    print(f"  • Bridge: ${float(costs.bridge_cost):,.2f}")
    print(f"  • Opportunity Cost: ${float(costs.opportunity_cost):,.2f}")
    print(f"  • Total Costs: ${float(costs.total_costs):,.2f} ({costs.total_cost_pct:.2%})")
    
    assert costs.total_costs > 0, "Total costs should be positive"
    assert costs.total_cost_pct > 0.07, "Kalshi fees alone are 7%"
    
    print("\n✅ Cost Calculator: PASSED")
    return True


async def test_arbitrage_detector():
    """Test ArbitrageDetector."""
    print("\n" + "="*70)
    print("TEST 2: Arbitrage Detector")
    print("="*70)
    
    from polytrader.data.alternative.arbitrage_detector import ArbitrageDetector
    from polytrader.data.alternative.price_aggregator import CrossPlatformPrice
    
    detector = ArbitrageDetector(min_net_profit_pct=0.01)
    print("✓ ArbitrageDetector initialized")
    
    # Create a 10% price differential
    price = CrossPlatformPrice(
        market_match_id="test_match",
        polymarket_market_id="poly_market_123",
        platform_market_id="KALSHI-TICKER",
        platform="kalshi",
        timestamp=datetime.now(timezone.utc),
        polymarket_bid=Decimal("0.40"),
        polymarket_ask=Decimal("0.42"),
        polymarket_mid=Decimal("0.41"),
        polymarket_spread=Decimal("0.02"),
        polymarket_volume_24h=Decimal("5000"),
        platform_bid=Decimal("0.48"),
        platform_ask=Decimal("0.52"),
        platform_mid=Decimal("0.50"),
        platform_spread=Decimal("0.04"),
        platform_volume_24h=Decimal("3000"),
        price_differential=Decimal("0.09"),
        spread_difference=Decimal("0.02"),
    )
    
    opportunity = await detector.calculate_opportunity(price)
    
    print(f"\nOpportunity Detected:")
    print(f"  • Direction: {opportunity.arbitrage_direction}")
    print(f"  • Price Differential: {float(opportunity.price_differential):.2%}")
    print(f"  • Gross Profit: {opportunity.gross_profit_pct:.2%}")
    print(f"  • Net Profit: {opportunity.net_profit_pct:.2%}")
    print(f"  • ROI (Annualized): {opportunity.roi_annualized:.1%}")
    print(f"  • Confidence: {opportunity.confidence:.1%}")
    print(f"  • Liquidity Score: {opportunity.liquidity_score:.1%}")
    print(f"  • Optimal Size: ${float(opportunity.optimal_size_usd):,.0f}")
    
    assert opportunity is not None, "Should detect opportunity"
    assert opportunity.net_profit_pct > 0, "Should have positive net profit"
    assert 0 < opportunity.confidence <= 1, "Confidence should be 0-1"
    
    print("\n✅ Arbitrage Detector: PASSED")
    return True


async def test_signal_generator():
    """Test ArbitrageSignalGenerator."""
    print("\n" + "="*70)
    print("TEST 3: Signal Generator")
    print("="*70)
    
    from polytrader.data.alternative.arbitrage_detector import ArbitrageOpportunity
    from polytrader.signals.polymarket.arbitrage_signal import ArbitrageSignalGenerator
    
    generator = ArbitrageSignalGenerator(min_net_profit=0.02)
    print("✓ ArbitrageSignalGenerator initialized")
    
    # Create a good opportunity
    opportunity = ArbitrageOpportunity(
        opportunity_id="test_opp_123",
        detected_at=datetime.now(timezone.utc),
        market_match_id="match_123",
        polymarket_market_id="poly_market_123",
        platform="kalshi",
        platform_market_id="KALSHI-TICKER",
        platform_ticker="KALSHI-TICKER",
        polymarket_price=Decimal("0.45"),
        platform_price=Decimal("0.55"),
        price_differential=Decimal("0.10"),
        arbitrage_direction="buy_poly_sell_platform",
        gross_profit_pct=0.08,
        net_profit_pct=0.04,
        roi_annualized=0.48,
        min_profitable_size_usd=Decimal("200"),
        max_recommended_size_usd=Decimal("5000"),
        optimal_size_usd=Decimal("2000"),
        polymarket_fee=Decimal("0"),
        platform_fee=Decimal("50"),
        estimated_slippage_poly=Decimal("8"),
        estimated_slippage_platform=Decimal("15"),
        gas_cost_estimate=Decimal("1"),
        total_costs=Decimal("74"),
        execution_risk="low",
        resolution_risk="low",
        capital_lock_days=30,
        liquidity_score=0.7,
        confidence=0.8,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        status="active",
    )
    
    signals = await generator.generate_signals([opportunity])
    
    assert len(signals) == 1, "Should generate one signal"
    signal = signals[0]
    
    print(f"\nSignal Generated:")
    print(f"  • Signal ID: {signal['signal_id']}")
    print(f"  • Strategy: {signal['strategy_name']}")
    print(f"  • Direction: {signal['direction']}")
    print(f"  • Confidence: {signal['confidence']:.1%}")
    print(f"  • Expected Edge: {signal['expected_edge']:.2%}")
    print(f"  • Quality: {signal['signal_quality']}")
    print(f"  • Position Size: ${signal['recommended_position_size']:,.0f}")
    print(f"  • Reason: {signal['primary_reason']}")
    
    assert signal["strategy_name"] == "cross_platform_arbitrage"
    assert signal["direction"] == "BUY"
    assert "metadata" in signal
    
    print("\n✅ Signal Generator: PASSED")
    return True


async def test_end_to_end():
    """Test complete pipeline."""
    print("\n" + "="*70)
    print("TEST 4: End-to-End Pipeline")
    print("="*70)
    
    from polytrader.data.alternative.price_aggregator import CrossPlatformPrice
    from polytrader.data.alternative.arbitrage_detector import ArbitrageDetector
    from polytrader.signals.polymarket.arbitrage_signal import ArbitrageSignalGenerator
    
    # Step 1: Price Data
    print("\n1️⃣  Creating price data...")
    price = CrossPlatformPrice(
        market_match_id="test_e2e",
        polymarket_market_id="poly_e2e",
        platform_market_id="KALSHI-E2E",
        platform="kalshi",
        timestamp=datetime.now(timezone.utc),
        polymarket_bid=Decimal("0.35"),
        polymarket_ask=Decimal("0.37"),
        polymarket_mid=Decimal("0.36"),
        polymarket_spread=Decimal("0.02"),
        polymarket_volume_24h=Decimal("10000"),
        platform_bid=Decimal("0.43"),
        platform_ask=Decimal("0.47"),
        platform_mid=Decimal("0.45"),
        platform_spread=Decimal("0.04"),
        platform_volume_24h=Decimal("8000"),
        price_differential=Decimal("0.09"),
        spread_difference=Decimal("0.02"),
    )
    print(f"   Polymarket: {float(price.polymarket_mid):.2f} | Kalshi: {float(price.platform_mid):.2f} | Diff: {float(price.price_differential):.2%}")
    
    # Step 2: Detect
    print("\n2️⃣  Detecting arbitrage...")
    detector = ArbitrageDetector(min_net_profit_pct=0.01)
    opportunity = await detector.calculate_opportunity(price)
    assert opportunity is not None
    print(f"   Net Profit: {opportunity.net_profit_pct:.2%} | Confidence: {opportunity.confidence:.1%}")
    
    # Step 3: Generate Signal
    print("\n3️⃣  Generating signal...")
    generator = ArbitrageSignalGenerator(min_net_profit=0.01)
    signals = await generator.generate_signals([opportunity])
    assert len(signals) == 1
    print(f"   Direction: {signals[0]['direction']} | Quality: {signals[0]['signal_quality']}")
    
    # Step 4: Validate
    print("\n4️⃣  Validating signal structure...")
    required_fields = ["signal_id", "strategy_name", "direction", "confidence", "expected_edge"]
    for field in required_fields:
        assert field in signals[0], f"Missing: {field}"
    print(f"   All {len(required_fields)} required fields present")
    
    print("\n✅ End-to-End Pipeline: PASSED")
    return True


async def main():
    """Run all tests."""
    print("\n" + "╔" + "="*68 + "╗")
    print("║" + " "*15 + "CROSS-PLATFORM ARBITRAGE VERIFICATION" + " "*15 + "║")
    print("╚" + "="*68 + "╝")
    
    tests = [
        ("Cost Calculator", test_cost_calculator),
        ("Arbitrage Detector", test_arbitrage_detector),
        ("Signal Generator", test_signal_generator),
        ("End-to-End Pipeline", test_end_to_end),
    ]
    
    passed = 0
    failed = 0
    
    for name, test_func in tests:
        try:
            result = await test_func()
            if result:
                passed += 1
        except Exception as e:
            failed += 1
            print(f"\n❌ {name}: FAILED")
            print(f"   Error: {e}")
            import traceback
            traceback.print_exc()
    
    # Summary
    print("\n" + "="*70)
    print("VERIFICATION SUMMARY")
    print("="*70)
    print(f"Tests Passed: {passed}/{len(tests)}")
    print(f"Tests Failed: {failed}/{len(tests)}")
    
    if failed == 0:
        print("\n🎉 ALL TESTS PASSED! Implementation is working correctly.")
        print("\n✅ Ready for:")
        print("   • Database migration (run migrations 030, 031, 032)")
        print("   • Market matching (use EnhancedCrossPlatformMatcher)")
        print("   • Service deployment (start CrossPlatformArbitrageService)")
        return 0
    else:
        print(f"\n⚠️  {failed} test(s) failed. Please review errors above.")
        return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
