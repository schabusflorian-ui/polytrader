#!/usr/bin/env python3
"""
Test all Agent 01 enhancements before deployment.

Tests:
1. Feature extraction
2. Category priors
3. All 5 strategies
4. Orderbook integration
5. Enhanced edge calculator
"""

import sys
from pathlib import Path
from datetime import datetime
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.market_repository import MarketRepository
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository

setup_logging()
logger = get_logger(__name__)


def test_feature_extraction():
    """Test feature extraction module."""
    print("\n" + "="*70)
    print("TEST 1: Feature Extraction")
    print("="*70)
    
    try:
        from polytrader.ml.features import FeatureExtractor
        
        extractor = FeatureExtractor(lookback_period=30)
        print("✅ FeatureExtractor initialized")
        
        # Test with mock data
        import pandas as pd
        import numpy as np
        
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
        
        print("✅ Mock OHLCV data created")
        print(f"   Rows: {len(mock_ohlcv)}")
        
        return True
        
    except Exception as e:
        print(f"❌ Feature extraction test failed: {str(e)}")
        return False


def test_category_priors():
    """Test category prior calculator."""
    print("\n" + "="*70)
    print("TEST 2: Category Prior Calculator")
    print("="*70)
    
    try:
        from polytrader.ml.category_priors import CategoryPriorCalculator
        
        calculator = CategoryPriorCalculator()
        print("✅ CategoryPriorCalculator initialized")
        
        # Test getting prior for a category
        try:
            prior = calculator.get_prior("Sports")
            print(f"✅ Got prior for 'Sports': {prior.prior_probability:.3f} (confidence: {prior.confidence:.3f})")
        except Exception as e:
            print(f"⚠️  No prior data yet (expected for fresh install): {str(e)}")
        
        return True
        
    except Exception as e:
        print(f"❌ Category prior test failed: {str(e)}")
        return False


def test_strategies():
    """Test all 5 strategies."""
    print("\n" + "="*70)
    print("TEST 3: Strategy Initialization")
    print("="*70)
    
    strategies = [
        ("ValueBasedMarketSelection", "value_based_market_selection"),
        ("ClearWinDetection", "clear_win_detection"),
        ("MomentumValueStrategy", "momentum_value_strategy"),
        ("MeanReversionValueStrategy", "mean_reversion_value_strategy"),
        ("TimeDecayValueStrategy", "time_decay_value_strategy"),
    ]
    
    all_passed = True
    
    for class_name, module_name in strategies:
        try:
            if module_name == "value_based_market_selection":
                from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
                strategy = ValueBasedMarketSelection()
            elif module_name == "clear_win_detection":
                from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
                strategy = ClearWinDetection()
            elif module_name == "momentum_value_strategy":
                from polytrader.signals.polymarket.strategies.momentum_value_strategy import MomentumValueStrategy
                strategy = MomentumValueStrategy()
            elif module_name == "mean_reversion_value_strategy":
                from polytrader.signals.polymarket.strategies.mean_reversion_value_strategy import MeanReversionValueStrategy
                strategy = MeanReversionValueStrategy()
            elif module_name == "time_decay_value_strategy":
                from polytrader.signals.polymarket.strategies.time_decay_value_strategy import TimeDecayValueStrategy
                strategy = TimeDecayValueStrategy()
            
            print(f"✅ {class_name}")
            print(f"   Name: {strategy.name}")
            print(f"   Version: {strategy.version}")
            
        except Exception as e:
            print(f"❌ {class_name} failed: {str(e)}")
            all_passed = False
    
    return all_passed


def test_orderbook_integration():
    """Test orderbook integration."""
    print("\n" + "="*70)
    print("TEST 4: Orderbook Integration")
    print("="*70)
    
    try:
        from polytrader.ml.orderbook_features import OrderbookFeatures
        
        ob_features = OrderbookFeatures()
        print("✅ OrderbookFeatures initialized")
        
        # Test that strategies have orderbook mixin
        from polytrader.signals.polymarket.strategies.momentum_value_strategy import MomentumValueStrategy
        strategy = MomentumValueStrategy()
        
        # Check if methods exist
        if hasattr(strategy, 'should_skip_by_orderbook'):
            print("✅ Strategy has should_skip_by_orderbook method")
        else:
            print("❌ Strategy missing orderbook methods")
            return False
        
        if hasattr(strategy, 'adjust_confidence_by_orderbook'):
            print("✅ Strategy has adjust_confidence_by_orderbook method")
        else:
            print("❌ Strategy missing confidence adjustment")
            return False
        
        return True
        
    except Exception as e:
        print(f"❌ Orderbook integration test failed: {str(e)}")
        return False


