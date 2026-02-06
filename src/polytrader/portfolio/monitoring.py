"""
HRP Portfolio Monitoring Metrics.

Observability metrics for HRP portfolio optimization to track in production.
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.portfolio.models import PortfolioAllocation

logger = get_logger(__name__)

# Try to import metrics module — uses get_counter/get_gauge/get_histogram API
try:
    from polytrader.observability.metrics import get_counter, get_gauge, get_histogram

    METRICS_AVAILABLE = True
except ImportError:
    METRICS_AVAILABLE = False
    logger.warning("observability_metrics_unavailable")


class HRPMonitor:
    """Monitor HRP portfolio optimization metrics."""

    def __init__(self):
        """Initialize monitor."""
        self.enabled = METRICS_AVAILABLE

    def record_optimization(
        self,
        allocation: PortfolioAllocation,
        duration_ms: float,
        success: bool = True,
    ):
        """Record HRP optimization event.

        Args:
            allocation: Portfolio allocation.
            duration_ms: Optimization duration in milliseconds.
            success: Whether optimization succeeded.
        """
        if not self.enabled:
            return

        labels = {"success": str(success).lower()}

        # Optimization duration
        get_histogram("portfolio.hrp.optimization_duration_ms").observe(
            duration_ms, labels=labels,
        )

        # Number of positions
        get_gauge("portfolio.hrp.n_positions").set(
            len(allocation.allocations),
        )

        # Total portfolio size
        get_gauge("portfolio.hrp.total_size").set(
            float(allocation.total_size),
        )

        # Weight statistics
        if len(allocation.hrp_weights) > 0:
            get_gauge("portfolio.hrp.max_weight").set(
                float(allocation.hrp_weights.max()),
            )

            get_gauge("portfolio.hrp.min_weight").set(
                float(allocation.hrp_weights.min()),
            )

            get_gauge("portfolio.hrp.weight_std").set(
                float(allocation.hrp_weights.std()),
            )

        logger.info(
            "hrp_optimization_recorded",
            n_positions=len(allocation.allocations),
            total_size=float(allocation.total_size),
            duration_ms=duration_ms,
            success=success,
        )

    def record_category_exposure(
        self,
        allocation: PortfolioAllocation,
        markets: dict,
    ):
        """Record category exposure metrics.

        Args:
            allocation: Portfolio allocation.
            markets: Dictionary of markets.
        """
        if not self.enabled:
            return

        exposures = allocation.get_category_weights()

        for category, exposure in exposures.items():
            get_gauge("portfolio.category_exposure").set(
                exposure,
                labels={"category": category},
            )

            # Alert if over limit (40%)
            if exposure > 0.40:
                get_counter("portfolio.category_exposure_violation").inc(
                    labels={"category": category, "exposure": f"{exposure:.2f}"},
                )

                logger.warning(
                    "category_exposure_exceeded",
                    category=category,
                    exposure=exposure,
                    limit=0.40,
                )

        logger.debug(
            "category_exposures_recorded",
            n_categories=len(exposures),
            exposures=exposures,
        )

    def record_rebalancing(
        self,
        reason: str,
        n_trades: int,
        total_trade_size: Decimal,
    ):
        """Record rebalancing event.

        Args:
            reason: Rebalancing reason (time_based, variance_increase, weight_drift).
            n_trades: Number of trades executed.
            total_trade_size: Total size of trades.
        """
        if not self.enabled:
            return

        labels = {"reason": reason}

        # Rebalancing counter
        get_counter("portfolio.rebalancing.triggered").inc(labels=labels)

        # Number of trades
        get_histogram("portfolio.rebalancing.n_trades").observe(
            n_trades, labels=labels,
        )

        # Total trade size
        get_histogram("portfolio.rebalancing.total_trade_size").observe(
            float(total_trade_size), labels=labels,
        )

        logger.info(
            "rebalancing_recorded",
            reason=reason,
            n_trades=n_trades,
            total_trade_size=float(total_trade_size),
        )

    def record_portfolio_variance(
        self,
        variance: float,
    ):
        """Record portfolio variance.

        Args:
            variance: Portfolio variance.
        """
        if not self.enabled:
            return

        get_gauge("portfolio.variance").set(variance)

        # Standard deviation (sqrt of variance)
        std = variance ** 0.5
        get_gauge("portfolio.volatility").set(std)

        logger.debug(
            "portfolio_variance_recorded",
            variance=variance,
            volatility=std,
        )

    def record_hrp_vs_kelly(
        self,
        hrp_size: Decimal,
        kelly_size: Decimal,
        final_size: Decimal,
    ):
        """Record HRP vs Kelly sizing comparison.

        Args:
            hrp_size: Size suggested by HRP.
            kelly_size: Size suggested by Kelly.
            final_size: Final size used (min of both).
        """
        if not self.enabled:
            return

        # Which sizing method was the constraint?
        constraint = "hrp" if hrp_size < kelly_size else "kelly"

        get_counter("portfolio.sizing.constraint").inc(
            labels={"method": constraint},
        )

        # Size reduction from unconstrained
        max_size = max(hrp_size, kelly_size)
        if max_size > 0:
            reduction = float((max_size - final_size) / max_size)

            get_histogram("portfolio.sizing.reduction_pct").observe(
                reduction, labels={"constraint": constraint},
            )


# Global monitor instance
hrp_monitor = HRPMonitor()
