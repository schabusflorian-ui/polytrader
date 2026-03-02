"""
Slippage tracking and measurement.

Tracks actual vs. expected fill prices in production to measure execution quality.
Implements recommendations from Crypto Trader expert.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Order, Trade
from polytrader.core.types import OrderSide

logger = get_logger(__name__)


@dataclass
class SlippageMeasurement:
    """Slippage measurement for a trade."""

    order_id: str
    """Order ID."""

    market_id: str
    """Market ID."""

    outcome_id: str
    """Outcome ID."""

    expected_price: Decimal
    """Expected fill price (from order or market)."""

    actual_price: Decimal
    """Actual fill price."""

    slippage_bps: float
    """Slippage in basis points (1 bps = 0.01%)."""

    slippage_absolute: Decimal
    """Absolute slippage (actual - expected)."""

    order_side: OrderSide
    """Order side (BUY or SELL)."""

    order_size: Decimal
    """Order size."""

    market_liquidity: Optional[Decimal] = None
    """Market liquidity at time of execution."""

    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """Measurement timestamp."""


@dataclass
class SlippageMetrics:
    """Aggregated slippage metrics."""

    total_trades: int
    """Total number of trades measured."""

    average_slippage_bps: float
    """Average slippage in basis points."""

    p50_slippage_bps: float
    """Median slippage in basis points."""

    p95_slippage_bps: float
    """95th percentile slippage in basis points."""

    p99_slippage_bps: float
    """99th percentile slippage in basis points."""

    max_slippage_bps: float
    """Maximum slippage observed."""

    positive_slippage_count: int
    """Number of trades with positive slippage (better than expected)."""

    negative_slippage_count: int
    """Number of trades with negative slippage (worse than expected)."""

    slippage_by_market: dict[str, float]
    """Average slippage by market ID."""

    slippage_by_size: dict[str, float]
    """Average slippage by order size bucket."""


class SlippageTracker:
    """Track slippage in production trading.
    
    Measures actual vs. expected fill prices to:
    - Monitor execution quality
    - Adjust position sizes based on slippage
    - Alert on high slippage
    - Optimize order routing
    """

    def __init__(self, max_history: int = 10000):
        """Initialize slippage tracker.

        Args:
            max_history: Maximum number of measurements to keep.
        """
        self.max_history = max_history
        self._measurements: list[SlippageMeasurement] = []

    def warm_up_from_db(self, database: "Database") -> int:
        """Load recent trades with slippage data from DB to populate in-memory cache.

        Args:
            database: Database instance.

        Returns:
            Number of measurements loaded.
        """
        from polytrader.data.storage.models import TradeModel

        try:
            with database.session() as session:
                rows = (
                    session.query(TradeModel)
                    .filter(TradeModel.slippage_bps.isnot(None))
                    .order_by(TradeModel.timestamp.desc())
                    .limit(self.max_history)
                    .all()
                )

                for row in reversed(rows):  # oldest first
                    m = SlippageMeasurement(
                        order_id=row.order_id,
                        market_id=row.market_id or "",
                        outcome_id=row.outcome_id or "",
                        expected_price=row.expected_price or Decimal("0"),
                        actual_price=row.price,
                        slippage_bps=row.slippage_bps or 0.0,
                        slippage_absolute=row.price - (row.expected_price or row.price),
                        order_side=OrderSide[row.side],
                        order_size=row.quantity,
                        timestamp=row.timestamp,
                    )
                    self._measurements.append(m)

                loaded = len(rows)
                if loaded:
                    logger.info("slippage_tracker_warmed_up", measurements_loaded=loaded)
                return loaded
        except Exception as e:
            logger.warning("slippage_tracker_warm_up_failed", error=str(e))
            return 0

    def record_trade(
        self,
        order: Order,
        trade: Trade,
        expected_price: Optional[Decimal] = None,
        market_liquidity: Optional[Decimal] = None,
    ) -> SlippageMeasurement:
        """Record slippage for a trade.
        
        Args:
            order: Original order.
            trade: Executed trade.
            expected_price: Expected fill price (uses order.price if None).
            market_liquidity: Market liquidity at execution time.
        
        Returns:
            SlippageMeasurement.
        """
        # Use order price as expected if not provided
        if expected_price is None:
            expected_price = order.price or Decimal("0")

        if expected_price <= 0:
            logger.warning(
                "invalid_expected_price",
                order_id=order.id,
                expected_price=expected_price,
            )
            expected_price = trade.price  # Fallback to actual price

        # Calculate slippage
        slippage_absolute = trade.price - expected_price

        # For BUY: positive slippage is bad (paid more)
        # For SELL: positive slippage is good (received more)
        if order.side == OrderSide.BUY:
            slippage_bps = float(slippage_absolute / expected_price * 10000) if expected_price > 0 else 0.0
        else:  # SELL
            slippage_bps = float(-slippage_absolute / expected_price * 10000) if expected_price > 0 else 0.0

        measurement = SlippageMeasurement(
            order_id=order.id,
            market_id=order.market_id or "",
            outcome_id=order.outcome_id or "",
            expected_price=expected_price,
            actual_price=trade.price,
            slippage_bps=slippage_bps,
            slippage_absolute=slippage_absolute,
            order_side=order.side,
            order_size=order.quantity,
            market_liquidity=market_liquidity,
        )

        self._record_measurement(measurement)

        # Alert on high slippage
        if abs(slippage_bps) > 50:  # > 50 bps = 0.5%
            logger.warning(
                "high_slippage_detected",
                order_id=order.id,
                market_id=order.market_id,
                slippage_bps=slippage_bps,
                expected_price=float(expected_price),
                actual_price=float(trade.price),
            )

        return measurement

    def _record_measurement(self, measurement: SlippageMeasurement) -> None:
        """Record a slippage measurement.
        
        Args:
            measurement: Measurement to record.
        """
        self._measurements.append(measurement)

        # Trim history if needed
        if len(self._measurements) > self.max_history:
            self._measurements = self._measurements[-self.max_history :]

    def get_recent_measurements(
        self,
        market_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[SlippageMeasurement]:
        """Get recent slippage measurements.
        
        Args:
            market_id: Optional market ID filter.
            limit: Maximum number of measurements.
        
        Returns:
            List of recent measurements.
        """
        measurements = self._measurements[-limit:] if limit else self._measurements

        if market_id:
            measurements = [m for m in measurements if m.market_id == market_id]

        return measurements

    def calculate_metrics(
        self,
        market_id: Optional[str] = None,
        since: Optional[datetime] = None,
    ) -> SlippageMetrics:
        """Calculate aggregated slippage metrics.
        
        Args:
            market_id: Optional market ID filter.
            since: Optional time filter.
        
        Returns:
            SlippageMetrics with aggregated statistics.
        """
        measurements = self._measurements

        # Apply filters
        if market_id:
            measurements = [m for m in measurements if m.market_id == market_id]
        if since:
            measurements = [m for m in measurements if m.timestamp >= since]

        if not measurements:
            return SlippageMetrics(
                total_trades=0,
                average_slippage_bps=0.0,
                p50_slippage_bps=0.0,
                p95_slippage_bps=0.0,
                p99_slippage_bps=0.0,
                max_slippage_bps=0.0,
                positive_slippage_count=0,
                negative_slippage_count=0,
                slippage_by_market={},
                slippage_by_size={},
            )

        slippages = [m.slippage_bps for m in measurements]
        slippages_sorted = sorted(slippages)

        # Calculate statistics
        total_trades = len(measurements)
        average_slippage = sum(slippages) / total_trades if total_trades > 0 else 0.0
        p50_slippage = slippages_sorted[len(slippages_sorted) // 2] if slippages_sorted else 0.0
        p95_slippage = slippages_sorted[int(len(slippages_sorted) * 0.95)] if slippages_sorted else 0.0
        p99_slippage = slippages_sorted[int(len(slippages_sorted) * 0.99)] if slippages_sorted else 0.0
        max_slippage = max(slippages) if slippages else 0.0

        positive_count = sum(1 for s in slippages if s > 0)
        negative_count = sum(1 for s in slippages if s < 0)

        # Group by market
        slippage_by_market: dict[str, list[float]] = {}
        for m in measurements:
            if m.market_id not in slippage_by_market:
                slippage_by_market[m.market_id] = []
            slippage_by_market[m.market_id].append(m.slippage_bps)

        market_averages = {
            market: sum(slippages) / len(slippages)
            for market, slippages in slippage_by_market.items()
        }

        # Group by size bucket
        slippage_by_size_bucket: dict[str, list[float]] = {}
        for m in measurements:
            size_bucket = self._get_size_bucket(m.order_size)
            if size_bucket not in slippage_by_size_bucket:
                slippage_by_size_bucket[size_bucket] = []
            slippage_by_size_bucket[size_bucket].append(m.slippage_bps)

        size_averages = {
            bucket: sum(slippages) / len(slippages)
            for bucket, slippages in slippage_by_size_bucket.items()
        }

        return SlippageMetrics(
            total_trades=total_trades,
            average_slippage_bps=average_slippage,
            p50_slippage_bps=p50_slippage,
            p95_slippage_bps=p95_slippage,
            p99_slippage_bps=p99_slippage,
            max_slippage_bps=max_slippage,
            positive_slippage_count=positive_count,
            negative_slippage_count=negative_count,
            slippage_by_market=market_averages,
            slippage_by_size=size_averages,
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

    def get_adjusted_position_size(
        self,
        base_size: Decimal,
        market_id: str,
        order_side: OrderSide,
        target_slippage_bps: float = 20.0,  # Target 20 bps
    ) -> Decimal:
        """Adjust position size based on historical slippage.
        
        Args:
            base_size: Base position size.
            market_id: Market ID.
            order_side: Order side.
            target_slippage_bps: Target slippage in basis points.
        
        Returns:
            Adjusted position size.
        """
        # Get recent slippage for this market
        recent = self.get_recent_measurements(market_id=market_id, limit=50)
        if not recent:
            return base_size  # No data, use base size

        # Filter by side
        side_recent = [m for m in recent if m.order_side == order_side]
        if not side_recent:
            return base_size

        # Calculate average slippage
        avg_slippage = sum(m.slippage_bps for m in side_recent) / len(side_recent)

        # Adjust size: if slippage is high, reduce size
        if avg_slippage > target_slippage_bps:
            # Reduce size proportionally
            adjustment_factor = target_slippage_bps / avg_slippage
            adjusted_size = base_size * Decimal(str(adjustment_factor))
            logger.debug(
                "position_size_adjusted_for_slippage",
                market_id=market_id,
                base_size=float(base_size),
                adjusted_size=float(adjusted_size),
                avg_slippage=avg_slippage,
                target_slippage=target_slippage_bps,
            )
            return adjusted_size

        return base_size

    def check_slippage_threshold(
        self, market_id: str, max_slippage_bps: float = 50.0
    ) -> tuple[bool, float]:
        """Check if market slippage exceeds threshold.
        
        Args:
            market_id: Market ID.
            max_slippage_bps: Maximum acceptable slippage in basis points.
        
        Returns:
            Tuple of (within_threshold, current_avg_slippage).
        """
        metrics = self.calculate_metrics(market_id=market_id)
        within_threshold = metrics.average_slippage_bps <= max_slippage_bps

        if not within_threshold:
            logger.warning(
                "slippage_threshold_exceeded",
                market_id=market_id,
                avg_slippage=metrics.average_slippage_bps,
                threshold=max_slippage_bps,
            )

        return within_threshold, metrics.average_slippage_bps


# Global slippage tracker instance
_global_tracker: Optional["SlippageTracker"] = None


def get_slippage_tracker() -> "SlippageTracker":
    """Get global slippage tracker instance.
    
    Returns:
        Global SlippageTracker instance.
    """
    global _global_tracker
    if _global_tracker is None:
        _global_tracker = SlippageTracker()
    return _global_tracker


def set_slippage_tracker(tracker: "SlippageTracker") -> None:
    """Set global slippage tracker instance.
    
    Args:
        tracker: SlippageTracker instance to use.
    """
    global _global_tracker
    _global_tracker = tracker
