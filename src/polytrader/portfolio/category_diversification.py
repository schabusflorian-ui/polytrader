"""
Category diversification filter.

Enforces maximum exposure per category to prevent concentration risk.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.portfolio.models import PortfolioAllocation

logger = get_logger(__name__)


class CategoryDiversificationFilter:
    """
    Ensures portfolio is diversified across categories.
    
    Enforces maximum exposure per category (e.g., politics, crypto, sports).
    If a category exceeds limits, scales down all positions in that category
    proportionally.
    """
    
    def __init__(
        self,
        max_category_exposure: Optional[dict[str, float]] = None,
        default_max_exposure: float = 0.40,
    ):
        """Initialize category diversification filter.
        
        Args:
            max_category_exposure: Dict of category -> max exposure (e.g., {'politics': 0.35}).
            default_max_exposure: Default max exposure for unlisted categories (default 0.40 = 40%).
        """
        self.max_category_exposure = max_category_exposure or {}
        self.default_max_exposure = default_max_exposure
    
    def apply_category_limits(
        self,
        allocation: PortfolioAllocation,
        markets: dict[str, Market],
    ) -> PortfolioAllocation:
        """
        Apply category exposure limits to allocation.
        
        If a category exceeds max exposure, scales down all positions in that category
        proportionally to meet the limit.
        
        Args:
            allocation: Portfolio allocation to filter.
            markets: Dictionary of market_id -> Market.
        
        Returns:
            Filtered portfolio allocation.
        """
        if not allocation.allocations:
            return allocation
        
        # Group allocations by category
        allocations_by_category = defaultdict(list)
        
        for alloc in allocation.allocations:
            # Get category from allocation or market
            category = alloc.category
            if not category:
                market = markets.get(alloc.market_id)
                if market:
                    category = market.category
            
            if not category:
                category = "uncategorized"
            
            allocations_by_category[category].append(alloc)
        
        # Check and adjust category exposures
        total_allocation = allocation.total_size
        adjusted_allocations = []
        
        if total_allocation == 0:
            return allocation
        
        for category, cat_allocations in allocations_by_category.items():
            # Calculate current category exposure
            category_size = sum(a.size for a in cat_allocations)
            category_exposure = float(category_size / total_allocation)
            
            # Get max exposure for this category
            max_exposure = self.max_category_exposure.get(
                category,
                self.default_max_exposure,
            )
            
            # Check if exceeds limit
            if category_exposure > max_exposure:
                # Scale down category
                scale_factor = max_exposure / category_exposure
                
                logger.warning(
                    "category_exposure_exceeded",
                    category=category,
                    current_exposure=category_exposure,
                    max_exposure=max_exposure,
                    scale_factor=scale_factor,
                )
                
                # Apply scale factor to all positions in category
                for alloc in cat_allocations:
                    alloc.size = Decimal(str(float(alloc.size) * scale_factor))
                    # Note: hrp_weight and kelly_fraction remain unchanged
                    # (they represent the original optimization results)
            
            adjusted_allocations.extend(cat_allocations)
        
        # Recalculate total size
        new_total_size = sum(a.size for a in adjusted_allocations)
        
        logger.info(
            "category_limits_applied",
            n_categories=len(allocations_by_category),
            original_total=float(allocation.total_size),
            adjusted_total=float(new_total_size),
        )
        
        return PortfolioAllocation(
            allocations=adjusted_allocations,
            total_size=new_total_size,
            hrp_weights=allocation.hrp_weights,
            timestamp=allocation.timestamp,
            rebalance_reason=allocation.rebalance_reason,
        )
    
    def get_category_exposures(
        self,
        allocation: PortfolioAllocation,
        markets: dict[str, Market],
    ) -> dict[str, float]:
        """Get current category exposures.
        
        Args:
            allocation: Portfolio allocation.
            markets: Dictionary of markets.
        
        Returns:
            Dict of category -> exposure (0.0 to 1.0).
        """
        if not allocation.allocations or allocation.total_size == 0:
            return {}
        
        # Group by category
        category_sizes = defaultdict(lambda: Decimal(0))
        
        for alloc in allocation.allocations:
            category = alloc.category
            if not category:
                market = markets.get(alloc.market_id)
                if market:
                    category = market.category
            
            if not category:
                category = "uncategorized"
            
            category_sizes[category] += alloc.size
        
        # Convert to exposures
        exposures = {
            category: float(size / allocation.total_size)
            for category, size in category_sizes.items()
        }
        
        return exposures
    
    def validate_exposures(
        self,
        allocation: PortfolioAllocation,
        markets: dict[str, Market],
    ) -> tuple[bool, list[str]]:
        """Validate that category exposures are within limits.
        
        Args:
            allocation: Portfolio allocation.
            markets: Dictionary of markets.
        
        Returns:
            Tuple of (is_valid, list of violations).
        """
        exposures = self.get_category_exposures(allocation, markets)
        violations = []
        
        for category, exposure in exposures.items():
            max_exposure = self.max_category_exposure.get(
                category,
                self.default_max_exposure,
            )
            
            if exposure > max_exposure:
                violations.append(
                    f"{category}: {exposure:.1%} exceeds {max_exposure:.1%}"
                )
        
        is_valid = len(violations) == 0
        
        return (is_valid, violations)
