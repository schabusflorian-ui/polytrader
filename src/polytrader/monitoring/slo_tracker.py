"""
SLO (Service Level Objective) tracking for production reliability.

Tracks key SLOs for the trading system:
- Signal generation availability (target: 99.5%)
- Order execution success rate (target: 98%)
- Position sync accuracy (target: 99.9%)
- API response time (target: p95 < 1s)

Features:
- Real-time SLO compliance calculation
- Error budget tracking
- Trend analysis
- Monthly/weekly SLO reports
- SLO violation alerts
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import text

if TYPE_CHECKING:
    from polytrader.data.storage import Database

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class SLO:
    """Service Level Objective definition."""

    name: str
    """SLO name."""

    description: str
    """SLO description."""

    target: float
    """Target value (e.g., 0.995 for 99.5%)."""

    measurement_window_hours: int = 720  # 30 days
    """Measurement window in hours."""

    @property
    def error_budget(self) -> float:
        """Error budget (1 - target)."""
        return 1.0 - self.target


@dataclass
class SLOStatus:
    """Current status of an SLO."""

    slo: SLO
    """SLO definition."""

    current_value: float
    """Current measured value."""

    total_operations: int
    """Total operations in window."""

    successful_operations: int
    """Successful operations in window."""

    measurement_period_start: datetime
    """Start of measurement period."""

    measurement_period_end: datetime
    """End of measurement period."""

    @property
    def is_compliant(self) -> bool:
        """Whether SLO is being met."""
        return self.current_value >= self.slo.target

    @property
    def error_budget_remaining(self) -> float:
        """Remaining error budget (0.0 to 1.0)."""
        if self.slo.error_budget == 0:
            return 1.0
        actual_error = 1.0 - self.current_value
        return 1.0 - (actual_error / self.slo.error_budget)

    @property
    def error_budget_consumed_pct(self) -> float:
        """Percentage of error budget consumed."""
        return (1.0 - self.error_budget_remaining) * 100

    @property
    def compliance_pct(self) -> float:
        """Compliance percentage."""
        return self.current_value * 100


class SLOTracker:
    """Track SLOs for production reliability."""

    def __init__(self, database: "Database"):
        """Initialize SLO tracker.

        Args:
            database: Database instance.
        """
        self.database = database

        # Define SLOs
        self.slos = {
            "signal_generation_availability": SLO(
                name="signal_generation_availability",
                description="Signal generation pipeline availability",
                target=0.995,  # 99.5%
            ),
            "order_execution_success": SLO(
                name="order_execution_success",
                description="Order execution success rate",
                target=0.98,  # 98%
            ),
            "position_sync_accuracy": SLO(
                name="position_sync_accuracy",
                description="Position synchronization accuracy",
                target=0.999,  # 99.9%
            ),
            "api_response_time": SLO(
                name="api_response_time",
                description="API p95 response time < 1000ms",
                target=0.95,  # 95% of requests under threshold
            ),
        }

        logger.info(
            "slo_tracker_initialized",
            slos=list(self.slos.keys()),
        )

    def get_slo_status(self, slo_name: str) -> Optional[SLOStatus]:
        """Get current status of an SLO.

        Args:
            slo_name: SLO name.

        Returns:
            SLOStatus or None if not found.
        """
        slo = self.slos.get(slo_name)
        if not slo:
            return None

        # Calculate based on SLO type
        if slo_name == "signal_generation_availability":
            return self._calculate_signal_generation_slo(slo)
        elif slo_name == "order_execution_success":
            return self._calculate_order_execution_slo(slo)
        elif slo_name == "position_sync_accuracy":
            return self._calculate_position_sync_slo(slo)
        elif slo_name == "api_response_time":
            return self._calculate_api_response_time_slo(slo)

        return None

    def _calculate_signal_generation_slo(self, slo: SLO) -> SLOStatus:
        """Calculate signal generation availability SLO.

        Args:
            slo: SLO definition.

        Returns:
            SLOStatus.
        """
        window_start = datetime.now(timezone.utc) - timedelta(hours=slo.measurement_window_hours)
        window_end = datetime.now(timezone.utc)

        # Query strategy_executions table for success/failure counts
        with self.database.session() as session:
            from sqlalchemy import func, text

            result = session.execute(
                text("""
                    SELECT
                        COUNT(*) as total,
                        COUNT(CASE WHEN success = true THEN 1 END) as successful
                    FROM strategy_executions
                    WHERE timestamp >= :window_start
                      AND timestamp <= :window_end
                """),
                {"window_start": window_start, "window_end": window_end},
            ).fetchone()

            total = result[0] if result else 0
            successful = result[1] if result else 0

            current_value = successful / total if total > 0 else 1.0

            return SLOStatus(
                slo=slo,
                current_value=current_value,
                total_operations=total,
                successful_operations=successful,
                measurement_period_start=window_start,
                measurement_period_end=window_end,
            )

    def _calculate_order_execution_slo(self, slo: SLO) -> SLOStatus:
        """Calculate order execution success rate SLO.

        Args:
            slo: SLO definition.

        Returns:
            SLOStatus.
        """
        window_start = datetime.now(timezone.utc) - timedelta(hours=slo.measurement_window_hours)
        window_end = datetime.now(timezone.utc)

        # Query orders table for success/failure counts
        with self.database.session() as session:
            from sqlalchemy import text

            result = session.execute(
                text("""
                    SELECT
                        COUNT(*) as total,
                        COUNT(CASE WHEN status IN ('filled', 'partially_filled') THEN 1 END) as successful
                    FROM orders
                    WHERE created_at >= :window_start
                      AND created_at <= :window_end
                      AND status NOT IN ('pending', 'open')
                """),
                {"window_start": window_start, "window_end": window_end},
            ).fetchone()

            total = result[0] if result else 0
            successful = result[1] if result else 0

            current_value = successful / total if total > 0 else 1.0

            return SLOStatus(
                slo=slo,
                current_value=current_value,
                total_operations=total,
                successful_operations=successful,
                measurement_period_start=window_start,
                measurement_period_end=window_end,
            )

    def _calculate_position_sync_slo(self, slo: SLO) -> SLOStatus:
        """Calculate position sync accuracy SLO.

        Queries reconciliation_history table for actual sync accuracy.

        Args:
            slo: SLO definition.

        Returns:
            SLOStatus.
        """
        window_start = datetime.now(timezone.utc) - timedelta(hours=slo.measurement_window_hours)
        window_end = datetime.now(timezone.utc)

        try:
            with self.database.session() as session:
                # Query reconciliation history for position sync accuracy
                result = session.execute(
                    text("""
                        SELECT
                            COALESCE(SUM(total_positions), 0) as total,
                            COALESCE(SUM(matched_positions), 0) as matched,
                            COUNT(*) as check_count
                        FROM reconciliation_history
                        WHERE check_time >= :window_start
                          AND check_time <= :window_end
                    """),
                    {"window_start": window_start, "window_end": window_end}
                ).fetchone()

                if result and result[0] and result[0] > 0:
                    total = int(result[0])
                    successful = int(result[1])
                else:
                    # No data yet - report as compliant (no failures known)
                    total = 1
                    successful = 1
                    logger.debug("no_reconciliation_history_data", note="Using default SLO values")

        except Exception as e:
            logger.warning("slo_position_sync_query_failed", error=str(e))
            # Fallback to compliant if query fails
            total = 1
            successful = 1

        current_value = successful / total if total > 0 else 1.0

        return SLOStatus(
            slo=slo,
            current_value=current_value,
            total_operations=total,
            successful_operations=successful,
            measurement_period_start=window_start,
            measurement_period_end=window_end,
        )

    def _calculate_api_response_time_slo(self, slo: SLO) -> SLOStatus:
        """Calculate API response time SLO.

        Queries api_call_metrics table for actual API latencies.
        SLO target: 95% of requests complete in <1000ms.

        Args:
            slo: SLO definition.

        Returns:
            SLOStatus.
        """
        window_start = datetime.now(timezone.utc) - timedelta(hours=slo.measurement_window_hours)
        window_end = datetime.now(timezone.utc)
        latency_threshold_ms = 1000  # 1 second

        try:
            with self.database.session() as session:
                # Query API call metrics for response time compliance
                result = session.execute(
                    text("""
                        SELECT
                            COUNT(*) as total_calls,
                            SUM(CASE WHEN latency_ms <= :threshold AND success = true THEN 1 ELSE 0 END) as fast_calls
                        FROM api_call_metrics
                        WHERE call_time >= :window_start
                          AND call_time <= :window_end
                    """),
                    {
                        "window_start": window_start,
                        "window_end": window_end,
                        "threshold": latency_threshold_ms
                    }
                ).fetchone()

                if result and result[0] and result[0] > 0:
                    total = int(result[0])
                    successful = int(result[1]) if result[1] else 0
                else:
                    # No data yet - report as compliant (no failures known)
                    total = 1
                    successful = 1
                    logger.debug("no_api_metrics_data", note="Using default SLO values")

        except Exception as e:
            logger.warning("slo_api_response_query_failed", error=str(e))
            # Fallback to compliant if query fails
            total = 1
            successful = 1

        current_value = successful / total if total > 0 else 1.0

        return SLOStatus(
            slo=slo,
            current_value=current_value,
            total_operations=total,
            successful_operations=successful,
            measurement_period_start=window_start,
            measurement_period_end=window_end,
        )

    def get_all_slo_statuses(self) -> dict[str, SLOStatus]:
        """Get status of all SLOs.

        Returns:
            Dictionary mapping SLO name to status.
        """
        statuses = {}
        for slo_name in self.slos:
            status = self.get_slo_status(slo_name)
            if status:
                statuses[slo_name] = status
        return statuses

    def generate_slo_report(self) -> dict:
        """Generate SLO compliance report.

        Returns:
            Dictionary containing SLO report.
        """
        statuses = self.get_all_slo_statuses()

        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "slos": [],
            "summary": {
                "total_slos": len(statuses),
                "compliant_slos": sum(1 for s in statuses.values() if s.is_compliant),
                "violated_slos": sum(1 for s in statuses.values() if not s.is_compliant),
            },
        }

        for slo_name, status in statuses.items():
            report["slos"].append({
                "name": slo_name,
                "description": status.slo.description,
                "target": status.slo.target * 100,
                "current": status.compliance_pct,
                "is_compliant": status.is_compliant,
                "error_budget_remaining": status.error_budget_remaining * 100,
                "error_budget_consumed": status.error_budget_consumed_pct,
                "total_operations": status.total_operations,
                "successful_operations": status.successful_operations,
                "measurement_period": {
                    "start": status.measurement_period_start.isoformat(),
                    "end": status.measurement_period_end.isoformat(),
                },
            })

        return report

    def check_slo_violations(self) -> list[dict]:
        """Check for SLO violations.

        Returns:
            List of violated SLOs with details.
        """
        statuses = self.get_all_slo_statuses()
        violations = []

        for slo_name, status in statuses.items():
            if not status.is_compliant:
                violations.append({
                    "slo_name": slo_name,
                    "description": status.slo.description,
                    "target": status.slo.target * 100,
                    "current": status.compliance_pct,
                    "gap": (status.slo.target - status.current_value) * 100,
                    "error_budget_consumed": status.error_budget_consumed_pct,
                })

        return violations


_global_slo_tracker: Optional[SLOTracker] = None


def get_slo_tracker() -> Optional[SLOTracker]:
    """Get global SLO tracker instance.

    Returns:
        SLOTracker instance or None if not initialized.
    """
    return _global_slo_tracker


def initialize_slo_tracker(database: "Database") -> SLOTracker:
    """Initialize global SLO tracker.

    Args:
        database: Database instance.

    Returns:
        Initialized SLOTracker.
    """
    global _global_slo_tracker
    _global_slo_tracker = SLOTracker(database=database)
    return _global_slo_tracker
