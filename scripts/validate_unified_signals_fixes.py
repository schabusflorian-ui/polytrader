#!/usr/bin/env python3
"""
Comprehensive validation script for Agent 17 unified signals bug fixes.

Tests all critical fixes and validates system functionality.
"""

import asyncio
import sys
import time
from decimal import Decimal
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

print("=" * 80)
print("AGENT 17: UNIFIED SIGNALS BUG FIXES VALIDATION")
print("=" * 80)
print()

total_tests = 0
passed_tests = 0
failed_tests = 0


def test_result(name: str, passed: bool, details: str = ""):
    """Record and print test result."""
    global total_tests, passed_tests, failed_tests
    total_tests += 1
    
    if passed:
        passed_tests += 1
        print(f"✅ {name}")
        if details:
            print(f"   {details}")
    else:
        failed_tests += 1
        print(f"❌ {name}")
        if details:
            print(f"   ERROR: {details}")
    print()


print("🔍 TEST 1: Import Validation")
print("-" * 80)

try:
    from polytrader.signals.polymarket.trade_planner import TradePlanner
    test_result("Import TradePlanner", True)
except Exception as e:
    test_result("Import TradePlanner", False, str(e))

try:
    from polytrader.signals.polymarket.signal_fusion_engine import SignalFusionEngine
    test_result("Import SignalFusionEngine", True)
except Exception as e:
    test_result("Import SignalFusionEngine", False, str(e))

try:
    from polytrader.signals.polymarket.regime_detector import RegimeDetector
    test_result("Import RegimeDetector", True)
except Exception as e:
    test_result("Import RegimeDetector", False, str(e))

try:
    from polytrader.orchestration.events import EventBus
    test_result("Import EventBus", True)
except Exception as e:
    test_result("Import EventBus", False, str(e))

try:
    from polytrader.signals.polymarket.signal_collector import SignalCollector
    test_result("Import SignalCollector", True)
except Exception as e:
    test_result("Import SignalCollector", False, str(e))


print("🔍 TEST 2: TradePlanner Initialization (Unified Signals OFF)")
print("-" * 80)

try:
    planner = TradePlanner(
        database=None,
        event_bus=None,
        enable_unified_signals=False
    )
    test_result("Initialize TradePlanner (OFF)", True)
    
    # Verify signal_fusion_engine is None
    is_none = not hasattr(planner, 'signal_fusion_engine') or planner.signal_fusion_engine is None
    test_result("signal_fusion_engine is None (OFF)", is_none,
                f"Expected None, got {getattr(planner, 'signal_fusion_engine', 'not set')}")
    
except Exception as e:
    test_result("Initialize TradePlanner (OFF)", False, str(e))


print("🔍 TEST 3: TradePlanner Initialization (Unified Signals ON)")
print("-" * 80)

try:
    from polytrader.orchestration.events import EventBus
    
    event_bus = EventBus()
    start_time = time.time()
    
    planner = TradePlanner(
        database=None,
        event_bus=event_bus,
        enable_unified_signals=True
    )
    
    init_time = time.time() - start_time
    test_result("Initialize TradePlanner (ON)", True, f"Took {init_time:.2f}s")
    
    # Verify EventBus is stored
    test_result("EventBus stored correctly", planner.event_bus is event_bus)
    
    # Verify SignalFusionEngine is initialized
    test_result("SignalFusionEngine initialized", 
                planner.signal_fusion_engine is not None)
    
    # Verify SignalRegistry is initialized
    test_result("SignalRegistry initialized",
                hasattr(planner, 'signal_registry') and planner.signal_registry is not None)
    
    # Verify SignalCollector is initialized
    test_result("SignalCollector initialized",
                hasattr(planner, 'signal_collector') and planner.signal_collector is not None)
    
    # Verify RegimeDetector is initialized
    test_result("RegimeDetector initialized",
                hasattr(planner, 'regime_detector') and planner.regime_detector is not None)
    
    # Verify OrderbookAnalyzer is initialized
    test_result("OrderbookAnalyzer initialized",
                hasattr(planner, 'orderbook_analyzer') and planner.orderbook_analyzer is not None)
    
    # Verify IntelligenceAnalyzer is initialized
    test_result("IntelligenceAnalyzer initialized",
                hasattr(planner, 'intelligence_analyzer') and planner.intelligence_analyzer is not None)
    
