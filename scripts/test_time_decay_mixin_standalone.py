#!/usr/bin/env python3
"""
Standalone test script for TimeDecayMixin.

Runs tests by importing modules directly, avoiding circular imports.
"""

import sys
import os
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock
import importlib.util

print("=" * 60)
print("TIMEDECAYMIXIN STANDALONE TESTS")
print("=" * 60)

# Get paths
project_root = Path(__file__).parent.parent
src_path = project_root / "src"

# Add to path
sys.path.insert(0, str(src_path))

# Import basic dependencies
from polytrader.core.models_polymarket import Market

# Import modules by file path to avoid __init__.py circular imports
def import_module_by_path(module_name, file_path):
    """Import a module from a file path."""
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module

# Import strategy modules directly
market_data_mod = import_module_by_path(
    "market_data",
    src_path / "polytrader/signals/polymarket/strategies/market_data.py"
)
MarketData = market_data_mod.MarketData

base_strategy_mod = import_module_by_path(
    "base_strategy",
    src_path / "polytrader/signals/polymarket/strategies/base_strategy.py"
)
BaseStrategy = base_strategy_mod.BaseStrategy

time_decay_mixin_mod = import_module_by_path(
    "time_decay_mixin",
    src_path / "polytrader/signals/polymarket/strategies/time_decay_mixin.py"
)
TimeDecayMixin = time_decay_mixin_mod.TimeDecayMixin


class TestStrategy(TimeDecayMixin, BaseStrategy):
    """Test strategy with TimeDecayMixin."""
    
    @property
    def name(self) -> str:
        return "test_timing"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def analyze(self, market, market_data, context):
        pass


def test_initialization():
    """Test 1: Initialization."""
    print("\n[Test 1] Initialization...")
    
    strategy = TestStrategy()
    strategy.initialize_timing_optimizer(
        min_hours_before_expiry=2.0,
        max_hours_before_expiry=168.0,
        timing_confidence_multiplier=1.3,
    )
    
    assert hasattr(strategy, 'timing_analyzer'), "Missing timing_analyzer"
    assert strategy.min_hours_before_expiry == 2.0, "Wrong min_hours"
    assert strategy.max_hours_before_expiry == 168.0, "Wrong max_hours"
    assert strategy.timing_confidence_multiplier == 1.3, "Wrong multiplier"
    
    print("✅ PASS: Initialization works")


def test_should_enter_without_expiry():
    """Test 2: Market without expiry."""
    print("\n[Test 2] Market without expiry...")
    
    strategy = TestStrategy()
    strategy.initialize_timing_optimizer()
    
    market = Market(
        id="test",
        slug="test",
        question="Test?",
        description="Test",
        category="sports",
        status="open",
        market_type="binary",
        end_date=None,  # No expiry
        liquidity=Decimal("10000"),
    )
    
    market_data = MarketData(
        market=market,
        all_outcomes=[Mock(id="o1")],
    )
    
    result = strategy.should_enter_now(market_data)
    assert result is True, "Should allow entry for market without expiry"
    
    print("✅ PASS: Market without expiry allows entry")


def test_should_enter_within_window():
    """Test 3: Market within timing window."""
    print("\n[Test 3] Market within timing window...")
    
    strategy = TestStrategy()
    strategy.initialize_timing_optimizer(
        min_hours_before_expiry=1.0,
        max_hours_before_expiry=720.0,
    )
    
    market = Market(
        id="test",
        slug="test",
        question="Test?",
        description="Test",
        category="sports",
        status="open",
        market_type="binary",
        end_date=datetime.utcnow() + timedelta(hours=12),  # 12h away
        liquidity=Decimal("10000"),
    )
    
    market_data = MarketData(
        market=market,
        all_outcomes=[Mock(id="o1")],
    )
    
    result = strategy.should_enter_now(market_data)
    assert result is True, "Should allow entry within window (12h is within 1-720h)"
    
    print("✅ PASS: Market within window allows entry")


def test_should_skip_too_close():
    """Test 4: Market too close to expiry."""
    print("\n[Test 4] Market too close to expiry...")
    
    strategy = TestStrategy()
    strategy.initialize_timing_optimizer(
        min_hours_before_expiry=1.0,
    )
    
    market = Market(
        id="test",
        slug="test",
        question="Test?",
        description="Test",
        category="sports",
        status="open",
        market_type="binary",
        end_date=datetime.utcnow() + timedelta(minutes=30),  # 0.5h away
        liquidity=Decimal("10000"),
    )
    
    market_data = MarketData(
        market=market,
        all_outcomes=[Mock(id="o1")],
    )
    
    result = strategy.should_enter_now(market_data)
    assert result is False, "Should skip entry too close to expiry (0.5h < 1h min)"
    
    print("✅ PASS: Market too close skipped")


