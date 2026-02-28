"""
Portfolio rebalancing manager.

Manages when and how to rebalance the portfolio based on multiple triggers.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Position
from polytrader.portfolio.models import PortfolioAllocation

logger = get_logger(__name__)


class RebalancingManager:
    """
    Manages portfolio rebalancing logic.
    
    Supports multiple rebalancing triggers:
    - Time-based: Rebalance every N days
    - Variance-based: Rebalance if portfolio variance increases significantly
    - Drift-based: Rebalance if weights drift too far from target
    """
    
    def __init__(
        self,
        rebalance_interval_days: int = 7,
        variance_threshold: float = 0.20,
        drift_threshold: float = 0.10,
    ):
        """Initialize rebalancing manager.
        
        Args:
            rebalance_interval_days: Days between rebalances (default 7).
            variance_threshold: Rebalance if variance increases by this much (default 0.20 = 20%).
            drift_threshold: Rebalance if weight drifts by this much (default 0.10 = 10%).
        """
        self.rebalance_interval = rebalance_interval_days
        self.variance_threshold = variance_threshold
        self.drift_threshold = drift_threshold
        
        self._last_rebalance: Optional[datetime] = None
        self._last_portfolio_variance: Optional[float] = None
        self._last_allocation: Optional[PortfolioAllocation] = None
    
    def should_rebalance(
        self,
        current_positions: list[Position],
        target_allocation: Optional[PortfolioAllocation] = None,
        current_portfolio_variance: Optional[float] = None,
    ) -> tuple[bool, Optional[str]]:
        """
        Determine if portfolio should be rebalanced.
        
        Checks three triggers:
        1. Time-based: Every N days
        2. Variance-based: Variance increased by >threshold
        3. Drift-based: Current weights differ from target by >threshold
        
        Args:
            current_positions: Current open positions.
            target_allocation: Target allocation (for drift calculation).
            current_portfolio_variance: Current portfolio variance (for variance trigger).
        
        Returns:
            Tuple of (should_rebalance, reason).
        """
        # Trigger 1: Time-based
        if self._last_rebalance is None:
            return (True, "initial_rebalance")
        
        days_since_rebalance = (datetime.now(timezone.utc) - self._last_rebalance).days
        if days_since_rebalance >= self.rebalance_interval:
            logger.info(
                "rebalance_trigger_time",
                days=days_since_rebalance,
                interval=self.rebalance_interval,
            )
            return (True, "time_based")
        
        # Trigger 2: Variance-based
        if current_portfolio_variance is not None and self._last_portfolio_variance is not None:
            if self._last_portfolio_variance > 0:
                variance_increase = (
                    current_portfolio_variance - self._last_portfolio_variance
                ) / self._last_portfolio_variance
                
                if variance_increase > self.variance_threshold:
                    logger.info(
                        "rebalance_trigger_variance",
                        variance_increase=variance_increase,
                        threshold=self.variance_threshold,
                    )
                    return (True, "variance_increase")
        
        # Trigger 3: Drift-based
        if target_allocation and self._last_allocation:
            drift = self._calculate_weight_drift(
                current_positions,
                target_allocation,
            )
            
            if drift > self.drift_threshold:
                logger.info(
                    "rebalance_trigger_drift",
                    drift=drift,
                    threshold=self.drift_threshold,
                )
                return (True, "weight_drift")
        
        return (False, None)
    
    def _calculate_weight_drift(
        self,
        current_positions: list[Position],
        target_allocation: PortfolioAllocation,
    ) -> float:
        """
        Calculate maximum drift between current and target weights.
        
        Args:
            current_positions: Current positions.
            target_allocation: Target allocation.
        
        Returns:
            Maximum weight drift (0.0 to 1.0).
        """
        if not current_positions:
            return 0.0
        
        # Calculate current weights
        total_value = sum(float(p.quantity) for p in current_positions)
        
        if total_value == 0:
            return 0.0
        
        current_weights = {
            f"{p.market_id}_{p.outcome_id}": float(p.quantity) / total_value
            for p in current_positions
        }
        
        # Get target weights
        target_weights = {
            f"{a.market_id}_{a.outcome_id}": a.hrp_weight
            for a in target_allocation.allocations
        }
        
        # Calculate max drift
        all_keys = set(current_weights.keys()) | set(target_weights.keys())
        
        max_drift = 0.0
        for key in all_keys:
            current_w = current_weights.get(key, 0.0)
            target_w = target_weights.get(key, 0.0)
            drift = abs(current_w - target_w)
            max_drift = max(max_drift, drift)
        
        return max_drift
    
    def record_rebalance(
        self,
        allocation: PortfolioAllocation,
        portfolio_variance: Optional[float] = None,
    ):
        """Record that a rebalance occurred.
        
        Args:
            allocation: New portfolio allocation.
            portfolio_variance: Portfolio variance after rebalance.
        """
        self._last_rebalance = datetime.now(timezone.utc)
        self._last_allocation = allocation
        
        if portfolio_variance is not None:
            self._last_portfolio_variance = portfolio_variance
        
        logger.info(
            "rebalance_recorded",
            timestamp=self._last_rebalance.isoformat(),
            n_positions=len(allocation.allocations),
            total_size=float(allocation.total_size),
            variance=portfolio_variance,
        )
    
    def reset(self):
        """Reset rebalancing state."""
        self._last_rebalance = None
        self._last_portfolio_variance = None
        self._last_allocation = None
        logger.info("rebalancing_state_reset")