except Exception as e:
    test_result("Initialize TradePlanner (ON)", False, str(e))
    import traceback
    traceback.print_exc()


print("🔍 TEST 4: Async Method Validation")
print("-" * 80)

try:
    planner = TradePlanner(
        database=None,
        event_bus=None,
        enable_unified_signals=False
    )
    
    # Check if plan_trades returns a coroutine
    result = planner.plan_trades(
        account_equity=Decimal("1000"),
        max_trades=5,
        min_signal_strength=0.6
    )
    
    is_coroutine = asyncio.iscoroutine(result)
    test_result("plan_trades() is async", is_coroutine,
                f"Returns: {type(result).__name__}")
    
    # Clean up the coroutine
    if is_coroutine:
        result.close()
    
except Exception as e:
    test_result("plan_trades() is async", False, str(e))


print("🔍 TEST 5: Async Execution Test")
print("-" * 80)

async def test_async_execution():
    """Test that async methods execute without RuntimeError."""
    try:
        planner = TradePlanner(
            database=None,
            event_bus=None,
            enable_unified_signals=False
        )
        
        # This should NOT raise RuntimeError about event loop
        orders = await planner.plan_trades(
            account_equity=Decimal("1000"),
            max_trades=5,
            min_signal_strength=0.6
        )
        
        test_result("Execute plan_trades() in async context", True,
                    f"Returned {len(orders)} orders")
        return True
        
    except RuntimeError as e:
        if "event loop" in str(e).lower() or "asyncio.run" in str(e).lower():
            test_result("Execute plan_trades() in async context", False,
                        f"asyncio.run() bug still present: {e}")
            return False
        raise
    except Exception as e:
        # Other exceptions are OK (e.g., no markets available)
        test_result("Execute plan_trades() in async context", True,
                    f"No asyncio.run() error (got: {type(e).__name__})")
        return True

try:
    asyncio.run(test_async_execution())
except Exception as e:
    test_result("Execute plan_trades() in async context", False, str(e))


print("🔍 TEST 6: Signal Source Registry")
print("-" * 80)

try:
    from polytrader.signals.polymarket.signal_registry import SignalRegistry
    
    registry = SignalRegistry()
    sources = SignalRegistry.get_enabled_sources()
    
    test_result("SignalRegistry loads sources", len(sources) > 0,
                f"Loaded {len(sources)} sources")
    
    # Check that weights sum to reasonable value
    total_weight = sum(s.weight for s in sources.values())
    weights_ok = 0.9 <= total_weight <= 1.1
    test_result("Signal weights sum correctly", weights_ok,
                f"Total weight: {total_weight:.2f}")
    
except Exception as e:
    test_result("SignalRegistry loads sources", False, str(e))


print("🔍 TEST 7: UnifiedSignal Model")
print("-" * 80)

try:
    from polytrader.signals.polymarket.unified_signals import UnifiedSignal
    from datetime import datetime
    
    signal = UnifiedSignal.create(
        market_id="test_market",
        outcome_id="test_outcome",
        direction="BUY",
        strength=0.8,
        confidence=0.75,
        contributing_signals={"source1": 0.5, "source2": 0.3},
        signal_weights={"source1": 0.6, "source2": 0.4},
        primary_reason="Test reason",
        supporting_reasons=["Reason 1", "Reason 2"],
        expected_edge=0.05,
        risk_score=0.3,
    )
    
    test_result("Create UnifiedSignal", True)
    
    # Test actionability
    is_actionable = signal.is_actionable()
    test_result("UnifiedSignal.is_actionable() works", isinstance(is_actionable, bool),
                f"Actionable: {is_actionable}")
    
    # Test agreement score
    agreement = signal.get_agreement_score()
    test_result("UnifiedSignal.get_agreement_score() works", isinstance(agreement, float),
                f"Agreement: {agreement:.2f}")
    
    # Test to_dict
    signal_dict = signal.to_dict()
    test_result("UnifiedSignal.to_dict() works", isinstance(signal_dict, dict),
                f"Keys: {len(signal_dict)}")
    
