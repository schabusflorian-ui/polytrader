"""
Real-time Risk Dashboard with WebSocket support.

Provides real-time risk metrics updates via WebSocket.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from polytrader.execution.polymarket.execution_service import PolymarketExecutionService

from polytrader.data.storage import Database
from polytrader.core.logging import get_logger
from polytrader.orchestration.events import EventBus, EventType
from polytrader.risk.polymarket.performance_attribution import PerformanceAttributor
from polytrader.risk.polymarket.risk_budgeting import RiskBudgetManager
from polytrader.risk.polymarket.risk_monitor import RiskMonitor

logger = get_logger(__name__)


@dataclass
class DashboardMetrics:
    """Real-time dashboard metrics."""

    timestamp: datetime
    """Metrics timestamp."""

    portfolio_exposure: Decimal
    """Total portfolio exposure."""

    portfolio_pnl: Decimal
    """Total portfolio P&L."""

    current_drawdown: float
    """Current drawdown."""

    sharpe_ratio: float
    """Portfolio Sharpe ratio."""

    num_positions: int
    """Number of open positions."""

    num_violations: int
    """Number of active risk violations."""

    top_positions: list[dict]
    """Top positions by exposure."""

    strategy_metrics: dict[str, dict]
    """Metrics by strategy."""

    risk_utilization: float
    """Overall risk budget utilization."""


class RiskDashboard:
    """Real-time risk dashboard with WebSocket updates.

    Aggregates risk metrics and publishes updates via event bus.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        event_bus: Optional[EventBus] = None,
        risk_monitor: Optional[RiskMonitor] = None,
        performance_attributor: Optional[PerformanceAttributor] = None,
        risk_budget_manager: Optional[RiskBudgetManager] = None,
        update_interval: float = 5.0,  # Update every 5 seconds
        execution_service: Optional["PolymarketExecutionService"] = None,
    ):
        """Initialize risk dashboard.

        Args:
            database: Database instance.
            event_bus: Event bus for publishing updates.
            risk_monitor: Risk monitor instance.
            performance_attributor: Performance attributor instance.
            risk_budget_manager: Risk budget manager instance.
            update_interval: Update interval in seconds.
            execution_service: Execution service for drawdown protection.
        """
        self.database = database or Database()
        self.event_bus = event_bus or EventBus()
        self.risk_monitor = risk_monitor or RiskMonitor(
            database=self.database,
            execution_service=execution_service,
        )
        self.performance_attributor = performance_attributor or PerformanceAttributor(database=self.database)
        self.risk_budget_manager = risk_budget_manager or RiskBudgetManager(database=self.database)
        self.update_interval = update_interval
        self._running = False
        self._task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """Start the dashboard update loop."""
        if self._running:
            logger.warning("dashboard_already_running")
            return

        self._running = True
        self._task = asyncio.create_task(self._update_loop())
        logger.info("dashboard_started", update_interval=self.update_interval)

    async def stop(self) -> None:
        """Stop the dashboard update loop."""
        if not self._running:
            return

        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

        logger.info("dashboard_stopped")

    async def _update_loop(self) -> None:
        """Background loop for updating dashboard metrics."""
        while self._running:
            try:
                metrics = await self.get_current_metrics()
                await self._publish_metrics(metrics)
                await asyncio.sleep(self.update_interval)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("dashboard_update_failed", error=str(e), exc_info=True)
                await asyncio.sleep(self.update_interval)

    async def get_current_metrics(self) -> DashboardMetrics:
        """Get current dashboard metrics.

        Returns:
            DashboardMetrics with current values.
        """
        from polytrader.core.account_service import AccountService

        account_service = AccountService(database=self.database)

        # Get portfolio metrics
        portfolio_perf = await asyncio.to_thread(
            self.performance_attributor.calculate_portfolio_performance
        )

        # Get current positions
        positions = await asyncio.to_thread(
            account_service.get_all_positions,
            "default",
        )

        # Calculate portfolio exposure
        portfolio_exposure = sum((p.quantity * p.current_price for p in positions if p.current_price), Decimal("0"))

        # Get risk violations
        violations = await asyncio.to_thread(
            self.risk_monitor.get_recent_violations,
            hours=24,
        )
        active_violations = [v for v in violations if isinstance(v, dict)]  # All violations are dicts

        # Get top positions
        sorted_positions = sorted(
            positions,
            key=lambda p: abs(p.quantity * p.current_price) if p.current_price else 0,
            reverse=True,
        )
        top_positions = [
            {
                "market_id": p.market_id,
                "exposure": float(p.quantity * p.current_price) if p.current_price else 0.0,
                "pnl": float((p.current_price - p.entry_price) * p.quantity) if p.current_price and p.entry_price else 0.0,
            }
            for p in sorted_positions[:5]
        ]

        # Get strategy metrics
        strategy_ids = list(set(p.strategy_id for p in positions if hasattr(p, "strategy_id") and p.strategy_id))
        strategy_metrics = {}
        for strategy_id in strategy_ids:
            try:
                attribution = await asyncio.to_thread(
                    self.performance_attributor.calculate_strategy_performance,
                    strategy_id,
                )
                strategy_metrics[strategy_id] = {
                    "pnl": float(attribution.metrics.total_pnl),
                    "sharpe": attribution.metrics.sharpe_ratio,
                    "num_trades": attribution.metrics.num_trades,
                }
            except Exception as e:
                logger.warning("failed_to_get_strategy_metrics", strategy_id=strategy_id, error=str(e))

        # Calculate risk utilization
        if self.risk_budget_manager.current_allocation:
            allocation = await asyncio.to_thread(
                self.risk_budget_manager.update_utilization,
                self.risk_budget_manager.current_allocation,
            )
            utilizations = [b.utilization_pct for b in allocation.strategy_budgets.values()]
            risk_utilization = sum(utilizations) / len(utilizations) if utilizations else 0.0
        else:
            risk_utilization = 0.0

        return DashboardMetrics(
            timestamp=datetime.utcnow(),
            portfolio_exposure=portfolio_exposure,
            portfolio_pnl=portfolio_perf.total_pnl,
            current_drawdown=portfolio_perf.max_drawdown,
            sharpe_ratio=portfolio_perf.sharpe_ratio,
            num_positions=len(positions),
            num_violations=len(active_violations),
            top_positions=top_positions,
            strategy_metrics=strategy_metrics,
            risk_utilization=risk_utilization,
        )

    async def _publish_metrics(self, metrics: DashboardMetrics) -> None:
        """Publish metrics to event bus.

        Args:
            metrics: Dashboard metrics to publish.
        """
        # Convert to dict for JSON serialization
        metrics_dict = {
            "timestamp": metrics.timestamp.isoformat(),
            "portfolio_exposure": float(metrics.portfolio_exposure),
            "portfolio_pnl": float(metrics.portfolio_pnl),
            "current_drawdown": metrics.current_drawdown,
            "sharpe_ratio": metrics.sharpe_ratio,
            "num_positions": metrics.num_positions,
            "num_violations": metrics.num_violations,
            "top_positions": metrics.top_positions,
            "strategy_metrics": metrics.strategy_metrics,
            "risk_utilization": metrics.risk_utilization,
        }

        await self.event_bus.publish(
            EventType.RISK_ALERT,  # Using RISK_ALERT for now, could add RISK_DASHBOARD event type
            {
                "type": "dashboard_update",
                "metrics": metrics_dict,
            },
            source="risk_dashboard",
        )

        logger.debug(
            "dashboard_metrics_published",
            exposure=str(metrics.portfolio_exposure),
            pnl=str(metrics.portfolio_pnl),
            num_positions=metrics.num_positions,
        )
