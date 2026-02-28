"""
Critical path monitoring for production reliability.

Monitors key system paths that must work for trading to function:
- Polymarket API health (latency, error rates, rate limits)
- Signal generation pipeline (success rate, latency)
- Order execution (fill rate, slippage)
- Position synchronization (accuracy, staleness)

Features:
- Real-time health checks
- Automatic alert generation
- Metrics aggregation
- Trend detection (degradation alerts)
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from polytrader.data.storage import Database
    from polytrader.observability.alerts import AlertManager

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class HealthMetrics:
    """Health metrics for a critical path component."""

    component: str
    """Component name."""

    success_count: int = 0
    """Number of successful operations."""

    failure_count: int = 0
    """Number of failed operations."""

    latencies: deque = field(default_factory=lambda: deque(maxlen=100))
    """Recent latencies (milliseconds)."""

    last_success: Optional[datetime] = None
    """Last successful operation timestamp."""

    last_failure: Optional[datetime] = None
    """Last failed operation timestamp."""

    error_messages: deque = field(default_factory=lambda: deque(maxlen=10))
    """Recent error messages."""

    @property
    def total_operations(self) -> int:
        """Total operations (success + failure)."""
        return self.success_count + self.failure_count

    @property
    def success_rate(self) -> float:
        """Success rate (0.0 to 1.0)."""
        if self.total_operations == 0:
            return 1.0
        return self.success_count / self.total_operations

    @property
    def error_rate(self) -> float:
        """Error rate (0.0 to 1.0)."""
        return 1.0 - self.success_rate

    @property
    def avg_latency_ms(self) -> float:
        """Average latency in milliseconds."""
        if not self.latencies:
            return 0.0
        return sum(self.latencies) / len(self.latencies)

    @property
    def p95_latency_ms(self) -> float:
        """95th percentile latency in milliseconds."""
        if not self.latencies:
            return 0.0
        sorted_latencies = sorted(self.latencies)
        idx = int(len(sorted_latencies) * 0.95)
        return sorted_latencies[idx] if idx < len(sorted_latencies) else sorted_latencies[-1]

    @property
    def time_since_last_success(self) -> Optional[float]:
        """Seconds since last successful operation."""
        if self.last_success is None:
            return None
        return (datetime.now(timezone.utc) - self.last_success).total_seconds()


@dataclass
class CriticalPathConfig:
    """Configuration for critical path monitoring."""

    # API Health thresholds
    api_success_rate_threshold: float = 0.95  # Alert if < 95%
    api_latency_threshold_ms: float = 1000.0  # Alert if p95 > 1s
    api_max_consecutive_failures: int = 5  # Alert after 5 consecutive failures

    # Signal generation thresholds
    signal_success_rate_threshold: float = 0.90  # Alert if < 90%
    signal_latency_threshold_ms: float = 5000.0  # Alert if p95 > 5s
    signal_staleness_threshold_seconds: float = 300.0  # Alert if no signals for 5 min

    # Order execution thresholds
    execution_success_rate_threshold: float = 0.95  # Alert if < 95%
    execution_latency_threshold_ms: float = 2000.0  # Alert if p95 > 2s
    execution_slippage_threshold: float = 0.05  # Alert if slippage > 5%

    # Position sync thresholds
    sync_success_rate_threshold: float = 0.99  # Alert if < 99%
    sync_staleness_threshold_seconds: float = 600.0  # Alert if no sync for 10 min
    sync_discrepancy_threshold_usd: float = 100.0  # Alert if discrepancy > $100

    # Monitoring intervals
    check_interval_seconds: float = 60.0  # Check health every minute
    metrics_window_seconds: float = 300.0  # Rolling 5-minute window


class CriticalPathMonitor:
    """Monitor critical system paths for production reliability."""

    def __init__(
        self,
        database: "Database",
        alert_manager: Optional["AlertManager"] = None,
        config: Optional[CriticalPathConfig] = None,
    ):
        """Initialize critical path monitor.

        Args:
            database: Database instance.
            alert_manager: Alert manager for generating alerts.
            config: Monitoring configuration.
        """
        self.database = database
        self.alert_manager = alert_manager
        self.config = config or CriticalPathConfig()

        # Component metrics
        self._metrics: dict[str, HealthMetrics] = {
            "polymarket_api": HealthMetrics(component="polymarket_api"),
            "signal_generation": HealthMetrics(component="signal_generation"),
            "order_execution": HealthMetrics(component="order_execution"),
            "position_sync": HealthMetrics(component="position_sync"),
        }

        # Monitoring state
        self._running = False
        self._monitor_task: Optional[asyncio.Task] = None

        # Alert state (prevent duplicate alerts)
        self._active_alerts: set[str] = set()

        logger.info(
            "critical_path_monitor_initialized",
            components=list(self._metrics.keys()),
            check_interval=self.config.check_interval_seconds,
        )

    async def start(self) -> None:
        """Start critical path monitoring."""
        if self._running:
            logger.warning("critical_path_monitor_already_running")
            return

        self._running = True
        self._monitor_task = asyncio.create_task(self._monitoring_loop())

        logger.info("critical_path_monitor_started")

    async def stop(self) -> None:
        """Stop critical path monitoring."""
        if not self._running:
            return

        self._running = False

        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass

        logger.info("critical_path_monitor_stopped")

    async def _monitoring_loop(self) -> None:
        """Main monitoring loop."""
        while self._running:
            try:
                await self._check_all_paths()
                await asyncio.sleep(self.config.check_interval_seconds)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(
                    "monitoring_loop_error",
                    error=str(e),
                    exc_info=True,
                )
                await asyncio.sleep(self.config.check_interval_seconds)

    async def _check_all_paths(self) -> None:
        """Check health of all critical paths."""
        # Check API health
        await self._check_api_health()

        # Check signal generation
        await self._check_signal_generation()

        # Check order execution
        await self._check_order_execution()

        # Check position sync
        await self._check_position_sync()

    async def _check_api_health(self) -> None:
        """Check Polymarket API health."""
        metrics = self._metrics["polymarket_api"]

        # Check success rate
        if metrics.total_operations > 10 and metrics.success_rate < self.config.api_success_rate_threshold:
            await self._generate_alert(
                component="polymarket_api",
                severity="critical",
                title="Polymarket API Error Rate High",
                message=f"API success rate: {metrics.success_rate:.1%} (threshold: {self.config.api_success_rate_threshold:.1%}). "
                f"Recent errors: {list(metrics.error_messages)}",
            )
        else:
            self._clear_alert("polymarket_api_error_rate")

        # Check latency
        if metrics.p95_latency_ms > self.config.api_latency_threshold_ms:
            await self._generate_alert(
                component="polymarket_api",
                severity="warning",
                title="Polymarket API Latency High",
                message=f"API p95 latency: {metrics.p95_latency_ms:.0f}ms (threshold: {self.config.api_latency_threshold_ms:.0f}ms)",
            )
        else:
            self._clear_alert("polymarket_api_latency")

        # Check staleness
        time_since_success = metrics.time_since_last_success
        if time_since_success and time_since_success > 600:  # 10 minutes
            await self._generate_alert(
                component="polymarket_api",
                severity="critical",
                title="Polymarket API No Recent Success",
                message=f"No successful API calls for {time_since_success:.0f} seconds. API may be down.",
            )
        else:
            self._clear_alert("polymarket_api_staleness")

    async def _check_signal_generation(self) -> None:
        """Check signal generation pipeline health."""
        metrics = self._metrics["signal_generation"]

        # Check success rate
        if metrics.total_operations > 5 and metrics.success_rate < self.config.signal_success_rate_threshold:
            await self._generate_alert(
                component="signal_generation",
                severity="critical",
                title="Signal Generation Failing",
                message=f"Signal generation success rate: {metrics.success_rate:.1%} (threshold: {self.config.signal_success_rate_threshold:.1%}). "
                f"Recent errors: {list(metrics.error_messages)}",
            )
        else:
            self._clear_alert("signal_generation_error_rate")

        # Check latency
        if metrics.p95_latency_ms > self.config.signal_latency_threshold_ms:
            await self._generate_alert(
                component="signal_generation",
                severity="warning",
                title="Signal Generation Slow",
                message=f"Signal generation p95 latency: {metrics.p95_latency_ms:.0f}ms (threshold: {self.config.signal_latency_threshold_ms:.0f}ms)",
            )
        else:
            self._clear_alert("signal_generation_latency")

        # Check staleness
        time_since_success = metrics.time_since_last_success
        if time_since_success and time_since_success > self.config.signal_staleness_threshold_seconds:
            await self._generate_alert(
                component="signal_generation",
                severity="critical",
                title="Signal Generation Stale",
                message=f"No signals generated for {time_since_success:.0f} seconds (threshold: {self.config.signal_staleness_threshold_seconds:.0f}s)",
            )
        else:
            self._clear_alert("signal_generation_staleness")

    async def _check_order_execution(self) -> None:
        """Check order execution health."""
        metrics = self._metrics["order_execution"]

        # Check success rate
        if metrics.total_operations > 5 and metrics.success_rate < self.config.execution_success_rate_threshold:
            await self._generate_alert(
                component="order_execution",
                severity="critical",
                title="Order Execution Failing",
                message=f"Order execution success rate: {metrics.success_rate:.1%} (threshold: {self.config.execution_success_rate_threshold:.1%}). "
                f"Recent errors: {list(metrics.error_messages)}",
            )
        else:
            self._clear_alert("order_execution_error_rate")

        # Check latency
        if metrics.p95_latency_ms > self.config.execution_latency_threshold_ms:
            await self._generate_alert(
                component="order_execution",
                severity="warning",
                title="Order Execution Slow",
                message=f"Order execution p95 latency: {metrics.p95_latency_ms:.0f}ms (threshold: {self.config.execution_latency_threshold_ms:.0f}ms)",
            )
        else:
            self._clear_alert("order_execution_latency")

    async def _check_position_sync(self) -> None:
        """Check position synchronization health."""
        metrics = self._metrics["position_sync"]

        # Check success rate
        if metrics.total_operations > 5 and metrics.success_rate < self.config.sync_success_rate_threshold:
            await self._generate_alert(
                component="position_sync",
                severity="critical",
                title="Position Sync Failing",
                message=f"Position sync success rate: {metrics.success_rate:.1%} (threshold: {self.config.sync_success_rate_threshold:.1%}). "
                f"Recent errors: {list(metrics.error_messages)}",
            )
        else:
            self._clear_alert("position_sync_error_rate")

        # Check staleness
        time_since_success = metrics.time_since_last_success
        if time_since_success and time_since_success > self.config.sync_staleness_threshold_seconds:
            await self._generate_alert(
                component="position_sync",
                severity="critical",
                title="Position Sync Stale",
                message=f"No position sync for {time_since_success:.0f} seconds (threshold: {self.config.sync_staleness_threshold_seconds:.0f}s). "
                "Position data may be outdated.",
            )
        else:
            self._clear_alert("position_sync_staleness")

    async def _generate_alert(
        self,
        component: str,
        severity: str,
        title: str,
        message: str,
    ) -> None:
        """Generate alert if not already active.

        Args:
            component: Component name.
            severity: Alert severity (critical, warning, info).
            title: Alert title.
            message: Alert message.
        """
        alert_key = f"{component}_{title.lower().replace(' ', '_')}"

        # Check if alert already active
        if alert_key in self._active_alerts:
            return

        # Mark as active
        self._active_alerts.add(alert_key)

        # Create alert
        if self.alert_manager:
            try:
                self.alert_manager.create_alert(
                    severity=severity,
                    title=title,
                    message=message,
                    component=component,
                    alert_rule="critical_path_monitor",
                )
                logger.info(
                    "critical_path_alert_generated",
                    component=component,
                    severity=severity,
                    title=title,
                )
            except Exception as e:
                logger.error(
                    "alert_generation_failed",
                    component=component,
                    error=str(e),
                )

    def _clear_alert(self, alert_key: str) -> None:
        """Clear an active alert.

        Args:
            alert_key: Alert key to clear.
        """
        self._active_alerts.discard(alert_key)

    def record_api_call(
        self,
        success: bool,
        latency_ms: float,
        error_message: Optional[str] = None,
    ) -> None:
        """Record API call result.

        Args:
            success: Whether call succeeded.
            latency_ms: Latency in milliseconds.
            error_message: Error message if failed.
        """
        metrics = self._metrics["polymarket_api"]

        if success:
            metrics.success_count += 1
            metrics.last_success = datetime.now(timezone.utc)
        else:
            metrics.failure_count += 1
            metrics.last_failure = datetime.now(timezone.utc)
            if error_message:
                metrics.error_messages.append(error_message)

        metrics.latencies.append(latency_ms)

    def record_signal_generation(
        self,
        success: bool,
        latency_ms: float,
        signal_count: int = 0,
        error_message: Optional[str] = None,
    ) -> None:
        """Record signal generation result.

        Args:
            success: Whether generation succeeded.
            latency_ms: Latency in milliseconds.
            signal_count: Number of signals generated.
            error_message: Error message if failed.
        """
        metrics = self._metrics["signal_generation"]

        if success:
            metrics.success_count += 1
            metrics.last_success = datetime.now(timezone.utc)
        else:
            metrics.failure_count += 1
            metrics.last_failure = datetime.now(timezone.utc)
            if error_message:
                metrics.error_messages.append(error_message)

        metrics.latencies.append(latency_ms)

    def record_order_execution(
        self,
        success: bool,
        latency_ms: float,
        slippage: Optional[float] = None,
        error_message: Optional[str] = None,
    ) -> None:
        """Record order execution result.

        Args:
            success: Whether execution succeeded.
            latency_ms: Latency in milliseconds.
            slippage: Slippage percentage (if applicable).
            error_message: Error message if failed.
        """
        metrics = self._metrics["order_execution"]

        if success:
            metrics.success_count += 1
            metrics.last_success = datetime.now(timezone.utc)
        else:
            metrics.failure_count += 1
            metrics.last_failure = datetime.now(timezone.utc)
            if error_message:
                metrics.error_messages.append(error_message)

        metrics.latencies.append(latency_ms)

        # Check slippage threshold
        if slippage and slippage > self.config.execution_slippage_threshold:
            logger.warning(
                "high_slippage_detected",
                slippage=slippage,
                threshold=self.config.execution_slippage_threshold,
            )

    def record_position_sync(
        self,
        success: bool,
        latency_ms: float,
        discrepancy_usd: Optional[float] = None,
        error_message: Optional[str] = None,
    ) -> None:
        """Record position sync result.

        Args:
            success: Whether sync succeeded.
            latency_ms: Latency in milliseconds.
            discrepancy_usd: Position discrepancy in USD (if any).
            error_message: Error message if failed.
        """
        metrics = self._metrics["position_sync"]

        if success:
            metrics.success_count += 1
            metrics.last_success = datetime.now(timezone.utc)
        else:
            metrics.failure_count += 1
            metrics.last_failure = datetime.now(timezone.utc)
            if error_message:
                metrics.error_messages.append(error_message)

        metrics.latencies.append(latency_ms)

        # Check discrepancy threshold
        if discrepancy_usd and abs(discrepancy_usd) > self.config.sync_discrepancy_threshold_usd:
            logger.warning(
                "position_sync_discrepancy_detected",
                discrepancy_usd=discrepancy_usd,
                threshold=self.config.sync_discrepancy_threshold_usd,
            )

    def get_health_summary(self) -> dict:
        """Get health summary for all components.

        Returns:
            Dictionary of component health summaries.
        """
        summary = {}

        for component, metrics in self._metrics.items():
            summary[component] = {
                "success_rate": metrics.success_rate,
                "error_rate": metrics.error_rate,
                "avg_latency_ms": metrics.avg_latency_ms,
                "p95_latency_ms": metrics.p95_latency_ms,
                "total_operations": metrics.total_operations,
                "time_since_last_success": metrics.time_since_last_success,
            }

        return summary


_global_critical_path_monitor: Optional[CriticalPathMonitor] = None


def get_critical_path_monitor() -> Optional[CriticalPathMonitor]:
    """Get global critical path monitor instance.

    Returns:
        CriticalPathMonitor instance or None if not initialized.
    """
    return _global_critical_path_monitor


def initialize_critical_path_monitor(
    database: "Database",
    alert_manager: Optional["AlertManager"] = None,
) -> CriticalPathMonitor:
    """Initialize global critical path monitor.

    Args:
        database: Database instance.
        alert_manager: Alert manager instance.

    Returns:
        Initialized CriticalPathMonitor.
    """
    global _global_critical_path_monitor
    _global_critical_path_monitor = CriticalPathMonitor(
        database=database,
        alert_manager=alert_manager,
    )
    return _global_critical_path_monitor