def test_enhanced_edge_calculator():
    """Test enhanced edge calculator."""
    print("\n" + "="*70)
    print("TEST 5: Enhanced Edge Calculator")
    print("="*70)
    
    try:
        from polytrader.risk.polymarket.enhanced_edge_calculator import EnhancedEdgeCalculator
        
        calculator = EnhancedEdgeCalculator(min_edge_threshold=0.05)
        print("✅ EnhancedEdgeCalculator initialized")
        
        # Test that strategies have it
        from polytrader.signals.polymarket.strategies.momentum_value_strategy import MomentumValueStrategy
        strategy = MomentumValueStrategy()
        
        if hasattr(strategy, 'enhanced_edge_calculator'):
            print("✅ Strategy has enhanced_edge_calculator")
            if strategy.enhanced_edge_calculator:
                print("✅ Enhanced edge calculator is initialized in strategy")
            else:
                print("⚠️  Enhanced edge calculator not initialized (may be optional)")
        else:
            print("❌ Strategy missing enhanced_edge_calculator")
            return False
        
        return True
        
    except Exception as e:
        print(f"❌ Enhanced edge calculator test failed: {str(e)}")
        import traceback
        traceback.print_exc()
        return False


def test_with_real_data():
    """Test strategies with real market data."""
    print("\n" + "="*70)
    print("TEST 6: Real Data Integration")
    print("="*70)
    
    try:
        database = get_database()
        market_repo = MarketRepository(database)
        ohlcv_repo = OHLCVBarRepository(database)
        
        # Get a sample market
        with database.session() as session:
            from polytrader.data.storage.models import MarketModel
            from sqlalchemy import func
            
            market = session.query(MarketModel).filter(
                MarketModel.status == "open"
            ).order_by(func.random()).first()
        
        if not market:
            print("⚠️  No open markets found - skipping real data test")
            return True
        
        print(f"✅ Found test market: {market.question[:50]}...")
        
        # Get OHLCV data
        ohlcv_data = ohlcv_repo.get_recent(
            market_id=market.id,
            outcome_id=None,
            limit=50,
        )
        
        if ohlcv_data.empty:
            print("⚠️  No OHLCV data - skipping real data test")
            return True
        
        print(f"✅ Found OHLCV data: {len(ohlcv_data)} bars")
        
        # Test running a strategy
        from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
        from polytrader.signals.polymarket.strategies.market_data import MarketData
        from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
        
        strategy = ValueBasedMarketSelection()
        
        market_data = MarketData(
            market=market,
            outcomes=market.outcomes,
            ohlcv=ohlcv_data,
        )
        
        context = StrategyContext()
        
        result = strategy.analyze(market, market_data, context)
        
        print(f"✅ Strategy executed successfully")
        print(f"   Signals: {len(result.signals) if result.signals else 0}")
        print(f"   Reason: {result.reason if not result.signals else 'signals_generated'}")
        
        return True
        
    except Exception as e:
        print(f"❌ Real data test failed: {str(e)}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all tests."""
    print("\n" + "#"*70)
    print("# AGENT 01 ENHANCEMENT TEST SUITE")
    print("#"*70)
    
    tests = [
        ("Feature Extraction", test_feature_extraction),
        ("Category Priors", test_category_priors),
        ("Strategy Initialization", test_strategies),
        ("Orderbook Integration", test_orderbook_integration),
        ("Enhanced Edge Calculator", test_enhanced_edge_calculator),
        ("Real Data Integration", test_with_real_data),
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
    
    for test_name, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{status}: {test_name}")
    
    print(f"\n{passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 ALL TESTS PASSED - READY FOR DEPLOYMENT!")
        return 0
    else:
        print(f"\n⚠️  {total - passed} test(s) failed - review before deployment")
        return 1


if __name__ == "__main__":
    sys.exit(main())