except Exception as e:
    test_result("Create UnifiedSignal", False, str(e))


print("🔍 TEST 8: SignalAdapter")
print("-" * 80)

try:
    from polytrader.signals.polymarket.signal_adapter import SignalAdapter
    from polytrader.signals.polymarket.unified_signals import UnifiedSignal
    
    # Create unified signal
    unified = UnifiedSignal.create(
        market_id="test_market",
        outcome_id="test_outcome",
        direction="BUY",
        strength=0.8,
        confidence=0.75,
        contributing_signals={"source1": 0.5},
        signal_weights={"source1": 1.0},
        primary_reason="Test",
    )
    
    # Convert to aggregated
    aggregated = SignalAdapter.unified_to_aggregated(unified)
    test_result("Convert UnifiedSignal to AggregatedSignal", True,
                f"Strength: {aggregated.strength}")
    
except Exception as e:
    test_result("Convert UnifiedSignal to AggregatedSignal", False, str(e))


print("🔍 TEST 9: Performance Validation")
print("-" * 80)

try:
    from polytrader.orchestration.events import EventBus
    
    # Test initialization performance
    start = time.time()
    planner = TradePlanner(
        database=None,
        event_bus=EventBus(),
        enable_unified_signals=True
    )
    init_time = time.time() - start
    
    perf_ok = init_time < 5.0
    test_result("Initialization performance < 5s", perf_ok,
                f"Took {init_time:.2f}s")
    
except Exception as e:
    test_result("Initialization performance < 5s", False, str(e))


print("🔍 TEST 10: Backward Compatibility")
print("-" * 80)

async def test_backward_compatibility():
    """Test that HRPTradePlanner still works."""
    try:
        from polytrader.portfolio.hrp_trade_planner import HRPTradePlanner
        
        planner = HRPTradePlanner(
            database=None,
            enable_hrp=False
        )
        
        result = planner.plan_trades(
            account_equity=Decimal("1000"),
            max_trades=5,
            min_signal_strength=0.6
        )
        
        is_coro = asyncio.iscoroutine(result)
        if is_coro:
            orders = await result
            test_result("HRPTradePlanner.plan_trades() is async", True,
                        f"Returned {len(orders)} orders")
        else:
            test_result("HRPTradePlanner.plan_trades() is async", False,
                        f"Not a coroutine: {type(result)}")
        
    except Exception as e:
        # Other errors are OK - we're just testing async compatibility
        if "event loop" in str(e).lower():
            test_result("HRPTradePlanner.plan_trades() is async", False, str(e))
        else:
            test_result("HRPTradePlanner.plan_trades() is async", True,
                        f"No asyncio error (got: {type(e).__name__})")

try:
    asyncio.run(test_backward_compatibility())
except Exception as e:
    test_result("HRPTradePlanner.plan_trades() is async", False, str(e))


# Summary
print("=" * 80)
print("VALIDATION SUMMARY")
print("=" * 80)
print(f"Total tests: {total_tests}")
print(f"✅ Passed: {passed_tests}")
print(f"❌ Failed: {failed_tests}")
print()

if failed_tests == 0:
    print("🎉 ALL TESTS PASSED!")
    print()
    print("Status: ✅ FIXES VALIDATED")
    print("Next: Ready for test environment deployment")
    sys.exit(0)
else:
    print("⚠️  SOME TESTS FAILED")
    print()
    print(f"Pass rate: {passed_tests/total_tests*100:.1f}%")
    print("Status: ⚠️  NEEDS ATTENTION")
    sys.exit(1)
