"""
Monitoring tasks for system health, drawdown protection, and signal quality.

This module contains scheduled tasks that monitor system health without
being on the critical trading path.
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional, TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database
from polytrader.orchestration.events import EventBus, EventType

if TYPE_CHECKING:
    from polytrader.orchestration.lifecycle import LifecycleManager
    from polytrader.orchestration.tail_position_monitor import TailPositionMonitorService
    from polytrader.risk.polymarket.resolution_path_service import PositionLifecycleManager
    from polytrader.signals.polymarket.ic_service import ICService

logger = get_logger(__name__)


class MonitoringTasks:
    """Scheduled monitoring tasks for system health and risk.

    Contains tasks for:
    - Health checks
    - OHLCV data collection monitoring
    - Drawdown protection
    - Tail position monitoring (Taleb-style)
    - IC (Information Coefficient) computation
    """

    def __init__(
        self,
        database: Database,
        event_bus: EventBus,
        lifecycle: "LifecycleManager",
        account_service: Any,
        execution_service: Any,
        alert_delivery_service: Any,
        tail_position_monitor: Optional["TailPositionMonitorService"] = None,
        position_lifecycle_manager: Optional["PositionLifecycleManager"] = None,
        ic_service: Optional["ICService"] = None,
    ) -> None:
        """Initialize monitoring tasks.

        Args:
            database: Database instance.
            event_bus: Event bus for publishing events.
            lifecycle: Lifecycle manager for health checks.
            account_service: Account service for equity lookups.
            execution_service: Execution service for position management.
            alert_delivery_service: Service for delivering alerts.
            tail_position_monitor: Optional tail position monitor.
            position_lifecycle_manager: Optional position lifecycle manager.
            ic_service: Optional IC computation service.
        """
        self.database = database
        self.event_bus = event_bus
        self.lifecycle = lifecycle
        self.account_service = account_service
        self.execution_service = execution_service
        self.alert_delivery_service = alert_delivery_service
        self.tail_position_monitor = tail_position_monitor
        self.position_lifecycle_manager = position_lifecycle_manager
        self.ic_service = ic_service

        logger.info("monitoring_tasks_initialized")

    async def health_check_task(self) -> None:
        """Scheduled task for health checks."""
        health = await self.lifecycle.check_health()
        await self.event_bus.publish(
            EventType.HEALTH_CHECK,
            health,
            source="monitoring_tasks",
        )

    async def deliver_alerts_task(self) -> None:
        """Scheduled task for delivering pending alerts to external channels.

        Delivers alerts to Slack, Email, PagerDuty, etc.
        """
        try:
            stats = await self.alert_delivery_service.deliver_pending_alerts()

            if stats["delivered"] > 0 or stats["failed"] > 0:
                logger.info(
                    "alert_delivery_completed",
                    delivered=stats["delivered"],
                    failed=stats["failed"],
                    pending=stats["pending"],
                )
        except Exception as e:
            logger.error("alert_delivery_failed", error=str(e), exc_info=True)

    async def check_ohlcv_health(self) -> None:
        """Monitor OHLCV data collection health.

        Verifies that OHLCV data is being collected for timing strategies.
        """
        try:
            from datetime import datetime, timedelta, timezone

            from polytrader.data.storage.repositories import MarketRepository
            from polytrader.data.storage.repositories.ohlcv_repository import (
                OHLCVBarRepository,
            )

            with self.database.session() as session:
                ohlcv_repo = OHLCVBarRepository(session)

                # Check for recent OHLCV bars (last 15 minutes)
                since = datetime.now(timezone.utc) - timedelta(minutes=15)

                # Sample a few markets to check
                market_repo = MarketRepository(session)
                sample_markets = market_repo.list_open(limit=5)

                if not sample_markets:
                    logger.warning("ohlcv_health_check_no_markets")
                    return

                markets_with_recent_data = 0
                total_recent_bars = 0

                for market in sample_markets:
                    recent_bars = ohlcv_repo.get_recent(
                        market_id=market.id,
                        since=since,
                        limit=10,
                    )
                    if recent_bars:
                        markets_with_recent_data += 1
                        total_recent_bars += len(recent_bars)

                if markets_with_recent_data == 0:
                    logger.warning(
                        "ohlcv_collection_stalled",
                        message="No OHLCV bars in last 15 minutes. "
                        "Check if start_realtime_collection.py is running.",
                    )
                else:
                    logger.info(
                        "ohlcv_collection_healthy",
                        markets_with_data=markets_with_recent_data,
                        total_markets_checked=len(sample_markets),
                        recent_bars=total_recent_bars,
                    )

        except Exception as e:
            logger.error("ohlcv_health_check_failed", error=str(e), exc_info=True)

    async def check_drawdown_protection_task(self) -> None:
        """Scheduled task for drawdown protection monitoring."""
        try:
            from polytrader.risk.polymarket.max_drawdown_protector import (
                MaximumDrawdownProtector,
            )

            drawdown_protector = MaximumDrawdownProtector(
                account_service=self.account_service,
                execution_service=self.execution_service,
                database=self.database,
                account_id="default",
                lifecycle_manager=self.position_lifecycle_manager,
            )

            # Check and protect
            drawdown_state = await asyncio.to_thread(
                drawdown_protector.check_and_protect
            )

            # Log if in warning or breach state
            if drawdown_state.status.value in ["warning", "breached", "cooldown"]:
                logger.warning(
                    "drawdown_protection_active",
                    status=drawdown_state.status.value,
                    current_drawdown=drawdown_state.current_drawdown,
                    threshold=drawdown_state.max_drawdown_threshold,
                )

                # Emit event
                await self.event_bus.publish(
                    EventType.ERROR,
                    {
                        "type": "drawdown_protection",
                        "status": drawdown_state.status.value,
                        "current_drawdown": drawdown_state.current_drawdown,
                        "threshold": drawdown_state.max_drawdown_threshold,
                    },
                    source="drawdown_protector",
                )

        except Exception as e:
            logger.error(
                "drawdown_protection_check_failed",
                error=str(e),
                exc_info=True,
            )

    async def check_tail_positions_task(self) -> None:
        """Scheduled task for tail position monitoring (Taleb-style optionality exits).

        Implements Taleb/Spitznagel's principle:
        - NO price-based exits (stop-loss defeats the purpose of tail positions)
        - Exit based on optionality exhaustion
        - Monitor portfolio-level theta bleed
        """
        if not self.tail_position_monitor:
            return

        try:
            logger.debug("tail_position_check_starting")

            # Get account equity for bleed calculations
            try:
                account = self.account_service.get_account("default")
                total_capital = float(account.equity)
            except Exception as e:
                logger.warning(
                    "failed_to_get_account_equity",
                    error=str(e),
                    using_default=True,
                )
                total_capital = 10000.0

            # Run the check
            status = await self.tail_position_monitor.check_tail_positions(
                total_capital=total_capital
            )

            # Log high-priority exit triggers
            for trigger in status.exit_triggers:
                if trigger.urgency == "HIGH":
                    logger.warning(
                        "tail_position_exit_recommended",
                        market_id=trigger.market_id,
                        exit_reason=trigger.exit_reason,
                        trigger_type=trigger.trigger_type,
                        optionality_theta_ratio=trigger.optionality_theta_ratio,
                        days_to_resolution=trigger.days_to_resolution,
                    )

            # Log bleed alerts
            if status.bleed_alert:
                logger.warning(
                    "tail_portfolio_bleed_alert",
                    daily_bleed_pct=f"{status.daily_bleed_pct:.4%}",
                    message=status.bleed_alert_message,
                    positions_affected=status.total_tail_positions,
                )

            logger.debug(
                "tail_position_check_completed",
                total_positions=status.total_tail_positions,
                positions_to_exit=status.positions_to_exit,
                daily_bleed_pct=f"{status.daily_bleed_pct:.4%}",
            )

        except Exception as e:
            logger.error("tail_position_check_failed", error=str(e), exc_info=True)

    async def compute_daily_ic_task(self) -> None:
        """Scheduled task for daily IC (Information Coefficient) computation.

        Measures signal quality per strategy by comparing predicted vs realized
        outcomes. Results feed into strategy weighting and recalibration.
        """
        if not self.ic_service:
            return

        try:
            logger.debug("ic_computation_daily_starting")

            results = await self.ic_service.compute_all_strategy_ic(
                lookback_days=90,
                min_samples=80,
            )

            logger.debug(
                "ic_computation_daily_completed",
                strategies_computed=results.get("strategies_computed", 0),
                strategies_skipped=results.get("strategies_skipped", 0),
                errors=results.get("errors", 0),
            )

        except Exception as e:
            logger.error("ic_computation_daily_failed", error=str(e), exc_info=True)
