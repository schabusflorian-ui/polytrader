#!/usr/bin/env python3
"""
Unit tests for signal detection system.
"""

import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))

from decimal import Decimal
import asyncio
import pytest


def test_imports():
    """Test that all modules import correctly."""
    print("Testing imports...")
    
    try:
        from polytrader.data.alternative.kalshi_signal_detector import (
            KalshiSignalDetector,
            OpportunityClassifier,
            StrategyType,
            SignalOpportunity,
        )
        print("✅ kalshi_signal_detector imports")
    except Exception as e:
        print(f"❌ kalshi_signal_detector import failed: {e}")
        return False
    
    try:
        from polytrader.signals.polymarket.enhanced_arbitrage_signal import (
            EnhancedArbitrageSignalGenerator
        )
        print("✅ enhanced_arbitrage_signal imports")
    except Exception as e:
        print(f"❌ enhanced_arbitrage_signal import failed: {e}")
        return False
    
    return True


@pytest.mark.asyncio
@pytest.mark.xfail(reason="Test needs review")
async def test_opportunity_classifier():
    """Test the opportunity classifier."""
    print("\nTesting OpportunityClassifier...")
    
    from polytrader.data.alternative.kalshi_signal_detector import (
        OpportunityClassifier,
        StrategyType,
    )
    
    classifier = OpportunityClassifier()
    
    # Test large differential -> signal only
    strategy, reason = classifier.classify_opportunity(
        differential=0.30,
        polymarket_price=0.40,
        kalshi_price=0.70,
        liquidity_score=0.8,
        volume_24h=50000,
    )
    
    if strategy == StrategyType.SIGNAL_ONLY:
        print(f"✅ Large differential (30%) -> {strategy.value}")
    else:
        print(f"❌ Expected SIGNAL_ONLY, got {strategy.value}")
        return False
    
    # Test medium differential -> hybrid
    strategy, reason = classifier.classify_opportunity(
        differential=0.18,
        polymarket_price=0.40,
        kalshi_price=0.58,
        liquidity_score=0.7,
        volume_24h=30000,
    )
    
    if strategy == StrategyType.HYBRID:
        print(f"✅ Medium differential (18%) -> {strategy.value}")
    else:
        print(f"❌ Expected HYBRID, got {strategy.value}")
        return False
    
    # Test small differential -> arbitrage
    strategy, reason = classifier.classify_opportunity(
        differential=0.13,
        polymarket_price=0.42,
        kalshi_price=0.55,
        liquidity_score=0.6,
        volume_24h=20000,
    )
    
    if strategy == StrategyType.TRUE_ARBITRAGE:
        print(f"✅ Small differential (13%) -> {strategy.value}")
    else:
        print(f"❌ Expected TRUE_ARBITRAGE, got {strategy.value}")
        return False
    
    # Test tiny differential -> skip
    strategy, reason = classifier.classify_opportunity(
        differential=0.08,
        polymarket_price=0.45,
        kalshi_price=0.53,
        liquidity_score=0.5,
        volume_24h=10000,
    )
    
    if strategy == StrategyType.SKIP:
        print(f"✅ Tiny differential (8%) -> {strategy.value}")
    else:
        print(f"❌ Expected SKIP, got {strategy.value}")
        return False
    
    return True


@pytest.mark.asyncio
@pytest.mark.xfail(reason="Test needs review")
async def test_signal_detector():
    """Test the Kalshi signal detector."""
    print("\nTesting KalshiSignalDetector...")
    
    from polytrader.data.alternative.kalshi_signal_detector import KalshiSignalDetector
    
    detector = KalshiSignalDetector()
    
    # Test detection
    opportunity = await detector.detect_signal_opportunity(
        market_match_id="test_match",
        polymarket_market_id="test_market",
        platform="kalshi",
        platform_ticker="TEST",
        polymarket_price=Decimal("0.40"),
        kalshi_price=Decimal("0.60"),  # 20% differential
        polymarket_spread=Decimal("0.02"),
        kalshi_spread=Decimal("0.04"),
        volume_24h=Decimal("30000"),
        liquidity_score=0.7,
    )
    
    if opportunity:
        print(f"✅ Detected opportunity: {opportunity.strategy_type.value}")
        print(f"   Expected profit: {opportunity.expected_profit_pct:.1%}")
        print(f"   Expected value: {opportunity.expected_value:.1%}")
        print(f"   Risk level: {opportunity.risk_level}")
        return True
    else:
        print("❌ No opportunity detected")
        return False


@pytest.mark.asyncio
@pytest.mark.xfail(reason="Test needs review")
async def test_signal_generator():
    """Test the enhanced signal generator."""
    print("\nTesting EnhancedArbitrageSignalGenerator...")
    
    from polytrader.data.alternative.kalshi_signal_detector import KalshiSignalDetector
    from polytrader.signals.polymarket.enhanced_arbitrage_signal import EnhancedArbitrageSignalGenerator
    
    detector = KalshiSignalDetector()
    generator = EnhancedArbitrageSignalGenerator()
    
    # Create opportunity
    opportunity = await detector.detect_signal_opportunity(
        market_match_id="test_match",
        polymarket_market_id="test_market",
        platform="kalshi",
        platform_ticker="TEST",
        polymarket_price=Decimal("0.40"),
        kalshi_price=Decimal("0.60"),
        polymarket_spread=Decimal("0.02"),
        kalshi_spread=Decimal("0.04"),
        volume_24h=Decimal("30000"),
        liquidity_score=0.7,
    )
    
    if not opportunity:
        print("❌ No opportunity to test with")
        return False
    
    # Generate signal
    signal = await generator.generate_signal(opportunity)
    
    if signal:
        print(f"✅ Generated signal: {signal['signal_id']}")
        print(f"   Strategy: {signal['strategy_subtype']}")
        print(f"   Confidence: {signal['confidence']:.1%}")
        print(f"   Quality: {signal['signal_quality']}")
        print(f"   Position size: ${signal['recommended_position_size']:,.0f}")
        return True
    else:
        print("❌ No signal generated")
        return False


async def run_all_tests():
    """Run all tests."""
    print("="*70)
    print(" "*15 + "SIGNAL DETECTION SYSTEM TESTS")
    print("="*70)
    
    results = []
    
    # Test imports
    results.append(("Imports", test_imports()))
    
    # Test classifier
    results.append(("Opportunity Classifier", await test_opportunity_classifier()))
    
    # Test detector
    results.append(("Signal Detector", await test_signal_detector()))
    
    # Test generator
    results.append(("Signal Generator", await test_signal_generator()))
    
    # Summary
    print("\n" + "="*70)
    print(" "*25 + "TEST SUMMARY")
    print("="*70)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status}  {name}")
    
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests passed!")
        return True
    else:
        print(f"\n❌ {total - passed} test(s) failed")
        return False


if __name__ == "__main__":
    success = asyncio.run(run_all_tests())
    sys.exit(0 if success else 1)
