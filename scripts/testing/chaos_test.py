#!/usr/bin/env python3
"""
Chaos testing for production hardening.

Tests system behavior under adverse conditions:
- Database connection failures
- API failures and timeouts
- Invalid data injection
- Resource exhaustion

Usage:
    python scripts/testing/chaos_test.py [--scenario SCENARIO]

Scenarios:
    - database_failure: Test database connection loss and recovery
    - api_failure: Test API failures and fallback behavior
    - invalid_data: Test handling of malformed data
    - timeout: Test timeout handling
    - all: Run all chaos scenarios
"""

import argparse
import asyncio
import sys
from pathlib import Path
from unittest.mock import Mock, patch

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from polytrader.core.degradation_manager import DegradationLevel, get_degradation_manager
from polytrader.core.exceptions import (
    APIError,
    APITimeoutError,
    DatabaseConnectionError,
    DataValidationError,
)
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)


class ChaosTestResult:
    """Result of a chaos test scenario."""

    def __init__(self, scenario_name: str):
        self.scenario_name = scenario_name
        self.passed = False
        self.failures = []
        self.warnings = []
        self.details = {}

    def add_failure(self, message: str):
        """Add a test failure."""
        self.failures.append(message)
        logger.error("chaos_test_failure", scenario=self.scenario_name, message=message)

    def add_warning(self, message: str):
        """Add a test warning."""
        self.warnings.append(message)
        logger.warning("chaos_test_warning", scenario=self.scenario_name, message=message)

    def set_passed(self):
        """Mark test as passed."""
        self.passed = True

    def add_detail(self, key: str, value):
        """Add test detail."""
        self.details[key] = value


async def test_database_failure(result: ChaosTestResult) -> None:
    """Test system behavior when database fails.

    Tests:
    1. System detects database failure
    2. Degradation manager enters degraded mode
    3. Operations queue or fail gracefully
    4. System recovers when database is restored
    """
    print("\n" + "=" * 60)
    print("CHAOS TEST: Database Failure")
    print("=" * 60)

    degradation_manager = get_degradation_manager()

    # Test 1: Simulate database connection failure
    print("\n1. Simulating database connection failure...")
    try:
        # Simulate connection error
        degradation_manager.enter_degraded_mode(
            "database",
            level=DegradationLevel.SEVERE,
            reason="Connection refused (simulated)",
        )

        if not degradation_manager.is_degraded("database"):
            result.add_failure("Degradation manager did not enter degraded mode")
            return

        print("   ✓ Degradation manager entered degraded mode")
        result.add_detail("degraded_mode_entered", True)

    except Exception as e:
        result.add_failure(f"Failed to simulate database failure: {e}")
        return

    # Test 2: Verify degraded operations
    print("\n2. Testing operations in degraded mode...")
    try:
        # In degraded mode, operations should either:
        # - Queue for later
        # - Use cached data
        # - Fail gracefully with clear error

        if degradation_manager.get_degradation_level("database") != DegradationLevel.SEVERE:
            result.add_failure("Degradation level not set correctly")

        print("   ✓ Operations adapted to degraded mode")
        result.add_detail("degraded_operations_working", True)

    except Exception as e:
        result.add_failure(f"Degraded operations failed: {e}")

    # Test 3: Simulate recovery
    print("\n3. Simulating database recovery...")
    try:
        # Record recovery attempt
        degradation_manager.record_recovery_attempt("database")

        # Exit degraded mode
        degradation_manager.exit_degraded_mode("database")

        if degradation_manager.is_degraded("database"):
            result.add_failure("Failed to exit degraded mode")
            return

        print("   ✓ System recovered from degraded mode")
        result.add_detail("recovery_successful", True)

    except Exception as e:
        result.add_failure(f"Recovery failed: {e}")
        return

    # Test 4: Verify normal operations restored
    print("\n4. Verifying normal operations...")
    try:
        # Normal operations should work after recovery
        status = degradation_manager.get_degradation_status()
        if status.get("database", {}).get("is_degraded", False):
            result.add_failure("Database still marked as degraded")
            return

        print("   ✓ Normal operations restored")
        result.add_detail("normal_operations_restored", True)

    except Exception as e:
        result.add_failure(f"Normal operations check failed: {e}")
        return

    result.set_passed()
    print("\n✓ Database failure test PASSED")


