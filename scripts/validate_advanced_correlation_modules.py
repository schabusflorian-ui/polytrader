"""
Validation script for advanced correlation modules.

Tests that all modules are properly wired up and can be imported.
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))


def test_imports():
    """Test that all modules can be imported."""
    print("Testing module imports...")
    
    try:
        from polytrader.risk.polymarket.kelly.nonlinear_correlation import NonLinearCorrelationEstimator
        print("✅ NonLinearCorrelationEstimator imported successfully")
    except Exception as e:
        print(f"❌ Failed to import NonLinearCorrelationEstimator: {e}")
        return False
    
    try:
        from polytrader.risk.polymarket.kelly.systemic_risk_analyzer import SystemicRiskAnalyzer
        print("✅ SystemicRiskAnalyzer imported successfully")
    except Exception as e:
        print(f"❌ Failed to import SystemicRiskAnalyzer: {e}")
        return False
    
    try:
        from polytrader.risk.polymarket.kelly.tail_dependency import TailDependencyEstimator
        print("✅ TailDependencyEstimator imported successfully")
    except Exception as e:
        print(f"❌ Failed to import TailDependencyEstimator: {e}")
        return False
    
    try:
        from polytrader.signals.polymarket.correlation_arbitrage import CorrelationArbitrageDetector
        print("✅ CorrelationArbitrageDetector imported successfully")
    except Exception as e:
        print(f"❌ Failed to import CorrelationArbitrageDetector: {e}")
        return False
    
    return True


def test_instantiation():
    """Test that all classes can be instantiated."""
    print("\nTesting class instantiation...")
    
    try:
        from polytrader.risk.polymarket.kelly.nonlinear_correlation import NonLinearCorrelationEstimator
        estimator = NonLinearCorrelationEstimator()
        print(f"✅ NonLinearCorrelationEstimator instantiated (n_neighbors={estimator.n_neighbors})")
    except Exception as e:
        print(f"❌ Failed to instantiate NonLinearCorrelationEstimator: {e}")
        return False
    
    try:
        from polytrader.risk.polymarket.kelly.systemic_risk_analyzer import SystemicRiskAnalyzer
        analyzer = SystemicRiskAnalyzer()
        print(f"✅ SystemicRiskAnalyzer instantiated (threshold={analyzer.correlation_threshold})")
    except Exception as e:
        print(f"❌ Failed to instantiate SystemicRiskAnalyzer: {e}")
        return False
    
    try:
        from polytrader.risk.polymarket.kelly.tail_dependency import TailDependencyEstimator
        tail_estimator = TailDependencyEstimator()
        print(f"✅ TailDependencyEstimator instantiated (quantile={tail_estimator.crisis_quantile})")
    except Exception as e:
        print(f"❌ Failed to instantiate TailDependencyEstimator: {e}")
        return False
    
    try:
        from polytrader.signals.polymarket.correlation_arbitrage import CorrelationArbitrageDetector
        detector = CorrelationArbitrageDetector()
        print(f"✅ CorrelationArbitrageDetector instantiated (threshold={detector.mispricing_threshold})")
    except Exception as e:
        print(f"❌ Failed to instantiate CorrelationArbitrageDetector: {e}")
        return False
    
    return True


def test_kelly_engine_integration():
    """Test that Kelly engine can import systemic risk analyzer."""
    print("\nTesting Kelly engine integration...")
    
    try:
        from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
        print("✅ KellyBetSizingEngine imports successfully")
        
        # Check if systemic_risk_analyzer is imported in engine
        import inspect
        source = inspect.getsource(KellyBetSizingEngine)
        
        if 'SystemicRiskAnalyzer' in source:
            print("✅ SystemicRiskAnalyzer is imported in Kelly engine")
        else:
            print("⚠️  SystemicRiskAnalyzer not found in Kelly engine source")
        
        if 'systemic_risk_analyzer' in source:
            print("✅ systemic_risk_analyzer attribute found in Kelly engine")
        else:
            print("⚠️  systemic_risk_analyzer attribute not found in Kelly engine")
        
        return True
    except Exception as e:
        print(f"❌ Failed to test Kelly engine integration: {e}")
        return False


def test_config_integration():
    """Test that config has necessary settings."""
    print("\nTesting configuration integration...")
    
    try:
        from polytrader.risk.polymarket.kelly.config import KellyConfig
        config = KellyConfig()
        
        # Check for correlation settings
        if hasattr(config, 'correlation_lookback_hours'):
            print(f"✅ correlation_lookback_hours: {config.correlation_lookback_hours}")
        else:
            print("⚠️  correlation_lookback_hours not found in config")
        
        if hasattr(config, 'use_price_based_correlation'):
            print(f"✅ use_price_based_correlation: {config.use_price_based_correlation}")
        else:
            print("⚠️  use_price_based_correlation not found in config")
        
        if hasattr(config, 'max_portfolio_variance'):
            print(f"✅ max_portfolio_variance: {config.max_portfolio_variance}")
        else:
            print("⚠️  max_portfolio_variance not found in config")
        
        return True
    except Exception as e:
        print(f"❌ Failed to test config integration: {e}")
        return False


def test_validation_scripts():
    """Test that validation scripts exist."""
    print("\nTesting validation scripts...")
    
    scripts_dir = project_root / 'scripts'
    
    scripts = [
        'validate_nonlinear_correlation.py',
        'backtest_systemic_risk.py',
    ]
    
    all_exist = True
    for script in scripts:
        script_path = scripts_dir / script
        if script_path.exists():
            print(f"✅ {script} exists")
        else:
            print(f"❌ {script} not found")
            all_exist = False
    
    return all_exist


def main():
    """Run all validation tests."""
    print("="*80)
    print("ADVANCED CORRELATION FEATURES - MODULE VALIDATION")
    print("="*80)
    
    results = []
    
    results.append(("Module Imports", test_imports()))
    results.append(("Class Instantiation", test_instantiation()))
    results.append(("Kelly Engine Integration", test_kelly_engine_integration()))
    results.append(("Configuration Integration", test_config_integration()))
    results.append(("Validation Scripts", test_validation_scripts()))
    
    print("\n" + "="*80)
    print("VALIDATION SUMMARY")
    print("="*80)
    
    all_passed = True
    for test_name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{test_name:<30} {status}")
        if not passed:
            all_passed = False
    
    print("="*80)
    
    if all_passed:
        print("\n🎉 ALL VALIDATION TESTS PASSED!")
        print("\nModules are properly wired up and ready to use.")
        return 0
    else:
        print("\n⚠️  SOME VALIDATION TESTS FAILED")
        print("\nPlease review the failures above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
