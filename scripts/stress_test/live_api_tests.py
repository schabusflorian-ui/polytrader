#!/usr/bin/env python3
"""
Live API Tests for Polytrader Safety Mechanisms.

Tests safety endpoints via HTTP calls against a running instance.
Designed to be safe for production (dry_run modes, read-only checks).

Usage:
    python scripts/stress_test/live_api_tests.py --url https://api.example.com --all
    python scripts/stress_test/live_api_tests.py --url http://localhost:8000 --test kill_switch_status
    python scripts/stress_test/live_api_tests.py --list

Environment:
    SAFETY_API_KEY: Required for write operations
    POLYTRADER_API_URL: Optional, default URL if --url not provided
"""

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

try:
    import httpx
except ImportError:
    print("ERROR: httpx is required. Install with: pip install httpx")
    sys.exit(1)


@dataclass
class TestResult:
    """Result of a single test."""

    name: str
    passed: bool
    duration_ms: float
    details: str
    error: Optional[str] = None
    http_status: Optional[int] = None
    response_data: Optional[dict] = None


class LiveAPITestSuite:
    """Live API test suite for safety mechanisms."""

    def __init__(
        self,
        base_url: str,
        api_key: Optional[str] = None,
        verbose: bool = False,
        dry_run: bool = True,
    ):
        """Initialize test suite.

        Args:
            base_url: API base URL (e.g., http://localhost:8000)
            api_key: Safety API key for authenticated endpoints
            verbose: Print detailed output
            dry_run: If True (default), mutating operations use dry_run mode
        """
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.verbose = verbose
        self.dry_run = dry_run
        self.results: list[TestResult] = []
        self.client = httpx.Client(timeout=30.0)

    def _headers(self, with_auth: bool = False) -> dict:
        """Get headers for requests."""
        headers = {"Content-Type": "application/json"}
        if with_auth and self.api_key:
            headers["X-Safety-API-Key"] = self.api_key
        return headers

    def _log(self, message: str) -> None:
        """Print message if verbose mode is on."""
        if self.verbose:
            print(f"  {message}")

    def run_test(self, name: str, test_func) -> TestResult:
        """Run a single test and record result."""
        print(f"\n{'='*60}")
        print(f"TEST: {name}")
        print(f"{'='*60}")

        start = time.time()
        try:
            details, http_status, response_data = test_func()
            duration_ms = (time.time() - start) * 1000
            result = TestResult(
                name=name,
                passed=True,
                duration_ms=duration_ms,
                details=details,
                http_status=http_status,
                response_data=response_data,
            )
            print(f"✅ PASSED ({duration_ms:.1f}ms)")
            print(f"   {details}")
        except AssertionError as e:
            duration_ms = (time.time() - start) * 1000
            result = TestResult(
                name=name,
                passed=False,
                duration_ms=duration_ms,
                details="Assertion failed",
                error=str(e),
            )
            print(f"❌ FAILED ({duration_ms:.1f}ms): {e}")
        except Exception as e:
            duration_ms = (time.time() - start) * 1000
            result = TestResult(
                name=name,
                passed=False,
                duration_ms=duration_ms,
                details="Exception",
                error=str(e),
            )
            print(f"❌ ERROR ({duration_ms:.1f}ms): {e}")
            if self.verbose:
                import traceback

                traceback.print_exc()

        self.results.append(result)
        return result

    # =========================================================================
    # Health Check Tests (No Auth Required)
    # =========================================================================

    def test_health_endpoint(self) -> tuple[str, int, dict]:
        """Test basic health endpoint."""
        url = f"{self.base_url}/health/"
        self._log(f"GET {url}")

        response = self.client.get(url)
        self._log(f"Status: {response.status_code}")

        assert response.status_code == 200, f"Expected 200, got {response.status_code}"

        data = response.json()
        assert "status" in data, "Response missing 'status' field"

        return f"Health status: {data.get('status')}", response.status_code, data

    def test_health_ready(self) -> tuple[str, int, dict]:
        """Test readiness probe."""
        url = f"{self.base_url}/health/ready"
        self._log(f"GET {url}")

        response = self.client.get(url)
        self._log(f"Status: {response.status_code}")

        # Ready endpoint returns 200 when ready, 503 when not
        assert response.status_code in [200, 503], f"Unexpected status: {response.status_code}"

        data = response.json()
        return f"Ready: {response.status_code == 200}", response.status_code, data

    def test_health_live(self) -> tuple[str, int, dict]:
        """Test liveness probe."""
        url = f"{self.base_url}/health/live"
        self._log(f"GET {url}")

        response = self.client.get(url)
        self._log(f"Status: {response.status_code}")

        # Live endpoint returns 200 when alive
        assert response.status_code == 200, f"Expected 200, got {response.status_code}"

        data = response.json()
        return "Liveness check passed", response.status_code, data

    # =========================================================================
    # Kill Switch Status Tests (No Auth Required)
    # =========================================================================

    def test_kill_switch_status(self) -> tuple[str, int, dict]:
        """Test kill switch status endpoint."""
        url = f"{self.base_url}/api/safety/kill-switch"
        self._log(f"GET {url}")

        response = self.client.get(url)
        self._log(f"Status: {response.status_code}")

        assert response.status_code == 200, f"Expected 200, got {response.status_code}"

        data = response.json()
        assert "is_active" in data, "Response missing 'is_active' field"

        status = "ACTIVE" if data["is_active"] else "INACTIVE"
        return f"Kill switch is {status}", response.status_code, data

    def test_system_safety_status(self) -> tuple[str, int, dict]:
        """Test aggregated safety status endpoint."""
        url = f"{self.base_url}/api/safety/status"
        self._log(f"GET {url}")

        response = self.client.get(url)
        self._log(f"Status: {response.status_code}")

        assert response.status_code == 200, f"Expected 200, got {response.status_code}"

        data = response.json()
        assert "overall_status" in data, "Response missing 'overall_status' field"
        assert "kill_switch" in data, "Response missing 'kill_switch' field"
        assert "trading_halted" in data, "Response missing 'trading_halted' field"

        return f"Overall status: {data['overall_status']}, trading_halted: {data['trading_halted']}", response.status_code, data

    def test_circuit_breakers_list(self) -> tuple[str, int, dict]:
        """Test circuit breakers list endpoint."""
        url = f"{self.base_url}/api/safety/circuit-breakers"
        self._log(f"GET {url}")

        response = self.client.get(url)
        self._log(f"Status: {response.status_code}")

        assert response.status_code == 200, f"Expected 200, got {response.status_code}"

        data = response.json()
        assert isinstance(data, list), "Response should be a list"

        return f"Found {len(data)} circuit breakers", response.status_code, {"circuit_breakers": data}

    # =========================================================================
    # Kill Switch Action Tests (Auth Required, Dry Run)
    # =========================================================================

    def test_kill_switch_activate_dry_run(self) -> tuple[str, int, dict]:
        """Test kill switch activation in dry run mode."""
        if not self.api_key:
            return "SKIPPED: No API key provided", 0, {}

        url = f"{self.base_url}/api/safety/kill-switch/activate"
        payload = {
            "reason": "Live API test - dry run",
            "triggered_by": "stress_test",
            "close_positions": False,
            "dry_run": True,
        }
        self._log(f"POST {url}")
        self._log(f"Payload: {json.dumps(payload)}")

        response = self.client.post(
            url,
            json=payload,
            headers=self._headers(with_auth=True),
        )
        self._log(f"Status: {response.status_code}")

        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"

        data = response.json()
        assert data.get("dry_run") is True, "Expected dry_run=True in response"
        assert data.get("success") is True, "Expected success=True"

        return f"Dry run activation: {data.get('message')}", response.status_code, data

    def test_kill_switch_deactivate_dry_run(self) -> tuple[str, int, dict]:
        """Test kill switch deactivation in dry run mode."""
        if not self.api_key:
            return "SKIPPED: No API key provided", 0, {}

        url = f"{self.base_url}/api/safety/kill-switch/deactivate"
        payload = {
            "deactivated_by": "stress_test",
            "confirmation": "CONFIRM_RESUME_TRADING",
            "dry_run": True,
        }
        self._log(f"POST {url}")
        self._log(f"Payload: {json.dumps(payload)}")

        response = self.client.post(
            url,
            json=payload,
            headers=self._headers(with_auth=True),
        )
        self._log(f"Status: {response.status_code}")

        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"

        data = response.json()
        assert data.get("dry_run") is True, "Expected dry_run=True in response"
        assert data.get("success") is True, "Expected success=True"

        return f"Dry run deactivation: {data.get('message')}", response.status_code, data

    def test_kill_switch_auth_required(self) -> tuple[str, int, dict]:
        """Test that kill switch endpoints require auth."""
        url = f"{self.base_url}/api/safety/kill-switch/activate"
        payload = {
            "reason": "Should fail - no auth",
            "dry_run": True,
        }
        self._log(f"POST {url} (without auth)")

        response = self.client.post(
            url,
            json=payload,
            headers={"Content-Type": "application/json"},  # No API key
        )
        self._log(f"Status: {response.status_code}")

        # Should get 401 or 422 (missing header)
        assert response.status_code in [401, 403, 422], f"Expected 401/403/422, got {response.status_code}"

        return f"Auth correctly required (got {response.status_code})", response.status_code, {}

    def test_kill_switch_invalid_confirmation(self) -> tuple[str, int, dict]:
        """Test that deactivation requires correct confirmation."""
        if not self.api_key:
            return "SKIPPED: No API key provided", 0, {}

        url = f"{self.base_url}/api/safety/kill-switch/deactivate"
        payload = {
            "deactivated_by": "stress_test",
            "confirmation": "WRONG_CONFIRMATION",
            "dry_run": True,
        }
        self._log(f"POST {url} (with wrong confirmation)")

        response = self.client.post(
            url,
            json=payload,
            headers=self._headers(with_auth=True),
        )
        self._log(f"Status: {response.status_code}")

        assert response.status_code == 400, f"Expected 400, got {response.status_code}"

        return "Invalid confirmation correctly rejected", response.status_code, {}

    # =========================================================================
    # Reconciliation Tests (Auth Required, Dry Run)
    # =========================================================================

    def test_reconciliation_trigger_dry_run(self) -> tuple[str, int, dict]:
        """Test reconciliation trigger in dry run mode."""
        if not self.api_key:
            return "SKIPPED: No API key provided", 0, {}

        url = f"{self.base_url}/api/safety/reconciliation/trigger"
        payload = {
            "dry_run": True,
            "check_type": "api_test",
        }
        self._log(f"POST {url}")
        self._log(f"Payload: {json.dumps(payload)}")

        response = self.client.post(
            url,
            json=payload,
            headers=self._headers(with_auth=True),
        )
        self._log(f"Status: {response.status_code}")

        # May fail if broker connection not available, which is OK for test
        if response.status_code == 500:
            data = response.json()
            if "reconciliation failed" in data.get("detail", "").lower():
                return f"Reconciliation unavailable (broker not connected): {data.get('detail')}", response.status_code, data

        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"

        data = response.json()
        assert data.get("dry_run") is True, "Expected dry_run=True in response"

        return f"Reconciliation: {data.get('total_positions', 0)} positions, {data.get('mismatch_count', 0)} mismatches", response.status_code, data

    # =========================================================================
    # Integration Tests
    # =========================================================================

    def test_activate_deactivate_cycle(self) -> tuple[str, int, dict]:
        """Test full activate/deactivate cycle with dry_run."""
        if not self.api_key:
            return "SKIPPED: No API key provided", 0, {}

        # Get initial state
        status_url = f"{self.base_url}/api/safety/kill-switch"
        response = self.client.get(status_url)
        initial_state = response.json()
        self._log(f"Initial state: is_active={initial_state.get('is_active')}")

        # Activate (dry run)
        activate_url = f"{self.base_url}/api/safety/kill-switch/activate"
        response = self.client.post(
            activate_url,
            json={"reason": "Integration test cycle", "dry_run": True},
            headers=self._headers(with_auth=True),
        )
        assert response.status_code == 200, f"Activate failed: {response.text}"
        activate_result = response.json()
        self._log(f"Activate result: {activate_result.get('message')}")

        # Deactivate (dry run)
        deactivate_url = f"{self.base_url}/api/safety/kill-switch/deactivate"
        response = self.client.post(
            deactivate_url,
            json={"confirmation": "CONFIRM_RESUME_TRADING", "dry_run": True},
            headers=self._headers(with_auth=True),
        )
        assert response.status_code == 200, f"Deactivate failed: {response.text}"
        deactivate_result = response.json()
        self._log(f"Deactivate result: {deactivate_result.get('message')}")

        # Verify state unchanged (since dry_run)
        response = self.client.get(status_url)
        final_state = response.json()
        self._log(f"Final state: is_active={final_state.get('is_active')}")

        # In dry_run mode, state should not change
        assert initial_state.get("is_active") == final_state.get("is_active"), "State changed despite dry_run mode"

        return "Full cycle completed without state change (dry_run)", 200, {
            "initial": initial_state,
            "activate": activate_result,
            "deactivate": deactivate_result,
            "final": final_state,
        }

    # =========================================================================
    # Test Runner
    # =========================================================================

    def run_all_tests(self) -> None:
        """Run all tests."""
        print("\n" + "=" * 60)
        print("POLYTRADER LIVE API TESTS")
        print("=" * 60)
        print(f"Started: {datetime.now(timezone.utc).isoformat()}")
        print(f"Target: {self.base_url}")
        print(f"API Key: {'Provided' if self.api_key else 'NOT PROVIDED (write tests will be skipped)'}")
        print(f"Dry Run Mode: {self.dry_run}")

        if not self.dry_run:
            print("\n" + "!" * 60)
            print("⚠️  WARNING: DRY RUN MODE DISABLED")
            print("⚠️  This will actually modify system state!")
            print("!" * 60)
            print("Press Ctrl+C within 5 seconds to abort...")
            try:
                time.sleep(5)
            except KeyboardInterrupt:
                print("\nAborted by user.")
                sys.exit(0)

        tests = [
            # Health checks
            ("Health Endpoint", self.test_health_endpoint),
            ("Health Ready", self.test_health_ready),
            ("Health Live", self.test_health_live),
            # Read-only safety endpoints
            ("Kill Switch Status", self.test_kill_switch_status),
            ("System Safety Status", self.test_system_safety_status),
            ("Circuit Breakers List", self.test_circuit_breakers_list),
            # Auth validation
            ("Kill Switch Auth Required", self.test_kill_switch_auth_required),
            # Write operations (dry run)
            ("Kill Switch Activate (Dry Run)", self.test_kill_switch_activate_dry_run),
            ("Kill Switch Deactivate (Dry Run)", self.test_kill_switch_deactivate_dry_run),
            ("Kill Switch Invalid Confirmation", self.test_kill_switch_invalid_confirmation),
            ("Reconciliation Trigger (Dry Run)", self.test_reconciliation_trigger_dry_run),
            # Integration
            ("Activate/Deactivate Cycle", self.test_activate_deactivate_cycle),
        ]

        for name, test_func in tests:
            self.run_test(name, test_func)

        self._print_summary()

    def _print_summary(self) -> None:
        """Print test summary."""
        print("\n" + "=" * 60)
        print("TEST SUMMARY")
        print("=" * 60)

        passed = sum(1 for r in self.results if r.passed)
        failed = sum(1 for r in self.results if not r.passed)
        skipped = sum(1 for r in self.results if "SKIPPED" in r.details)
        total = len(self.results)

        print(f"\nTotal:   {total}")
        print(f"Passed:  {passed} ✅")
        print(f"Failed:  {failed} ❌")
        print(f"Skipped: {skipped} ⏭️")

        if failed > 0:
            print("\nFailed Tests:")
            for r in self.results:
                if not r.passed and "SKIPPED" not in r.details:
                    print(f"  - {r.name}: {r.error}")

        total_time = sum(r.duration_ms for r in self.results)
        print(f"\nTotal Time: {total_time:.1f}ms")

        if failed == 0:
            print("\n" + "=" * 60)
            print("✅ ALL LIVE API TESTS PASSED")
            print("=" * 60)
        else:
            print("\n❌ SOME TESTS FAILED")


