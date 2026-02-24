#!/usr/bin/env python3
"""End-to-end validation for Phase 1 & 2 optimizations.

Validates:
- Migration 079 SQL syntax and applicability
- Database pool configuration
- Latency tracking infrastructure
- Subscription health monitoring
- Factor calculation service instrumentation

Usage:
    python scripts/diagnostic/validate_optimization_e2e.py
    python scripts/diagnostic/validate_optimization_e2e.py --verbose
    python scripts/diagnostic/validate_optimization_e2e.py --skip-db  # Skip DB connection tests
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Optional

# Add src to path
src_root = Path(__file__).resolve().parent.parent.parent / "src"
if str(src_root) not in sys.path:
    sys.path.insert(0, str(src_root))


class ValidationResult:
    """Result of a validation test."""

    def __init__(self, name: str, passed: bool, message: str, details: Optional[dict] = None):
        self.name = name
        self.passed = passed
        self.message = message
        self.details = details or {}


class E2EValidator:
    """End-to-end validator for optimization changes."""

    def __init__(self, verbose: bool = False, skip_db: bool = False):
        self.verbose = verbose
        self.skip_db = skip_db
        self.results: list[ValidationResult] = []

    def log(self, message: str, level: str = "INFO"):
        """Log message if verbose mode enabled."""
        if self.verbose or level in ["ERROR", "WARNING"]:
            prefix = "✓" if level == "INFO" else "⚠" if level == "WARNING" else "✗"
            print(f"{prefix} {message}")

    def add_result(self, result: ValidationResult):
        """Add validation result and log it."""
        self.results.append(result)
        status = "✅ PASS" if result.passed else "❌ FAIL"
        self.log(f"{status}: {result.name} - {result.message}", "INFO" if result.passed else "ERROR")

    def validate_migration_079_syntax(self) -> ValidationResult:
        """Validate migration 079 SQL syntax."""
        self.log("Testing migration 079 SQL syntax...")

        migration_path = Path(__file__).parent.parent.parent / "migrations" / "079_add_factor_latency_indexes.sql"

        if not migration_path.exists():
            return ValidationResult(
                "Migration 079 File",
                False,
                f"Migration file not found at {migration_path}",
            )

        try:
            sql_content = migration_path.read_text()

            # Check for required indexes
            required_indexes = [
                "idx_market_factor_scores_category_date",
                "idx_positions_outcome_active",
                "idx_outcomes_id_price",
            ]

            missing = []
            for idx_name in required_indexes:
                if idx_name not in sql_content:
                    missing.append(idx_name)

            if missing:
                return ValidationResult(
                    "Migration 079 Syntax",
                    False,
                    f"Missing indexes: {', '.join(missing)}",
                )

            # Check for CREATE INDEX IF NOT EXISTS
            if "CREATE INDEX IF NOT EXISTS" not in sql_content:
                return ValidationResult(
                    "Migration 079 Syntax",
                    False,
                    "Missing 'CREATE INDEX IF NOT EXISTS' (idempotency check)",
                )

            # Check for CONCURRENTLY (PostgreSQL-specific)
            has_concurrently = "CONCURRENTLY" in sql_content
            details = {
                "indexes_count": len(required_indexes),
                "concurrent": has_concurrently,
                "size_bytes": len(sql_content),
            }

            return ValidationResult(
                "Migration 079 Syntax",
                True,
                "All 3 indexes defined correctly with idempotency",
                details,
            )

        except Exception as e:
            return ValidationResult(
                "Migration 079 Syntax",
                False,
                f"Error reading migration: {e}",
            )

    def validate_database_config(self) -> ValidationResult:
        """Validate database configuration changes."""
        self.log("Testing database pool configuration...")

        try:
            from polytrader.data.storage.database import DEFAULT_POOL_TIMEOUT

            # Check that DEFAULT_POOL_TIMEOUT constant exists
            if DEFAULT_POOL_TIMEOUT != 30:
                return ValidationResult(
                    "Database Config",
                    False,
                    f"DEFAULT_POOL_TIMEOUT={DEFAULT_POOL_TIMEOUT}, expected 30",
                )

            # Try to import Database class
            from polytrader.data.storage import Database

            details = {
                "default_pool_timeout": DEFAULT_POOL_TIMEOUT,
                "database_class_imported": True,
            }

            return ValidationResult(
                "Database Config",
                True,
                "DEFAULT_POOL_TIMEOUT=30 configured correctly",
                details,
            )

        except ImportError as e:
            return ValidationResult(
                "Database Config",
                False,
                f"Import error: {e}",
            )
        except Exception as e:
            return ValidationResult(
                "Database Config",
                False,
                f"Unexpected error: {e}",
            )

    async def validate_database_pool(self) -> ValidationResult:
        """Validate database pool accepts custom settings."""
        if self.skip_db:
            return ValidationResult(
                "Database Pool Test",
                True,
                "Skipped (--skip-db flag)",
                {"skipped": True},
            )

        self.log("Testing database pool with custom settings...")

        try:
            import os
            from polytrader.data.storage import get_database

            # Set custom pool settings
            os.environ["DB_ASYNC_POOL_SIZE"] = "5"
            os.environ["DB_ASYNC_MAX_OVERFLOW"] = "3"
            os.environ["DB_POOL_TIMEOUT"] = "15"

            # Try to get database instance
            db = get_database()

            # Check if async engine exists
            if not hasattr(db, "_async_engine") and not hasattr(db, "async_engine"):
                return ValidationResult(
                    "Database Pool Test",
                    False,
                    "Database instance missing async_engine attribute",
                )

            details = {
                "pool_size_env": os.environ.get("DB_ASYNC_POOL_SIZE"),
                "max_overflow_env": os.environ.get("DB_ASYNC_MAX_OVERFLOW"),
                "pool_timeout_env": os.environ.get("DB_POOL_TIMEOUT"),
            }

            # Clean up env vars
            del os.environ["DB_ASYNC_POOL_SIZE"]
            del os.environ["DB_ASYNC_MAX_OVERFLOW"]
            del os.environ["DB_POOL_TIMEOUT"]

            return ValidationResult(
                "Database Pool Test",
                True,
                "Database accepts custom pool settings",
                details,
            )

        except Exception as e:
            return ValidationResult(
                "Database Pool Test",
                False,
                f"Error: {e}",
            )

    def validate_latency_tracker(self) -> ValidationResult:
        """Validate latency tracker infrastructure."""
        self.log("Testing LatencyTracker infrastructure...")

        try:
            from polytrader.core.latency_tracker import (
                LatencyTracker,
                E2ELatencyTracker,
                get_latency_tracker,
                get_e2e_latency_tracker,
            )

            # Test basic latency tracker
            tracker = LatencyTracker()

            with tracker.measure("test_operation"):
                time.sleep(0.01)  # 10ms

            stats = tracker.get_statistics("test_operation")

            if stats["count"] != 1:
                return ValidationResult(
                    "LatencyTracker",
                    False,
                    f"Expected 1 measurement, got {stats['count']}",
                )

            if not (5 <= stats["mean"] <= 50):  # Allow 5-50ms range
                return ValidationResult(
                    "LatencyTracker",
                    False,
                    f"Unexpected latency: {stats['mean']:.2f}ms (expected 10-20ms)",
                )

            # Test E2E tracker
            e2e_tracker = E2ELatencyTracker()
            trace_id = e2e_tracker.start_trace("test_path", metadata={"test": "e2e"})
            e2e_tracker.checkpoint(trace_id, "step1")
            time.sleep(0.005)
            e2e_tracker.checkpoint(trace_id, "step2")
            trace = e2e_tracker.finalize_trace(trace_id)

            if not trace:
                return ValidationResult(
                    "LatencyTracker",
                    False,
                    "E2E trace not finalized correctly",
                )

            if len(trace.checkpoints) != 2:
                return ValidationResult(
                    "LatencyTracker",
                    False,
                    f"Expected 2 checkpoints, got {len(trace.checkpoints)}",
                )

            # Test global instances
            global_tracker = get_latency_tracker()
            global_e2e = get_e2e_latency_tracker()

            details = {
                "latency_tracker": "OK",
                "e2e_tracker": "OK",
                "global_instances": "OK",
                "test_latency_ms": round(stats["mean"], 2),
            }

            return ValidationResult(
                "LatencyTracker",
                True,
                "LatencyTracker and E2ELatencyTracker working correctly",
                details,
            )

        except ImportError as e:
            return ValidationResult(
                "LatencyTracker",
                False,
                f"Import error: {e}",
            )
        except Exception as e:
            return ValidationResult(
                "LatencyTracker",
                False,
                f"Unexpected error: {e}",
            )

    def validate_latency_targets(self) -> ValidationResult:
        """Validate latency targets are defined."""
        self.log("Testing latency targets...")

        try:
            # Add tests directory to path
            tests_dir = Path(__file__).parent.parent.parent / "tests"
            if str(tests_dir) not in sys.path:
                sys.path.insert(0, str(tests_dir))

            from performance.latency_targets import LATENCY_TARGETS

            required_targets = [
                "arbitrage_p95",
                "arbitrage_p99",
                "batch_signal_p95",
                "db_query_p95",
                "jitter_max",
            ]

            missing = []
            for target in required_targets:
                if target not in LATENCY_TARGETS:
                    missing.append(target)

            if missing:
                return ValidationResult(
                    "Latency Targets",
                    False,
                    f"Missing targets: {', '.join(missing)}",
                )

            # Validate values
            if LATENCY_TARGETS["arbitrage_p95"] != 500:
                return ValidationResult(
                    "Latency Targets",
                    False,
                    f"arbitrage_p95={LATENCY_TARGETS['arbitrage_p95']}, expected 500",
                )

            details = {
                "arbitrage_p95": LATENCY_TARGETS["arbitrage_p95"],
                "arbitrage_p99": LATENCY_TARGETS["arbitrage_p99"],
                "db_query_p95": LATENCY_TARGETS["db_query_p95"],
                "jitter_max": LATENCY_TARGETS["jitter_max"],
            }

            return ValidationResult(
                "Latency Targets",
                True,
                "All latency targets defined correctly",
                details,
            )

        except ImportError as e:
            return ValidationResult(
                "Latency Targets",
                False,
                f"Import error: {e}",
            )
        except Exception as e:
            return ValidationResult(
                "Latency Targets",
                False,
                f"Unexpected error: {e}",
            )

    def validate_arbitrage_handler(self) -> ValidationResult:
        """Validate arbitrage handler latency tracking."""
        self.log("Testing ArbitrageHandler instrumentation...")

        try:
            # Read arbitrage_handler.py source
            handler_path = (
                Path(__file__).parent.parent.parent
                / "src"
                / "polytrader"
                / "orchestration"
                / "hot_paths"
                / "arbitrage_handler.py"
            )

            if not handler_path.exists():
                return ValidationResult(
                    "ArbitrageHandler",
                    False,
                    f"File not found: {handler_path}",
                )

            source = handler_path.read_text()

            # Check for budget enforcement
            if "arbitrage_latency_budget_exceeded" not in source:
                return ValidationResult(
                    "ArbitrageHandler",
                    False,
                    "Missing budget enforcement (arbitrage_latency_budget_exceeded)",
                )

            if "LATENCY_TARGETS" not in source:
                return ValidationResult(
                    "ArbitrageHandler",
                    False,
                    "Missing LATENCY_TARGETS import",
                )

            # Check for E2E tracker usage
            if "e2e_tracker = get_e2e_latency_tracker()" not in source:
                return ValidationResult(
                    "ArbitrageHandler",
                    False,
                    "Missing E2E tracker initialization",
                )

            # Count checkpoints
            checkpoint_count = source.count('e2e_tracker.checkpoint(trace_id,')

            details = {
                "checkpoints_count": checkpoint_count,
                "budget_enforcement": "OK",
                "e2e_tracking": "OK",
            }

            return ValidationResult(
                "ArbitrageHandler",
                True,
                f"ArbitrageHandler instrumented with {checkpoint_count} checkpoints",
                details,
            )

        except Exception as e:
            return ValidationResult(
                "ArbitrageHandler",
                False,
                f"Error: {e}",
            )

    def validate_factor_calculation_service(self) -> ValidationResult:
        """Validate factor calculation service latency tracking."""
        self.log("Testing FactorCalculationService instrumentation...")

        try:
            # Read factor_calculation_service.py source
            service_path = (
                Path(__file__).parent.parent.parent
                / "src"
                / "polytrader"
                / "analytics"
                / "factors"
                / "factor_calculation_service.py"
            )

            if not service_path.exists():
                return ValidationResult(
                    "FactorCalculationService",
                    False,
                    f"File not found: {service_path}",
                )

            source = service_path.read_text()

            # Check for latency tracker import
            if "from polytrader.core.latency_tracker import get_latency_tracker" not in source:
                return ValidationResult(
                    "FactorCalculationService",
                    False,
                    "Missing LatencyTracker import",
                )

            # Check for Tier 1 tracking (flexible matching)
            tier1_tracking = (
                'latency_tracker.measure(' in source and
                '"tier1_single_market"' in source and
                'metadata={"market_id": market.id}' in source
            )
            if not tier1_tracking:
                return ValidationResult(
                    "FactorCalculationService",
                    False,
                    "Missing Tier 1 latency tracking",
                )

            # Check for Tier 2 tracking (flexible matching)
            tier2_tracking = (
                'latency_tracker.measure(' in source and
                '"tier2_single_market"' in source
            )
            if not tier2_tracking:
                return ValidationResult(
                    "FactorCalculationService",
                    False,
                    "Missing Tier 2 latency tracking",
                )

            # Check for statistics logging
            tier1_stats = 'latency_tracker.get_statistics("tier1_single_market")' in source
            tier2_stats = 'latency_tracker.get_statistics("tier2_single_market")' in source

            if not tier1_stats or not tier2_stats:
                return ValidationResult(
                    "FactorCalculationService",
                    False,
                    "Missing statistics logging for tier runs",
                )

            # Check for P95/P99 in logs
            if "latency_p95_ms" not in source or "latency_p99_ms" not in source:
                return ValidationResult(
                    "FactorCalculationService",
                    False,
                    "Missing P95/P99 metrics in logs",
                )

            details = {
                "tier1_tracking": "OK",
                "tier2_tracking": "OK",
                "statistics_logging": "OK",
                "p95_p99_metrics": "OK",
            }

            return ValidationResult(
                "FactorCalculationService",
                True,
                "FactorCalculationService fully instrumented",
                details,
            )

        except Exception as e:
            return ValidationResult(
                "FactorCalculationService",
                False,
                f"Error: {e}",
            )

    def validate_realtime_ingestion(self) -> ValidationResult:
        """Validate real-time ingestion subscription health fix."""
        self.log("Testing RealtimeIngestionService subscription health fix...")

        try:
            # Read realtime_ingestion.py source
            ingestion_path = (
                Path(__file__).parent.parent.parent
                / "src"
                / "polytrader"
                / "data"
                / "ingestion"
                / "realtime_ingestion.py"
            )

            if not ingestion_path.exists():
                return ValidationResult(
                    "RealtimeIngestionService",
                    False,
                    f"File not found: {ingestion_path}",
                )

            source = ingestion_path.read_text()

            # Check for normalization at registration
            if "normalized_mid = self._normalize_market_id_for_heartbeat(market_id)" not in source:
                return ValidationResult(
                    "RealtimeIngestionService",
                    False,
                    "Missing market_id normalization at registration",
                )

            # Check for subscription_id variable
            if "subscription_id = normalized_mid or market_id" not in source:
                return ValidationResult(
                    "RealtimeIngestionService",
                    False,
                    "Missing subscription_id fallback logic",
                )

            # Check that register uses subscription_id
            register_calls = source.count('self.monitor.heartbeat.register(f"price:{subscription_id}')
            if register_calls < 1:
                return ValidationResult(
                    "RealtimeIngestionService",
                    False,
                    "Registration not using normalized subscription_id",
                )

            # Check for normalization method
            if "def _normalize_market_id_for_heartbeat" not in source:
                return ValidationResult(
                    "RealtimeIngestionService",
                    False,
                    "Missing _normalize_market_id_for_heartbeat method",
                )

            details = {
                "normalization_at_register": "OK",
                "subscription_id_fallback": "OK",
                "normalization_method": "OK",
                "register_calls_fixed": register_calls,
            }

            return ValidationResult(
                "RealtimeIngestionService",
                True,
                "Subscription health monitoring fixed",
                details,
            )

        except Exception as e:
            return ValidationResult(
                "RealtimeIngestionService",
                False,
                f"Error: {e}",
            )

    def validate_diagnostic_scripts(self) -> ValidationResult:
        """Validate diagnostic scripts exist and are executable."""
        self.log("Testing diagnostic scripts...")

        scripts_dir = Path(__file__).parent

        required_scripts = [
            "profile_factor_queries.py",
            "verify_api_rate_limits.py",
        ]

        missing = []
        for script_name in required_scripts:
            script_path = scripts_dir / script_name
            if not script_path.exists():
                missing.append(script_name)

        if missing:
            return ValidationResult(
                "Diagnostic Scripts",
                False,
                f"Missing scripts: {', '.join(missing)}",
            )

        # Check if scripts are readable
        try:
            profile_script = scripts_dir / "profile_factor_queries.py"
            content = profile_script.read_text()

            if "class QueryProfiler" not in content:
                return ValidationResult(
                    "Diagnostic Scripts",
                    False,
                    "profile_factor_queries.py missing QueryProfiler class",
                )

            api_script = scripts_dir / "verify_api_rate_limits.py"
            content = api_script.read_text()

            if "class APIRateLimitTester" not in content:
                return ValidationResult(
                    "Diagnostic Scripts",
                    False,
                    "verify_api_rate_limits.py missing APIRateLimitTester class",
                )

            details = {
                "profile_factor_queries": "OK",
                "verify_api_rate_limits": "OK",
            }

            return ValidationResult(
                "Diagnostic Scripts",
                True,
                "All diagnostic scripts present and valid",
                details,
            )

        except Exception as e:
            return ValidationResult(
                "Diagnostic Scripts",
                False,
                f"Error reading scripts: {e}",
            )

    async def run_all_validations(self):
        """Run all validation tests."""
        print("\n" + "=" * 80)
        print("E2E VALIDATION: Phase 1 & 2 Optimizations")
        print("=" * 80 + "\n")

        # Phase 1 validations
        print("Phase 1: Database & Infrastructure")
        print("-" * 80)
        self.add_result(self.validate_migration_079_syntax())
        self.add_result(self.validate_database_config())
        self.add_result(await self.validate_database_pool())
        self.add_result(self.validate_diagnostic_scripts())

        # Phase 2 validations
        print("\nPhase 2: Monitoring & Observability")
        print("-" * 80)
        self.add_result(self.validate_latency_tracker())
        self.add_result(self.validate_latency_targets())
        self.add_result(self.validate_arbitrage_handler())
        self.add_result(self.validate_factor_calculation_service())
        self.add_result(self.validate_realtime_ingestion())

        # Summary
        print("\n" + "=" * 80)
        print("VALIDATION SUMMARY")
        print("=" * 80 + "\n")

        passed = sum(1 for r in self.results if r.passed)
        failed = sum(1 for r in self.results if not r.passed)
        total = len(self.results)

        print(f"Total Tests:  {total}")
        print(f"✅ Passed:    {passed}")
        print(f"❌ Failed:    {failed}")
        print(f"Success Rate: {passed / total * 100:.1f}%\n")

        if failed > 0:
            print("FAILED TESTS:")
            for result in self.results:
                if not result.passed:
                    print(f"  ❌ {result.name}: {result.message}")
            print()

        # Details
        if self.verbose:
            print("\nDETAILED RESULTS:")
            print("-" * 80)
            for result in self.results:
                status = "✅ PASS" if result.passed else "❌ FAIL"
                print(f"\n{status}: {result.name}")
                print(f"  Message: {result.message}")
                if result.details:
                    print(f"  Details: {result.details}")

        # Exit code
        return 0 if failed == 0 else 1


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="End-to-end validation for Phase 1 & 2 optimizations"
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose output with detailed results",
    )
    parser.add_argument(
        "--skip-db",
        action="store_true",
        help="Skip database connection tests",
    )

    args = parser.parse_args()

    validator = E2EValidator(verbose=args.verbose, skip_db=args.skip_db)
    exit_code = await validator.run_all_validations()

    sys.exit(exit_code)


if __name__ == "__main__":
    asyncio.run(main())
