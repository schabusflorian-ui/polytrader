"""
Reconciliation tasks for order, account, and position consistency.

This module contains scheduled tasks for reconciliation:
- Order reconciliation (pending orders with broker)
- Account reconciliation (balance check)
- Position reconciliation (internal vs broker positions - CRITICAL)
- Resolution monitoring
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Optional, TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, MarketRepository
from polytrader.orchestration.events import EventBus, EventType

if TYPE_CHECKING:
    from polytrader.execution.polymarket.resolution_monitor import ResolutionMonitor
    from polytrader.signals.polymarket.trade_planner import TradePlanner

logger = get_logger(__name__)


class ReconciliationTasks:
    """Scheduled tasks for system reconciliation.

    Contains tasks for:
    - Resolution monitoring
    - Order reconciliation
    - Position synchronization
    - Account reconciliation
    - Position valuation
    - Consolidated reconciliation (CRITICAL - triggers kill switch)
    """

    def __init__(
        self,
        database: Database,
        event_bus: EventBus,
        account_service: Any,
        settings: Any,
        trade_planner: Optional["TradePlanner"] = None,
    ) -> None:
        """Initialize reconciliation tasks.

        Args:
            database: Database instance.
            event_bus: Event bus for publishing events.
            account_service: Account service for equity.
            settings: Application settings.
            trade_planner: Optional trade planner for Kelly engine.
        """
        self.database = database
        self.event_bus = event_bus
        self.account_service = account_service
        self.settings = settings
        self.trade_planner = trade_planner

        # Resolution monitor (initialized lazily)
        self.resolution_monitor: Optional["ResolutionMonitor"] = None

        logger.info("reconciliation_tasks_initialized")

    async def monitor_resolutions(self) -> None:
        """Monitor market resolutions."""
        logger.debug("resolution_monitoring_started")

        try:
            # Initialize resolution monitor if not already initialized
            if self.resolution_monitor is None:
                from polytrader.execution.polymarket.resolution_monitor import (
                    ResolutionMonitor,
                )

                # Get kelly_engine from trade_planner if available
                kelly_engine = None
                if (
                    self.trade_planner
                    and hasattr(self.trade_planner, "kelly_engine")
                ):
                    kelly_engine = self.trade_planner.kelly_engine

                self.resolution_monitor = ResolutionMonitor(
                    database=self.database,
                    kelly_engine=kelly_engine,
                )
                logger.info("resolution_monitor_initialized")

            # Get markets that are pending resolution
            pending_market_ids = (
                await asyncio.to_thread(
                    self.resolution_monitor.get_pending_resolutions
                )
                if self.resolution_monitor
                else []
            )

            # Also check some open markets (in case status changed)
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                open_markets = market_repo.list_open(limit=50)
                open_market_ids = [m.id for m in open_markets]

            # Combine and deduplicate
            market_ids = list(set(pending_market_ids + open_market_ids))

            if market_ids:
                # Run in thread since it's sync
                resolved_count = await asyncio.to_thread(
                    (
                        self.resolution_monitor.monitor_resolutions
                        if self.resolution_monitor
                        else lambda x: 0
                    ),
                    market_ids=market_ids,
                )

                if resolved_count > 0:
                    logger.info("markets_resolved", count=resolved_count)
                    await self.event_bus.publish(
                        EventType.MARKET_RESOLVED,
                        {
                            "count": resolved_count,
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                        },
                        source="reconciliation_tasks",
                    )

            logger.debug("resolution_monitoring_completed", checked=len(market_ids))

        except asyncio.CancelledError:
            logger.warning(
                "resolution_monitoring_cancelled",
                message="Task cancelled mid-operation - unsettled markets will be retried",
            )
            raise
        except Exception as e:
            logger.error("resolution_monitoring_failed", error=str(e), exc_info=True)
            await self.event_bus.publish(
                EventType.ERROR,
                {"error": str(e), "source": "resolution_monitoring"},
                source="reconciliation_tasks",
            )

    async def monitor_resolutions_task(self) -> None:
        """Scheduled task for resolution monitoring with timeout protection."""
        timeout_seconds = 300  # 5 minute timeout
        try:
            await asyncio.wait_for(
                self.monitor_resolutions(),
                timeout=timeout_seconds,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "resolution_monitoring_timeout",
                timeout_seconds=timeout_seconds,
                message="Task timed out - will retry next scheduled run",
            )
        except asyncio.CancelledError:
            logger.info("resolution_monitoring_cancelled_gracefully")
            raise

    async def reconcile_orders_task(self) -> None:
        """Scheduled task for order reconciliation."""
        try:
            from polytrader.execution.polymarket.order_reconciliation import (
                OrderReconciliationService,
            )

            service = OrderReconciliationService(database=self.database)
            reconciled = await asyncio.to_thread(service.reconcile_pending_orders)

            if reconciled > 0:
                logger.info("orders_reconciled", count=reconciled)

        except Exception as e:
            logger.error("order_reconciliation_failed", error=str(e), exc_info=True)

    async def refresh_equity_task(self) -> None:
        """Scheduled task for refreshing account equity."""
        try:
            equity = await asyncio.to_thread(
                self.account_service.calculate_equity,
                "default",
            )

            await asyncio.to_thread(
                self.account_service.update_equity,
                "default",
                equity,
                reason="Periodic equity refresh",
            )

            logger.debug("equity_refreshed", equity=str(equity))

        except Exception as e:
            logger.error("equity_refresh_failed", error=str(e), exc_info=True)

    async def sync_positions_task(self) -> None:
        """Scheduled task for position synchronization with broker."""
        try:
            # Skip position sync in paper trading mode without broker credentials
            if self.settings.paper_trading:
                polymarket_username = getattr(
                    self.settings, "polymarket_username", None
                )
                if not polymarket_username:
                    logger.debug(
                        "position_sync_skipped_paper_mode",
                        reason="no_polymarket_username",
                    )
                    return

            from polytrader.execution.polymarket.position_sync import (
                PositionSyncService,
            )

            service = PositionSyncService(database=self.database)
            stats = await asyncio.to_thread(service.sync_positions_from_broker)

            if stats.get("synced", 0) > 0:
                logger.info("positions_synced", **stats)
                # Refresh equity after sync
                await self.refresh_equity_task()

        except Exception as e:
            logger.error("position_sync_failed", error=str(e), exc_info=True)

    async def reconcile_account_task(self) -> None:
        """Scheduled task for account reconciliation."""
        try:
            from polytrader.core.account_reconciliation import (
                AccountReconciliationService,
            )

            service = AccountReconciliationService(database=self.database)
            report = await asyncio.to_thread(service.reconcile_account, "default")

            if not report.is_balanced:
                logger.warning(
                    "account_reconciliation_discrepancy",
                    account_id=report.account_id,
                    balance_discrepancy=str(report.balance_discrepancy),
                    equity_discrepancy=str(report.equity_discrepancy),
                )
            else:
                logger.info(
                    "account_reconciliation_passed",
                    account_id=report.account_id,
                )

        except Exception as e:
            logger.error("account_reconciliation_failed", error=str(e), exc_info=True)

    async def position_valuation_task(self) -> None:
        """CONSOLIDATED: Position prices + equity refresh (runs every 2 minutes).

        Combines:
        - Position price updates
        - Equity refresh
        """
        try:
            # Step 1: Update position prices
            from polytrader.execution.polymarket.position_price_update import (
                PositionPriceUpdateService,
            )

            price_service = PositionPriceUpdateService(database=self.database)
            updated = await asyncio.to_thread(price_service.update_all_positions)

            # Step 2: Refresh equity (always run after price updates)
            equity = await asyncio.to_thread(
                self.account_service.calculate_equity,
                "default",
            )
            await asyncio.to_thread(
                self.account_service.update_equity,
                "default",
                equity,
                reason="Periodic position valuation",
            )

            logger.debug(
                "position_valuation_complete",
                positions_updated=updated,
                equity=str(equity),
            )

        except Exception as e:
            logger.error("position_valuation_failed", error=str(e), exc_info=True)

    async def reconciliation_task(self) -> None:
        """CONSOLIDATED: Order + account + position reconciliation (runs every 5 minutes).

        Combines:
        - Order reconciliation (pending orders with broker)
        - Account reconciliation (balance check)
        - Position reconciliation (internal vs broker positions - CRITICAL)

        Position reconciliation triggers kill switch on critical mismatch.
        """
        try:
            # Step 1: Reconcile pending orders
            from polytrader.execution.polymarket.order_reconciliation import (
                OrderReconciliationService,
            )

            order_service = OrderReconciliationService(database=self.database)
            reconciled = await asyncio.to_thread(
                order_service.reconcile_pending_orders
            )

            # Step 2: Full account reconciliation
            from polytrader.core.account_reconciliation import (
                AccountReconciliationService,
            )

            account_service = AccountReconciliationService(database=self.database)
            account_report = await asyncio.to_thread(
                account_service.reconcile_account,
                "default",
            )

            # Step 3: CRITICAL - Position reconciliation with broker
            from polytrader.execution.reconciliation_service import (
                KillSwitchTrigger,
                get_kill_switch,
                get_reconciliation_service,
            )

            skip_broker_reconciliation = False
            if self.settings.paper_trading:
                polymarket_username = getattr(
                    self.settings, "polymarket_username", None
                )
                if not polymarket_username:
                    skip_broker_reconciliation = True
                    logger.info(
                        "broker_reconciliation_limited_paper_mode",
                        reason="no_polymarket_username",
                        message="Running internal reconciliation only",
                    )

            position_service = get_reconciliation_service()

            if skip_broker_reconciliation:
                logger.info(
                    "reconciliation_completed_paper_mode",
                    orders_reconciled=reconciled,
                    account_balanced=account_report.is_balanced,
                    broker_check="skipped",
                )
                return

            position_report = position_service.reconcile_positions()

            if position_report.has_critical_mismatch:
                logger.critical(
                    "position_mismatch_detected",
                    total_positions=position_report.total_positions,
                    mismatch_count=position_report.mismatch_count,
                    mismatches=[
                        {
                            "market_id": m.market_id[:16],
                            "difference_pct": f"{m.difference_pct:.2f}%",
                        }
                        for m in position_report.mismatches[:5]
                    ],
                )

                # Trigger kill switch immediately - CRITICAL safety mechanism
                kill_switch = get_kill_switch()
                mismatch_details = ", ".join(
                    [
                        f"{m.market_id[:8]}... ({m.difference_pct:.2f}%)"
                        for m in position_report.mismatches[:3]
                    ]
                )
                kill_switch.activate(
                    reason=f"Position mismatch detected: {position_report.mismatch_count} positions differ. Details: {mismatch_details}",
                    triggered_by=KillSwitchTrigger.RECONCILIATION,
                )

                # Emit event for alerting
                await self.event_bus.publish(
                    EventType.ERROR,
                    {
                        "type": "position_mismatch",
                        "severity": "CRITICAL",
                        "mismatch_count": position_report.mismatch_count,
                        "total_positions": position_report.total_positions,
                        "action": "kill_switch_activated",
                    },
                    source="reconciliation_service",
                )

            # Log results
            if (
                reconciled > 0
                or not account_report.is_balanced
                or position_report.total_positions > 0
            ):
                logger.info(
                    "reconciliation_complete",
                    orders_reconciled=reconciled,
                    account_balanced=account_report.is_balanced,
                    positions_checked=position_report.total_positions,
                    positions_matched=(
                        position_report.total_positions
                        - position_report.mismatch_count
                    ),
                    balance_discrepancy=(
                        str(account_report.balance_discrepancy)
                        if not account_report.is_balanced
                        else None
                    ),
                )

            if not account_report.is_balanced:
                logger.warning(
                    "account_reconciliation_discrepancy",
                    account_id=account_report.account_id,
                    balance_discrepancy=str(account_report.balance_discrepancy),
                    equity_discrepancy=str(account_report.equity_discrepancy),
                )

        except Exception as e:
            logger.error("reconciliation_failed", error=str(e), exc_info=True)
