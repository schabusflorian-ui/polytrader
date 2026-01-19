#!/usr/bin/env python3
"""
Phase 1: Basic Verification of Value Hunter Strategies.

Tests:
1. File existence
2. Direct import
3. Strategy instantiation
4. Basic parameter checking
5. Registry functionality
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def test_file_existence():
    """Test that strategy files exist."""
    print("\n" + "=" * 70)
    print("TEST 1: File Existence")
    print("=" * 70)
    
    strategy_dir = Path("src/polytrader/signals/polymarket/strategies")
    files_to_check = [
        "value_based_market_selection.py",
        "clear_win_detection.py",
        "register_value_hunter_strategies.py",
    ]
    
    all_exist = True
    for filename in files_to_check:
        filepath = strategy_dir / filename
        if filepath.exists():
            print(f"✅ {filename}")
        else:
            print(f"❌ {filename} - NOT FOUND!")
            all_exist = False
    
    return all_exist


def test_direct_import():
    """Test direct import of strategies."""
    print("\n" + "=" * 70)
    print("TEST 2: Direct Import")
    print("=" * 70)
    
    try:
        from polytrader.signals.polymarket.strategies.value_based_market_selection import (
            ValueBasedMarketSelection,
        )
        print("✅ ValueBasedMarketSelection imported")
    except Exception as e:
        print(f"❌ ValueBasedMarketSelection import failed: {e}")
        return False
    
    try:
        from polytrader.signals.polymarket.strategies.clear_win_detection import (
            ClearWinDetection,
        )
        print("✅ ClearWinDetection imported")
    except Exception as e:
        print(f"❌ ClearWinDetection import failed: {e}")
        return False
    
    return True


def test_strategy_instantiation():
    """Test strategy instantiation with default parameters."""
    print("\n" + "=" * 70)
    print("TEST 3: Strategy Instantiation")
    print("=" * 70)
    
    try:
        from polytrader.signals.polymarket.strategies.value_based_market_selection import (
            ValueBasedMarketSelection,
        )
        
        strategy = ValueBasedMarketSelection()
        print(f"✅ ValueBasedMarketSelection instantiated")
        print(f"   Name: {strategy.name}")
        print(f"   Version: {strategy.version}")
        print(f"   Stateful: {strategy.is_stateful}")
        print(f"   Margin of Safety: {strategy.margin_of_safety}")
        print(f"   Min Edge: {strategy.min_edge_threshold}")
    except Exception as e:
        print(f"❌ ValueBasedMarketSelection instantiation failed: {e}")
        return False
    
    try:
        from polytrader.signals.polymarket.strategies.clear_win_detection import (
            ClearWinDetection,
        )
        
        strategy = ClearWinDetection()
        print(f"\n✅ ClearWinDetection instantiated")
        print(f"   Name: {strategy.name}")
        print(f"   Version: {strategy.version}")
        print(f"   Stateful: {strategy.is_stateful}")
        print(f"   Max Margin: {strategy.max_margin}")
        print(f"   Min Probability: {strategy.min_probability}")
    except Exception as e:
        print(f"❌ ClearWinDetection instantiation failed: {e}")
        return False
    
    return True


def test_custom_parameters():
    """Test strategy instantiation with custom parameters."""
    print("\n" + "=" * 70)
    print("TEST 4: Custom Parameters")
    print("=" * 70)
    
    try:
        from polytrader.signals.polymarket.strategies.value_based_market_selection import (
            ValueBasedMarketSelection,
        )
        
        strategy = ValueBasedMarketSelection(
            margin_of_safety=0.3,
            min_edge_threshold=0.10,
            min_confidence=0.8,
        )
        print(f"✅ ValueBasedMarketSelection with custom params")
        print(f"   Margin of Safety: {strategy.margin_of_safety} (expected: 0.3)")
        print(f"   Min Edge: {strategy.min_edge_threshold} (expected: 0.10)")
        print(f"   Min Confidence: {strategy.min_confidence} (expected: 0.8)")
        
        assert strategy.margin_of_safety == 0.3
        assert strategy.min_edge_threshold == 0.10
        assert strategy.min_confidence == 0.8
        print("✅ All parameters match")
    except Exception as e:
        print(f"❌ Custom parameters failed: {e}")
        return False
    
    return True


def test_registry_functionality():
    """Test strategy registry integration."""
    print("\n" + "=" * 70)
    print("TEST 5: Registry Functionality")
    print("=" * 70)
    
    try:
        from polytrader.signals.polymarket.strategies.strategy_registry import (
            StrategyRegistry,
        )
        from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import (
            register_value_hunter_strategies,
        )
        
        # Create registry and register
        registry = StrategyRegistry()
        count = register_value_hunter_strategies(registry)
        print(f"✅ Registered {count} strategies")
        
        # List strategies
        strategies = registry.list_all()
        print(f"✅ Available strategies: {', '.join(strategies)}")
        
        assert "value_based_market_selection" in strategies
        assert "clear_win_detection" in strategies
        print("✅ Both strategies found in registry")
        
        # Create instances from registry
        vbms = registry.create_instance("value_based_market_selection")
        print(f"✅ Created {vbms.__class__.__name__} from registry")
        
        cwd = registry.create_instance("clear_win_detection")
        print(f"✅ Created {cwd.__class__.__name__} from registry")
        
        return True
    except Exception as e:
        print(f"❌ Registry functionality failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_algorithm_imports():
    """Test that core algorithms can be imported."""
    print("\n" + "=" * 70)
    print("TEST 6: Core Algorithm Imports")
    print("=" * 70)
    
    algorithms = [
        ("polytrader.risk.polymarket.edge_calculator", "EdgeCalculator"),
        (
            "polytrader.risk.polymarket.kelly.probability_calibrator",
            "ProbabilityCalibrator",
        ),
        (
            "polytrader.signals.polymarket.integrated_strategy_evaluator",
            "IntegratedStrategyEvaluator",
        ),
    ]
    
    all_imported = True
    for module_path, class_name in algorithms:
        try:
            module = __import__(module_path, fromlist=[class_name])
            cls = getattr(module, class_name)
            print(f"✅ {class_name}")
        except Exception as e:
            print(f"❌ {class_name}: {e}")
            all_imported = False
    
    return all_imported


def main():
    """Run all verification tests."""
    print("\n" + "=" * 70)
    print("VALUE HUNTER - PHASE 1: BASIC VERIFICATION")
    print("=" * 70)
    
    tests = [
        ("File Existence", test_file_existence),
        ("Direct Import", test_direct_import),
        ("Strategy Instantiation", test_strategy_instantiation),
        ("Custom Parameters", test_custom_parameters),
        ("Registry Functionality", test_registry_functionality),
        ("Algorithm Imports", test_algorithm_imports),
    ]
    
    results = {}
    for test_name, test_func in tests:
        try:
            results[test_name] = test_func()
        except Exception as e:
            print(f"\n❌ {test_name} crashed: {e}")
            import traceback
            traceback.print_exc()
            results[test_name] = False
    
    # Summary
    print("\n" + "=" * 70)
    print("TEST SUMMARY")
    print("=" * 70)
    
    passed = sum(1 for result in results.values() if result)
    total = len(results)
    
    for test_name, result in results.items():
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status} - {test_name}")
    
    print("\n" + "=" * 70)
    print(f"Results: {passed}/{total} tests passed")
    print("=" * 70)
    
    if passed == total:
        print("\n🎉 All tests passed! Strategies are ready for Phase 2.")
        return 0
    else:
        print(f"\n⚠️  {total - passed} test(s) failed. Please review and fix.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
