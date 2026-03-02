"""
Execution Quality Metrics.

Tracks comprehensive execution quality metrics including fill rate,
time to fill, partial fills, and order rejections.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Order, Trade
from polytrader.core.types import OrderStatus

logger = get_logger(__name__)


@dataclass
class ExecutionQualityMetrics:
    """Comprehensive execution quality metrics."""

    total_orders: int
    """Total orders submitted."""

    filled_orders: int
    """Orders that were filled (fully or partially)."""

    fully_filled_orders: int
    """Orders that were fully filled."""

    partially_filled_orders: int
    """Orders that were partially filled."""

    rejected_orders: int
    """Orders that were rejected."""

    cancelled_orders: int
    """Orders that were cancelled."""

    fill_rate: float
    """Fill rate (filled_orders / total_orders)."""

    full_fill_rate: float
    """Full fill rate (fully_filled_orders / total_orders)."""

    rejection_rate: float
    """Rejection rate (rejected_orders / total_orders)."""

    average_time_to_fill_ms: float
    """Average time from submission to fill (milliseconds)."""

    p50_time_to_fill_ms: float
    """Median time to fill (milliseconds)."""

    p95_time_to_fill_ms: float
    """95th percentile time to fill (milliseconds)."""

    p99_time_to_fill_ms: float
    """99th percentile time to fill (milliseconds)."""

    average_fill_percentage: float
    """Average fill percentage (filled_quantity / ordered_quantity)."""

    partial_fill_rate: float
    """Partial fill rate (partially_filled_orders / filled_orders)."""

    metrics_by_market: dict[str, dict]
    """Metrics grouped by market ID."""

    metrics_by_order_size: dict[str, dict]
    """Metrics grouped by order size bucket."""


@dataclass
class OrderExecution:
    """Single order execution record."""

    order_id: str
    """Order ID."""

    market_id: str
    """Market ID."""

    outcome_id: str
    """Outcome ID."""

    order_status: OrderStatus
    """Final order status."""

    ordered_quantity: Decimal
    """Original order quantity."""

    filled_quantity: Decimal
    """Filled quantity."""

    fill_percentage: float
    """Fill percentage [0.0, 1.0]."""

    time_to_fill_ms: Optional[float]
    """Time from submission to fill (None if not filled)."""

    submission_time: datetime
    """Order submission time."""

    fill_time: Optional[datetime]
    """Order fill time (None if not filled)."""

    rejection_reason: Optional[str]
    """Rejection reason if rejected."""


class ExecutionQualityTracker:
    """Track execution quality metrics.
    
    Monitors:
    - Fill rate (overall and by market/size)
    - Time to fill (average, percentiles)
    - Partial fill handling
    - Order rejections
    - Execution quality trends
    """

    def __init__(self, max_history: int = 10000):
        """Initialize execution quality tracker.

        Args:
            max_history: Maximum number of executions to keep in history.
        """
        self.max_history = max_history
        self._executions: list[OrderExecution] = []

    def warm_up_from_db(self, database: "Database") -> int:
        """Load recent orders from DB to populate in-memory cache.

        Args:
            database: Database instance.

        Returns:
            Number of executions loaded.
        """
        from polytrader.data.storage.models import OrderModel

        try:
            with database.session() as session:
                rows = (
                    session.query(OrderModel)
                    .order_by(OrderModel.created_at.desc())
                    .limit(self.max_history)
                    .all()
                )

                for row in reversed(rows):  # oldest first
                    filled_at = getattr(row, "filled_at", None)
                    time_to_fill_ms = None
                    if filled_at and row.created_at:
                        delta = filled_at - row.created_at
                        time_to_fill_ms = delta.total_seconds() * 1000.0

                    fill_pct = 0.0
                    if row.quantity and row.quantity > 0 and row.filled_quantity:
                        fill_pct = float(row.filled_quantity / row.quantity)

                    execution = OrderExecution(
                        order_id=row.id,
                        market_id=row.market_id or "",
                        outcome_id=row.outcome_id or "",
                        order_status=OrderStatus(row.status),
                        ordered_quantity=row.quantity,
                        filled_quantity=row.filled_quantity or Decimal("0"),
                        fill_percentage=fill_pct,
                        time_to_fill_ms=time_to_fill_ms,
                        submission_time=row.created_at,
                        fill_time=filled_at,
                        rejection_reason=row.error_message,
                    )
                    self._executions.append(execution)

                loaded = len(rows)
                if loaded:
                    logger.info("execution_quality_tracker_warmed_up", executions_loaded=loaded)
                return loaded
        except Exception as e:
            logger.warning("execution_quality_tracker_warm_up_failed", error=str(e))
            return 0

    def record_order_submission(
        self,
        order: Order,
        submission_time: Optional[datetime] = None,
    ) -> None:
        """Record order submission.
        
        Args:
            order: Order that was submitted.
            submission_time: Submission time (uses current time if None).
        """
        if submission_time is None:
            submission_time = datetime.now(timezone.utc)

        # Check if already recorded
        existing = next(
            (e for e in self._executions if e.order_id == order.id), None
        )
        if existing:
            # Update existing record
            existing.submission_time = submission_time
            return

        # Create new execution record
        execution = OrderExecution(
            order_id=order.id,
            market_id=order.market_id or "",
            outcome_id=order.outcome_id or "",
            order_status=order.status,
            ordered_quantity=order.quantity,
            filled_quantity=order.filled_quantity or Decimal("0"),
            fill_percentage=float(
                (order.filled_quantity or Decimal("0")) / order.quantity
                if order.quantity > 0
                else 0.0
            ),
            time_to_fill_ms=None,
            submission_time=submission_time,
            fill_time=None,
            rejection_reason=order.error_message,
        )

        self._executions.append(execution)

        # Trim history if needed
        if len(self._executions) > self.max_history:
            self._executions = self._executions[-self.max_history :]

    def record_order_update(
        self,
        order: Order,
        trade: Optional[Trade] = None,
    ) -> None:
        """Record order status update (fill, rejection, etc.).
        
        Args:
            order: Updated order.
            trade: Optional trade if order was filled.
        """
        execution = next(
            (e for e in self._executions if e.order_id == order.id), None
        )
        if not execution:
            # Create new record if not found
            self.record_order_submission(order)
            execution = next(
                (e for e in self._executions if e.order_id == order.id), None
            )
            if not execution:
                return

        # Update execution record
        execution.order_status = order.status
        execution.filled_quantity = order.filled_quantity or Decimal("0")
        execution.fill_percentage = float(
            execution.filled_quantity / execution.ordered_quantity
            if execution.ordered_quantity > 0
            else 0.0
        )
        execution.rejection_reason = order.error_message

        # Update fill time if filled
        if order.status in [OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED]:
            if execution.fill_time is None:
                execution.fill_time = datetime.now(timezone.utc)
                if execution.submission_time:
                    delta = execution.fill_time - execution.submission_time
                    execution.time_to_fill_ms = delta.total_seconds() * 1000.0

    def calculate_metrics(
        self,
        market_id: Optional[str] = None,
        since: Optional[datetime] = None,
    ) -> ExecutionQualityMetrics:
        """Calculate aggregated execution quality metrics.
        
        Args:
            market_id: Optional market ID filter.
            since: Optional time filter.
        
        Returns:
            ExecutionQualityMetrics with aggregated statistics.
        """
        executions = self._executions

        # Apply filters
        if market_id:
            executions = [e for e in executions if e.market_id == market_id]
        if since:
            executions = [e for e in executions if e.submission_time >= since]

        if not executions:
            return ExecutionQualityMetrics(
                total_orders=0,
                filled_orders=0,
                fully_filled_orders=0,
                partially_filled_orders=0,
                rejected_orders=0,
                cancelled_orders=0,
                fill_rate=0.0,
                full_fill_rate=0.0,
                rejection_rate=0.0,
                average_time_to_fill_ms=0.0,
                p50_time_to_fill_ms=0.0,
                p95_time_to_fill_ms=0.0,
                p99_time_to_fill_ms=0.0,
                average_fill_percentage=0.0,
                partial_fill_rate=0.0,
                metrics_by_market={},
                metrics_by_order_size={},
            )

        total_orders = len(executions)

        # Count by status
        filled_orders = sum(
            1
            for e in executions
            if e.order_status in [OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED]
        )
        fully_filled_orders = sum(
            1 for e in executions if e.order_status == OrderStatus.FILLED
        )
        partially_filled_orders = sum(
            1 for e in executions if e.order_status == OrderStatus.PARTIALLY_FILLED
        )
        rejected_orders = sum(
            1 for e in executions if e.order_status == OrderStatus.REJECTED
        )
        cancelled_orders = sum(
            1 for e in executions if e.order_status == OrderStatus.CANCELLED
        )

        # Calculate rates
        fill_rate = filled_orders / total_orders if total_orders > 0 else 0.0
        full_fill_rate = fully_filled_orders / total_orders if total_orders > 0 else 0.0
        rejection_rate = rejected_orders / total_orders if total_orders > 0 else 0.0
        partial_fill_rate = (
            partially_filled_orders / filled_orders if filled_orders > 0 else 0.0
        )

        # Time to fill statistics
        times_to_fill = [
            e.time_to_fill_ms
            for e in executions
            if e.time_to_fill_ms is not None
        ]
        times_to_fill_sorted = sorted(times_to_fill) if times_to_fill else []

        average_time_to_fill = (
            sum(times_to_fill) / len(times_to_fill) if times_to_fill else 0.0
        )
        p50_time_to_fill = (
            times_to_fill_sorted[len(times_to_fill_sorted) // 2]
            if times_to_fill_sorted
            else 0.0
        )
        p95_time_to_fill = (
            times_to_fill_sorted[int(len(times_to_fill_sorted) * 0.95)]
            if times_to_fill_sorted
            else 0.0
        )
        p99_time_to_fill = (
            times_to_fill_sorted[int(len(times_to_fill_sorted) * 0.99)]
            if times_to_fill_sorted
            else 0.0
        )

        # Average fill percentage
        average_fill_percentage = (
            sum(e.fill_percentage for e in executions) / total_orders
            if total_orders > 0
            else 0.0
        )

        # Group by market
        metrics_by_market: dict[str, dict] = {}
        market_groups: dict[str, list[OrderExecution]] = {}
        for e in executions:
            if e.market_id not in market_groups:
                market_groups[e.market_id] = []
            market_groups[e.market_id].append(e)

        for market_id, market_executions in market_groups.items():
            market_filled = sum(
                1
                for e in market_executions
                if e.order_status in [OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED]
            )
            metrics_by_market[market_id] = {
                "total_orders": len(market_executions),
                "filled_orders": market_filled,
                "fill_rate": market_filled / len(market_executions)
                if market_executions
                else 0.0,
            }

        # Group by order size
        metrics_by_size: dict[str, dict] = {}
        size_groups: dict[str, list[OrderExecution]] = {}
        for e in executions:
            size_bucket = self._get_size_bucket(e.ordered_quantity)
            if size_bucket not in size_groups:
                size_groups[size_bucket] = []
            size_groups[size_bucket].append(e)

        for size_bucket, size_executions in size_groups.items():
            size_filled = sum(
                1
                for e in size_executions
                if e.order_status in [OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED]
            )
            metrics_by_size[size_bucket] = {
                "total_orders": len(size_executions),
                "filled_orders": size_filled,
                "fill_rate": size_filled / len(size_executions)
                if size_executions
                else 0.0,
            }

        return ExecutionQualityMetrics(
            total_orders=total_orders,
            filled_orders=filled_orders,
            fully_filled_orders=fully_filled_orders,
            partially_filled_orders=partially_filled_orders,
            rejected_orders=rejected_orders,
            cancelled_orders=cancelled_orders,
            fill_rate=fill_rate,
            full_fill_rate=full_fill_rate,
            rejection_rate=rejection_rate,
            average_time_to_fill_ms=average_time_to_fill,
            p50_time_to_fill_ms=p50_time_to_fill,
            p95_time_to_fill_ms=p95_time_to_fill,
            p99_time_to_fill_ms=p99_time_to_fill,
            average_fill_percentage=average_fill_percentage,
            partial_fill_rate=partial_fill_rate,
            metrics_by_market=metrics_by_market,
            metrics_by_order_size=metrics_by_size,
        )

    def _get_size_bucket(self, size: Decimal) -> str:
        """Get size bucket for order size.
        
        Args:
            size: Order size.
        
        Returns:
            Size bucket string (e.g., "small", "medium", "large").
        """
        size_float = float(size)
        if size_float < 100:
            return "small"
        elif size_float < 1000:
            return "medium"
        elif size_float < 10000:
            return "large"
        else:
            return "xlarge"

    def get_recent_executions(
        self,
        market_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[OrderExecution]:
        """Get recent order executions.
        
        Args:
            market_id: Optional market ID filter.
            limit: Maximum number of executions.
        
        Returns:
            List of recent executions.
        """
        executions = self._executions[-limit:] if limit else self._executions

        if market_id:
            executions = [e for e in executions if e.market_id == market_id]

        return executions


# Global execution quality tracker instance
_global_tracker: Optional["ExecutionQualityTracker"] = None


def get_execution_quality_tracker() -> "ExecutionQualityTracker":
    """Get global execution quality tracker instance.
    
    Returns:
        Global ExecutionQualityTracker instance.
    """
    global _global_tracker
    if _global_tracker is None:
        _global_tracker = ExecutionQualityTracker()
    return _global_tracker


def set_execution_quality_tracker(tracker: "ExecutionQualityTracker") -> None:
    """Set global execution quality tracker instance.
    
    Args:
        tracker: ExecutionQualityTracker instance to use.
    """
    global _global_tracker
    _global_tracker = tracker