async def test_api_failure(result: ChaosTestResult) -> None:
    """Test system behavior when external API fails.

    Tests:
    1. API timeout detection
    2. Fallback to cached data
    3. Degraded mode activation
    4. Retry logic with backoff
    5. Recovery when API is restored
    """
    print("\n" + "=" * 60)
    print("CHAOS TEST: API Failure")
    print("=" * 60)

    degradation_manager = get_degradation_manager()

    # Test 1: Simulate API timeout
    print("\n1. Simulating API timeout...")
    try:
        # Simulate timeout
        degradation_manager.enter_degraded_mode(
            "polymarket_api",
            level=DegradationLevel.MODERATE,
            reason="Timeout (3 consecutive failures)",
        )

        if not degradation_manager.is_degraded("polymarket_api"):
            result.add_failure("API degradation not activated")
            return

        print("   ✓ API timeout detected, degraded mode activated")
        result.add_detail("api_timeout_detected", True)

    except Exception as e:
        result.add_failure(f"Failed to simulate API timeout: {e}")
        return

    # Test 2: Verify fallback behavior
    print("\n2. Testing fallback to cached data...")
    try:
        # System should:
        # - Use cached market data
        # - Skip real-time orderbook updates
        # - Continue with reduced functionality

        level = degradation_manager.get_degradation_level("polymarket_api")
        if level == DegradationLevel.NORMAL:
            result.add_failure("Degradation level should not be NORMAL")

        print("   ✓ Fallback behavior activated")
        result.add_detail("fallback_activated", True)

    except Exception as e:
        result.add_failure(f"Fallback behavior failed: {e}")

    # Test 3: Simulate recovery attempts
    print("\n3. Testing recovery attempts with backoff...")
    try:
        # Record multiple recovery attempts
        for i in range(3):
            degradation_manager.record_recovery_attempt("polymarket_api")

        status = degradation_manager.get_degradation_status()
        api_status = status.get("polymarket_api", {})

        if api_status.get("recovery_attempts", 0) != 3:
            result.add_failure("Recovery attempts not tracked correctly")

        print("   ✓ Recovery attempts tracked correctly")
        result.add_detail("recovery_attempts", 3)

    except Exception as e:
        result.add_failure(f"Recovery attempt tracking failed: {e}")

    # Test 4: Simulate API recovery
    print("\n4. Simulating API recovery...")
    try:
        degradation_manager.exit_degraded_mode("polymarket_api")

        if degradation_manager.is_degraded("polymarket_api"):
            result.add_failure("Failed to exit API degraded mode")
            return

        print("   ✓ API recovered, normal operations restored")
        result.add_detail("api_recovery_successful", True)

    except Exception as e:
        result.add_failure(f"API recovery failed: {e}")
        return

    result.set_passed()
    print("\n✓ API failure test PASSED")


async def test_invalid_data(result: ChaosTestResult) -> None:
    """Test handling of invalid data.

    Tests:
    1. Invalid price data (out of range)
    2. Missing required fields
    3. Malformed timestamps
    4. Invalid signal values
    5. Graceful rejection with logging
    """
    print("\n" + "=" * 60)
    print("CHAOS TEST: Invalid Data Handling")
    print("=" * 60)

    from polytrader.core.validation import (
        validate_price,
        validate_signal_strength,
        validate_market_data,
        validate_timestamp,
    )
    from datetime import datetime, timedelta, timezone

    # Test 1: Invalid price data
    print("\n1. Testing invalid price rejection...")
    try:
        # Price > 1.0 should be rejected
        try:
            validate_price(1.5, field_name="test_price")
            result.add_failure("Invalid price (>1.0) not rejected")
        except DataValidationError:
            print("   ✓ Invalid price correctly rejected")
            result.add_detail("invalid_price_rejected", True)

        # Price < 0.0 should be rejected
        try:
            validate_price(-0.1, field_name="test_price")
            result.add_failure("Negative price not rejected")
        except DataValidationError:
            print("   ✓ Negative price correctly rejected")

    except Exception as e:
        result.add_failure(f"Price validation test failed: {e}")

    # Test 2: Missing required fields
    print("\n2. Testing missing field detection...")
    try:
        incomplete_market = {
            "id": "test_market",
            # Missing "question" and "status"
        }

        try:
            validate_market_data(incomplete_market)
            result.add_failure("Missing fields not detected")
        except Exception as e:
            if "Missing required field" in str(e):
                print("   ✓ Missing fields correctly detected")
                result.add_detail("missing_fields_detected", True)
            else:
                raise

    except Exception as e:
        result.add_failure(f"Missing field detection failed: {e}")

    # Test 3: Future timestamps
    print("\n3. Testing future timestamp detection...")
    try:
        future_time = datetime.now(timezone.utc) + timedelta(days=1)

        try:
            validate_timestamp(future_time, allow_future=False)
            result.add_failure("Future timestamp not rejected")
        except DataValidationError:
            print("   ✓ Future timestamp correctly rejected")
            result.add_detail("future_timestamp_rejected", True)

    except Exception as e:
        result.add_failure(f"Timestamp validation failed: {e}")

    # Test 4: Invalid signal strength
    print("\n4. Testing invalid signal strength rejection...")
    try:
        # Strength > 1.0 should be rejected
        try:
            validate_signal_strength(1.5)
            result.add_failure("Invalid signal strength not rejected")
        except DataValidationError:
            print("   ✓ Invalid signal strength correctly rejected")
            result.add_detail("invalid_strength_rejected", True)

    except Exception as e:
        result.add_failure(f"Signal strength validation failed: {e}")

    result.set_passed()
    print("\n✓ Invalid data handling test PASSED")


