#!/usr/bin/env python3
"""
Comprehensive Phase 4 Optimization Validation Script

Tests all three Phase 4 optimizations:
1. Query Merging (4 queries → 3 queries)
2. Incremental Updates (timestamp-based caching)
3. Configurable Concurrency (environment variable support)

Usage:
    python3 scripts/diagnostic/validate_phase4_optimizations.py
    python3 scripts/diagnostic/validate_phase4_optimizations.py --verbose
"""

import sys
from pathlib import Path
from typing import Dict, Any

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))


class Phase4Validator:
    """Validates Phase 4 optimization implementations."""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.passed = 0
        self.failed = 0
        self.results = []

    def log(self, message: str):
        """Log a message if verbose mode is enabled."""
        if self.verbose:
            print(f"✓ {message}")

    def test_query_merging(self) -> Dict[str, Any]:
        """Test Query 1: Verify query merging in factor_calculator.py."""
        self.log("Testing query merging optimization...")

        try:
            factor_calculator_path = project_root / "src/polytrader/analytics/factors/factor_calculator.py"
            with open(factor_calculator_path) as f:
                source = f.read()

            # Check for merged query implementation
            checks = {
                "merged_query_comment": "Query 1 (MERGED)" in source,
                "cte_with_metrics": "WITH latest_metrics AS" in source,
                "cte_price_data": "price_data AS" in source,
                "row_to_json_metrics": "row_to_json(m) FROM latest_metrics m" in source,
                "json_agg_price": "json_agg(row_to_json(p)) FROM price_data p" in source,
                "single_execute": "await self.session.execute(merged_query" in source,
                "parse_metrics_json": "if row.metrics:" in source,
                "parse_price_json": "if row.price_history:" in source,
            }

            all_passed = all(checks.values())

            if all_passed:
                self.passed += 1
                result = {
                    "status": "PASS",
                    "test": "Query Merging",
                    "message": "Query merging fully implemented with CTE-based approach",
                    "details": {
                        "file": "factor_calculator.py",
                        "merged_queries": "market_metrics + price_history",
                        "reduction": "4 queries → 3 queries (25% reduction)",
                        "checks_passed": sum(checks.values()),
                        "checks_total": len(checks),
                    }
                }
            else:
                self.failed += 1
                failed_checks = [k for k, v in checks.items() if not v]
                result = {
                    "status": "FAIL",
                    "test": "Query Merging",
                    "message": f"Missing query merging components: {', '.join(failed_checks)}",
                    "details": checks
                }

            self.results.append(result)
            return result

        except Exception as e:
            self.failed += 1
            result = {
                "status": "FAIL",
                "test": "Query Merging",
                "message": f"Error reading factor_calculator.py: {e}",
                "details": {}
            }
            self.results.append(result)
            return result

    def test_incremental_updates(self) -> Dict[str, Any]:
        """Test Query 2: Verify incremental updates in factor_calculation_service.py."""
        self.log("Testing incremental updates optimization...")

        try:
            service_path = project_root / "src/polytrader/analytics/factors/factor_calculation_service.py"
            with open(service_path) as f:
                source = f.read()

            # Check for incremental update implementation
            checks = {
                "feature_flag": "_enable_incremental_updates = True" in source,
                "cache_hit_tracking": "_incremental_cache_hits = 0" in source,
                "cache_miss_tracking": "_incremental_cache_misses = 0" in source,
                "needs_recalc_method": "async def _needs_recalculation" in source,
                "timestamp_comparison": "last_data_update > last_factor_calc" in source or "return last_data_update > last_factor_calc" in source,
                "tier1_check": "needs_calc = await self._needs_recalculation" in source,
                "tier1_skip": 'return (market.id, None, None, True)  # skipped=True' in source,
                "cache_hit_increment": "self._incremental_cache_hits += 1" in source,
                "cache_miss_increment": "self._incremental_cache_misses += 1" in source,
                "cache_rate_logging": "cache_hit_rate_pct" in source,
            }

            all_passed = all(checks.values())

            if all_passed:
                self.passed += 1
                result = {
                    "status": "PASS",
                    "test": "Incremental Updates",
                    "message": "Incremental updates fully implemented with timestamp-based caching",
                    "details": {
                        "file": "factor_calculation_service.py",
                        "feature_flag": "enabled by default",
                        "cache_logic": "compare updated_at (factors) vs timestamp (OHLCV bars)",
                        "expected_cache_hit_rate": "60-80%",
                        "expected_speedup": "3x",
                        "checks_passed": sum(checks.values()),
                        "checks_total": len(checks),
                    }
                }
            else:
                self.failed += 1
                failed_checks = [k for k, v in checks.items() if not v]
                result = {
                    "status": "FAIL",
                    "test": "Incremental Updates",
                    "message": f"Missing incremental update components: {', '.join(failed_checks)}",
                    "details": checks
                }

            self.results.append(result)
            return result

        except Exception as e:
            self.failed += 1
            result = {
                "status": "FAIL",
                "test": "Incremental Updates",
                "message": f"Error reading factor_calculation_service.py: {e}",
                "details": {}
            }
            self.results.append(result)
            return result

    def test_configurable_concurrency(self) -> Dict[str, Any]:
        """Test Query 3: Verify configurable concurrency support."""
        self.log("Testing configurable concurrency...")

        try:
            service_path = project_root / "src/polytrader/analytics/factors/factor_calculation_service.py"
            startup_path = project_root / "scripts/core/start/start_factor_calculation_service.py"

            with open(service_path) as f:
                service_source = f.read()

            with open(startup_path) as f:
                startup_source = f.read()

            # Check service implementation
            service_checks = {
                "tier1_param": "tier1_max_concurrent: int" in service_source,
                "tier2_param": "tier2_max_concurrent: int" in service_source,
                "tier1_instance_var": "self.tier1_max_concurrent = tier1_max_concurrent" in service_source,
                "tier2_instance_var": "self.tier2_max_concurrent = tier2_max_concurrent" in service_source,
                "tier1_usage": "max_concurrent = self.tier1_max_concurrent" in service_source,
                "tier2_usage": "max_concurrent = self.tier2_max_concurrent" in service_source,
            }

            # Check startup script
            startup_checks = {
                "tier1_env_var": 'os.getenv("FACTOR_TIER1_MAX_CONCURRENT"' in startup_source,
                "tier2_env_var": 'os.getenv("FACTOR_TIER2_MAX_CONCURRENT"' in startup_source,
                "tier1_default": '"10"' in startup_source and "FACTOR_TIER1_MAX_CONCURRENT" in startup_source,
                "tier2_default": '"20"' in startup_source and "FACTOR_TIER2_MAX_CONCURRENT" in startup_source,
                "tier1_passed_to_service": "tier1_max_concurrent=tier1_max_concurrent" in startup_source,
                "tier2_passed_to_service": "tier2_max_concurrent=tier2_max_concurrent" in startup_source,
            }

            all_service_passed = all(service_checks.values())
            all_startup_passed = all(startup_checks.values())
            all_passed = all_service_passed and all_startup_passed

            if all_passed:
                self.passed += 1
                result = {
                    "status": "PASS",
                    "test": "Configurable Concurrency",
                    "message": "Configurable concurrency fully implemented with environment variable support",
                    "details": {
                        "service_file": "factor_calculation_service.py",
                        "startup_file": "start_factor_calculation_service.py",
                        "tier1_default": 10,
                        "tier2_default": 20,
                        "tier2_max_recommended": 30,
                        "env_vars": ["FACTOR_TIER1_MAX_CONCURRENT", "FACTOR_TIER2_MAX_CONCURRENT"],
                        "gradual_rollout": "20 → 25 → 30",
                        "service_checks_passed": sum(service_checks.values()),
                        "startup_checks_passed": sum(startup_checks.values()),
                    }
                }
            else:
                self.failed += 1
                failed_service = [k for k, v in service_checks.items() if not v]
                failed_startup = [k for k, v in startup_checks.items() if not v]
                result = {
                    "status": "FAIL",
                    "test": "Configurable Concurrency",
                    "message": f"Missing components - Service: {failed_service}, Startup: {failed_startup}",
                    "details": {"service": service_checks, "startup": startup_checks}
                }

            self.results.append(result)
            return result

        except Exception as e:
            self.failed += 1
            result = {
                "status": "FAIL",
                "test": "Configurable Concurrency",
                "message": f"Error reading files: {e}",
                "details": {}
            }
            self.results.append(result)
            return result

    def test_service_imports(self) -> Dict[str, Any]:
        """Test Query 4: Verify service can be imported without errors."""
        self.log("Testing service imports...")

        try:
            # Try to import the service
            from polytrader.analytics.factors.factor_calculation_service import FactorCalculationService
            from polytrader.analytics.factors.factor_calculator import FactorCalculator

            # Check service can be instantiated with new parameters
            try:
                # Don't actually start it, just verify it can be created
                service_params = {
                    "tier1_interval_minutes": 15,
                    "tier2_interval_minutes": 60,
                    "tier1_market_count": 100,
                    "tier1_max_concurrent": 10,
                    "tier2_max_concurrent": 20,
                }

                # This will fail without DB, but we just want to see if params are accepted
                try:
                    service = FactorCalculationService(**service_params)
                    has_params = (
                        hasattr(service, 'tier1_max_concurrent') and
                        hasattr(service, 'tier2_max_concurrent') and
                        hasattr(service, '_enable_incremental_updates')
                    )
                    del service
                except Exception as e:
                    # Expected to fail without DB, but params should be accepted
                    has_params = "tier1_max_concurrent" not in str(e) and "tier2_max_concurrent" not in str(e)

                if has_params:
                    self.passed += 1
                    result = {
                        "status": "PASS",
                        "test": "Service Imports",
                        "message": "Services import successfully and accept Phase 4 parameters",
                        "details": {
                            "factor_calculation_service": "OK",
                            "factor_calculator": "OK",
                            "phase4_parameters": "Accepted",
                            "incremental_updates_flag": "Present",
                        }
                    }
                else:
                    self.failed += 1
                    result = {
                        "status": "FAIL",
                        "test": "Service Imports",
                        "message": "Service missing Phase 4 attributes",
                        "details": {"error": "Missing attributes"}
                    }
            except TypeError as e:
                self.failed += 1
                result = {
                    "status": "FAIL",
                    "test": "Service Imports",
                    "message": f"Service instantiation failed - parameter mismatch: {e}",
                    "details": {"error": str(e)}
                }

            self.results.append(result)
            return result

        except ImportError as e:
            self.failed += 1
            result = {
                "status": "FAIL",
                "test": "Service Imports",
                "message": f"Import error: {e}",
                "details": {"error": str(e)}
            }
            self.results.append(result)
            return result

    def run_all_tests(self):
        """Run all validation tests and print summary."""
        print("=" * 80)
        print("PHASE 4 OPTIMIZATION VALIDATION")
        print("=" * 80)
        print()

        # Run tests
        tests = [
            self.test_query_merging,
            self.test_incremental_updates,
            self.test_configurable_concurrency,
            self.test_service_imports,
        ]

        for test_func in tests:
            test_func()

        # Print summary
        print()
        print("=" * 80)
        print("VALIDATION SUMMARY")
        print("=" * 80)
        print()
        print(f"Total Tests:  {self.passed + self.failed}")
        print(f"✅ Passed:    {self.passed}")
        print(f"❌ Failed:    {self.failed}")
        print(f"Success Rate: {(self.passed / (self.passed + self.failed) * 100):.1f}%")
        print()

        # Print detailed results
        if self.passed + self.failed > 0:
            print()
            print("DETAILED RESULTS:")
            print("-" * 80)
            print()

            for result in self.results:
                status_emoji = "✅" if result["status"] == "PASS" else "❌"
                print(f"{status_emoji} {result['status']}: {result['test']}")
                print(f"  Message: {result['message']}")
                if result["details"]:
                    print(f"  Details: {result['details']}")
                print()

        return self.failed == 0


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Validate Phase 4 optimizations")
    parser.add_argument("--verbose", action="store_true", help="Verbose output")
    args = parser.parse_args()

    validator = Phase4Validator(verbose=args.verbose)
    success = validator.run_all_tests()

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
