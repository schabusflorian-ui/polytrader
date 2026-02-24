"""Latency budget monitoring service.

Monitors latency budgets for critical trading paths and logs violations.
Runs in background to continuously check P95/P99 latency against defined targets.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from polytrader.core.latency_tracker import get_e2e_latency_tracker, get_latency_tracker
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# Latency budget targets (ms)
LATENCY_BUDGETS = {
    # E2E path budgets
    "arbitrage_p95": 500,  # WebSocket → order fill
    "batch_signal_p95": 2000,  # Signal generation → execution
    # Component budgets
    "db_query_p95": 50,  # Hot path database queries
    "risk_validation_p95": 50,  # Risk manager validation
    "signal_generation_p95": 100,  # Signal generation component
    # Jitter targets
    "jitter_max": 100,  # Maximum acceptable jitter
}


class LatencyBudgetMonitor:
    """Monitors latency budgets and logs violations.

    Periodically checks latency statistics from LatencyTracker and E2ELatencyTracker
    against defined budget targets. Logs warnings when budgets are exceeded.

    Used in production to detect latency regressions and performance degradation.
    """

    def __init__(self, check_interval_seconds: float = 60.0):
        """Initialize latency budget monitor.

        Args:
            check_interval_seconds: How often to check budgets (default: 60s).
        """
        self.check_interval_seconds = check_interval_seconds
        self.latency_tracker = get_latency_tracker()
        self.e2e_tracker = get_e2e_latency_tracker()
        self.running = False
        self._task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """Start monitoring loop in background."""
        if self.running:
            logger.warning("latency_budget_monitor_already_running")
            return

        self.running = True
        self._task = asyncio.create_task(self._monitor_loop())
        logger.info(
            "latency_budget_monitor_started",
            check_interval_seconds=self.check_interval_seconds,
        )

    async def stop(self) -> None:
        """Stop monitoring loop."""
        if not self.running:
            return

        self.running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

        logger.info("latency_budget_monitor_stopped")

    async def _monitor_loop(self) -> None:
        """Main monitoring loop."""
        while self.running:
            try:
                await asyncio.sleep(self.check_interval_seconds)
                self._check_budgets()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(
                    "latency_budget_monitor_error",
                    error=str(e),
                    exc_info=True,
                )

    def _check_budgets(self) -> None:
        """Check all latency budgets and log violations."""
        # Check E2E path budgets
        self._check_e2e_path_budget("arbitrage", "arbitrage_p95")
        self._check_e2e_path_budget("batch_signal", "batch_signal_p95")

        # Check component budgets
        self._check_component_budget("risk_validation", "risk_validation_p95")
        self._check_component_budget("signal_generation", "signal_generation_p95")

        # Check database query budgets
        db_operations = [
            "db_orderbook_get_latest",
            "db_position_get",
            "db_position_get_all_open",
            "db_ohlcv_get_recent",
            "db_market_exposure_query",
            "db_category_exposure_query",
        ]
        for operation in db_operations:
            self._check_component_budget(operation, "db_query_p95", component=operation)

        # Check jitter budgets
        self._check_jitter("arbitrage")
        self._check_jitter("batch_signal")
        self._check_jitter("risk_validation")

    def _check_e2e_path_budget(self, path: str, budget_key: str) -> None:
        """Check E2E path latency against budget.

        Args:
            path: E2E path name (e.g., "arbitrage", "batch_signal").
            budget_key: Budget key in LATENCY_BUDGETS dict.
        """
        stats = self.e2e_tracker.get_path_statistics(path)

        if stats["count"] == 0:
            # No data yet, skip check
            return

        budget_ms = LATENCY_BUDGETS[budget_key]
        actual_p95 = stats["p95"]

        if actual_p95 > budget_ms:
            violation_pct = ((actual_p95 / budget_ms) - 1) * 100
            logger.warning(
                "latency_budget_exceeded",
                path=path,
                metric="p95",
                actual_ms=round(actual_p95, 2),
                budget_ms=budget_ms,
                violation_pct=round(violation_pct, 1),
                count=stats["count"],
                mean_ms=round(stats["mean"], 2),
                p99_ms=round(stats["p99"], 2),
            )

    def _check_component_budget(
        self,
        operation: str,
        budget_key: str,
        component: Optional[str] = None,
    ) -> None:
        """Check component-level latency against budget.

        Args:
            operation: Operation name for statistics lookup.
            budget_key: Budget key in LATENCY_BUDGETS dict.
            component: Optional component filter for statistics.
        """
        stats = self.latency_tracker.get_statistics(operation, component=component)

        if stats["count"] == 0:
            # No data yet, skip check
            return

        budget_ms = LATENCY_BUDGETS[budget_key]
        actual_p95 = stats["p95"]

        if actual_p95 > budget_ms:
            violation_pct = ((actual_p95 / budget_ms) - 1) * 100
            logger.warning(
                "latency_budget_exceeded",
                operation=operation,
                component=component,
                metric="p95",
                actual_ms=round(actual_p95, 2),
                budget_ms=budget_ms,
                violation_pct=round(violation_pct, 1),
                count=stats["count"],
                mean_ms=round(stats["mean"], 2),
            )

    def _check_jitter(self, operation_or_path: str) -> None:
        """Check jitter (latency variance) against budget.

        Args:
            operation_or_path: Operation or path name for statistics lookup.
        """
        # Try E2E path first
        stats = self.e2e_tracker.get_path_statistics(operation_or_path)

        # Fallback to component-level stats
        if stats["count"] == 0:
            stats = self.latency_tracker.get_statistics(operation_or_path)

        if stats["count"] == 0:
            # No data yet, skip check
            return

        budget_ms = LATENCY_BUDGETS["jitter_max"]
        actual_jitter = stats["jitter"]

        if actual_jitter > budget_ms:
            violation_pct = ((actual_jitter / budget_ms) - 1) * 100
            logger.warning(
                "jitter_budget_exceeded",
                operation=operation_or_path,
                actual_jitter_ms=round(actual_jitter, 2),
                budget_ms=budget_ms,
                violation_pct=round(violation_pct, 1),
                count=stats["count"],
                p95_ms=round(stats["p95"], 2),
            )

    def get_current_status(self) -> dict:
        """Get current latency budget status.

        Returns:
            Dictionary with current latency metrics and budget compliance.
        """
        return {
            "arbitrage_path": {
                "statistics": self.e2e_tracker.get_path_statistics("arbitrage"),
                "budget_p95": LATENCY_BUDGETS["arbitrage_p95"],
                "within_budget": self._is_within_budget("arbitrage", "arbitrage_p95"),
            },
            "batch_signal_path": {
                "statistics": self.e2e_tracker.get_path_statistics("batch_signal"),
                "budget_p95": LATENCY_BUDGETS["batch_signal_p95"],
                "within_budget": self._is_within_budget("batch_signal", "batch_signal_p95"),
            },
            "risk_validation": {
                "statistics": self.latency_tracker.get_statistics("risk_validation"),
                "budget_p95": LATENCY_BUDGETS["risk_validation_p95"],
                "within_budget": self._is_component_within_budget(
                    "risk_validation", "risk_validation_p95"
                ),
            },
            "database_queries": {
                "orderbook_get_latest": self.latency_tracker.get_statistics(
                    component="db_orderbook_get_latest"
                ),
                "position_get": self.latency_tracker.get_statistics(
                    component="db_position_get"
                ),
                "budget_p95": LATENCY_BUDGETS["db_query_p95"],
            },
        }

    def _is_within_budget(self, path: str, budget_key: str) -> bool:
        """Check if E2E path is within budget.

        Args:
            path: E2E path name.
            budget_key: Budget key in LATENCY_BUDGETS dict.

        Returns:
            True if within budget, False otherwise.
        """
        stats = self.e2e_tracker.get_path_statistics(path)
        if stats["count"] == 0:
            return True  # No data yet, assume compliant

        return stats["p95"] <= LATENCY_BUDGETS[budget_key]

    def _is_component_within_budget(
        self, operation: str, budget_key: str, component: Optional[str] = None
    ) -> bool:
        """Check if component operation is within budget.

        Args:
            operation: Operation name.
            budget_key: Budget key in LATENCY_BUDGETS dict.
            component: Optional component filter.

        Returns:
            True if within budget, False otherwise.
        """
        stats = self.latency_tracker.get_statistics(operation, component=component)
        if stats["count"] == 0:
            return True  # No data yet, assume compliant

        return stats["p95"] <= LATENCY_BUDGETS[budget_key]