def test_confidence_adjustment():
    """Test 5: Confidence adjustment."""
    print("\n[Test 5] Confidence adjustment...")
    
    strategy = TestStrategy()
    strategy.initialize_timing_optimizer()
    
    # Test without expiry (no adjustment)
    market_no_expiry = Market(
        id="test",
        slug="test",
        question="Test?",
        description="Test",
        category="sports",
        status="open",
        market_type="binary",
        end_date=None,
        liquidity=Decimal("10000"),
    )
    
    market_data = MarketData(
        market=market_no_expiry,
        all_outcomes=[Mock(id="o1")],
    )
    
    base_conf = 0.75
    result = strategy.adjust_signal_confidence_by_timing(base_conf, market_data)
    assert result == base_conf, "Confidence should not change without expiry"
    
    # Test with expiry (should adjust)
    market_with_expiry = Market(
        id="test",
        slug="test",
        question="Test?",
        description="Test",
        category="sports",
        status="open",
        market_type="binary",
        end_date=datetime.utcnow() + timedelta(hours=12),
        liquidity=Decimal("10000"),
    )
    
    market_data2 = MarketData(
        market=market_with_expiry,
        all_outcomes=[Mock(id="o1")],
    )
    
    result2 = strategy.adjust_signal_confidence_by_timing(base_conf, market_data2)
    assert 0.0 <= result2 <= 1.0, "Adjusted confidence must be in [0,1]"
    
    print("✅ PASS: Confidence adjustment works")


def test_timing_metadata():
    """Test 6: Timing metadata."""
    print("\n[Test 6] Timing metadata...")
    
    strategy = TestStrategy()
    strategy.initialize_timing_optimizer()
    
    # Without expiry
    market_no_expiry = Market(
        id="test",
        slug="test",
        question="Test?",
        description="Test",
        category="sports",
        status="open",
        market_type="binary",
        end_date=None,
        liquidity=Decimal("10000"),
    )
    
    market_data = MarketData(
        market=market_no_expiry,
        all_outcomes=[Mock(id="o1")],
    )
    
    metadata = strategy.get_timing_metadata(market_data)
    assert metadata["timing_applicable"] is False
    
    # With expiry
    market_with_expiry = Market(
        id="test",
        slug="test",
        question="Test?",
        description="Test",
        category="sports",
        status="open",
        market_type="binary",
        end_date=datetime.utcnow() + timedelta(hours=12),
        liquidity=Decimal("10000"),
    )
    
    market_data2 = MarketData(
        market=market_with_expiry,
        all_outcomes=[Mock(id="o1")],
    )
    
    metadata2 = strategy.get_timing_metadata(market_data2)
    assert metadata2["timing_applicable"] is True
    assert "hours_to_expiry" in metadata2
    assert "timing_decision" in metadata2
    assert "timing_quality" in metadata2
    
    print("✅ PASS: Timing metadata works")


def test_exit_timing():
    """Test 7: Exit timing."""
    print("\n[Test 7] Exit timing...")
    
    strategy = TestStrategy()
    strategy.initialize_timing_optimizer()
    
    market = Market(
        id="test",
        slug="test",
        question="Test?",
        description="Test",
        category="sports",
        status="open",
        market_type="binary",
        end_date=datetime.utcnow() + timedelta(hours=12),
        liquidity=Decimal("10000"),
    )
    
    market_data = MarketData(
        market=market,
        all_outcomes=[Mock(id="o1")],
    )
    
    # Get optimal exit time
    exit_time = strategy.get_optimal_exit_time(market_data)
    assert exit_time is not None
    assert isinstance(exit_time, datetime)
    assert exit_time <= market.end_date
    
    # Get time to exit
    time_to_exit = strategy.get_time_to_exit(market_data)
    assert time_to_exit is not None
    assert isinstance(time_to_exit, timedelta)
    assert time_to_exit.total_seconds() > 0
    
    # Should exit now?
    should_exit = strategy.should_exit_now(market_data)
    assert isinstance(should_exit, bool)
    
    print("✅ PASS: Exit timing works")


def main():
    """Run all tests."""
    tests = [
        test_initialization,
        test_should_enter_without_expiry,
        test_should_enter_within_window,
        test_should_skip_too_close,
        test_confidence_adjustment,
        test_timing_metadata,
        test_exit_timing,
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            test()
            passed += 1
        except AssertionError as e:
            print(f"❌ FAIL: {e}")
            failed += 1
        except Exception as e:
            print(f"❌ ERROR: {e}")
            import traceback
            traceback.print_exc()
            failed += 1
    
    print("\n" + "=" * 60)
    print(f"RESULTS: {passed} passed, {failed} failed")
    print("=" * 60)
    
    if failed == 0:
        print("\n🎉 ALL TESTS PASSED!")
        return 0
    else:
        print(f"\n⚠️  {failed} TEST(S) FAILED")
        return 1


if __name__ == "__main__":
    sys.exit(main())
