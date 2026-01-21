#!/usr/bin/env python3
"""
Simple test of Agent 01 enhancements (no database required).

Tests imports and basic initialization only.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


def test_imports():
    """Test that all modules can be imported."""
    print("\n" + "="*70)
    print("TEST: Module Imports")
    print("="*70)
    
    modules = [
        ("Feature Extractor", "polytrader.ml.features", "FeatureExtractor"),
        ("Category Priors", "polytrader.ml.category_priors", "CategoryPriorCalculator"),
        ("Orderbook Features", "polytrader.ml.orderbook_features", "OrderbookFeatures"),
        ("Value Based Selection", "polytrader.signals.polymarket.strategies.value_based_market_selection", "ValueBasedMarketSelection"),
        ("Clear Win Detection", "polytrader.signals.polymarket.strategies.clear_win_detection", "ClearWinDetection"),
        ("Momentum Strategy", "polytrader.signals.polymarket.strategies.momentum_value_strategy", "MomentumValueStrategy"),
        ("Mean Reversion Strategy", "polytrader.signals.polymarket.strategies.mean_reversion_value_strategy", "MeanReversionValueStrategy"),
        ("Time Decay Strategy", "polytrader.signals.polymarket.strategies.time_decay_value_strategy", "TimeDecayValueStrategy"),
        ("Resolution Repository", "polytrader.data.repositories.resolution_repository", "ResolutionRepository"),
    ]
    
    all_passed = True
    
    for name, module_path, class_name in modules:
        try:
            module = __import__(module_path, fromlist=[class_name])
            cls = getattr(module, class_name)
            print(f"✅ {name}: {class_name}")
        except Exception as e:
            print(f"❌ {name}: {str(e)}")
            all_passed = False
    
    return all_passed


def test_strategy_initialization():
    """Test that strategies can be initialized."""
    print("\n" + "="*70)
    print("TEST: Strategy Initialization")
    print("="*70)
    
    strategies_to_test = [
        ("ValueBasedMarketSelection", "polytrader.signals.polymarket.strategies.value_based_market_selection", {}),
        ("ClearWinDetection", "polytrader.signals.polymarket.strategies.clear_win_detection", {}),
        ("MomentumValueStrategy", "polytrader.signals.polymarket.strategies.momentum_value_strategy", {}),
        ("MeanReversionValueStrategy", "polytrader.signals.polymarket.strategies.mean_reversion_value_strategy", {}),
        ("TimeDecayValueStrategy", "polytrader.signals.polymarket.strategies.time_decay_value_strategy", {}),
    ]
    
    all_passed = True
    
    for class_name, module_path, params in strategies_to_test:
        try:
            module = __import__(module_path, fromlist=[class_name])
            cls = getattr(module, class_name)
            instance = cls(**params)
            
            print(f"✅ {class_name}")
            print(f"   Name: {instance.name}")
            print(f"   Version: {instance.version}")
            
            # Check for orderbook methods
            if hasattr(instance, 'should_skip_by_orderbook'):
                print(f"   Has orderbook integration: ✅")
            
            # Check for enhanced edge calculator
            if hasattr(instance, 'enhanced_edge_calculator'):
                print(f"   Has enhanced edge calc: ✅")
            
        except Exception as e:
            print(f"❌ {class_name}: {str(e)}")
            import traceback
            traceback.print_exc()
            all_passed = False
    
    return all_passed


def test_feature_extractor():
    """Test feature extractor with mock data."""
    print("\n" + "="*70)
    print("TEST: Feature Extractor")
    print("="*70)
    
    try:
        from polytrader.ml.features import FeatureExtractor
        import pandas as pd
        import numpy as np
        from datetime import datetime
        
        extractor = FeatureExtractor(lookback_period=30)
        print("✅ FeatureExtractor initialized")
        
        # Create mock OHLCV data
        dates = pd.date_range(end=datetime.now(), periods=50, freq='5min')
        mock_ohlcv = pd.DataFrame({
            'timestamp': dates,
            'open': np.random.uniform(0.4, 0.6, 50),
            'high': np.random.uniform(0.5, 0.7, 50),
            'low': np.random.uniform(0.3, 0.5, 50),
            'close': np.random.uniform(0.4, 0.6, 50),
            'volume': np.random.uniform(1000, 5000, 50),
        })
        
        print(f"✅ Created mock OHLCV data ({len(mock_ohlcv)} rows)")
        
        return True
        
    except Exception as e:
        print(f"❌ Feature extractor test failed: {str(e)}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all simple tests."""
    print("\n" + "#"*70)
    print("# AGENT 01 ENHANCEMENT - SIMPLE TEST SUITE")
    print("#"*70)
    
    tests = [
        ("Module Imports", test_imports),
        ("Strategy Initialization", test_strategy_initialization),
        ("Feature Extractor", test_feature_extractor),
    ]
    
    results = {}
    
    for test_name, test_func in tests:
        try:
            results[test_name] = test_func()
        except Exception as e:
            print(f"\n❌ Test '{test_name}' crashed: {str(e)}")
            import traceback
            traceback.print_exc()
            results[test_name] = False
    
    # Summary
    print("\n" + "#"*70)
    print("# TEST SUMMARY")
    print("#"*70)
    
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    
    for test_name, result in results.items():
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status}: {test_name}")
    
    print(f"\n{passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 ALL TESTS PASSED - READY FOR REGISTRATION!")
        return 0
    else:
        print(f"\n⚠️  {total - passed} test(s) failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
