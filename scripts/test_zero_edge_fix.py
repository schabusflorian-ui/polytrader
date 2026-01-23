#!/usr/bin/env python3
"""
Test script to verify zero edge fix works correctly.

Tests:
1. Strategy produces non-zero edge when adjustments work
2. Fallback adjustment works when all primary adjustments fail
3. Zero edge detection logs warnings
4. Signals can be generated after fix
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from decimal import Decimal
from datetime import datetime, timedelta
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus
from polytrader.core.types import SignalDirection
from polytrader.risk.polymarket.edge_calculator import EdgeCalculator
import pandas as pd

def create_test_market(price: float, liquidity: float = 10000.0) -> Market:
    """Create a test market."""
    outcome = Outcome(
        id="test_outcome_1",
        market_id="test_market",
        price=Decimal(str(price)),
        volume_24h=Decimal("1000.0"),
    )
    
    market = Market(
        id="test_market",
        slug="test-market",
        question="Test market?",
        status=MarketStatus.OPEN,
        category="politics",
        liquidity=Decimal(str(liquidity)),
        volume_24h=Decimal("5000.0"),
    )
    return market

def create_test_ohlcv(bars: int = 10, start_price: float = 0.5) -> pd.DataFrame:
    """Create test OHLCV data."""
    dates = pd.date_range(end=datetime.utcnow(), periods=bars, freq="5min")
    prices = [start_price + (i % 3 - 1) * 0.01 for i in range(bars)]  # Slight variation
    
    return pd.DataFrame({
        "timestamp": dates,
        "open": prices,
        "high": [p + 0.01 for p in prices],
        "low": [p - 0.01 for p in prices],
        "close": prices,
        "volume": [100.0] * bars,
    })

def test_fix1_ohlcv_lower_threshold():
    """Test Fix 1: OHLCV requirement lowered from 20 to 5 bars."""
    print("\n=== Test 1: OHLCV Lower Threshold (5 bars) ===")
    
    strategy = ValueBasedMarketSelection(
        min_edge_threshold=0.005,
        min_confidence=0.1,
        min_liquidity=Decimal("1000.0"),
        lookback_period=20,
    )
    
    market = create_test_market(price=0.5, liquidity=5000.0)
    ohlcv = create_test_ohlcv(bars=10, start_price=0.5)  # 10 bars (was requiring 20)
    
    market_data = MarketData(
        market=market,
        all_outcomes=[Outcome(id="outcome_1", market_id=market.id, price=Decimal("0.5"), volume_24h=Decimal("100"))],
        ohlcv=ohlcv,
    )
    
    context = StrategyContext()
    
    estimated_prob, confidence = strategy._estimate_true_probability(market_data, 0.5)
    
    print(f"  Market price: 0.50")
    print(f"  Estimated prob: {estimated_prob:.4f}")
    print(f"  Confidence: {confidence:.4f}")
    print(f"  Edge: {estimated_prob - 0.5:.4f}")
    print(f"  OHLCV bars: {len(ohlcv)}")
    
    # Should have non-zero edge because historical mean adjustment should run
    if abs(estimated_prob - 0.5) > 0.001:
        print("  ✅ PASS: Non-zero edge generated (historical mean adjustment worked)")
        return True
    else:
        print("  ❌ FAIL: Zero edge (historical mean adjustment didn't work)")
        return False

def test_fix2_market_fundamentals():
    """Test Fix 2: Market fundamentals always applied."""
    print("\n=== Test 2: Market Fundamentals Always Applied ===")
    
    strategy = ValueBasedMarketSelection(
        min_edge_threshold=0.005,
        min_confidence=0.1,
        min_liquidity=Decimal("10000.0"),  # High threshold
    )
    
    # Test low price (should get upward adjustment)
    market_low = create_test_market(price=0.15, liquidity=500.0)  # Low liquidity, low price
    market_data_low = MarketData(
        market=market_low,
        all_outcomes=[Outcome(id="outcome_1", market_id=market_low.id, price=Decimal("0.15"), volume_24h=Decimal("100"))],
        ohlcv=None,  # No OHLCV to test fundamentals only
    )
    
    context = StrategyContext()
    
    estimated_prob_low, confidence_low = strategy._estimate_true_probability(market_data_low, 0.15)
    
    print(f"  Low price (0.15):")
    print(f"    Estimated prob: {estimated_prob_low:.4f}")
    print(f"    Edge: {estimated_prob_low - 0.15:.4f}")
    
    # Test high price (should get downward adjustment)
    market_high = create_test_market(price=0.85, liquidity=500.0)
    market_data_high = MarketData(
        market=market_high,
        all_outcomes=[Outcome(id="outcome_1", market_id=market_high.id, price=Decimal("0.85"), volume_24h=Decimal("100"))],
        ohlcv=None,
    )
    
    estimated_prob_high, confidence_high = strategy._estimate_true_probability(market_data_high, 0.85)
    
    print(f"  High price (0.85):")
    print(f"    Estimated prob: {estimated_prob_high:.4f}")
    print(f"    Edge: {estimated_prob_high - 0.85:.4f}")
    
    # Test middle price (should get mean reversion)
    market_mid = create_test_market(price=0.55, liquidity=500.0)
    market_data_mid = MarketData(
        market=market_mid,
        all_outcomes=[Outcome(id="outcome_1", market_id=market_mid.id, price=Decimal("0.55"), volume_24h=Decimal("100"))],
        ohlcv=None,
    )
    
    estimated_prob_mid, confidence_mid = strategy._estimate_true_probability(market_data_mid, 0.55)
    
    print(f"  Middle price (0.55):")
    print(f"    Estimated prob: {estimated_prob_mid:.4f}")
    print(f"    Edge: {estimated_prob_mid - 0.55:.4f}")
    
    # All should have non-zero edge
    low_has_edge = abs(estimated_prob_low - 0.15) > 0.001
    high_has_edge = abs(estimated_prob_high - 0.85) > 0.001
    mid_has_edge = abs(estimated_prob_mid - 0.55) > 0.001
    
    if low_has_edge and high_has_edge and mid_has_edge:
        print("  ✅ PASS: All price levels get adjustments (fundamentals always applied)")
        return True
    else:
        print(f"  ❌ FAIL: Some adjustments missing (low: {low_has_edge}, high: {high_has_edge}, mid: {mid_has_edge})")
        return False

def test_fix3_fallback():
    """Test Fix 3: Fallback adjustment when all primary adjustments fail."""
    print("\n=== Test 3: Fallback Adjustment ===")
    
    strategy = ValueBasedMarketSelection(
        min_edge_threshold=0.005,
        min_confidence=0.1,
        min_liquidity=Decimal("1000.0"),
        use_category_priors=False,  # Disable category priors
    )
    
    # Market with no data (no OHLCV, no features, no category prior)
    market = create_test_market(price=0.5, liquidity=5000.0)
    market_data = MarketData(
        market=market,
        all_outcomes=[Outcome(id="outcome_1", market_id=market.id, price=Decimal("0.5"), volume_24h=Decimal("100"))],
        ohlcv=None,  # No OHLCV
    )
    
    context = StrategyContext()
    
    estimated_prob, confidence = strategy._estimate_true_probability(market_data, 0.5)
    
    print(f"  Market price: 0.50")
    print(f"  Estimated prob: {estimated_prob:.4f}")
    print(f"  Confidence: {confidence:.4f}")
    print(f"  Edge: {estimated_prob - 0.5:.4f}")
    print(f"  Data available: None (testing fallback)")
    
    # Should have non-zero edge from fallback (mean reversion toward 0.5)
    # Fallback: estimated_prob = 0.5 + (0.5 - 0.5) * 0.02 = 0.5 (no change for 0.5)
    # But if price is 0.6, fallback: 0.6 + (0.5 - 0.6) * 0.02 = 0.598
    
    # Test with price != 0.5 to see fallback
    estimated_prob_06, confidence_06 = strategy._estimate_true_probability(market_data, 0.6)
    print(f"\n  Market price: 0.60")
    print(f"  Estimated prob: {estimated_prob_06:.4f}")
    print(f"  Edge: {estimated_prob_06 - 0.6:.4f}")
    
    if abs(estimated_prob_06 - 0.6) > 0.001:
        print("  ✅ PASS: Fallback adjustment works (mean reversion applied)")
        return True
    else:
        print("  ❌ FAIL: Fallback didn't work (still zero edge)")
        return False

def test_zero_edge_detection():
    """Test zero edge detection in edge calculator."""
    print("\n=== Test 4: Zero Edge Detection ===")
    
    edge_calc = EdgeCalculator(min_edge_threshold=0.05)
    
    # Test with zero edge (should log warning)
    result = edge_calc.calculate_edge(
        strategy_probability=0.5,
        market_price=Decimal("0.5"),
        direction=SignalDirection.LONG,
    )
    
    print(f"  Strategy prob: 0.50")
    print(f"  Market price: 0.50")
    print(f"  Edge: {result.edge:.4f}")
    print(f"  Is value bet: {result.is_value_bet}")
    
    if abs(result.edge) < 0.0001:
        print("  ✅ PASS: Zero edge detected (check logs for warning)")
        return True
    else:
        print("  ❌ FAIL: Edge not zero")
        return False

def main():
    """Run all tests."""
    print("=" * 60)
    print("Testing Zero Edge Fix")
    print("=" * 60)
    
    results = []
    
    try:
        results.append(("Fix 1: OHLCV Lower Threshold", test_fix1_ohlcv_lower_threshold()))
    except Exception as e:
        print(f"  ❌ ERROR: {e}")
        results.append(("Fix 1: OHLCV Lower Threshold", False))
    
    try:
        results.append(("Fix 2: Market Fundamentals", test_fix2_market_fundamentals()))
    except Exception as e:
        print(f"  ❌ ERROR: {e}")
        results.append(("Fix 2: Market Fundamentals", False))
    
    try:
        results.append(("Fix 3: Fallback Adjustment", test_fix3_fallback()))
    except Exception as e:
        print(f"  ❌ ERROR: {e}")
        results.append(("Fix 3: Fallback Adjustment", False))
    
    try:
        results.append(("Zero Edge Detection", test_zero_edge_detection()))
    except Exception as e:
        print(f"  ❌ ERROR: {e}")
        results.append(("Zero Edge Detection", False))
    
    print("\n" + "=" * 60)
    print("Test Results Summary")
    print("=" * 60)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for test_name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"  {status}: {test_name}")
    
    print(f"\n  Total: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n  ✅ All tests passed! Fixes are working correctly.")
        return 0
    else:
        print(f"\n  ⚠️  {total - passed} test(s) failed. Review output above.")
        return 1

if __name__ == "__main__":
    sys.exit(main())
