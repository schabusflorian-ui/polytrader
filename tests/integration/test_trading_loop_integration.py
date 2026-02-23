"""
End-to-end integration tests for TradingOrchestrator.

Uses real database (PostgreSQL when available). Exercises startup and shutdown
sequence and optionally a short run() to validate the main loop with real
scheduler and task modules. External APIs (Polymarket, Gamma) are mocked.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polytrader.orchestration.trading_loop import TradingOrchestrator
from tests.integration.conftest import requires_postgres_compatible_db


pytestmark = requires_postgres_compatible_db


def _integration_settings() -> MagicMock:
    """Minimal settings for integration: no orderbook/arbitrage, paper trading."""
    s = MagicMock()
    s.orderbook_streaming_enabled = False
    s.orderbook_max_snapshot_history = 100
    s.realtime_arbitrage_enabled = False
    s.use_entry_timing_optimizer = False
    s.use_unified_signals = True
    s.risk_monitoring_enabled = False
    s.tail_position_monitoring_enabled = False
    s.recalibration_enabled = False
    s.market_context_enabled = False
    s.resolution_path_enabled = False
    s.whale_tracking_enabled = False
    s.trading_loop_interval_seconds = 2
    s.market_discovery_interval_minutes = 5
    s.market_discovery_timeout_seconds = 300
    s.signal_generation_interval_minutes = 1
    s.resolution_monitoring_interval_minutes = 15
    s.health_check_interval_seconds = 60
    s.paper_trading = True
    return s


def _mock_orchestrator_initializer() -> MagicMock:
    """OrchestratorInitializer instance that avoids DB/agent infra."""
    mock_oi = MagicMock()
    mock_autonomous = MagicMock()
    mock_autonomous.start = AsyncMock()
    mock_autonomous.stop = AsyncMock()
    mock_oi.initialize_autonomous_system.return_value = mock_autonomous
    mock_oi.initialize_database = AsyncMock()
    mock_oi.initialize_agent_infrastructure = MagicMock()
    mock_oi.outcome_store = MagicMock()
    mock_oi.outcome_tracker = MagicMock()
    mock_oi.ic_calculator = MagicMock()
    mock_oi.ic_service = MagicMock()
    return mock_oi


@pytest.fixture
def orchestrator_patches():
    """Patches so orchestrator builds and runs without external APIs."""
    with (
        patch("polytrader.orchestration.trading_loop.get_settings", side_effect=_integration_settings),
        patch("polytrader.execution.polymarket.execution_service.PolymarketExecutionService", new_callable=MagicMock),
        patch("polytrader.orchestration.trading_loop.TradePlanner", new_callable=MagicMock),
        patch("polytrader.orchestration.trading_loop.OrchestratorInitializer", side_effect=lambda **kw: _mock_orchestrator_initializer()),
        patch("polytrader.orchestration.trading_loop.get_alert_delivery_service", new_callable=MagicMock),
    ):
        yield


def _mock_event_bus():
    """Event bus mock: publish is awaited in run()."""
    bus = MagicMock()
    bus.publish = AsyncMock(return_value=None)
    return bus


@pytest.mark.integration
@pytest.mark.asyncio
async def test_trading_orchestrator_startup_shutdown_with_real_db(test_database, orchestrator_patches):
    """E2E: Orchestrator startup and shutdown run against real DB without error."""
    orchestrator = TradingOrchestrator(
        database=test_database,
        event_bus=_mock_event_bus(),
        lifecycle_manager=None,  # create real LifecycleManager with test_database
        scheduler=None,
    )

    await orchestrator.lifecycle.startup()
    await orchestrator.lifecycle.shutdown(timeout=15.0)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_trading_orchestrator_run_starts_and_stops_cleanly(test_database, orchestrator_patches):
    """E2E: run() starts, one loop iteration (or startup only), then stops via self.running = False."""
    orchestrator = TradingOrchestrator(
        database=test_database,
        event_bus=_mock_event_bus(),
        lifecycle_manager=None,
        scheduler=None,
    )

    loop = asyncio.get_event_loop()

    async def run_with_stop():
        # Patch add_signal_handler so run() doesn't register real handlers (conflict in tests / Windows)
        with patch.object(loop, "add_signal_handler", MagicMock()):
            await orchestrator.run()

    task = asyncio.create_task(run_with_stop())

    # Allow startup and one or two loop iterations
    await asyncio.sleep(4.0)
    orchestrator.running = False

    try:
        await asyncio.wait_for(task, timeout=25.0)
    except asyncio.TimeoutError:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        raise AssertionError("run() did not exit within 25s after setting running=False")
