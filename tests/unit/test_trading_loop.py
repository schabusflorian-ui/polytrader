"""
Unit tests for TradingOrchestrator.

Tests verify init, lifecycle registration, scheduled tasks setup,
startup and shutdown callbacks with heavy mocking (no real DB or external services).
"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.orchestration.trading_loop import TradingOrchestrator


def _make_mock_settings() -> MagicMock:
    """Build a minimal settings mock so orchestrator __init__ and _setup_scheduled_tasks work."""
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
    s.trading_loop_interval_seconds = 10
    s.market_discovery_interval_minutes = 5
    s.market_discovery_timeout_seconds = 300
    s.signal_generation_interval_minutes = 1
    s.resolution_monitoring_interval_minutes = 15
    s.health_check_interval_seconds = 60
    s.paper_trading = True
    return s


@patch("polytrader.orchestration.trading_loop.get_settings", side_effect=_make_mock_settings)
@patch("polytrader.orchestration.trading_loop.get_database")
@patch("polytrader.execution.polymarket.execution_service.PolymarketExecutionService", new_callable=MagicMock)
@patch("polytrader.orchestration.trading_loop.TradePlanner", new_callable=MagicMock)
@patch("polytrader.orchestration.trading_loop.OrchestratorInitializer")
@patch("polytrader.orchestration.trading_loop.get_alert_delivery_service", new_callable=MagicMock)
def test_init_stores_database_and_event_bus(
    mock_alert_svc: MagicMock,
    mock_oi_class: MagicMock,
    mock_trade_planner: MagicMock,
    mock_exec_svc: MagicMock,
    mock_get_db: MagicMock,
    mock_get_settings: MagicMock,
) -> None:
    """Constructor with optional database and event_bus stores them; uses get_database() when database is None."""
    mock_db = MagicMock()
    mock_bus = MagicMock()
    mock_lifecycle = MagicMock()
    mock_scheduler = MagicMock()

    # OrchestratorInitializer: instance must provide autonomous_system and agent infra attrs
    mock_oi_instance = MagicMock()
    mock_autonomous = MagicMock()
    mock_autonomous.start = AsyncMock()
    mock_autonomous.stop = AsyncMock()
    mock_oi_instance.initialize_autonomous_system.return_value = mock_autonomous
    mock_oi_instance.initialize_database = AsyncMock()
    mock_oi_instance.initialize_agent_infrastructure = MagicMock()
    mock_oi_instance.outcome_store = MagicMock()
    mock_oi_instance.outcome_tracker = MagicMock()
    mock_oi_instance.ic_calculator = MagicMock()
    mock_oi_instance.ic_service = MagicMock()
    mock_oi_class.return_value = mock_oi_instance

    # Build orchestrator with injected deps
    orchestrator = TradingOrchestrator(
        database=mock_db,
        event_bus=mock_bus,
        lifecycle_manager=mock_lifecycle,
        scheduler=mock_scheduler,
    )

    assert orchestrator.database is mock_db
    assert orchestrator.event_bus is mock_bus
    assert orchestrator.lifecycle is mock_lifecycle
    assert orchestrator.scheduler is mock_scheduler
    mock_get_db.assert_not_called()

    # When database is None, get_database() is used
    mock_get_db.reset_mock()
    mock_get_db.return_value = MagicMock()
    mock_oi_class.return_value = mock_oi_instance
    orchestrator2 = TradingOrchestrator(
        database=None,
        event_bus=mock_bus,
        lifecycle_manager=mock_lifecycle,
        scheduler=mock_scheduler,
    )
    assert orchestrator2.database is mock_get_db.return_value
    mock_get_db.assert_called_once()


@patch("polytrader.orchestration.trading_loop.get_settings", side_effect=_make_mock_settings)
@patch("polytrader.orchestration.trading_loop.get_database")
@patch("polytrader.execution.polymarket.execution_service.PolymarketExecutionService", new_callable=MagicMock)
@patch("polytrader.orchestration.trading_loop.TradePlanner", new_callable=MagicMock)
@patch("polytrader.orchestration.trading_loop.OrchestratorInitializer")
@patch("polytrader.orchestration.trading_loop.get_alert_delivery_service", new_callable=MagicMock)
def test_init_registers_startup_and_shutdown_callbacks(
    mock_alert_svc: MagicMock,
    mock_oi_class: MagicMock,
    mock_trade_planner: MagicMock,
    mock_exec_svc: MagicMock,
    mock_get_db: MagicMock,
    mock_get_settings: MagicMock,
) -> None:
    """With a mock LifecycleManager, after constructing the orchestrator, register_startup_callback and register_shutdown_callback were each called once."""
    mock_lifecycle = MagicMock()
    mock_oi_instance = MagicMock()
    mock_oi_instance.initialize_autonomous_system.return_value = MagicMock()
    mock_oi_instance.initialize_database = AsyncMock()
    mock_oi_instance.initialize_agent_infrastructure = MagicMock()
    mock_oi_instance.outcome_store = MagicMock()
    mock_oi_instance.outcome_tracker = MagicMock()
    mock_oi_instance.ic_calculator = MagicMock()
    mock_oi_instance.ic_service = MagicMock()
    mock_oi_class.return_value = mock_oi_instance

    TradingOrchestrator(
        database=MagicMock(),
        event_bus=MagicMock(),
        lifecycle_manager=mock_lifecycle,
        scheduler=MagicMock(),
    )

    assert mock_lifecycle.register_startup_callback.call_count == 1
    assert mock_lifecycle.register_shutdown_callback.call_count == 1
    # Callbacks should be the orchestrator's _on_startup and _on_shutdown
    (startup_cb,) = mock_lifecycle.register_startup_callback.call_args[0]
    (shutdown_cb,) = mock_lifecycle.register_shutdown_callback.call_args[0]
    assert startup_cb.__name__ == "_on_startup"
    assert shutdown_cb.__name__ == "_on_shutdown"


@pytest.mark.asyncio
@patch("polytrader.orchestration.trading_loop.get_settings", side_effect=_make_mock_settings)
@patch("polytrader.orchestration.trading_loop.get_database")
@patch("polytrader.execution.polymarket.execution_service.PolymarketExecutionService", new_callable=MagicMock)
@patch("polytrader.orchestration.trading_loop.TradePlanner", new_callable=MagicMock)
@patch("polytrader.orchestration.trading_loop.OrchestratorInitializer")
@patch("polytrader.orchestration.trading_loop.get_alert_delivery_service", new_callable=MagicMock)
async def test_setup_scheduled_tasks_adds_core_task_ids(
    mock_alert_svc: MagicMock,
    mock_oi_class: MagicMock,
    mock_trade_planner: MagicMock,
    mock_exec_svc: MagicMock,
    mock_get_db: MagicMock,
    mock_get_settings: MagicMock,
) -> None:
    """_setup_scheduled_tasks() registers task_ids that include market_discovery, signal_generation, resolution_monitoring, health_check."""
    mock_scheduler = MagicMock()
    mock_oi_instance = MagicMock()
    mock_oi_instance.initialize_autonomous_system.return_value = MagicMock()
    mock_oi_instance.initialize_database = AsyncMock()
    mock_oi_instance.initialize_agent_infrastructure = MagicMock()
    mock_oi_instance.outcome_store = MagicMock()
    mock_oi_instance.outcome_tracker = MagicMock()
    mock_oi_instance.ic_calculator = MagicMock()
    mock_oi_instance.ic_service = MagicMock()
    mock_oi_class.return_value = mock_oi_instance

    orchestrator = TradingOrchestrator(
        database=MagicMock(),
        event_bus=MagicMock(),
        lifecycle_manager=MagicMock(),
        scheduler=mock_scheduler,
    )

    await orchestrator._setup_scheduled_tasks()

    calls = mock_scheduler.add_periodic_task.call_args_list
    task_ids = [c[1]["task_id"] for c in calls]
    required = {"market_discovery", "signal_generation", "resolution_monitoring", "health_check"}
    for rid in required:
        assert rid in task_ids, f"expected task_id {rid!r} in {task_ids}"


@pytest.mark.asyncio
@patch("polytrader.orchestration.trading_loop.get_settings", side_effect=_make_mock_settings)
@patch("polytrader.orchestration.trading_loop.get_database")
@patch("polytrader.execution.polymarket.execution_service.PolymarketExecutionService", new_callable=MagicMock)
@patch("polytrader.orchestration.trading_loop.TradePlanner", new_callable=MagicMock)
@patch("polytrader.orchestration.trading_loop.OrchestratorInitializer")
@patch("polytrader.orchestration.trading_loop.get_alert_delivery_service", new_callable=MagicMock)
async def test_on_startup_calls_scheduler_start_and_setup_tasks(
    mock_alert_svc: MagicMock,
    mock_oi_class: MagicMock,
    mock_trade_planner: MagicMock,
    mock_exec_svc: MagicMock,
    mock_get_db: MagicMock,
    mock_get_settings: MagicMock,
) -> None:
    """await _on_startup() leads to scheduler.start() awaited and _setup_scheduled_tasks invoked."""
    mock_scheduler = MagicMock()
    mock_scheduler.start = AsyncMock()
    mock_oi_instance = MagicMock()
    mock_oi_instance.initialize_autonomous_system.return_value = MagicMock()
    mock_oi_instance.initialize_database = AsyncMock()
    mock_oi_instance.initialize_agent_infrastructure = MagicMock()
    mock_oi_instance.outcome_store = MagicMock()
    mock_oi_instance.outcome_tracker = MagicMock()
    mock_oi_instance.ic_calculator = MagicMock()
    mock_oi_instance.ic_service = MagicMock()
    mock_oi_class.return_value = mock_oi_instance

    orchestrator = TradingOrchestrator(
        database=MagicMock(),
        event_bus=MagicMock(),
        lifecycle_manager=MagicMock(),
        scheduler=mock_scheduler,
    )

    with patch.object(orchestrator, "_setup_scheduled_tasks", new_callable=AsyncMock) as mock_setup:
        await orchestrator._on_startup()

    mock_scheduler.start.assert_awaited_once()
    mock_setup.assert_awaited_once()


@pytest.mark.asyncio
@patch("polytrader.orchestration.trading_loop.get_settings", side_effect=_make_mock_settings)
@patch("polytrader.orchestration.trading_loop.get_database")
@patch("polytrader.execution.polymarket.execution_service.PolymarketExecutionService", new_callable=MagicMock)
@patch("polytrader.orchestration.trading_loop.TradePlanner", new_callable=MagicMock)
@patch("polytrader.orchestration.trading_loop.OrchestratorInitializer")
@patch("polytrader.orchestration.trading_loop.get_alert_delivery_service", new_callable=MagicMock)
async def test_on_shutdown_calls_scheduler_stop(
    mock_alert_svc: MagicMock,
    mock_oi_class: MagicMock,
    mock_trade_planner: MagicMock,
    mock_exec_svc: MagicMock,
    mock_get_db: MagicMock,
    mock_get_settings: MagicMock,
) -> None:
    """await _on_shutdown() leads to scheduler.stop(wait=True) awaited (shutdown runs without error)."""
    mock_scheduler = MagicMock()
    mock_scheduler.stop = AsyncMock()
    mock_oi_instance = MagicMock()
    mock_oi_instance.initialize_autonomous_system.return_value = MagicMock()
    mock_oi_instance.initialize_database = AsyncMock()
    mock_oi_instance.initialize_agent_infrastructure = MagicMock()
    mock_oi_instance.outcome_store = MagicMock()
    mock_oi_instance.outcome_tracker = MagicMock()
    mock_oi_instance.ic_calculator = MagicMock()
    mock_oi_instance.ic_service = MagicMock()
    mock_oi_class.return_value = mock_oi_instance

    orchestrator = TradingOrchestrator(
        database=MagicMock(),
        event_bus=MagicMock(),
        lifecycle_manager=MagicMock(),
        scheduler=mock_scheduler,
    )

    with patch.object(orchestrator, "_cancel_all_pending_orders", new_callable=AsyncMock), patch.object(
        orchestrator, "_run_final_reconciliation", new_callable=AsyncMock
    ):
        await orchestrator._on_shutdown()

    mock_scheduler.stop.assert_awaited_once_with(wait=True)
