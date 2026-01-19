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

# Try to import metrics module
try:
    from polytrader.observability.metrics import metrics
    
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
        
        timestamp = datetime.utcnow().isoformat()
        
        # Optimization duration
        metrics.histogram(
            "portfolio.hrp.optimization_duration_ms",
            duration_ms,
            tags={"success": str(success).lower(), "timestamp": timestamp},
        )
        
        # Number of positions
        metrics.gauge(
            "portfolio.hrp.n_positions",
            len(allocation.allocations),
            tags={"timestamp": timestamp},
        )
        
        # Total portfolio size
        metrics.gauge(
            "portfolio.hrp.total_size",
            float(allocation.total_size),
            tags={"timestamp": timestamp},
        )
        
        # Weight statistics
        if len(allocation.hrp_weights) > 0:
            metrics.gauge(
                "portfolio.hrp.max_weight",
                float(allocation.hrp_weights.max()),
                tags={"timestamp": timestamp},
            )
            
            metrics.gauge(
                "portfolio.hrp.min_weight",
                float(allocation.hrp_weights.min()),
                tags={"timestamp": timestamp},
            )
            
            metrics.gauge(
                "portfolio.hrp.weight_std",
                float(allocation.hrp_weights.std()),
                tags={"timestamp": timestamp},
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
        timestamp = datetime.utcnow().isoformat()
        
        for category, exposure in exposures.items():
            metrics.gauge(
                "portfolio.category_exposure",
                exposure,
                tags={"category": category, "timestamp": timestamp},
            )
            
            # Alert if over limit (40%)
            if exposure > 0.40:
                metrics.counter(
                    "portfolio.category_exposure_violation",
                    tags={"category": category, "exposure": f"{exposure:.2f}"},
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
        
        timestamp = datetime.utcnow().isoformat()
        
        # Rebalancing counter
        metrics.counter(
            "portfolio.rebalancing.triggered",
            tags={"reason": reason, "timestamp": timestamp},
        )
        
        # Number of trades
        metrics.histogram(
            "portfolio.rebalancing.n_trades",
            n_trades,
            tags={"reason": reason},
        )
        
        # Total trade size
        metrics.histogram(
            "portfolio.rebalancing.total_trade_size",
            float(total_trade_size),
            tags={"reason": reason},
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
        
        timestamp = datetime.utcnow().isoformat()
        
        metrics.gauge(
            "portfolio.variance",
            variance,
            tags={"timestamp": timestamp},
        )
        
        # Standard deviation (sqrt of variance)
        std = variance ** 0.5
        metrics.gauge(
            "portfolio.volatility",
            std,
            tags={"timestamp": timestamp},
        )
        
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
        
        metrics.counter(
            "portfolio.sizing.constraint",
            tags={"method": constraint},
        )
        
        # Size reduction from unconstrained
        max_size = max(hrp_size, kelly_size)
        if max_size > 0:
            reduction = float((max_size - final_size) / max_size)
            
            metrics.histogram(
                "portfolio.sizing.reduction_pct",
                reduction,
                tags={"constraint": constraint},
            )


# Global monitor instance
hrp_monitor = HRPMonitor()
