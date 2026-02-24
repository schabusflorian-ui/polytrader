"""
Full-stack E2E arbitrage latency integration test.

Runs the complete path: inject price update -> RealtimeArbitrageDetector
-> ArbitrageHandler (with test DB and mocked execution) -> E2ELatencyTracker.
Asserts on path statistics (P95, jitter) using relaxed targets for CI.

Requires PostgreSQL (test_database). Marked performance + integration.
Run: pytest tests/integration/test_e2e_arbitrage_latency.py -v -s
"""

from __future__ import annotations

import asyncio
import time
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polytrader.core.latency_tracker import (
    E2ELatencyTracker,
    get_e2e_latency_tracker,
    set_e2e_latency_tracker,
)
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.data.storage import MarketRepository, OutcomeRepository
from polytrader.orchestration.events import EventBus
from polytrader.orchestration.hot_paths.arbitrage_handler import ArbitrageHandler
from polytrader.signals.polymarket.realtime_arbitrage_detector import (
    RealtimeArbitrageDetector,
)

from tests.integration.conftest import requires_postgres_compatible_db
from tests.performance.latency_targets import LATENCY_TARGETS_RELAXED

pytestmark = [requires_postgres_compatible_db, pytest.mark.integration, pytest.mark.performance]

# Market/outcome IDs used in the test (must match DB and detector state).
# Market ID must be numeric (MarketRepository validation).
E2E_MARKET_ID = "999999001"
E2E_OUTCOME_YES = "e2e_arb_yes"
E2E_OUTCOME_NO = "e2e_arb_no"


def _create_market_and_outcomes(test_database):
    """Create minimal market and two outcomes in DB for handler lookup."""
    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        market = Market(
            id=E2E_MARKET_ID,
            slug="e2e-arb-lat-1",
            question="E2E arbitrage latency test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            liquidity=Decimal("50000"),
            volume_24h=Decimal("10000"),
        )
        market_repo.create(market)
        session.flush()

        for oid, name in [(E2E_OUTCOME_YES, "Yes"), (E2E_OUTCOME_NO, "No")]:
            outcome = Outcome(
                id=oid,
                market_id=E2E_MARKET_ID,
                name=name,
                price=Decimal("0.5"),
            )
            outcome_repo.create(outcome)
        session.commit()


def _teardown_market_and_outcomes(test_database):
    """Remove test market and outcomes."""
    from sqlalchemy import text

    with test_database.session() as session:
        session.execute(text("DELETE FROM orderbook_snapshots WHERE market_id = :id"), {"id": E2E_MARKET_ID})
        session.execute(text("DELETE FROM outcomes WHERE market_id = :id"), {"id": E2E_MARKET_ID})
        session.execute(text("DELETE FROM markets WHERE id = :id"), {"id": E2E_MARKET_ID})
        session.commit()


@pytest.fixture
def e2e_tracker():
    """Fresh E2E latency tracker for the test."""
    tracker = E2ELatencyTracker()
    set_e2e_latency_tracker(tracker)
    yield tracker


@pytest.fixture
def mock_execution_service():
    """Mock execution service: execute_order_async returns success immediately."""
    mock = MagicMock()
    result = MagicMock()
    result.success = True
    result.order_id = "mock-order-e2e"
    result.fill_price = Decimal("0.5")
    result.error = None
    mock.execute_order_async = AsyncMock(return_value=result)
    return mock


@pytest.fixture
def mock_execution_service_failure():
    """Mock execution service: execute_order_async returns failure."""
    mock = MagicMock()
    result = MagicMock()
    result.success = False
    result.order_id = None
    result.fill_price = None
    result.error = "Insufficient liquidity"
    mock.execute_order_async = AsyncMock(return_value=result)
    return mock


@pytest.fixture
def mock_execution_service_exception():
    """Mock execution service: execute_order_async raises exception."""
    mock = MagicMock()
    mock.execute_order_async = AsyncMock(side_effect=Exception("Connection timeout"))
    return mock


@pytest.fixture
def mock_account_service():
    """Mock account service: get_account returns equity."""
    mock = MagicMock()
    account = MagicMock()
    account.equity = Decimal("10000")
    mock.get_account = MagicMock(return_value=account)
    return mock


