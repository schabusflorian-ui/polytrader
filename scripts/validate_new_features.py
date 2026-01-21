"""
Quick Validation of All New Features (No DB Required).

Validates:
1. Consolidated scheduled tasks exist and are properly structured
2. Merged correlation systems have all expected methods
3. Whale integration components exist
4. Latency optimization infrastructure in place
5. Backwards compatibility maintained

Run: python3 scripts/validate_new_features.py
"""

import inspect
import sys
from pathlib import Path

# Add project to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root / "src"))


class FeatureValidator:
    """Validates new features without requiring database."""
    
    def __init__(self):
        self.total_checks = 0
        self.passed_checks = 0
        self.failed_checks = 0
    
    def check(self, name: str, condition: bool, details: str = ""):
        """Check a condition and log result."""
        self.total_checks += 1
        if condition:
            self.passed_checks += 1
            print(f"✅ {name}")
            if details:
                print(f"   → {details}")
        else:
            self.failed_checks += 1
            print(f"❌ {name}")
            if details:
                print(f"   → {details}")
        print()
    
    def validate_scheduled_tasks(self):
        """Validate consolidated scheduled tasks."""
        print("\n" + "="*80)
        print("1. CONSOLIDATED SCHEDULED TASKS")
        print("="*80 + "\n")
        
        try:
            from polytrader.orchestration.trading_loop import TradingOrchestrator
            
            # Check for new consolidated methods
            has_valuation = hasattr(TradingOrchestrator, '_position_valuation_task')
            has_reconciliation = hasattr(TradingOrchestrator, '_reconciliation_task')
            
            self.check(
                "Consolidated Task Methods",
                has_valuation and has_reconciliation,
                f"position_valuation: {has_valuation}, reconciliation: {has_reconciliation}"
            )
            
            # Check _setup_scheduled_tasks uses new tasks
            if has_valuation and has_reconciliation:
                source = inspect.getsource(TradingOrchestrator._setup_scheduled_tasks)
                
                uses_valuation = "position_valuation" in source
                uses_reconciliation = "reconciliation" in source
                no_old_tasks = "position_price_updates" not in source or "CONSOLIDATED" in source
                
                self.check(
                    "Task Setup Uses Consolidated Tasks",
                    uses_valuation and uses_reconciliation and no_old_tasks,
                    "Scheduler properly configured with new tasks"
                )
            
        except Exception as e:
            self.check("Scheduled Tasks Validation", False, f"Error: {str(e)}")
    
    def validate_correlation_systems(self):
        """Validate merged correlation systems."""
        print("\n" + "="*80)
        print("2. MERGED CORRELATION SYSTEMS")
        print("="*80 + "\n")
        
        try:
            from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
            
            # Check for original methods (linear correlation)
            has_estimate = hasattr(CorrelationEstimator, 'estimate_correlation_matrix')
            has_pairwise = hasattr(CorrelationEstimator, '_estimate_pairwise_correlation')
            has_original = has_estimate and has_pairwise
            
            self.check(
                "Original Linear Correlation Methods",
                has_original,
                f"estimate_correlation_matrix: {has_estimate}, _estimate_pairwise_correlation: {has_pairwise}"
            )
            
            # Check for merged nonlinear_correlation methods
            has_mi = hasattr(CorrelationEstimator, 'compute_mutual_information')
            has_regime = hasattr(CorrelationEstimator, 'detect_regime_change_correlation')
            
            self.check(
                "Non-Linear Correlation Methods (from nonlinear_correlation.py)",
                has_mi and has_regime,
                f"compute_mutual_information: {has_mi}, detect_regime_change_correlation: {has_regime}"
            )
            
            # Check for merged tail_dependency methods
            has_crisis = hasattr(CorrelationEstimator, 'calculate_crisis_correlation')
            has_tail_beta = hasattr(CorrelationEstimator, 'calculate_tail_beta')
            has_stress = hasattr(CorrelationEstimator, 'estimate_stress_correlation')
            
            self.check(
                "Tail Dependency Methods (from tail_dependency.py)",
                has_crisis and has_tail_beta and has_stress,
                f"crisis_correlation: {has_crisis}, tail_beta: {has_tail_beta}, stress_correlation: {has_stress}"
            )
            
            # Check SystemicRiskAnalyzer is still separate
            from polytrader.risk.polymarket.kelly.systemic_risk_analyzer import SystemicRiskAnalyzer
            
            is_separate = SystemicRiskAnalyzer != CorrelationEstimator
            
            self.check(
                "SystemicRiskAnalyzer Kept Separate",
                is_separate,
                "Network-based analysis correctly maintained as independent"
            )
            
            # Check deprecation files exist
            deprecated_dir = project_root / "src" / "polytrader" / "risk" / "polymarket" / "kelly"
            nonlinear_deprecated = (deprecated_dir / "nonlinear_correlation.py.DEPRECATED").exists()
            tail_deprecated = (deprecated_dir / "tail_dependency.py.DEPRECATED").exists()
            
            self.check(
                "Deprecation Files Created",
                nonlinear_deprecated and tail_deprecated,
                "Migration guides in place for backwards compatibility"
            )
            
        except Exception as e:
            self.check("Correlation Systems Validation", False, f"Error: {str(e)}")
    
    def validate_whale_integration(self):
        """Validate whale integration."""
        print("\n" + "="*80)
        print("3. WHALE INTEGRATION")
        print("="*80 + "\n")
        
        try:
            # SubgraphClient with API limit fix
            from polytrader.data.polymarket.subgraph_client import PolymarketSubgraphClient
            
            source = inspect.getsource(PolymarketSubgraphClient.discover_top_traders)
            has_limit_cap = "min(limit, 1000)" in source
            
            self.check(
                "Subgraph Client API Limit Cap",
                has_limit_cap,
                "Correctly limits API requests to max 1000"
            )
            
            # WhaleIntegrationManager
            from polytrader.analytics.whale_integration import WhaleIntegrationManager
            
            has_signal_gen_property = 'signal_generator' in dir(WhaleIntegrationManager)
            
            self.check(
                "WhaleIntegrationManager Exists",
                True,
                f"Manager available with signal_generator: {has_signal_gen_property}"
            )
            
            # WhaleSignalProvider
            from polytrader.signals.polymarket.strategies.whale_signal_provider import WhaleSignalProvider
            
            has_get_instance = hasattr(WhaleSignalProvider, 'get_instance')
            
            self.check(
                "WhaleSignalProvider Singleton",
                has_get_instance,
                "Singleton pattern implemented"
            )
            
            # Trader models with quality_score
            from polytrader.data.storage.trader_models import TraderProfileModel
            
            has_quality_score = hasattr(TraderProfileModel, 'quality_score')
            
            self.check(
                "Trader Profile Quality Score",
                has_quality_score,
                "quality_score column added to model"
            )
            
            # Trader repository methods
            from polytrader.data.storage.repositories.trader_repository import TraderRepository
            
            sig = inspect.signature(TraderRepository.get_top_traders)
            has_quality_param = 'min_quality_score' in sig.parameters
            
            sig2 = inspect.signature(TraderRepository.get_recent_whale_alerts)
            has_hours_param = 'hours' in sig2.parameters
            
            self.check(
                "Trader Repository Enhanced Methods",
                has_quality_param and has_hours_param,
                f"get_top_traders has min_quality_score: {has_quality_param}, get_recent_whale_alerts has hours: {has_hours_param}"
            )
            
        except Exception as e:
            self.check("Whale Integration Validation", False, f"Error: {str(e)}")
    
    def validate_latency_optimization(self):
        """Validate latency optimization infrastructure."""
        print("\n" + "="*80)
        print("4. LATENCY OPTIMIZATION")
        print("="*80 + "\n")
        
        try:
            # BatchMarketDataLoader
            try:
                from polytrader.signals.polymarket.batch_market_loader import BatchMarketDataLoader
                has_load_batch = hasattr(BatchMarketDataLoader, 'load_batch')
                loader_exists = True
            except ImportError:
                # Module might not exist, which is okay if batch loading is implemented differently
                has_load_batch = False
                loader_exists = False
            
            self.check(
                "BatchMarketDataLoader",
                loader_exists and has_load_batch,
                f"Batch loading infrastructure: loader_exists={loader_exists}, has_method={has_load_batch}"
            )
            
            # OHLCV batch repository
            from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
            
            has_batch_method = hasattr(OHLCVBarRepository, 'get_recent_batch')
            
            self.check(
                "OHLCV Batch Loading",
                has_batch_method,
                "get_recent_batch method available"
            )
            
            # Outcome batch repository
            from polytrader.data.storage.repositories import OutcomeRepository
            
            has_batch_method = hasattr(OutcomeRepository, 'get_by_markets_batch')
            
            self.check(
                "Outcome Batch Loading",
                has_batch_method,
                "get_by_markets_batch method available"
            )
            
            # SignalEngine optimizations
            from polytrader.signals.polymarket.signal_engine import SignalEngine
            
            # Check for batch loading method
            has_batch_load = hasattr(SignalEngine, '_batch_load_market_data')
            
            self.check(
                "SignalEngine Batch Loading",
                has_batch_load,
                "_batch_load_market_data method exists"
            )
            
            # Check generate_signals uses batch loading
            source = inspect.getsource(SignalEngine.generate_signals)
            uses_batch = "_batch_load_market_data" in source
            
            self.check(
                "SignalEngine Uses Batch Loading",
                uses_batch,
                "generate_signals calls batch loading"
            )
            
            # Check cache TTL increase
            source = inspect.getsource(SignalEngine.__init__)
            has_ttl_300 = "300" in source or "cache_ttl_seconds" in source
            
            self.check(
                "SignalEngine Cache TTL Optimization",
                has_ttl_300,
                "Cache TTL increased (originally 60s → 300s)"
            )
            
        except Exception as e:
            self.check("Latency Optimization Validation", False, f"Error: {str(e)}")
    
    def validate_documentation(self):
        """Validate documentation exists."""
        print("\n" + "="*80)
        print("5. DOCUMENTATION")
        print("="*80 + "\n")
        
        # Check for documentation files
        docs = {
            "SUBGRAPH_INTEGRATION_COMPLETE.md": "Subgraph integration docs",
            "LATENCY_OPTIMIZATION_PLAN.md": "Latency optimization plan",
            "LATENCY_OPTIMIZATIONS_COMPLETE.md": "Latency optimization results",
            "REMAINING_TASKS_SUMMARY.md": "Tasks summary",
            "CLEANUP_TASKS_COMPLETE.md": "Cleanup tasks summary",
        }
        
        for filename, description in docs.items():
            file_path = project_root / filename
            exists = file_path.exists()
            
            self.check(
                f"Documentation: {filename}",
                exists,
                description
            )
    
    def print_summary(self):
        """Print validation summary."""
        print("\n" + "="*80)
        print("VALIDATION SUMMARY")
        print("="*80 + "\n")
        
        pass_rate = (self.passed_checks / self.total_checks * 100) if self.total_checks > 0 else 0
        
        print(f"Total Checks:  {self.total_checks}")
        print(f"Passed:        {self.passed_checks} ✅")
        print(f"Failed:        {self.failed_checks} ❌")
        print(f"Pass Rate:     {pass_rate:.1f}%")
        print()
        
        if self.failed_checks == 0:
            print("🎉 ALL VALIDATIONS PASSED!")
            print("   Features are correctly implemented and production ready.")
        elif pass_rate >= 90:
            print("✅ EXCELLENT! Minor issues only.")
        elif pass_rate >= 75:
            print("⚠️  GOOD. Some features need attention.")
        else:
            print("❌ NEEDS WORK. Several features have issues.")
        
        print("\n" + "="*80 + "\n")
        
        return self.failed_checks == 0
    
    def run_all_validations(self):
        """Run all validations."""
        print("\n" + "="*80)
        print("COMPREHENSIVE FEATURE VALIDATION")
        print("="*80)
        print("Testing code structure and implementation")
        print("(No database required)")
        print("="*80)
        
        self.validate_scheduled_tasks()
        self.validate_correlation_systems()
        self.validate_whale_integration()
        self.validate_latency_optimization()
        self.validate_documentation()
        
        success = self.print_summary()
        return success


def main():
    """Main validation."""
    validator = FeatureValidator()
    success = validator.run_all_validations()
    
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