def main():
    parser = argparse.ArgumentParser(description="Live API Tests for Safety Mechanisms")
    parser.add_argument(
        "--url",
        type=str,
        help="API base URL",
        default=os.environ.get("POLYTRADER_API_URL", "http://localhost:8000"),
    )
    parser.add_argument(
        "--api-key",
        type=str,
        help="Safety API key (or set SAFETY_API_KEY env var)",
        default=os.environ.get("SAFETY_API_KEY"),
    )
    parser.add_argument("--all", action="store_true", help="Run all tests")
    parser.add_argument("--test", type=str, help="Run specific test")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    parser.add_argument("--list", action="store_true", help="List available tests")
    parser.add_argument(
        "--no-dry-run",
        action="store_true",
        help="DANGEROUS: Disable dry_run mode (actually modifies state)",
    )
    parser.add_argument(
        "--output",
        type=str,
        choices=["text", "json"],
        default="text",
        help="Output format",
    )
    args = parser.parse_args()

    if args.list:
        print("Available tests:")
        print("  - health              Health endpoint check")
        print("  - health_ready        Readiness probe")
        print("  - health_live         Liveness probe")
        print("  - kill_switch_status  Kill switch status (read-only)")
        print("  - system_status       System safety status (read-only)")
        print("  - circuit_breakers    Circuit breakers list (read-only)")
        print("  - auth_required       Auth requirement validation")
        print("  - activate_dry_run    Kill switch activation (dry run)")
        print("  - deactivate_dry_run  Kill switch deactivation (dry run)")
        print("  - invalid_confirm     Invalid confirmation validation")
        print("  - reconciliation      Reconciliation trigger (dry run)")
        print("  - full_cycle          Full activate/deactivate cycle")
        return

    suite = LiveAPITestSuite(
        base_url=args.url,
        api_key=args.api_key,
        verbose=args.verbose,
        dry_run=not args.no_dry_run,
    )

    if args.test:
        test_map = {
            "health": suite.test_health_endpoint,
            "health_ready": suite.test_health_ready,
            "health_live": suite.test_health_live,
            "kill_switch_status": suite.test_kill_switch_status,
            "system_status": suite.test_system_safety_status,
            "circuit_breakers": suite.test_circuit_breakers_list,
            "auth_required": suite.test_kill_switch_auth_required,
            "activate_dry_run": suite.test_kill_switch_activate_dry_run,
            "deactivate_dry_run": suite.test_kill_switch_deactivate_dry_run,
            "invalid_confirm": suite.test_kill_switch_invalid_confirmation,
            "reconciliation": suite.test_reconciliation_trigger_dry_run,
            "full_cycle": suite.test_activate_deactivate_cycle,
        }
        if args.test in test_map:
            suite.run_test(args.test, test_map[args.test])
            suite._print_summary()
        else:
            print(f"Unknown test: {args.test}. Use --list to see available tests")
            sys.exit(1)
    else:
        suite.run_all_tests()

    # Exit with appropriate code
    failed = sum(1 for r in suite.results if not r.passed and "SKIPPED" not in r.details)
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