def test_full_stack_arbitrage_e2e_latency(
    test_database,
    e2e_tracker,
    mock_execution_service,
    mock_account_service,
):
    """
    Full-stack E2E: inject price update -> detector -> handler -> mock execution.
    Asserts arbitrage path P95 and jitter vs relaxed targets.
    Uses asyncio.run() so the test works without pytest-asyncio event loop.
    """
    asyncio.run(
        _run_full_stack_arbitrage_e2e_latency(
            test_database=test_database,
            e2e_tracker=e2e_tracker,
            mock_execution_service=mock_execution_service,
            mock_account_service=mock_account_service,
        )
    )


async def _run_full_stack_arbitrage_e2e_latency(
    test_database,
    e2e_tracker,
    mock_execution_service,
    mock_account_service,
):
    """Async body of the full-stack E2E latency test."""
    _create_market_and_outcomes(test_database)
    try:
        event_bus = EventBus()
        detector = RealtimeArbitrageDetector(
            database=test_database,
            min_deviation=Decimal("0.003"),
        )

        handler = ArbitrageHandler(
            database=test_database,
            execution_service=mock_execution_service,
            event_bus=event_bus,
            realtime_arbitrage_detector=detector,
            account_service=mock_account_service,
        )
        detector.on_opportunity = handler.handle_arbitrage_opportunity

        # Pre-populate detector state so one update triggers arbitrage (total 0.90, deviation 0.10)
        from polytrader.signals.polymarket.realtime_arbitrage_detector import MarketPriceState

        detector._market_states[E2E_MARKET_ID] = MarketPriceState(
            market_id=E2E_MARKET_ID,
            outcome_prices={E2E_OUTCOME_YES: Decimal("0.45")},
            outcome_count=2,
        )

        # Disable idempotency so we don't need a store (patch where it is defined)
        with patch("polytrader.core.idempotency.get_idempotency_manager", return_value=None):
            # Run multiple iterations to get statistics
            n_runs = 15
            for i in range(n_runs):
                entry_ts = time.perf_counter_ns()
                data = {
                    "market": E2E_MARKET_ID,
                    "outcome_id": E2E_OUTCOME_NO,
                    "price": "0.45",
                }
                await detector.on_price_update(data, entry_timestamp_ns=entry_ts)
                # Reset state for next run
                detector._market_states[E2E_MARKET_ID].outcome_prices = {E2E_OUTCOME_YES: Decimal("0.45")}
                detector._last_signal_time.clear()
                await asyncio.sleep(0.02)  # Small gap between runs

        stats = e2e_tracker.get_path_statistics("arbitrage")
        assert stats["count"] >= 1, "At least one completed trace expected"

        p95 = stats["p95"]
        jitter = stats["jitter"]
        print(f"\nFull-stack E2E arbitrage latency: count={stats['count']}, P95={p95:.2f}ms, jitter={jitter:.2f}ms")

        assert p95 < LATENCY_TARGETS_RELAXED["arbitrage_p95"], (
            f"Arbitrage P95 {p95:.2f}ms exceeds relaxed target {LATENCY_TARGETS_RELAXED['arbitrage_p95']}ms"
        )
        assert jitter < LATENCY_TARGETS_RELAXED["jitter_max"], (
            f"Jitter {jitter:.2f}ms exceeds relaxed target {LATENCY_TARGETS_RELAXED['jitter_max']}ms"
        )
    finally:
        _teardown_market_and_outcomes(test_database)


def test_arbitrage_order_rejection_handling(
    test_database,
    e2e_tracker,
    mock_execution_service_failure,
    mock_account_service,
):
    """
    Error scenario: execution service returns failure (order rejected).
    Verifies the handler gracefully handles rejection without crashing,
    and the trace is still finalized with 'order_failed' checkpoint.
    """
    asyncio.run(
        _run_arbitrage_order_rejection_test(
            test_database=test_database,
            e2e_tracker=e2e_tracker,
            mock_execution_service=mock_execution_service_failure,
            mock_account_service=mock_account_service,
        )
    )


