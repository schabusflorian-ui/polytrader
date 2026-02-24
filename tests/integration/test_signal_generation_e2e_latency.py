"""
Signal Generation E2E Latency Integration Test.

Tests complete path: signal generation → execution with E2E latency tracking.
Validates against batch_signal_p95 target (2500ms relaxed for CI).

Requires PostgreSQL (test_database). Marked integration + performance.
Run: pytest tests/integration/test_signal_generation_e2e_latency.py -v -s
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from polytrader.core.latency_tracker import (
    E2ELatencyTracker,
    get_e2e_latency_tracker,
    set_e2e_latency_tracker,
)
from polytrader.core.models import OHLCVBar, Order
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.core.types import OrderSide, OrderType, SignalDirection, Timeframe
from polytrader.data.storage import (
    MarketRepository,
    OHLCVBarRepository,
    OutcomeRepository,
)
from polytrader.signals.polymarket.signal_generator import PolymarketSignalGenerator

from tests.integration.conftest import requires_postgres_compatible_db
from tests.performance.latency_targets import LATENCY_TARGETS_RELAXED

pytestmark = [requires_postgres_compatible_db, pytest.mark.integration, pytest.mark.performance]

# Test market/outcome IDs
E2E_SIGNAL_MARKET_ID = "999999002"
E2E_SIGNAL_OUTCOME_YES = "e2e_signal_yes"
E2E_SIGNAL_OUTCOME_NO = "e2e_signal_no"


def _create_test_market_with_ohlcv(test_database):
    """Create test market with OHLCV bars for signal generation."""
    # Clean up any existing test data first
    _teardown_test_market(test_database)

    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)

        # Create market
        market = Market(
            id=E2E_SIGNAL_MARKET_ID,
            slug="e2e-signal-latency",
            question="E2E signal generation latency test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            liquidity=Decimal("100000"),
            volume_24h=Decimal("50000"),
            end_date=datetime.now(timezone.utc) + timedelta(days=7),
        )
        market_repo.create(market)

        # Create outcomes
        for oid, name in [(E2E_SIGNAL_OUTCOME_YES, "Yes"), (E2E_SIGNAL_OUTCOME_NO, "No")]:
            outcome = Outcome(
                id=oid,
                market_id=E2E_SIGNAL_MARKET_ID,
                name=name,
                price=Decimal("0.5"),
            )
            outcome_repo.create(outcome)

        # Flush to ensure market and outcomes exist before creating OHLCV bars
        session.flush()

        # Create OHLCV bars for trend signal (uptrend pattern)
        base_time = datetime.now(timezone.utc) - timedelta(hours=50)
        for i in range(50):
            # Create uptrend: prices increase from 0.30 to 0.70
            price = Decimal("0.30") + (Decimal("0.40") * Decimal(i) / Decimal("49"))
            bar = OHLCVBar(
                market_id=E2E_SIGNAL_MARKET_ID,
                outcome_id=E2E_SIGNAL_OUTCOME_YES,
                timeframe=Timeframe.HOUR_1,
                timestamp=base_time + timedelta(hours=i),
                open=price,
                high=price + Decimal("0.01"),
                low=price - Decimal("0.01"),
                close=price,
                volume=Decimal("1000"),
            )
            ohlcv_repo.create(bar)

        session.commit()


def _teardown_test_market(test_database):
    """Remove test market and associated data."""
    from sqlalchemy import text

    with test_database.session() as session:
        session.execute(text("DELETE FROM ohlcv_bars WHERE market_id = :id"), {"id": E2E_SIGNAL_MARKET_ID})
        session.execute(text("DELETE FROM outcomes WHERE market_id = :id"), {"id": E2E_SIGNAL_MARKET_ID})
        session.execute(text("DELETE FROM markets WHERE id = :id"), {"id": E2E_SIGNAL_MARKET_ID})
        session.commit()


@pytest.fixture
def e2e_tracker():
    """Fresh E2E latency tracker for the test."""
    tracker = E2ELatencyTracker()
    set_e2e_latency_tracker(tracker)
    yield tracker


@pytest.fixture
def mock_execution_result():
    """Mock execution result for order execution."""
    result = MagicMock()
    result.success = True
    result.order_id = "mock-signal-e2e-order"
    result.fill_price = Decimal("0.6")
    result.error = None
    return result


def test_signal_to_execution_e2e_latency(
    test_database,
    e2e_tracker,
    mock_execution_result,
):
    """
    Test signal generation → execution E2E path meets P95 target.
    Measures complete flow from signal generation through order execution.
    """
    _create_test_market_with_ohlcv(test_database)

    try:
        # Create signal generator
        signal_gen = PolymarketSignalGenerator(database=test_database)

        # Run multiple iterations to get statistics
        n_runs = 10  # Reduced for integration test speed
        successful_traces = 0

        for i in range(n_runs):
            # Create E2E trace (execution path owns the trace)
            trace_id = e2e_tracker.start_trace(
                "batch_signal",
                metadata={"market_id": E2E_SIGNAL_MARKET_ID, "test_run": i}
            )

            # Generate trend signal (pass trace_id so it doesn't finalize)
            signal = signal_gen.generate_trend_signal(
                market_id=E2E_SIGNAL_MARKET_ID,
                outcome_id=E2E_SIGNAL_OUTCOME_YES,
                lookback_periods=20,
                min_strength=0.1,  # Low threshold to ensure signal generation
                trace_id=trace_id,  # Pass trace_id so signal gen doesn't finalize
            )

            # If signal generated successfully, complete execution path
            if signal:
                successful_traces += 1

                # Verify trace_id is in signal metadata
                assert signal.metadata is not None, "Signal metadata should not be None"
                assert signal.metadata.get("trace_id") == trace_id, "Signal should preserve trace_id"

                # Simulate execution path (mock execution service)
                # In real scenario, execution service would extract trace_id and add checkpoints
                e2e_tracker.checkpoint(trace_id, "execution_received")
                e2e_tracker.checkpoint(trace_id, "risk_validation_started")
                e2e_tracker.checkpoint(trace_id, "risk_validation_completed")
                e2e_tracker.checkpoint(trace_id, "order_submitted")
                e2e_tracker.checkpoint(trace_id, "order_filled")

                # Finalize trace (normally done by execution service)
                trace = e2e_tracker.finalize_trace(trace_id)

                # Verify trace structure
                assert trace is not None, f"Trace {trace_id} should be finalized"
                assert len(trace.checkpoints) >= 10, f"Expected at least 10 checkpoints, got {len(trace.checkpoints)}"
            else:
                # Signal not generated, finalize trace anyway to clean up
                e2e_tracker.finalize_trace(trace_id)

        # Get statistics
        stats = e2e_tracker.get_path_statistics("batch_signal")

        print(f"\nSignal→Execution E2E Latency (n={successful_traces}):")
        print(f"  Mean:   {stats['mean']:.2f}ms")
        print(f"  P95:    {stats['p95']:.2f}ms")
        print(f"  P99:    {stats['p99']:.2f}ms")
        print(f"  Jitter: {stats['jitter']:.2f}ms")

        # Assert targets (relaxed for CI environment)
        assert successful_traces >= 5, f"Expected at least 5 successful signal generations, got {successful_traces}"
        assert stats["count"] >= 5, f"Expected at least 5 completed traces, got {stats['count']}"

        # Relaxed targets for CI (coverage overhead, shared DB)
        assert stats["p95"] < LATENCY_TARGETS_RELAXED["batch_signal_p95"], (
            f"Batch signal P95 {stats['p95']:.2f}ms exceeds "
            f"relaxed target {LATENCY_TARGETS_RELAXED['batch_signal_p95']}ms"
        )

        assert stats["jitter"] < LATENCY_TARGETS_RELAXED["jitter_max"], (
            f"Jitter {stats['jitter']:.2f}ms exceeds "
            f"relaxed target {LATENCY_TARGETS_RELAXED['jitter_max']}ms"
        )

    finally:
        _teardown_test_market(test_database)


def test_signal_to_execution_breakdown(
    test_database,
    e2e_tracker,
):
    """
    Test latency breakdown for signal→execution path.
    Verifies that each transition meets sub-targets.
    """
    _create_test_market_with_ohlcv(test_database)

    try:
        signal_gen = PolymarketSignalGenerator(database=test_database)

        # Run a few iterations
        for i in range(5):
            # Create trace (execution path owns it)
            trace_id = e2e_tracker.start_trace("batch_signal", metadata={"test_run": i})

            signal = signal_gen.generate_trend_signal(
                market_id=E2E_SIGNAL_MARKET_ID,
                outcome_id=E2E_SIGNAL_OUTCOME_YES,
                lookback_periods=20,
                min_strength=0.1,
                trace_id=trace_id,  # Pass trace_id so signal gen doesn't finalize
            )

            if signal:
                # Add execution checkpoints
                e2e_tracker.checkpoint(trace_id, "execution_received")
                e2e_tracker.checkpoint(trace_id, "risk_validation_started")
                e2e_tracker.checkpoint(trace_id, "risk_validation_completed")
                e2e_tracker.checkpoint(trace_id, "order_submitted")
                e2e_tracker.checkpoint(trace_id, "order_filled")

                # Finalize trace
                e2e_tracker.finalize_trace(trace_id)
            else:
                # No signal, clean up trace
                e2e_tracker.finalize_trace(trace_id)

        print("\nCheckpoint Breakdown (P95):")

        # Key transitions to verify
        transitions = [
            ("signal_generation_started", "price_data_loaded", 100),  # DB query
            ("price_data_loaded", "indicators_calculated", 50),  # Pandas calculation
            ("signal_created", "signal_finalized", 10),  # Signal tracking
            # Note: execution checkpoints would be verified in full E2E test
        ]

        for start, end, target_ms in transitions:
            checkpoint_pair = f"{start}→{end}"
            stats = e2e_tracker.get_checkpoint_statistics("batch_signal", checkpoint_pair)

            if stats["count"] > 0:
                print(f"  {checkpoint_pair}: {stats['p95']:.2f}ms (target <{target_ms}ms)")

                # Relaxed assertion for CI
                assert stats["p95"] < target_ms * 5, (
                    f"{checkpoint_pair} P95 {stats['p95']:.2f}ms exceeds "
                    f"relaxed target {target_ms * 5}ms"
                )

    finally:
        _teardown_test_market(test_database)


def test_signal_generation_without_trace_id(
    test_database,
    e2e_tracker,
):
    """
    Test that signal generation works correctly when no trace_id is provided.
    The signal generator should create its own trace automatically.
    """
    _create_test_market_with_ohlcv(test_database)

    try:
        signal_gen = PolymarketSignalGenerator(database=test_database)

        # Generate signal WITHOUT providing trace_id (batch mode)
        signal = signal_gen.generate_trend_signal(
            market_id=E2E_SIGNAL_MARKET_ID,
            outcome_id=E2E_SIGNAL_OUTCOME_YES,
            lookback_periods=20,
            min_strength=0.1,
        )

        # Verify signal generated
        assert signal is not None, "Signal should be generated"
        assert signal.direction in [SignalDirection.LONG, SignalDirection.SHORT], "Signal should have valid direction"

        # Verify trace_id was automatically created
        assert "trace_id" in signal.metadata, "Signal should have trace_id in metadata"

        # Verify trace was finalized (signal_gen finalizes it automatically)
        traces = e2e_tracker.get_completed_traces(path="batch_signal", limit=1)
        assert len(traces) >= 1, "At least one trace should be completed"

        trace = traces[0]
        assert trace.metadata["market_id"] == E2E_SIGNAL_MARKET_ID
        assert trace.metadata["strategy"] == "trend"

        print(f"\nAuto-created trace: {trace.trace_id}")
        print(f"  Checkpoints: {len(trace.checkpoints)}")
        print(f"  Total latency: {trace.total_latency_ms():.2f}ms")

    finally:
        _teardown_test_market(test_database)


def test_signal_generation_failure_trace_cleanup(
    test_database,
    e2e_tracker,
):
    """
    Test that traces are properly finalized even when signal generation fails.
    Verifies no trace leaks when signals are rejected.
    """
    _create_test_market_with_ohlcv(test_database)

    try:
        signal_gen = PolymarketSignalGenerator(database=test_database)

        # Initial active traces count
        initial_active = len(e2e_tracker._active_traces)

        # Try to generate signal with very high strength threshold (will fail)
        signal = signal_gen.generate_trend_signal(
            market_id=E2E_SIGNAL_MARKET_ID,
            outcome_id=E2E_SIGNAL_OUTCOME_YES,
            lookback_periods=20,
            min_strength=0.999,  # Impossibly high threshold
        )

        # Verify signal was rejected
        assert signal is None, "Signal should be rejected due to high threshold"

        # Verify no trace leaks (all traces should be finalized)
        final_active = len(e2e_tracker._active_traces)
        assert final_active == initial_active, (
            f"Trace leak detected: started with {initial_active} active, "
            f"ended with {final_active} active traces"
        )

        print(f"\n✓ No trace leaks: {initial_active} active traces before and after rejection")

    finally:
        _teardown_test_market(test_database)


def test_momentum_signal_e2e_latency(
    test_database,
    e2e_tracker,
):
    """
    Test momentum signal generation E2E latency.
    Verifies that momentum strategy also has proper E2E tracking.
    """
    _create_test_market_with_ohlcv(test_database)

    try:
        signal_gen = PolymarketSignalGenerator(database=test_database)

        # Generate momentum signal
        signal = signal_gen.generate_momentum_signal(
            market_id=E2E_SIGNAL_MARKET_ID,
            outcome_id=E2E_SIGNAL_OUTCOME_YES,
            lookback_periods=10,
            min_momentum=0.01,  # Low threshold to ensure signal
        )

        if signal:
            # Verify trace_id
            assert "trace_id" in signal.metadata, "Momentum signal should have trace_id"

            # Get the trace
            traces = e2e_tracker.get_completed_traces(path="batch_signal", limit=1)
            assert len(traces) >= 1, "Momentum trace should be completed"

            trace = traces[0]
            assert trace.metadata["strategy"] == "momentum"

            # Verify expected checkpoints
            checkpoint_names = [cp.name for cp in trace.checkpoints]
            expected = [
                "signal_generation_started",
                "price_data_loaded",
                "indicators_calculated",
                "signal_created",
                "signal_finalized"
            ]

            for expected_cp in expected:
                assert expected_cp in checkpoint_names, (
                    f"Expected checkpoint '{expected_cp}' missing from momentum trace"
                )

            print(f"\n✓ Momentum signal E2E tracking verified")
            print(f"  Total latency: {trace.total_latency_ms():.2f}ms")
            print(f"  Checkpoints: {' → '.join(checkpoint_names)}")

    finally:
        _teardown_test_market(test_database)