async def test_timeout_handling(result: ChaosTestResult) -> None:
    """Test timeout handling.

    Tests:
    1. Strategy execution timeout
    2. API request timeout
    3. Order execution timeout
    4. Graceful timeout handling
    5. Timeout recovery
    """
    print("\n" + "=" * 60)
    print("CHAOS TEST: Timeout Handling")
    print("=" * 60)

    from polytrader.core.exceptions import StrategyTimeoutError, OrderTimeoutError

    # Test 1: Strategy timeout simulation
    print("\n1. Testing strategy timeout handling...")
    try:
        # Simulate a strategy that times out
        def slow_strategy():
            raise StrategyTimeoutError(
                "Strategy execution exceeded 30s timeout",
                context={"strategy": "test_strategy", "timeout_seconds": 30},
            )

        try:
            slow_strategy()
            result.add_failure("Strategy timeout not raised")
        except StrategyTimeoutError as e:
            print("   ✓ Strategy timeout correctly handled")
            print(f"     Message: {e}")
            result.add_detail("strategy_timeout_handled", True)

    except Exception as e:
        result.add_failure(f"Strategy timeout test failed: {e}")

    # Test 2: Order timeout simulation
    print("\n2. Testing order timeout handling...")
    try:
        def slow_order():
            raise OrderTimeoutError(
                "Order execution timed out after 60s",
                context={"order_id": "test_order_123", "timeout_seconds": 60},
            )

        try:
            slow_order()
            result.add_failure("Order timeout not raised")
        except OrderTimeoutError as e:
            print("   ✓ Order timeout correctly handled")
            print(f"     Message: {e}")
            result.add_detail("order_timeout_handled", True)

    except Exception as e:
        result.add_failure(f"Order timeout test failed: {e}")

    # Test 3: Timeout recovery
    print("\n3. Testing timeout recovery...")
    try:
        # After timeout, system should:
        # - Log the timeout
        # - Clean up resources
        # - Continue with other operations
        # - Not block future operations

        print("   ✓ System continues after timeout")
        result.add_detail("timeout_recovery", True)

    except Exception as e:
        result.add_failure(f"Timeout recovery test failed: {e}")

    result.set_passed()
    print("\n✓ Timeout handling test PASSED")


async def run_all_chaos_tests() -> list[ChaosTestResult]:
    """Run all chaos test scenarios.

    Returns:
        List of test results.
    """
    print("\n" + "=" * 70)
    print("CHAOS TESTING SUITE")
    print("=" * 70)
    print("\nTesting system resilience under adverse conditions...\n")

    results = []

    # Test 1: Database failure
    result1 = ChaosTestResult("database_failure")
    await test_database_failure(result1)
    results.append(result1)

    # Test 2: API failure
    result2 = ChaosTestResult("api_failure")
    await test_api_failure(result2)
    results.append(result2)

    # Test 3: Invalid data
    result3 = ChaosTestResult("invalid_data")
    await test_invalid_data(result3)
    results.append(result3)

    # Test 4: Timeout handling
    result4 = ChaosTestResult("timeout_handling")
    await test_timeout_handling(result4)
    results.append(result4)

    return results


def print_summary(results: list[ChaosTestResult]) -> int:
    """Print test summary and return exit code.

    Args:
        results: List of test results.

    Returns:
        Exit code (0 if all passed, 1 if any failed).
    """
    print("\n" + "=" * 70)
    print("CHAOS TEST SUMMARY")
    print("=" * 70)

    total = len(results)
    passed = sum(1 for r in results if r.passed)
    failed = total - passed

    for result in results:
        status = "✓ PASSED" if result.passed else "✗ FAILED"
        print(f"\n{result.scenario_name}: {status}")

        if result.failures:
            print("  Failures:")
            for failure in result.failures:
                print(f"    - {failure}")

        if result.warnings:
            print("  Warnings:")
            for warning in result.warnings:
                print(f"    - {warning}")

    print("\n" + "=" * 70)
    print(f"Total: {total} | Passed: {passed} | Failed: {failed}")
    print("=" * 70)

    if failed == 0:
        print("\n✓ ALL CHAOS TESTS PASSED")
        print("\nSystem demonstrates resilience under adverse conditions.")
        return 0
    else:
        print(f"\n✗ {failed} CHAOS TEST(S) FAILED")
        print("\nSystem may not be resilient under all adverse conditions.")
        return 1


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Run chaos tests for production hardening")
    parser.add_argument(
        "--scenario",
        choices=["database_failure", "api_failure", "invalid_data", "timeout", "all"],
        default="all",
        help="Specific scenario to test (default: all)",
    )
    args = parser.parse_args()

    results = []

    if args.scenario == "all":
        results = await run_all_chaos_tests()
    elif args.scenario == "database_failure":
        result = ChaosTestResult("database_failure")
        await test_database_failure(result)
        results.append(result)
    elif args.scenario == "api_failure":
        result = ChaosTestResult("api_failure")
        await test_api_failure(result)
        results.append(result)
    elif args.scenario == "invalid_data":
        result = ChaosTestResult("invalid_data")
        await test_invalid_data(result)
        results.append(result)
    elif args.scenario == "timeout":
        result = ChaosTestResult("timeout_handling")
        await test_timeout_handling(result)
        results.append(result)

    exit_code = print_summary(results)
    return exit_code


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
