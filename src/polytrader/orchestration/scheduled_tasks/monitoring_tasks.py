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
    from polytrader.orchestration.recalibration_orchestrator import RecalibrationOrchestrator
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
        recalibration_orchestrator: Optional["RecalibrationOrchestrator"] = None,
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
            recalibration_orchestrator: Optional recalibration orchestrator.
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
        self.recalibration_orchestrator = recalibration_orchestrator

        logger.info("monitoring_tasks_initialized")

    async def health_check_task(self) -> None:
        """Scheduled task for health checks."""
        health = await self.lifecycle.check_health()
        await self.event_bus.publish(
            EventType.HEALTH_CHECK,
            health,
            source="monitoring_tasks",
        )

        # Service memory snapshot for Railway constraint monitoring
        try:
            import resource
            import platform

            rusage = resource.getrusage(resource.RUSAGE_SELF)
            # macOS reports ru_maxrss in bytes, Linux in KB
            if platform.system() == "Darwin":
                memory_mb = rusage.ru_maxrss / (1024 * 1024)
            else:
                memory_mb = rusage.ru_maxrss / 1024
            logger.info("service_memory_snapshot", memory_mb=f"{memory_mb:.1f}")
        except Exception:
            pass  # resource module not available on all platforms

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
                    skipped=stats["skipped"],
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

            from polytrader.core.config import get_config
            config = get_config()

            drawdown_protector = MaximumDrawdownProtector(
                account_service=self.account_service,
                execution_service=self.execution_service,
                database=self.database,
                account_id="default",
                lifecycle_manager=self.position_lifecycle_manager,
                paper_trading=config.paper_trading,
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
            else:
                # Periodic drawdown snapshot during normal operation
                logger.info(
                    "drawdown_snapshot",
                    status=drawdown_state.status.value,
                    current_drawdown=f"{drawdown_state.current_drawdown:.4f}",
                    threshold=f"{drawdown_state.max_drawdown_threshold:.4f}",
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

    async def run_ic_check_task(self) -> None:
        """Scheduled task for hourly IC check (recalibration pipeline).

        Monitors factor IC performance and triggers weight adjustments
        when drift exceeds threshold.
        """
        if not self.recalibration_orchestrator:
            return

        try:
            logger.debug("recalibration_ic_check_starting")

            event = await self.recalibration_orchestrator.run_hourly_ic_check()

            if event.changes_made:
                logger.info(
                    "recalibration_ic_check_changes",
                    changes=event.changes_made,
                )

            # Publish event if significant drift detected
            if event.details.get("should_update_weights"):
                await self.event_bus.publish(
                    EventType.ANOMALY_DETECTED,
                    data={
                        "type": "ic_drift_detected",
                        "drift": event.details.get("ic_drift", {}),
                        "update_reason": event.details.get("update_reason"),
                    },
                    source="recalibration_orchestrator",
                )

            # Create persistent alert for degraded factors → Slack delivery
            alerts = event.details.get("alerts", {})
            degraded_factors = [
                f for f, status in alerts.items() if status == "DEGRADED"
            ]
            if degraded_factors:
                try:
                    from polytrader.observability.alerts import get_alert_manager

                    drift = event.details.get("ic_drift", {})
                    drift_summary = ", ".join(
                        f"{f}: {drift.get(f, 0) * 100:.1f}%"
                        for f in degraded_factors
                    )
                    alert_manager = get_alert_manager()
                    alert_manager.create_alert(
                        severity="warning",
                        title=f"Factor IC Degradation: {len(degraded_factors)} factor(s)",
                        message=(
                            f"30-day IC drift detected in: {drift_summary}. "
                            f"Reason: {event.details.get('update_reason', 'N/A')}"
                        ),
                        component="recalibration_orchestrator",
                        alert_rule="ic_drift_degradation",
                        metadata={
                            "degraded_factors": degraded_factors,
                            "drift": {f: drift.get(f) for f in degraded_factors},
                        },
                    )
                    logger.info(
                        "ic_degradation_alert_created",
                        degraded_factors=degraded_factors,
                    )
                except Exception as e:
                    logger.error("ic_degradation_alert_failed", error=str(e))

            logger.debug(
                "recalibration_ic_check_completed",
                success=event.success,
            )

        except Exception as e:
            logger.error("recalibration_ic_check_failed", error=str(e), exc_info=True)

    async def run_daily_recalibration_task(self) -> None:
        """Scheduled task for daily recalibration (weight optimization).

        Runs full IC analysis and optimizes factor weights.
        """
        if not self.recalibration_orchestrator:
            return

        try:
            logger.debug("recalibration_daily_starting")

            event = await self.recalibration_orchestrator.run_daily_recalibration()

            if event.changes_made:
                logger.info(
                    "recalibration_daily_changes",
                    changes=event.changes_made,
                )

                # Publish event for weight updates
                await self.event_bus.publish(
                    EventType.SIGNAL_GENERATED,
                    data={
                        "type": "factor_weights_updated",
                        "new_weights": event.details.get("optimized_weights", {}),
                        "recent_ics": event.details.get("recent_ics", {}),
                    },
                    source="recalibration_orchestrator",
                )

            logger.debug(
                "recalibration_daily_completed",
                success=event.success,
            )

        except Exception as e:
            logger.error("recalibration_daily_failed", error=str(e), exc_info=True)

    async def run_retirement_check_task(self) -> None:
        """Scheduled task for weekly factor retirement check.

        Retires factors with consistently low IC.
        """
        if not self.recalibration_orchestrator:
            return

        try:
            logger.debug("recalibration_retirement_check_starting")

            event = await self.recalibration_orchestrator.run_weekly_retirement_check()

            if event.changes_made:
                logger.warning(
                    "recalibration_factor_retirement",
                    changes=event.changes_made,
                )

                # Publish event for factor retirement
                await self.event_bus.publish(
                    EventType.ANOMALY_DETECTED,
                    data={
                        "type": "factor_retirement",
                        "retired_factors": event.details.get("retired_this_check", []),
                        "at_risk_factors": event.details.get("at_risk_factors", []),
                    },
                    source="recalibration_orchestrator",
                )

                # Create persistent alert for factor retirement → Slack delivery
                retired = event.details.get("retired_this_check", [])
                if retired:
                    try:
                        from polytrader.observability.alerts import get_alert_manager

                        at_risk = event.details.get("at_risk_factors", [])
                        at_risk_names = [
                            f.get("factor", f) if isinstance(f, dict) else str(f)
                            for f in at_risk
                        ]
                        alert_manager = get_alert_manager()
                        alert_manager.create_alert(
                            severity="critical",
                            title=f"Factor Auto-Retired: {', '.join(retired)}",
                            message=(
                                f"Factors retired due to consistently low IC: {retired}. "
                                f"At-risk factors: {at_risk_names or 'none'}"
                            ),
                            component="recalibration_orchestrator",
                            alert_rule="factor_retirement",
                            metadata={
                                "retired_factors": retired,
                                "at_risk_factors": at_risk,
                            },
                        )
                        logger.info(
                            "factor_retirement_alert_created",
                            retired_factors=retired,
                        )
                    except Exception as e:
                        logger.error("factor_retirement_alert_failed", error=str(e))

            logger.debug(
                "recalibration_retirement_check_completed",
                success=event.success,
            )

        except Exception as e:
            logger.error("recalibration_retirement_check_failed", error=str(e), exc_info=True)

    async def run_category_recalibration_task(self) -> None:
        """Scheduled task for category-specific recalibration.

        Runs IC analysis and weight optimization for each market category
        (crypto, politics, sports, etc.) separately.
        """
        if not self.recalibration_orchestrator:
            return

        try:
            logger.debug("recalibration_category_starting")

            results = await self.recalibration_orchestrator.run_all_category_recalibration()

            # Aggregate results
            categories_updated = []
            for category, event in results.items():
                if event.changes_made:
                    categories_updated.append(category)
                    logger.debug(
                        "category_weights_updated",
                        category=category,
                        changes=event.changes_made,
                    )

            if categories_updated:
                # Publish event for category weight updates
                await self.event_bus.publish(
                    EventType.SIGNAL_GENERATED,
                    data={
                        "type": "category_weights_updated",
                        "categories_updated": categories_updated,
                        "all_weights": self.recalibration_orchestrator.get_all_category_weights(),
                    },
                    source="recalibration_orchestrator",
                )

            logger.debug(
                "recalibration_category_completed",
                total_categories=len(results),
                categories_updated=len(categories_updated),
            )

        except Exception as e:
            logger.error("recalibration_category_failed", error=str(e), exc_info=True)

    async def log_execution_quality_task(self) -> None:
        """Scheduled task for hourly aggregated execution quality logging.

        Logs fill rate and slippage metrics from the last hour to structured logs,
        enabling monitoring via Railway log queries without new infrastructure.
        """
        try:
            from datetime import datetime, timedelta, timezone

            from polytrader.execution.polymarket.execution_quality import (
                get_execution_quality_tracker,
            )
            from polytrader.execution.polymarket.slippage_tracker import (
                get_slippage_tracker,
            )

            since = datetime.now(timezone.utc) - timedelta(hours=1)

            # Fill rate metrics
            eq_tracker = get_execution_quality_tracker()
            eq_metrics = eq_tracker.calculate_metrics(since=since)
            if eq_metrics.total_orders > 0:
                logger.info(
                    "execution_quality_hourly",
                    total_orders=eq_metrics.total_orders,
                    fill_rate=f"{eq_metrics.fill_rate:.3f}",
                    full_fill_rate=f"{eq_metrics.full_fill_rate:.3f}",
                    rejection_rate=f"{eq_metrics.rejection_rate:.3f}",
                    avg_time_to_fill_ms=f"{eq_metrics.average_time_to_fill_ms:.1f}",
                    p95_time_to_fill_ms=f"{eq_metrics.p95_time_to_fill_ms:.1f}",
                )

            # Slippage metrics
            slip_tracker = get_slippage_tracker()
            slip_metrics = slip_tracker.calculate_metrics(since=since)
            if slip_metrics.total_trades > 0:
                logger.info(
                    "slippage_hourly",
                    total_trades=slip_metrics.total_trades,
                    avg_slippage_bps=f"{slip_metrics.average_slippage_bps:.2f}",
                    p95_slippage_bps=f"{slip_metrics.p95_slippage_bps:.2f}",
                    positive_count=slip_metrics.positive_slippage_count,
                    negative_count=slip_metrics.negative_slippage_count,
                )

        except Exception as e:
            logger.error("execution_quality_log_failed", error=str(e), exc_info=True)
