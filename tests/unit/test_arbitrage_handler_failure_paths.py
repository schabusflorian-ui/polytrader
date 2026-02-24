"""
Unit tests for ArbitrageHandler failure and edge paths.

Covers market_not_found, orphan checkpoint, and other hot-path branches
to improve coverage of orchestration/hot_paths/arbitrage_handler.
"""

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polytrader.core.latency_tracker import (
    E2ELatencyTracker,
    get_e2e_latency_tracker,
    set_e2e_latency_tracker,
)
from polytrader.core.types import SignalDirection
from polytrader.orchestration.hot_paths.arbitrage_handler import ArbitrageHandler
from polytrader.signals.polymarket.realtime_arbitrage_detector import ArbitrageOpportunity


@pytest.fixture
def mock_deps():
    """Minimal mocks for ArbitrageHandler."""
    db = MagicMock()
    session = MagicMock()
    db.session.return_value.__enter__ = MagicMock(return_value=session)
    db.session.return_value.__exit__ = MagicMock(return_value=False)

    execution = MagicMock()
    execution.execute_order_async = AsyncMock(return_value=MagicMock(status="FILLED"))

    event_bus = MagicMock()
    event_bus.publish = AsyncMock()

    detector = MagicMock()
    signal = MagicMock()
    signal.direction = SignalDirection.LONG
    signal.outcome_id = "yes"
    detector.create_signal_from_opportunity.return_value = signal

    account = MagicMock()
    account.calculate_equity.return_value = Decimal("10000")
    account.equity = Decimal("10000")
    account.get_account = MagicMock(return_value=account)

    return {
        "database": db,
        "execution_service": execution,
        "event_bus": event_bus,
        "realtime_arbitrage_detector": detector,
        "account_service": account,
    }


@pytest.fixture
def handler(mock_deps):
    """ArbitrageHandler with mocked dependencies."""
    return ArbitrageHandler(
        database=mock_deps["database"],
        execution_service=mock_deps["execution_service"],
        event_bus=mock_deps["event_bus"],
        realtime_arbitrage_detector=mock_deps["realtime_arbitrage_detector"],
        account_service=mock_deps["account_service"],
    )


@pytest.mark.asyncio
async def test_market_not_found_finalizes_trace_and_returns(handler):
    """When market lookup returns None, handler checkpoints market_not_found and returns."""
    tracker = E2ELatencyTracker()
    set_e2e_latency_tracker(tracker)

    opportunity = ArbitrageOpportunity(
        market_id="nonexistent_market_123",
        outcomes={"yes": Decimal("0.5"), "no": Decimal("0.5")},
        total_price=Decimal("1.0"),
        deviation=Decimal("0.01"),
        direction=SignalDirection.LONG,
        detected_at=datetime.now(timezone.utc),
        trace_id=tracker.start_trace("arbitrage", metadata={"market_id": "nonexistent_market_123"}),
    )

    with patch.object(handler, "_get_cached_market", return_value=None):
        with patch("polytrader.core.idempotency.get_idempotency_manager", return_value=None):
            await handler.handle_arbitrage_opportunity(opportunity)

    # Trace should be finalized (market_not_found path)
    completed = tracker.get_completed_traces(path="arbitrage", limit=1)
    assert len(completed) == 1
    checkpoint_names = [c.name for c in completed[0].checkpoints]
    assert "market_not_found" in checkpoint_names
