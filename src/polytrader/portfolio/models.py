"""
Data models for portfolio construction.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

import numpy as np


@dataclass
class PortfolioConstraints:
    """Constraints for portfolio optimization.
    
    Attributes:
        min_weight: Minimum weight per position (e.g., 0.02 = 2%).
        max_weight: Maximum weight per position (e.g., 0.25 = 25%).
        max_category_weight: Maximum weight per category (e.g., {'politics': 0.40}).
        max_total_exposure: Maximum total portfolio exposure (e.g., 1.0 = 100%).
    """
    
    min_weight: Optional[float] = None
    max_weight: Optional[float] = None
    max_category_weight: Optional[dict[str, float]] = None
    max_total_exposure: float = 1.0


@dataclass
class PositionAllocation:
    """Allocation for a single position.
    
    Attributes:
        market_id: Market identifier.
        outcome_id: Outcome identifier.
        size: Dollar size of position.
        hrp_weight: Weight assigned by HRP (0.0 to 1.0).
        kelly_fraction: Kelly fraction for this position.
        category: Market category (e.g., 'politics', 'crypto').
    """
    
    market_id: str
    outcome_id: str
    size: Decimal
    hrp_weight: float
    kelly_fraction: float
    category: Optional[str] = None
    
    @property
    def weight(self) -> float:
        """Effective weight in portfolio (hrp_weight)."""
        return self.hrp_weight


@dataclass
class PortfolioAllocation:
    """Complete portfolio allocation.
    
    Attributes:
        allocations: List of position allocations.
        total_size: Total dollar size of portfolio.
        hrp_weights: HRP weight vector (numpy array).
        timestamp: Timestamp when allocation was created.
        rebalance_reason: Reason for rebalancing (if applicable).
    """
    
    allocations: list[PositionAllocation]
    total_size: Decimal
    hrp_weights: np.ndarray
    timestamp: Optional[str] = None
    rebalance_reason: Optional[str] = None
    
    def get_category_exposure(self) -> dict[str, Decimal]:
        """Get exposure by category.
        
        Returns:
            Dictionary of category -> total exposure.
        """
        exposure_by_category: dict[str, Decimal] = {}
        
        for alloc in self.allocations:
            if alloc.category:
                if alloc.category not in exposure_by_category:
                    exposure_by_category[alloc.category] = Decimal(0)
                exposure_by_category[alloc.category] += alloc.size
        
        return exposure_by_category
    
    def get_category_weights(self) -> dict[str, float]:
        """Get weights by category.
        
        Returns:
            Dictionary of category -> weight (0.0 to 1.0).
        """
        if self.total_size == 0:
            return {}
        
        exposure = self.get_category_exposure()
        return {
            category: float(exp / self.total_size)
            for category, exp in exposure.items()
        }
