"""
Strategy health monitoring.

Tracks strategy execution errors, latency, and implements circuit breakers
for failing strategies.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class HealthStatus(str, Enum):
    """Strategy health status."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    CIRCUIT_OPEN = "circuit_open"


@dataclass
class HealthMetrics:
    """Health metrics for a strategy."""

    strategy_name: str
    status: HealthStatus = HealthStatus.HEALTHY
    total_executions: int = 0
    error_count: int = 0
    success_count: int = 0
    average_latency_ms: float = 0.0
    recent_errors: deque = field(default_factory=lambda: deque(maxlen=10))
    recent_latencies: deque = field(default_factory=lambda: deque(maxlen=100))
    last_error_time: Optional[datetime] = None
    last_success_time: Optional[datetime] = None
    circuit_breaker_opened_at: Optional[datetime] = None


class StrategyHealthMonitor:
    """Monitor strategy health in production.
    
    Tracks:
    - Execution errors
    - Latency per strategy
    - Success/failure rates
    - Circuit breaker state
    
    Features:
    - Automatic circuit breaking for failing strategies
    - Health status reporting
    - Performance degradation alerts
    - Database persistence for scalability
    """

    def __init__(
        self,
        database=None,
        persist_to_db: bool = True,
        error_threshold: int = 5,
        error_window_seconds: int = 60,
        latency_threshold_ms: float = 1000.0,
        circuit_breaker_timeout_seconds: int = 300,
        degraded_error_rate: float = 0.1,
    ):
        """Initialize health monitor.
        
        Args:
            database: Optional database instance for persistence.
            persist_to_db: Whether to persist to database (default: True).
            error_threshold: Number of errors to trigger circuit breaker.
            error_window_seconds: Time window for error counting.
            latency_threshold_ms: Latency threshold for degradation (ms).
            circuit_breaker_timeout_seconds: Time before retrying after circuit opens.
            degraded_error_rate: Error rate threshold for degraded status (0.0 to 1.0).
        """
        self.database = database
        self.persist_to_db = persist_to_db and database is not None
        self.error_threshold = error_threshold
        self.error_window_seconds = error_window_seconds
        self.latency_threshold_ms = latency_threshold_ms
        self.circuit_breaker_timeout_seconds = circuit_breaker_timeout_seconds
        self.degraded_error_rate = degraded_error_rate

        self._metrics: dict[str, HealthMetrics] = defaultdict(
            lambda: HealthMetrics(strategy_name="")
        )
        self._pending_updates: list[dict] = []  # Batch updates for scaling
        self._pending_executions: list[dict] = []  # Batch execution records

    def record_execution(
        self,
        strategy_name: str,
        success: bool,
        latency_ms: float,
        error: Optional[Exception] = None,
    ) -> None:
        """Record strategy execution.
        
        Args:
            strategy_name: Strategy name.
            success: Whether execution succeeded.
            latency_ms: Execution latency in milliseconds.
            error: Exception if execution failed.
        """
        metrics = self._get_or_create_metrics(strategy_name)

        metrics.total_executions += 1
        metrics.recent_latencies.append(latency_ms)

        if success:
            metrics.success_count += 1
            metrics.last_success_time = datetime.now(timezone.utc)
        else:
            metrics.error_count += 1
            metrics.last_error_time = datetime.now(timezone.utc)
            if error:
                metrics.recent_errors.append(
                    {
                        "time": datetime.now(timezone.utc),
                        "error": str(error),
                        "type": type(error).__name__,
                    }
                )

        # Update average latency
        if metrics.recent_latencies:
            metrics.average_latency_ms = sum(metrics.recent_latencies) / len(
                metrics.recent_latencies
            )

        # Update health status
        self._update_health_status(metrics)

        # Persist to database (batch updates for scaling)
        if self.persist_to_db:
            # Record execution
            self._pending_executions.append({
                "strategy_name": strategy_name,
                "market_id": None,  # Would come from context
                "outcome_id": None,
                "execution_time_ms": latency_ms,
                "success": success,
                "error_message": str(error) if error else None,
                "error_type": type(error).__name__ if error else None,
                "signals_generated": 0,  # Would come from result
            })
            
            # Update health metrics
            self._pending_updates.append({
                "strategy_name": strategy_name,
                "status": metrics.status.value,
                "total_executions": metrics.total_executions,
                "error_count": metrics.error_count,
                "success_count": metrics.success_count,
                "average_latency_ms": metrics.average_latency_ms,
                "last_error_time": metrics.last_error_time,
                "last_success_time": metrics.last_success_time,
                "circuit_breaker_opened_at": metrics.circuit_breaker_opened_at,
            })
            
            # Batch persist every 10 updates or every 5 seconds
            if len(self._pending_updates) >= 10 or len(self._pending_executions) >= 50:
                self._flush_updates()

        logger.debug(
            "execution_recorded",
            strategy_name=strategy_name,
            success=success,
            latency_ms=latency_ms,
            total_executions=metrics.total_executions,
        )

    def get_health_status(self, strategy_name: str) -> HealthStatus:
        """Get current health status for strategy.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Health status.
        """
        metrics = self._get_or_create_metrics(strategy_name)
        return metrics.status

    def is_healthy(self, strategy_name: str) -> bool:
        """Check if strategy is healthy (can execute).
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            True if strategy is healthy and can execute.
        """
        status = self.get_health_status(strategy_name)
        return status in [HealthStatus.HEALTHY, HealthStatus.DEGRADED]

    def get_metrics(self, strategy_name: str) -> Optional[HealthMetrics]:
        """Get health metrics for strategy.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Health metrics or None if not found.
        """
        return self._metrics.get(strategy_name)

    def get_all_metrics(self) -> dict[str, HealthMetrics]:
        """Get health metrics for all strategies.
        
        Returns:
            Dictionary of strategy_name -> HealthMetrics.
        """
        return dict(self._metrics)

    def reset_circuit_breaker(self, strategy_name: str) -> bool:
        """Manually reset circuit breaker for strategy.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            True if reset successful.
        """
        metrics = self._get_or_create_metrics(strategy_name)
        
        if metrics.status == HealthStatus.CIRCUIT_OPEN:
            metrics.status = HealthStatus.HEALTHY
            metrics.circuit_breaker_opened_at = None
            logger.info("circuit_breaker_reset", strategy_name=strategy_name)
            return True
        
        return False

    def _get_or_create_metrics(self, strategy_name: str) -> HealthMetrics:
        """Get or create health metrics for strategy.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Health metrics.
        """
        if strategy_name not in self._metrics:
            self._metrics[strategy_name] = HealthMetrics(strategy_name=strategy_name)
        
        return self._metrics[strategy_name]

    def _update_health_status(self, metrics: HealthMetrics) -> None:
        """Update health status based on metrics.
        
        Args:
            metrics: Health metrics to update.
        """
        # Check circuit breaker timeout
        if metrics.status == HealthStatus.CIRCUIT_OPEN:
            if metrics.circuit_breaker_opened_at:
                elapsed = (
                    datetime.now(timezone.utc) - metrics.circuit_breaker_opened_at
                ).total_seconds()
                if elapsed >= self.circuit_breaker_timeout_seconds:
                    # Timeout expired - try again
                    metrics.status = HealthStatus.HEALTHY
                    metrics.circuit_breaker_opened_at = None
                    logger.info(
                        "circuit_breaker_timeout_expired",
                        strategy_name=metrics.strategy_name,
                    )
                else:
                    # Still in timeout
                    return

        # Check for circuit breaker trigger
        if metrics.status != HealthStatus.CIRCUIT_OPEN:
            recent_errors = self._count_recent_errors(metrics)
            if recent_errors >= self.error_threshold:
                metrics.status = HealthStatus.CIRCUIT_OPEN
                metrics.circuit_breaker_opened_at = datetime.now(timezone.utc)
                logger.warning(
                    "circuit_breaker_opened",
                    strategy_name=metrics.strategy_name,
                    error_count=recent_errors,
                )
                return

        # Check for degradation
        if metrics.total_executions > 0:
            error_rate = metrics.error_count / metrics.total_executions
            
            # Check error rate
            if error_rate >= self.degraded_error_rate:
                if metrics.status == HealthStatus.HEALTHY:
                    metrics.status = HealthStatus.DEGRADED
                    logger.warning(
                        "strategy_degraded",
                        strategy_name=metrics.strategy_name,
                        error_rate=error_rate,
                    )
            else:
                # Check latency
                if metrics.average_latency_ms > self.latency_threshold_ms:
                    if metrics.status == HealthStatus.HEALTHY:
                        metrics.status = HealthStatus.DEGRADED
                        logger.warning(
                            "strategy_degraded_latency",
                            strategy_name=metrics.strategy_name,
                            latency_ms=metrics.average_latency_ms,
                        )
                else:
                    # Healthy
                    if metrics.status == HealthStatus.DEGRADED:
                        metrics.status = HealthStatus.HEALTHY
                        logger.info(
                            "strategy_recovered",
                            strategy_name=metrics.strategy_name,
                        )

    def _count_recent_errors(self, metrics: HealthMetrics) -> int:
        """Count errors in recent time window.
        
        Args:
            metrics: Health metrics.
        
        Returns:
            Number of recent errors.
        """
        if not metrics.recent_errors:
            return 0
        
        cutoff_time = datetime.now(timezone.utc) - timedelta(seconds=self.error_window_seconds)
        recent_count = sum(
            1
            for error_record in metrics.recent_errors
            if error_record["time"] >= cutoff_time
        )
        
        return recent_count

    def get_health_summary(self) -> dict[str, dict]:
        """Get health summary for all strategies.
        
        Returns:
            Dictionary with health summary per strategy.
        """
        summary = {}
        
        for strategy_name, metrics in self._metrics.items():
            error_rate = (
                metrics.error_count / metrics.total_executions
                if metrics.total_executions > 0
                else 0.0
            )
            
            summary[strategy_name] = {
                "status": metrics.status.value,
                "total_executions": metrics.total_executions,
                "error_count": metrics.error_count,
                "success_count": metrics.success_count,
                "error_rate": error_rate,
                "average_latency_ms": metrics.average_latency_ms,
                "last_error_time": (
                    metrics.last_error_time.isoformat()
                    if metrics.last_error_time
                    else None
                ),
                "last_success_time": (
                    metrics.last_success_time.isoformat()
                    if metrics.last_success_time
                    else None
                ),
                "circuit_breaker_open": metrics.status == HealthStatus.CIRCUIT_OPEN,
            }
        
        return summary

    def _flush_updates(self) -> None:
        """Flush pending updates to database (batch operation for scaling)."""
        if not self.persist_to_db or (not self._pending_updates and not self._pending_executions):
            return

        try:
            with self.database.session() as session:
                from polytrader.data.storage import (
                    StrategyExecutionRepository,
                    StrategyHealthRepository,
                )

                health_repo = StrategyHealthRepository(session)
                exec_repo = StrategyExecutionRepository(session)
                
                # Batch update health metrics
                if self._pending_updates:
                    for update in self._pending_updates:
                        health_repo.update(**update)
                
                # Batch create execution records
                if self._pending_executions:
                    exec_repo.bulk_create(self._pending_executions)
                
                session.commit()
                self._pending_updates.clear()
                self._pending_executions.clear()
                
        except Exception as e:
            logger.error(
                "health_persistence_failed",
                error=str(e),
                updates_count=len(self._pending_updates),
                executions_count=len(self._pending_executions),
            )
            # Don't clear on error - will retry on next flush

    def load_from_database(self) -> None:
        """Load health metrics from database on startup."""
        if not self.persist_to_db:
            return

        try:
            with self.database.session() as session:
                from polytrader.data.storage import StrategyHealthRepository

                repo = StrategyHealthRepository(session)
                db_healths = repo.get_all()
                
                for db_health in db_healths:
                    metrics = HealthMetrics(
                        strategy_name=db_health.strategy_name,
                        status=HealthStatus(db_health.status),
                        total_executions=db_health.total_executions,
                        error_count=db_health.error_count,
                        success_count=db_health.success_count,
                        average_latency_ms=float(db_health.average_latency_ms),
                        last_error_time=db_health.last_error_time,
                        last_success_time=db_health.last_success_time,
                        circuit_breaker_opened_at=db_health.circuit_breaker_opened_at,
                    )
                    self._metrics[db_health.strategy_name] = metrics
                
                logger.info(
                    "health_loaded_from_db",
                    strategies_count=len(self._metrics),
                )
        except Exception as e:
            logger.error("health_load_failed", error=str(e))

    def flush(self) -> None:
        """Manually flush pending updates to database."""
        self._flush_updates()
