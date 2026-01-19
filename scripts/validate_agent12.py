#!/usr/bin/env python3
"""
Validation script for Agent 12: IC Analysis & Strategy Selection

Tests and validates the IC analysis system without relying on pytest.
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from datetime import datetime, timedelta
from decimal import Decimal

# Import core models
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection

# Import analytics components (will test if imports work)
print("Testing imports...")
try:
    from polytrader.analytics.ic_calculator import (
        ICCalculator,
        ICAnalysis,
        TradeOutcome,
        SignalOutcomePair,
    )
    print("✓ IC Calculator imported successfully")
except Exception as e:
    print(f"✗ Failed to import IC Calculator: {e}")
    sys.exit(1)

try:
    from polytrader.analytics.rolling_ic_tracker import (
        RollingICTracker,
        ICMonitorService,
    )
    print("✓ Rolling IC Tracker imported successfully")
except Exception as e:
    print(f"✗ Failed to import Rolling IC Tracker: {e}")
    sys.exit(1)

try:
    from polytrader.analytics.strategy_selector import (
        DynamicStrategySelector,
        StrategyStatus,
    )
    print("✓ Strategy Selector imported successfully")
except Exception as e:
    print(f"✗ Failed to import Strategy Selector: {e}")
    sys.exit(1)

try:
    from polytrader.analytics.weight_allocator import StrategyWeightAllocator
    print("✓ Weight Allocator imported successfully")
except Exception as e:
    print(f"✗ Failed to import Weight Allocator: {e}")
    sys.exit(1)

try:
    from polytrader.analytics.backtest_ic_analyzer import BacktestICAnalyzer
    print("✓ Backtest IC Analyzer imported successfully")
except Exception as e:
    print(f"✗ Failed to import Backtest IC Analyzer: {e}")
    sys.exit(1)

print("\n" + "=" * 80)
print("All imports successful! Now testing functionality...")
print("=" * 80 + "\n")


def create_test_signals(n=50, strategy_name="test_strategy"):
    """Create test signals with increasing strength."""
    signals = []
    base_time = datetime.utcnow() - timedelta(days=90)
    
    for i in range(n):
        signal = Signal(
            market_id=f"market_{i}",
            outcome_id="yes",
            timestamp=base_time + timedelta(hours=i),
            direction=SignalDirection.LONG,
            strength=0.1 + (i / n) * 0.4,  # 0.1 to 0.5
            confidence=0.5 + (i / n) * 0.3,  # 0.5 to 0.8
            source=strategy_name,
        )
        signals.append(signal)
    
    return signals


def create_test_outcomes(signals, correlation=1.0):
    """Create test outcomes with specified correlation to signal strength.
    
    Args:
        signals: List of signals
        correlation: 1.0 = perfect positive, -1.0 = perfect negative, 0 = random
    """
    import random
    random.seed(42)
    
    outcomes = []
    for signal in signals:
        # Base return correlates with signal strength
        if correlation > 0:
            base_return = signal.strength * correlation + random.uniform(-0.05, 0.05) * (1 - abs(correlation))
        elif correlation < 0:
            base_return = -signal.strength * abs(correlation) + random.uniform(-0.05, 0.05) * (1 - abs(correlation))
        else:
            base_return = random.uniform(-0.10, 0.10)
        
        entry_price = 0.50
        exit_price = entry_price * (1 + base_return)
        
        outcome = TradeOutcome(
            market_id=signal.market_id,
            signal_timestamp=signal.timestamp,
            entry_price=entry_price,
            exit_price=exit_price,
            return_pct=base_return,
            pnl=base_return * 100,
            exit_timestamp=signal.timestamp + timedelta(hours=24),
            strategy_name=signal.source,
        )
        outcomes.append(outcome)
    
    return outcomes


def test_ic_calculator():
    """Test IC calculator with perfect positive correlation."""
    print("\n" + "=" * 80)
    print("TEST 1: IC Calculator - Perfect Positive Correlation")
    print("=" * 80)
    
    calc = ICCalculator(min_samples=10, strong_ic_threshold=0.10, weak_ic_threshold=0.05)
    
    # Create signals and outcomes with perfect correlation
    signals = create_test_signals(50, "perfect_strategy")
    outcomes = create_test_outcomes(signals, correlation=1.0)
    
    ic_analysis = calc.calculate_ic(
        strategy_name="perfect_strategy",
        signals=signals,
        outcomes=outcomes,
        lookback_days=90,
    )
    
    print(f"Strategy: {ic_analysis.strategy_name}")
    print(f"IC: {ic_analysis.ic:.4f}")
    print(f"P-value: {ic_analysis.ic_pvalue:.6f}")
    print(f"Status: {ic_analysis.status}")
    print(f"Num Signals: {ic_analysis.num_signals}")
    print(f"Win Rate: {ic_analysis.win_rate:.1%}")
    print(f"Sharpe: {ic_analysis.sharpe_ratio:.2f}")
    print(f"Mean Return: {ic_analysis.mean_return:.2%}")
    
    # Validate
    assert ic_analysis.ic > 0.80, f"IC should be high for perfect correlation, got {ic_analysis.ic}"
    assert ic_analysis.status == "STRONG", f"Status should be STRONG, got {ic_analysis.status}"
    assert ic_analysis.is_significant(), "IC should be statistically significant"
    
    print("✓ Test passed: IC calculator correctly identifies strong positive correlation")
    return True


def test_negative_correlation():
    """Test IC calculator with negative correlation."""
    print("\n" + "=" * 80)
    print("TEST 2: IC Calculator - Negative Correlation")
    print("=" * 80)
    
    calc = ICCalculator(min_samples=10)
    
    # Create signals with NEGATIVE correlation to returns
    signals = create_test_signals(50, "bad_strategy")
    outcomes = create_test_outcomes(signals, correlation=-0.8)
    
    ic_analysis = calc.calculate_ic(
        strategy_name="bad_strategy",
        signals=signals,
        outcomes=outcomes,
        lookback_days=90,
    )
    
    print(f"Strategy: {ic_analysis.strategy_name}")
    print(f"IC: {ic_analysis.ic:.4f}")
    print(f"Status: {ic_analysis.status}")
    
    # Validate
    assert ic_analysis.ic < 0, f"IC should be negative, got {ic_analysis.ic}"
    assert ic_analysis.status == "NEGATIVE", f"Status should be NEGATIVE, got {ic_analysis.status}"
    
    print("✓ Test passed: IC calculator correctly identifies negative correlation")
    return True


def test_insufficient_data():
    """Test IC calculator with insufficient data."""
    print("\n" + "=" * 80)
    print("TEST 3: IC Calculator - Insufficient Data")
    print("=" * 80)
    
    calc = ICCalculator(min_samples=50)  # Require 50 samples
    
    # Only create 10 signals (below threshold)
    signals = create_test_signals(10, "new_strategy")
    outcomes = create_test_outcomes(signals, correlation=0.5)
    
    ic_analysis = calc.calculate_ic(
        strategy_name="new_strategy",
        signals=signals,
        outcomes=outcomes,
        lookback_days=90,
    )
    
    print(f"Strategy: {ic_analysis.strategy_name}")
    print(f"Num Signals: {ic_analysis.num_signals}")
    print(f"Min Required: {calc.min_samples}")
    print(f"Status: {ic_analysis.status}")
    
    # Validate
    assert ic_analysis.status == "INSUFFICIENT_DATA", f"Status should be INSUFFICIENT_DATA, got {ic_analysis.status}"
    assert ic_analysis.num_signals < calc.min_samples, "Should have insufficient signals"
    
    print("✓ Test passed: IC calculator correctly handles insufficient data")
    return True


def test_strategy_selector():
    """Test dynamic strategy selector."""
    print("\n" + "=" * 80)
    print("TEST 4: Dynamic Strategy Selector")
    print("=" * 80)
    
    calc = ICCalculator(min_samples=10)
    selector = DynamicStrategySelector(
        ic_calculator=calc,
        min_ic=0.05,
        min_sharpe=0.5,
        min_win_rate=0.48,
    )
    
    # Test with strong strategy
    print("\nTesting strong strategy...")
    signals = create_test_signals(50, "strong_strategy")
    outcomes = create_test_outcomes(signals, correlation=0.8)
    
    status = selector.evaluate_strategy(
        strategy_name="strong_strategy",
        signals=signals,
        outcomes=outcomes,
    )
    
    print(f"Status: {status.status}")
    print(f"IC: {status.ic:.4f}")
    print(f"Sharpe: {status.sharpe:.2f}")
    print(f"Win Rate: {status.win_rate:.1%}")
    
    assert status.status == "ACTIVE", f"Strong strategy should be ACTIVE, got {status.status}"
    assert status.is_active(), "Strong strategy should be active"
    
    print("✓ Strong strategy correctly marked as ACTIVE")
    
    # Test with weak strategy
    print("\nTesting weak strategy...")
    weak_signals = create_test_signals(50, "weak_strategy")
    weak_outcomes = create_test_outcomes(weak_signals, correlation=0.0)  # No correlation
    
    weak_status = selector.evaluate_strategy(
        strategy_name="weak_strategy",
        signals=weak_signals,
        outcomes=weak_outcomes,
    )
    
    print(f"Status: {weak_status.status}")
    print(f"IC: {weak_status.ic:.4f}")
    print(f"Reasons: {weak_status.reasons}")
    
    assert weak_status.status in ["DISABLED", "NOT_SIGNIFICANT"], f"Weak strategy should be disabled, got {weak_status.status}"
    
    print("✓ Weak strategy correctly disabled")
    return True


def test_weight_allocator():
    """Test strategy weight allocator."""
    print("\n" + "=" * 80)
    print("TEST 5: Strategy Weight Allocator")
    print("=" * 80)
    
    allocator = StrategyWeightAllocator(
        min_allocation=0.05,
        max_allocation=0.50,
    )
    
    # Create strategy statuses
    statuses = {
        "strategy_a": StrategyStatus(
            strategy_name="strategy_a",
            status="ACTIVE",
            ic=0.15,
            sharpe=1.5,
            win_rate=0.60,
            num_trades=100,
        ),
        "strategy_b": StrategyStatus(
            strategy_name="strategy_b",
            status="ACTIVE",
            ic=0.10,
            sharpe=1.0,
            win_rate=0.55,
            num_trades=80,
        ),
        "strategy_c": StrategyStatus(
            strategy_name="strategy_c",
            status="DISABLED",
            ic=0.02,
            sharpe=0.3,
            win_rate=0.48,
            num_trades=50,
        ),
    }
    
    weights = allocator.calculate_weights(statuses)
    
    print(f"Weights calculated:")
    for strategy, weight in weights.items():
        print(f"  {strategy}: {weight:.1%}")
    
    # Validate
    assert "strategy_c" not in weights, "Disabled strategy should not get weight"
    assert abs(sum(weights.values()) - 1.0) < 0.01, f"Weights should sum to 1.0, got {sum(weights.values())}"
    assert weights["strategy_a"] > weights["strategy_b"], "Higher IC*Sharpe should get more weight"
    
    for weight in weights.values():
        assert weight >= allocator.min_allocation - 0.001, f"Weight {weight} below min {allocator.min_allocation}"
        assert weight <= allocator.max_allocation + 0.001, f"Weight {weight} above max {allocator.max_allocation}"
    
    print("✓ Weight allocator working correctly")
    return True


def test_rolling_ic():
    """Test rolling IC tracker."""
    print("\n" + "=" * 80)
    print("TEST 6: Rolling IC Tracker")
    print("=" * 80)
    
    calc = ICCalculator(min_samples=10)
    tracker = RollingICTracker(calc, windows=[30, 90])
    
    # Create signals spread over time
    signals = []
    outcomes = []
    base_time = datetime.utcnow() - timedelta(days=100)
    
    for i in range(100):
        signal = Signal(
            market_id=f"market_{i}",
            outcome_id="yes",
            timestamp=base_time + timedelta(days=i),
            direction=SignalDirection.LONG,
            strength=0.5,
            confidence=0.6,
            source="time_spread_strategy",
        )
        signals.append(signal)
        
        outcome = TradeOutcome(
            market_id=signal.market_id,
            signal_timestamp=signal.timestamp,
            entry_price=0.5,
            exit_price=0.55,
            return_pct=0.10,
            pnl=50.0,
            exit_timestamp=signal.timestamp + timedelta(hours=1),
            strategy_name="time_spread_strategy",
        )
        outcomes.append(outcome)
    
    rolling_ic = tracker.calculate_rolling_ic(
        strategy_name="time_spread_strategy",
        signals=signals,
        outcomes=outcomes,
    )
    
    print(f"Rolling IC calculated:")
    for window, ic_analysis in rolling_ic.items():
        print(f"  {window}-day: IC={ic_analysis.ic:.4f}, Status={ic_analysis.status}, N={ic_analysis.num_signals}")
    
    # Validate
    assert 30 in rolling_ic, "Should have 30-day IC"
    assert 90 in rolling_ic, "Should have 90-day IC"
    
    print("✓ Rolling IC tracker working correctly")
    return True


def test_integration_scenario():
    """Test complete integration scenario."""
    print("\n" + "=" * 80)
    print("TEST 7: Complete Integration Scenario")
    print("=" * 80)
    
    # Setup
    ic_calc = ICCalculator(min_samples=10, strong_ic_threshold=0.10, weak_ic_threshold=0.05)
    selector = DynamicStrategySelector(ic_calc, min_ic=0.05, min_sharpe=0.5)
    allocator = StrategyWeightAllocator(min_allocation=0.05, max_allocation=0.50)
    
    # Create multiple strategies
    print("\n1. Creating test data for 3 strategies...")
    strategies_data = {
        "value_hunter": (create_test_signals(60, "value_hunter"), 0.7),  # Good
        "momentum_follow": (create_test_signals(50, "momentum_follow"), 0.5),  # Okay
        "random_walk": (create_test_signals(40, "random_walk"), 0.0),  # Bad
    }
    
    signals_by_strategy = {}
    outcomes_by_strategy = {}
    
    for strategy_name, (signals, correlation) in strategies_data.items():
        outcomes = create_test_outcomes(signals, correlation)
        signals_by_strategy[strategy_name] = signals
        outcomes_by_strategy[strategy_name] = outcomes
    
    # Calculate IC for each strategy
    print("\n2. Calculating IC for each strategy...")
    for strategy_name in signals_by_strategy.keys():
        ic_analysis = ic_calc.calculate_ic(
            strategy_name=strategy_name,
            signals=signals_by_strategy[strategy_name],
            outcomes=outcomes_by_strategy[strategy_name],
        )
        print(f"  {strategy_name}: IC={ic_analysis.ic:.4f}, Status={ic_analysis.status}")
    
    # Update strategy statuses
    print("\n3. Evaluating strategies...")
    statuses = selector.update_all_strategies(
        signals_by_strategy=signals_by_strategy,
        outcomes_by_strategy=outcomes_by_strategy,
    )
    
    for name, status in statuses.items():
        print(f"  {name}: {status.status} (IC={status.ic:.4f}, Sharpe={status.sharpe:.2f})")
    
    # Get active strategies
    active = selector.get_active_strategies()
    print(f"\n4. Active strategies: {active}")
    
    # Calculate weights
    print("\n5. Allocating capital...")
    weights = allocator.calculate_weights(statuses)
    
    for strategy, weight in sorted(weights.items(), key=lambda x: x[1], reverse=True):
        print(f"  {strategy}: {weight:.1%}")
    
    # Validate
    assert len(active) > 0, "Should have at least one active strategy"
    assert "value_hunter" in active, "value_hunter should be active (high IC)"
    assert "random_walk" not in active, "random_walk should be disabled (no IC)"
    assert abs(sum(weights.values()) - 1.0) < 0.01, "Weights should sum to 1.0"
    
    print("\n✓ Complete integration scenario passed!")
    return True


def main():
    """Run all validation tests."""
    print("\n" + "=" * 80)
    print("AGENT 12 VALIDATION SCRIPT")
    print("IC Analysis & Strategy Selection System")
    print("=" * 80)
    
    tests = [
        ("IC Calculator - Positive Correlation", test_ic_calculator),
        ("IC Calculator - Negative Correlation", test_negative_correlation),
        ("IC Calculator - Insufficient Data", test_insufficient_data),
        ("Strategy Selector", test_strategy_selector),
        ("Weight Allocator", test_weight_allocator),
        ("Rolling IC Tracker", test_rolling_ic),
        ("Complete Integration", test_integration_scenario),
    ]
    
    passed = 0
    failed = 0
    
    for test_name, test_func in tests:
        try:
            if test_func():
                passed += 1
            else:
                failed += 1
                print(f"✗ {test_name} FAILED")
        except Exception as e:
            failed += 1
            print(f"✗ {test_name} FAILED with exception: {e}")
            import traceback
            traceback.print_exc()
    
    print("\n" + "=" * 80)
    print("VALIDATION SUMMARY")
    print("=" * 80)
    print(f"Tests passed: {passed}/{len(tests)}")
    print(f"Tests failed: {failed}/{len(tests)}")
    
    if failed == 0:
        print("\n✅ All tests passed! Agent 12 is working correctly.")
        return 0
    else:
        print(f"\n❌ {failed} test(s) failed. Please review errors above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