async def _run_arbitrage_order_rejection_test(
    test_database,
    e2e_tracker,
    mock_execution_service,
    mock_account_service,
):
    """Async body of order rejection test."""
    _create_market_and_outcomes(test_database)
    try:
        event_bus = EventBus()
        detector = RealtimeArbitrageDetector(
            database=test_database,
            min_deviation=Decimal("0.003"),
        )

        handler = ArbitrageHandler(
            database=test_database,
            execution_service=mock_execution_service,
            event_bus=event_bus,
            realtime_arbitrage_detector=detector,
            account_service=mock_account_service,
        )
        detector.on_opportunity = handler.handle_arbitrage_opportunity

        from polytrader.signals.polymarket.realtime_arbitrage_detector import MarketPriceState

        detector._market_states[E2E_MARKET_ID] = MarketPriceState(
            market_id=E2E_MARKET_ID,
            outcome_prices={E2E_OUTCOME_YES: Decimal("0.45")},
            outcome_count=2,
        )

        with patch("polytrader.core.idempotency.get_idempotency_manager", return_value=None):
            entry_ts = time.perf_counter_ns()
            data = {
                "market": E2E_MARKET_ID,
                "outcome_id": E2E_OUTCOME_NO,
                "price": "0.45",
            }
            # Should not raise exception despite order failure
            await detector.on_price_update(data, entry_timestamp_ns=entry_ts)

        # Verify trace was finalized (with order_failed checkpoint)
        stats = e2e_tracker.get_path_statistics("arbitrage")
        assert stats["count"] >= 1, "Trace should complete even on order failure"

        # Get the completed trace and verify it has order_failed checkpoint
        traces = e2e_tracker.get_completed_traces(path="arbitrage", limit=1)
        assert len(traces) == 1
        trace = traces[0]
        checkpoint_names = [cp.name for cp in trace.checkpoints]
        assert "order_failed" in checkpoint_names, f"Expected 'order_failed' checkpoint, got: {checkpoint_names}"
        print(f"\nOrder rejection handled gracefully: checkpoints={checkpoint_names}")

    finally:
        _teardown_market_and_outcomes(test_database)


def test_arbitrage_execution_exception_handling(
    test_database,
    e2e_tracker,
    mock_execution_service_exception,
    mock_account_service,
):
    """
    Error scenario: execution service raises exception (e.g., timeout).
    Verifies the handler catches the exception, logs error,
    and finalizes trace with 'error_occurred' checkpoint.
    """
    asyncio.run(
        _run_arbitrage_execution_exception_test(
            test_database=test_database,
            e2e_tracker=e2e_tracker,
            mock_execution_service=mock_execution_service_exception,
            mock_account_service=mock_account_service,
        )
    )


async def _run_arbitrage_execution_exception_test(
    test_database,
    e2e_tracker,
    mock_execution_service,
    mock_account_service,
):
    """Async body of execution exception test."""
    _create_market_and_outcomes(test_database)
    try:
        event_bus = EventBus()
        detector = RealtimeArbitrageDetector(
            database=test_database,
            min_deviation=Decimal("0.003"),
        )

        handler = ArbitrageHandler(
            database=test_database,
            execution_service=mock_execution_service,
            event_bus=event_bus,
            realtime_arbitrage_detector=detector,
            account_service=mock_account_service,
        )
        detector.on_opportunity = handler.handle_arbitrage_opportunity

        from polytrader.signals.polymarket.realtime_arbitrage_detector import MarketPriceState

        detector._market_states[E2E_MARKET_ID] = MarketPriceState(
            market_id=E2E_MARKET_ID,
            outcome_prices={E2E_OUTCOME_YES: Decimal("0.45")},
            outcome_count=2,
        )

        with patch("polytrader.core.idempotency.get_idempotency_manager", return_value=None):
            entry_ts = time.perf_counter_ns()
            data = {
                "market": E2E_MARKET_ID,
                "outcome_id": E2E_OUTCOME_NO,
                "price": "0.45",
            }
            # Should not raise exception - handler should catch and log
            await detector.on_price_update(data, entry_timestamp_ns=entry_ts)

        # Verify trace was finalized (with error_occurred checkpoint)
        stats = e2e_tracker.get_path_statistics("arbitrage")
        assert stats["count"] >= 1, "Trace should complete even on exception"

        # Get the completed trace and verify it has error_occurred checkpoint
        traces = e2e_tracker.get_completed_traces(path="arbitrage", limit=1)
        assert len(traces) == 1
        trace = traces[0]
        checkpoint_names = [cp.name for cp in trace.checkpoints]
        assert "error_occurred" in checkpoint_names, f"Expected 'error_occurred' checkpoint, got: {checkpoint_names}"
        print(f"\nExecution exception handled gracefully: checkpoints={checkpoint_names}")

    finally:
        _teardown_market_and_outcomes(test_database)
