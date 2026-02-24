"""
Performance tests for risk manager latency.

Validates that risk validation meets P95 targets for critical path.
Target: <50ms P95 for full validation (from latency_targets.py)

Run: pytest tests/performance/test_risk_manager_latency.py -v -s
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from polytrader.core.latency_tracker import LatencyTracker, set_latency_tracker
from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.core.types import OrderSide, OrderType
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
from tests.integration.conftest import requires_postgres_compatible_db
from tests.performance.latency_targets import LATENCY_TARGETS

pytestmark = [requires_postgres_compatible_db, pytest.mark.performance]


@pytest.fixture
def latency_tracker():
    """Fresh latency tracker for each test."""
    tracker = LatencyTracker()
    set_latency_tracker(tracker)
    yield tracker
    tracker.clear_history()


@pytest.fixture
def risk_manager(test_database):
    """Create risk manager instance with test database."""
    return PolymarketRiskManager(database=test_database)


@pytest.fixture
def test_market():
    """Create test market."""
    return Market(
        id="test_market_risk_001",
        slug="test-risk-latency",
        question="Test risk latency?",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        liquidity=Decimal("10000"),
        volume_24h=Decimal("5000"),
        end_date=datetime.now(timezone.utc),
    )


@pytest.fixture
def test_order():
    """Create test order."""
    return Order(
        market_id="test_market_risk_001",
        outcome_id="test_outcome_001",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("10"),
        signal_source="test",
    )


def test_validate_order_latency_p95(
    latency_tracker, risk_manager, test_market, test_order, test_database
):
    """Test that validate_order meets P95 latency target."""
    # Run 100 validations to get statistical distribution
    n_iterations = 100
    for i in range(n_iterations):
        try:
            risk_manager.validate_order(
                test_order,
                test_market,
                current_equity=Decimal("10000"),
            )
        except Exception:
            # Some validations may fail (e.g., risk limits) - that's OK
            # We're measuring latency, not success rate
            pass

    # Get statistics
    stats = latency_tracker.get_statistics("risk_validation")

    print(f"\nRisk Validation Latency (n={stats['count']}):")
    print(f"  Mean:   {stats['mean']:.2f}ms")
    print(f"  P50:    {stats['p50']:.2f}ms")
    print(f"  P95:    {stats['p95']:.2f}ms")
    print(f"  P99:    {stats['p99']:.2f}ms")
    print(f"  Jitter: {stats['jitter']:.2f}ms")
    print(f"  Min:    {stats['min']:.2f}ms")
    print(f"  Max:    {stats['max']:.2f}ms")

    # Assert P95 meets target
    # Note: Using db_query_p95 (50ms) as proxy since risk validation includes DB queries
    assert stats["count"] >= 50, f"Need at least 50 measurements, got {stats['count']}"
    assert stats["p95"] < LATENCY_TARGETS["db_query_p95"], (
        f"Risk validation P95 {stats['p95']:.2f}ms exceeds {LATENCY_TARGETS['db_query_p95']}ms target"
    )


def test_validate_order_latency_jitter(
    latency_tracker, risk_manager, test_market, test_order
):
    """Test that risk validation jitter is acceptable."""
    # Run validations
    for i in range(50):
        try:
            risk_manager.validate_order(
                test_order,
                test_market,
                current_equity=Decimal("10000"),
            )
        except Exception:
            pass

    # Get statistics
    stats = latency_tracker.get_statistics("risk_validation")

    # Assert jitter (variance) is acceptable
    assert stats["jitter"] < LATENCY_TARGETS["jitter_max"], (
        f"Risk validation jitter {stats['jitter']:.2f}ms exceeds {LATENCY_TARGETS['jitter_max']}ms target"
    )


def test_risk_component_breakdown(
    latency_tracker, risk_manager, test_market, test_order
):
    """Test individual component latencies."""
    # Run validations
    for i in range(50):
        try:
            risk_manager.validate_order(
                test_order,
                test_market,
                current_equity=Decimal("10000"),
            )
        except Exception:
            pass

    # Check component breakdowns
    print("\nComponent Latency Breakdown:")

    # Drawdown check should be fast (in-memory calculation)
    drawdown_stats = latency_tracker.get_statistics(
        "risk_validation", component="drawdown_check"
    )
    if drawdown_stats["count"] > 0:
        print(f"  Drawdown check: P95={drawdown_stats['p95']:.2f}ms")
        assert drawdown_stats["p95"] < 10, (
            f"Drawdown check P95 {drawdown_stats['p95']:.2f}ms exceeds 10ms"
        )

    # Time decay check should be fast (simple calculation)
    time_decay_stats = latency_tracker.get_statistics(
        "risk_validation", component="time_decay_check"
    )
    if time_decay_stats["count"] > 0:
        print(f"  Time decay check: P95={time_decay_stats['p95']:.2f}ms")
        assert time_decay_stats["p95"] < 5, (
            f"Time decay check P95 {time_decay_stats['p95']:.2f}ms exceeds 5ms"
        )

    # Liquidity check should be fast (simple calculation)
    liquidity_stats = latency_tracker.get_statistics(
        "risk_validation", component="liquidity_check"
    )
    if liquidity_stats["count"] > 0:
        print(f"  Liquidity check: P95={liquidity_stats['p95']:.2f}ms")
        assert liquidity_stats["p95"] < 5, (
            f"Liquidity check P95 {liquidity_stats['p95']:.2f}ms exceeds 5ms"
        )

    # Position limits check includes DB query - allow more time
    position_stats = latency_tracker.get_statistics(
        "risk_validation", component="position_limits_check"
    )
    if position_stats["count"] > 0:
        print(f"  Position limits check: P95={position_stats['p95']:.2f}ms")
        assert position_stats["p95"] < 50, (
            f"Position limits check P95 {position_stats['p95']:.2f}ms exceeds 50ms"
        )


def test_database_query_latency(latency_tracker, risk_manager, test_database):
    """Test that market/category exposure queries meet P95 target."""
    # Run market exposure queries
    for i in range(100):
        risk_manager._calculate_market_exposure("test_market_001")

    # Get market exposure query stats
    market_exp_stats = latency_tracker.get_statistics(
        "risk_validation", component="market_exposure_query"
    )

    print(f"\nMarket Exposure Query Latency:")
    print(f"  P95: {market_exp_stats['p95']:.2f}ms")
    print(f"  Mean: {market_exp_stats['mean']:.2f}ms")

    assert market_exp_stats["p95"] < LATENCY_TARGETS["db_query_p95"], (
        f"Market exposure query P95 {market_exp_stats['p95']:.2f}ms exceeds {LATENCY_TARGETS['db_query_p95']}ms"
    )

    # Clear history for category test
    latency_tracker.clear_history()

    # Run category exposure queries
    for i in range(100):
        risk_manager._calculate_category_exposure("test_category")

    # Get category exposure query stats
    category_exp_stats = latency_tracker.get_statistics(
        "risk_validation", component="category_exposure_query"
    )

    print(f"\nCategory Exposure Query Latency:")
    print(f"  P95: {category_exp_stats['p95']:.2f}ms")
    print(f"  Mean: {category_exp_stats['mean']:.2f}ms")

    assert category_exp_stats["p95"] < LATENCY_TARGETS["db_query_p95"], (
        f"Category exposure query P95 {category_exp_stats['p95']:.2f}ms exceeds {LATENCY_TARGETS['db_query_p95']}ms"
    )


def test_concurrent_validations_no_contention(
    latency_tracker, risk_manager, test_market, test_order
):
    """Test that concurrent validations don't cause lock contention."""
    import concurrent.futures

    def validate_order_wrapper(iteration):
        """Wrapper to validate order and handle exceptions."""
        try:
            risk_manager.validate_order(
                test_order,
                test_market,
                current_equity=Decimal("10000"),
            )
        except Exception:
            pass
        return iteration

    # Run 10 validations concurrently
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(validate_order_wrapper, i) for i in range(50)]
        results = [f.result() for f in concurrent.futures.as_completed(futures)]

    # Get statistics
    stats = latency_tracker.get_statistics("risk_validation")

    print(f"\nConcurrent Validation Latency:")
    print(f"  Count:  {stats['count']}")
    print(f"  P95:    {stats['p95']:.2f}ms")
    print(f"  Jitter: {stats['jitter']:.2f}ms")

    # Jitter should still be acceptable even under concurrent load
    assert stats["jitter"] < LATENCY_TARGETS["jitter_max"], (
        f"Concurrent validation jitter {stats['jitter']:.2f}ms exceeds {LATENCY_TARGETS['jitter_max']}ms"
    )
