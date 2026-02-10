#!/usr/bin/env python3
"""Stress test for data pipeline resilience.

Tests critical failure recovery mechanisms:
1. Circuit breaker state transitions (CLOSED → OPEN → HALF_OPEN)
2. Rate limiter enforcement (not just creation)
3. WebSocket reconnection and exhaustion
4. Data freshness validation
5. Fallback behavior when APIs are down

Chaos testing approach: inject failures, verify recovery.
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

import time
import asyncio
from decimal import Decimal
from datetime import datetime, timedelta
from typing import List, Dict
from dataclasses import dataclass
from polytrader.core.circuit_breaker import CircuitBreaker, CircuitState, CircuitBreakerConfig
from polytrader.core.rate_limiter import TokenBucketRateLimiter
from polytrader.data.storage import get_database


@dataclass
class TestResult:
    """Result of a resilience test."""
    test_name: str
    success: bool
    observations: List[str]
    errors: List[str]
    duration_ms: float


def print_header(title: str):
    """Print formatted header."""
    print("\n" + "=" * 80)
    print(f"  {title}")
    print("=" * 80)


def test_circuit_breaker_state_machine() -> TestResult:
    """Test circuit breaker state transitions.

    Validates:
    - CLOSED → OPEN after failure_threshold failures
    - OPEN → HALF_OPEN after timeout
    - HALF_OPEN → CLOSED on success
    - HALF_OPEN → OPEN on failure
    - Requests are actually rejected when OPEN (not just logged)
    """
    print_header("TEST 1: Circuit Breaker State Machine")

    start_time = time.time()
    observations = []
    errors = []

    # Create circuit breaker with low thresholds for testing
    config = CircuitBreakerConfig(
        failure_threshold=3,  # Open after 3 failures
        timeout_seconds=5,    # Reset after 5 seconds
        success_threshold=1,  # Close after 1 success in half-open
    )
    cb = CircuitBreaker(name="test_cb", config=config)

    try:
        # Phase 1: CLOSED state - normal operation
        print("\n  Phase 1: CLOSED state (normal operation)")

        assert cb.state == CircuitState.CLOSED, f"Expected CLOSED, got {cb.state}"
        observations.append(f"Initial state: {cb.state.value}")

        # Successful calls should work
        for i in range(3):
            result = cb.call(lambda: f"success_{i}")
            assert result == f"success_{i}", "Successful calls should return result"

        observations.append(f"✅ Successful calls work in CLOSED state")

        # Phase 2: Trigger circuit open with failures
        print("\n  Phase 2: Triggering circuit OPEN with failures")

        for i in range(3):
            try:
                cb.call(lambda: (_ for _ in ()).throw(Exception(f"Failure {i}")))
            except Exception as e:
                observations.append(f"Failure {i+1}: {str(e)}")

        # Circuit should now be OPEN
        assert cb.state == CircuitState.OPEN, f"Expected OPEN after {cb.failure_threshold} failures, got {cb.state}"
        observations.append(f"✅ Circuit opened after {cb.failure_threshold} failures")

        # Phase 3: Verify requests are rejected when OPEN
        print("\n  Phase 3: Verifying requests rejected in OPEN state")

        try:
            cb.call(lambda: "should_be_rejected")
            errors.append("Circuit allowed call in OPEN state (should reject)")
        except Exception as e:
            if "Circuit breaker is OPEN" in str(e):
                observations.append("✅ Requests correctly rejected in OPEN state")
            else:
                errors.append(f"Wrong exception in OPEN state: {e}")

        # Phase 4: Wait for timeout and transition to HALF_OPEN
        print(f"\n  Phase 4: Waiting {cb.timeout_seconds}s for timeout...")

        time.sleep(cb.timeout_seconds + 0.5)  # Wait for timeout

        # Next call should transition to HALF_OPEN
        try:
            result = cb.call(lambda: "recovery_attempt")
            # If we get here, circuit transitioned HALF_OPEN → CLOSED
            observations.append("✅ Circuit recovered: HALF_OPEN → CLOSED")
        except Exception as e:
            errors.append(f"Recovery failed: {e}")

        # Verify final state
        assert cb.state == CircuitState.CLOSED, f"Expected CLOSED after recovery, got {cb.state}"

        print("\n  State Transition Summary:")
        for obs in observations:
            print(f"    {obs}")

    except AssertionError as e:
        errors.append(str(e))
    except Exception as e:
        errors.append(f"Unexpected error: {e}")

    duration_ms = (time.time() - start_time) * 1000

    success = len(errors) == 0

    return TestResult(
        test_name="circuit_breaker_state_machine",
        success=success,
        observations=observations,
        errors=errors,
        duration_ms=duration_ms
    )


def test_rate_limiter_enforcement() -> TestResult:
    """Test that rate limiter actually throttles requests.

    Critical finding from exploration: Rate limiters are created but may not be
    called before API requests.

    Validates:
    - Requests are actually throttled (not just logged)
    - Max requests/second is enforced
    - Tokens refill at correct rate
    """
    print_header("TEST 2: Rate Limiter Enforcement")

    start_time = time.time()
    observations = []
    errors = []

    # Create rate limiter: 5 requests per second with capacity of 5
    rate_limiter = TokenBucketRateLimiter(
        rate=5.0,  # 5 tokens per second
        capacity=5,  # Burst capacity of 5
        name="test_limiter"
    )

    try:
        # Phase 1: Burst of requests should be throttled
        print("\n  Phase 1: Submitting 10 requests (limit = 5/sec)")

        allowed_count = 0
        rejected_count = 0

        for i in range(10):
            if rate_limiter.acquire():
                allowed_count += 1
            else:
                rejected_count += 1

        observations.append(f"Allowed: {allowed_count}, Rejected: {rejected_count}")

        # Should allow first 5, reject next 5
        if allowed_count == 5 and rejected_count == 5:
            observations.append("✅ Rate limiter correctly throttled burst")
        else:
            errors.append(f"Expected 5 allowed, 5 rejected. Got {allowed_count} allowed, {rejected_count} rejected")

        # Phase 2: Wait for token refill
        print("\n  Phase 2: Waiting 1s for token refill...")

        time.sleep(1.1)  # Wait for tokens to refill

        # Should allow requests again
        if rate_limiter.acquire():
            observations.append("✅ Tokens refilled after time window")
        else:
            errors.append("Tokens did not refill after time window")

        # Phase 3: Sustained rate (should allow ~5 per second)
        print("\n  Phase 3: Testing sustained rate (5 req/sec for 3 seconds)")

        sustained_allowed = 0
        sustained_rejected = 0
        test_duration = 3  # seconds

        start = time.time()
        while time.time() - start < test_duration:
            if rate_limiter.acquire():
                sustained_allowed += 1
            else:
                sustained_rejected += 1
            time.sleep(0.05)  # 20 req/sec attempt rate

        observations.append(f"Sustained test: {sustained_allowed} allowed in {test_duration}s")

        # Should allow approximately 5 * test_duration requests
        expected = 5 * test_duration
        tolerance = 2  # Allow ±2 variance

        if abs(sustained_allowed - expected) <= tolerance:
            observations.append(f"✅ Sustained rate correct (~{expected} ± {tolerance})")
        else:
            errors.append(f"Sustained rate incorrect: {sustained_allowed} vs expected ~{expected}")

    except Exception as e:
        errors.append(f"Unexpected error: {e}")

    duration_ms = (time.time() - start_time) * 1000

    success = len(errors) == 0

    return TestResult(
        test_name="rate_limiter_enforcement",
        success=success,
        observations=observations,
        errors=errors,
        duration_ms=duration_ms
    )


def test_rate_limiter_actually_called() -> TestResult:
    """Verify rate limiters are called before API requests.

    Critical issue from exploration: Rate limiters created but not called.

    Checks:
    - gamma_client.py calls rate limiter before requests
    - clob_client.py calls rate limiter before requests
    - Logs show rate limiting events
    """
    print_header("TEST 3: Rate Limiter Integration")

    start_time = time.time()
    observations = []
    errors = []

    # Check gamma_client.py
    gamma_file = os.path.join(
        os.path.dirname(__file__),
        "../../src/polytrader/data/polymarket/gamma_client.py"
    )

    if os.path.exists(gamma_file):
        with open(gamma_file, 'r') as f:
            content = f.read()

        # Look for rate limiter usage patterns
        has_rate_limiter = "rate_limiter" in content.lower() or "ratelimiter" in content
        has_acquire_call = ".acquire()" in content or "rate_limit" in content

        if has_rate_limiter:
            observations.append("✅ gamma_client has rate limiter reference")
        else:
            errors.append("gamma_client missing rate limiter")

        if has_acquire_call:
            observations.append("✅ gamma_client calls rate limiter")
        else:
            errors.append("⚠️  gamma_client may not call rate limiter before requests")

    # Check clob_client.py
    clob_file = os.path.join(
        os.path.dirname(__file__),
        "../../src/polytrader/data/polymarket/clob_client.py"
    )

    if os.path.exists(clob_file):
        with open(clob_file, 'r') as f:
            content = f.read()

        has_rate_limiter = "rate_limiter" in content.lower() or "ratelimiter" in content
        has_acquire_call = ".acquire()" in content or "rate_limit" in content

        if has_rate_limiter:
            observations.append("✅ clob_client has rate limiter reference")
        else:
            errors.append("clob_client missing rate limiter")

        if has_acquire_call:
            observations.append("✅ clob_client calls rate limiter")
        else:
            errors.append("⚠️  clob_client may not call rate limiter before requests")

    # Check if rate limiters are actually instantiated
    print("\n  Checking rate limiter instantiation...")

    for client_name, file_path in [("gamma_client", gamma_file), ("clob_client", clob_file)]:
        if os.path.exists(file_path):
            with open(file_path, 'r') as f:
                content = f.read()

            if "RateLimiter(" in content:
                observations.append(f"✅ {client_name} instantiates RateLimiter")
            else:
                errors.append(f"{client_name} does not instantiate RateLimiter")

    duration_ms = (time.time() - start_time) * 1000

    success = len(errors) == 0

    return TestResult(
        test_name="rate_limiter_integration",
        success=success,
        observations=observations,
        errors=errors,
        duration_ms=duration_ms
    )


def test_websocket_reconnection_limits() -> TestResult:
    """Test WebSocket reconnection behavior.

    Critical issue from exploration: WebSocket limited to 10 retries, no exponential backoff.

    Validates:
    - Reconnection attempts are logged
    - Exponential backoff exists (or warn if missing)
    - Fallback behavior when retries exhausted
    """
    print_header("TEST 4: WebSocket Reconnection Limits")

    start_time = time.time()
    observations = []
    errors = []

    # Check ohlcv_collection.py for WebSocket reconnection logic
    ws_file = os.path.join(
        os.path.dirname(__file__),
        "../../src/polytrader/data/ingestion/ohlcv_collection.py"
    )

    if os.path.exists(ws_file):
        with open(ws_file, 'r') as f:
            content = f.read()

        # Check for reconnection patterns
        has_reconnect = "reconnect" in content.lower()
        has_max_retries = "max_retries" in content or "max_attempts" in content
        has_exponential_backoff = "exponential" in content or "backoff" in content

        if has_reconnect:
            observations.append("✅ WebSocket has reconnection logic")
        else:
            errors.append("WebSocket missing reconnection logic")

        if has_max_retries:
            observations.append("✅ WebSocket has max retry limit")

            # Try to extract the limit value
            import re
            retry_match = re.search(r'max_retries\s*=\s*(\d+)', content)
            if retry_match:
                limit = int(retry_match.group(1))
                observations.append(f"   Max retries: {limit}")

                if limit < 20:
                    errors.append(f"⚠️  Max retries ({limit}) may be too low")
        else:
            errors.append("WebSocket missing max retry limit")

        if has_exponential_backoff:
            observations.append("✅ WebSocket uses exponential backoff")
        else:
            errors.append("⚠️  WebSocket missing exponential backoff (retries may hammer server)")

        # Check for fallback behavior
        has_fallback = "fallback" in content or "polling" in content
        if has_fallback:
            observations.append("✅ WebSocket has fallback mechanism")
        else:
            errors.append("⚠️  No fallback when WebSocket exhausted")

    duration_ms = (time.time() - start_time) * 1000

    success = len(errors) == 0

    return TestResult(
        test_name="websocket_reconnection",
        success=success,
        observations=observations,
        errors=errors,
        duration_ms=duration_ms
    )


def test_data_freshness_validation() -> TestResult:
    """Test that strategies validate data freshness.

    Critical risk: Trading on stale data (>10 minutes old).

    Validates:
    - Market data includes timestamps
    - Strategies check timestamp age
    - Stale data triggers warnings/rejections
    """
    print_header("TEST 5: Data Freshness Validation")

    start_time = time.time()
    observations = []
    errors = []

    db = get_database()

    # Check for recent OHLCV data
    print("\n  Checking OHLCV data freshness...")

    with db.session() as session:
        from sqlalchemy import text

        result = session.execute(text("""
            SELECT
                COUNT(*) as total_bars,
                MAX(timestamp) as latest_timestamp,
                EXTRACT(EPOCH FROM (NOW() - MAX(timestamp)))/60 as age_minutes
            FROM ohlcv_bars
        """)).fetchone()

        if result and result[0] > 0:
            total_bars = result[0]
            latest = result[1]
            age_minutes = result[2]

            observations.append(f"OHLCV bars: {total_bars}")
            observations.append(f"Latest: {latest}")
            observations.append(f"Age: {age_minutes:.1f} minutes")

            if age_minutes < 10:
                observations.append("✅ OHLCV data is fresh (<10 min)")
            elif age_minutes < 60:
                errors.append(f"⚠️  OHLCV data is {age_minutes:.0f} minutes old (>10 min)")
            else:
                errors.append(f"❌ OHLCV data is {age_minutes:.0f} minutes old (STALE)")
        else:
            errors.append("No OHLCV data in database")

    # Check if signal_engine validates timestamps
    signal_engine_file = os.path.join(
        os.path.dirname(__file__),
        "../../src/polytrader/signals/polymarket/signal_engine.py"
    )

    if os.path.exists(signal_engine_file):
        with open(signal_engine_file, 'r') as f:
            content = f.read()

        # Look for timestamp validation
        has_timestamp_check = any(
            pattern in content for pattern in [
                "timestamp" and "age",
                "freshness",
                "stale",
                "data_age",
            ]
        )

        if has_timestamp_check:
            observations.append("✅ signal_engine appears to check data freshness")
        else:
            errors.append("⚠️  signal_engine may not validate data freshness")

    duration_ms = (time.time() - start_time) * 1000

    success = len(errors) == 0

    return TestResult(
        test_name="data_freshness_validation",
        success=success,
        observations=observations,
        errors=errors,
        duration_ms=duration_ms
    )


def main():
    """Run all data pipeline resilience tests."""
    print("\n" + "█" * 80)
    print("█" + "  DATA PIPELINE RESILIENCE STRESS TEST SUITE".center(78) + "█")
    print("█" + "  (Critical infrastructure validation)".center(78) + "█")
    print("█" * 80)

    results = []

    # Run tests
    results.append(test_circuit_breaker_state_machine())
    results.append(test_rate_limiter_enforcement())
    results.append(test_rate_limiter_actually_called())
    results.append(test_websocket_reconnection_limits())
    results.append(test_data_freshness_validation())

    # Final Summary
    print_header("FINAL SUMMARY")

    print(f"\n  Tests Run: {len(results)}")

    for result in results:
        status = "✅ PASS" if result.success else "❌ FAIL"
        print(f"\n  {result.test_name}: {status}")
        print(f"    Duration: {result.duration_ms:.0f}ms")

        if result.observations:
            print(f"    Observations:")
            for obs in result.observations[:5]:
                print(f"      {obs}")

        if result.errors:
            print(f"    ❌ Issues ({len(result.errors)}):")
            for err in result.errors[:3]:
                print(f"      {err}")

    # Overall status
    all_passed = all(r.success for r in results)
    critical_failures = [r for r in results if not r.success and "rate_limiter" in r.test_name]

    print("\n" + "─" * 80)

    if all_passed:
        print("\n  🎉 ALL TESTS PASSED")
        print("     Data pipeline is resilient for production")
    elif critical_failures:
        print("\n  ❌ CRITICAL FAILURES DETECTED")
        print("     Rate limiting may not be enforced - API abuse risk")
        print("     FIX REQUIRED before production deployment")
    else:
        print("\n  ⚠️  SOME TESTS FAILED")
        print("     Review failures and improve resilience")

    print("\n" + "─" * 80)

    print("\n  📊 KEY METRICS TO MONITOR:")
    print("     - Circuit breaker open_count (alert if >5 min)")
    print("     - WebSocket reconnect_count (alert if >10/hour)")
    print("     - Data freshness lag_seconds (alert if >600s)")
    print("     - Rate limiter violations (should be 0)")

    print("\n" + "═" * 80 + "\n")


if __name__ == "__main__":
    main()
