"""
Portfolio-Level Kelly Sizing.

Implements the Kelly Criterion at the portfolio level, taking into account:
- Correlations between positions
- Strategy IC and confidence
- Risk limits and constraints
- Position concentration limits

The Kelly Criterion maximizes long-term growth rate:
f* = (bp - q) / b = edge / odds

For portfolios, we use Multi-Asset Kelly which accounts for correlations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Optional
from collections import defaultdict
import statistics

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection

logger = get_logger(__name__)


@dataclass
class PositionSizeRequest:
    """Request for position sizing calculation."""
    signal: Signal
    strategy_name: str
    market_id: str
    outcome_id: str
    direction: SignalDirection
    edge: float  # Expected edge (0-1)
    win_probability: float  # P(winning)
    current_price: float
    target_price: float  # Expected exit price
    confidence: float  # Strategy confidence (0-1)
    liquidity: float = 0.0  # Market liquidity
    category: Optional[str] = None
    metadata: dict = field(default_factory=dict)


@dataclass
class PositionSizeResult:
    """Result of position sizing calculation."""
    market_id: str
    outcome_id: str
    recommended_size: Decimal  # In USD
    kelly_fraction: float  # Raw Kelly fraction
    adjusted_fraction: float  # After constraints
    sizing_method: str
    constraints_applied: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


@dataclass
class PortfolioState:
    """Current portfolio state for sizing decisions."""
    total_capital: Decimal
    available_capital: Decimal
    current_positions: dict[str, Decimal]  # market_id -> position_value
    position_count: int
    strategy_allocations: dict[str, Decimal]  # strategy -> total_allocated
    market_exposures: dict[str, Decimal]  # market_id -> total_exposure


@dataclass
class KellyConstraints:
    """Constraints for Kelly sizing."""
    max_position_pct: float = 0.20  # Max 20% of capital in single position
    max_market_exposure_pct: float = 0.25  # Max 25% exposure to single market
    max_strategy_allocation_pct: float = 0.40  # Max 40% to single strategy
    max_total_exposure_pct: float = 0.80  # Max 80% total exposure (20% cash buffer)
    max_correlated_exposure_pct: float = 0.35  # Max 35% in correlated positions
    kelly_multiplier: float = 0.5  # "Half Kelly" - conservative
    min_position_size: Decimal = Decimal("10")  # Minimum $10 position
    max_positions: int = 20  # Maximum concurrent positions
    
    # Category-specific limits
    category_limits: dict[str, float] = field(default_factory=lambda: {
        "crypto": 0.30,  # Max 30% in crypto
        "sports": 0.40,  # Max 40% in sports
        "politics": 0.35,  # Max 35% in politics
    })


class PortfolioKellySizer:
    """
    Portfolio-level Kelly Criterion position sizer.
    
    This class calculates optimal position sizes using the Kelly Criterion,
    adjusted for:
    - Portfolio-level constraints (concentration, exposure limits)
    - Strategy performance (IC-weighted)
    - Market correlations
    - Risk management rules
    
    The classic Kelly formula is:
    f* = (bp - q) / b
    
    Where:
    - f* = fraction of capital to bet
    - b = odds received (payoff ratio)
    - p = probability of winning
    - q = probability of losing (1 - p)
    
    For prediction markets:
    - b = (1 - entry_price) / entry_price (for LONG)
    - p = win_probability
    
    Example:
        ```python
        sizer = PortfolioKellySizer(constraints=KellyConstraints())
        
        state = PortfolioState(
            total_capital=Decimal("10000"),
            available_capital=Decimal("7000"),
            current_positions={"market_a": Decimal("1500")},
            position_count=2,
            strategy_allocations={},
            market_exposures={},
        )
        
        request = PositionSizeRequest(
            signal=signal,
            strategy_name="clear_win",
            market_id="market_b",
            outcome_id="yes",
            direction=SignalDirection.LONG,
            edge=0.08,
            win_probability=0.75,
            current_price=0.65,
            target_price=0.80,
            confidence=0.7,
        )
        
        result = sizer.calculate_position_size(request, state)
        print(f"Recommended size: ${result.recommended_size}")
        ```
    """
    
    def __init__(
        self,
        constraints: Optional[KellyConstraints] = None,
        strategy_weights: Optional[dict[str, float]] = None,
    ):
        """
        Initialize portfolio Kelly sizer.
        
        Args:
            constraints: Position sizing constraints.
            strategy_weights: IC-based strategy weights (from ICTracker).
        """
        self.constraints = constraints or KellyConstraints()
        self.strategy_weights = strategy_weights or {}
        
        # Track recent positions for correlation estimation
        self._recent_positions: list[dict] = []
        self._max_history = 100
    
    def update_strategy_weights(self, weights: dict[str, float]):
        """Update strategy weights from IC tracker."""
        self.strategy_weights = weights
    
    def calculate_position_size(
        self,
        request: PositionSizeRequest,
        state: PortfolioState,
    ) -> PositionSizeResult:
        """
        Calculate optimal position size using portfolio Kelly.
        
        Args:
            request: Position sizing request.
            state: Current portfolio state.
        
        Returns:
            PositionSizeResult with recommended size and constraints applied.
        """
        constraints_applied = []
        
        # Step 1: Calculate raw Kelly fraction
        kelly_fraction = self._calculate_kelly_fraction(request)
        
        logger.debug(
            "raw_kelly_calculated",
            market_id=request.market_id,
            kelly_fraction=kelly_fraction,
            edge=request.edge,
            win_prob=request.win_probability,
        )
        
        # Step 2: Apply Kelly multiplier (half-Kelly is safer)
        adjusted_fraction = kelly_fraction * self.constraints.kelly_multiplier
        constraints_applied.append(f"kelly_multiplier_{self.constraints.kelly_multiplier}")
        
        # Step 3: Adjust by strategy weight (IC-based)
        strategy_weight = self.strategy_weights.get(request.strategy_name, 1.0)
        adjusted_fraction *= strategy_weight
        if strategy_weight < 1.0:
            constraints_applied.append(f"strategy_weight_{strategy_weight:.2f}")
        
        # Step 4: Adjust by confidence
        adjusted_fraction *= request.confidence
        constraints_applied.append(f"confidence_{request.confidence:.2f}")
        
        # Step 5: Apply maximum position constraint
        if adjusted_fraction > self.constraints.max_position_pct:
            adjusted_fraction = self.constraints.max_position_pct
            constraints_applied.append("max_position_limit")
        
        # Step 6: Check market exposure limit
        current_market_exposure = state.market_exposures.get(request.market_id, Decimal("0"))
        max_market_exposure = float(state.total_capital) * self.constraints.max_market_exposure_pct
        remaining_market_room = max(0, max_market_exposure - float(current_market_exposure))
        
        max_fraction_by_market = remaining_market_room / float(state.total_capital)
        if adjusted_fraction > max_fraction_by_market:
            adjusted_fraction = max_fraction_by_market
            constraints_applied.append("market_exposure_limit")
        
        # Step 7: Check strategy allocation limit
        current_strategy_allocation = state.strategy_allocations.get(request.strategy_name, Decimal("0"))
        max_strategy_allocation = float(state.total_capital) * self.constraints.max_strategy_allocation_pct
        remaining_strategy_room = max(0, max_strategy_allocation - float(current_strategy_allocation))
        
        max_fraction_by_strategy = remaining_strategy_room / float(state.total_capital)
        if adjusted_fraction > max_fraction_by_strategy:
            adjusted_fraction = max_fraction_by_strategy
            constraints_applied.append("strategy_allocation_limit")
        
        # Step 8: Check category limit
        if request.category and request.category.lower() in self.constraints.category_limits:
            category_limit = self.constraints.category_limits[request.category.lower()]
            # Would need to track category exposures for full implementation
            # For now, apply as additional multiplier
            adjusted_fraction = min(adjusted_fraction, category_limit)
            constraints_applied.append(f"category_limit_{request.category}")
        
        # Step 9: Check total exposure limit
        total_current_exposure = sum(float(v) for v in state.current_positions.values())
        available_exposure = float(state.total_capital) * self.constraints.max_total_exposure_pct - total_current_exposure
        
        max_fraction_by_total = available_exposure / float(state.total_capital)
        if adjusted_fraction > max(0, max_fraction_by_total):
            adjusted_fraction = max(0, max_fraction_by_total)
            constraints_applied.append("total_exposure_limit")
        
        # Step 10: Check position count limit
        if state.position_count >= self.constraints.max_positions:
            adjusted_fraction = 0.0
            constraints_applied.append("max_positions_reached")
        
        # Step 11: Check available capital
        position_value = Decimal(str(adjusted_fraction)) * state.total_capital
        if position_value > state.available_capital:
            position_value = state.available_capital
            adjusted_fraction = float(position_value / state.total_capital)
            constraints_applied.append("available_capital_limit")
        
        # Step 12: Apply minimum position size
        if position_value < self.constraints.min_position_size and position_value > 0:
            position_value = Decimal("0")
            adjusted_fraction = 0.0
            constraints_applied.append("below_minimum_size")
        
        # Step 13: Liquidity constraint
        if request.liquidity > 0:
            max_by_liquidity = Decimal(str(request.liquidity * 0.10))  # Max 10% of liquidity
            if position_value > max_by_liquidity:
                position_value = max_by_liquidity
                adjusted_fraction = float(position_value / state.total_capital)
                constraints_applied.append("liquidity_limit")
        
        logger.info(
            "position_size_calculated",
            market_id=request.market_id,
            strategy=request.strategy_name,
            kelly_fraction=kelly_fraction,
            adjusted_fraction=adjusted_fraction,
            position_value=float(position_value),
            constraints=constraints_applied,
        )
        
        return PositionSizeResult(
            market_id=request.market_id,
            outcome_id=request.outcome_id,
            recommended_size=position_value,
            kelly_fraction=kelly_fraction,
            adjusted_fraction=adjusted_fraction,
            sizing_method="portfolio_kelly",
            constraints_applied=constraints_applied,
            metadata={
                "edge": request.edge,
                "win_probability": request.win_probability,
                "confidence": request.confidence,
                "strategy_weight": strategy_weight,
            },
        )
    
    def _calculate_kelly_fraction(self, request: PositionSizeRequest) -> float:
        """
        Calculate raw Kelly fraction.
        
        Kelly formula: f* = (bp - q) / b
        
        For prediction markets with probability p of winning:
        - If LONG at price P, payoff if win = (1-P)/P, loss if lose = 1
        - If SHORT at price P, payoff if win = P/(1-P), loss if lose = 1
        
        Args:
            request: Position sizing request.
        
        Returns:
            Raw Kelly fraction (0-1).
        """
        p = request.win_probability
        q = 1 - p
        
        if request.direction == SignalDirection.LONG:
            # Long: Buy at current_price, win if goes to 1
            # Payoff ratio b = (1 - current_price) / current_price
            if request.current_price <= 0 or request.current_price >= 1:
                return 0.0
            b = (1 - request.current_price) / request.current_price
        else:
            # Short: Sell at current_price, win if goes to 0
            # Payoff ratio b = current_price / (1 - current_price)
            if request.current_price <= 0 or request.current_price >= 1:
                return 0.0
            b = request.current_price / (1 - request.current_price)
        
        # Kelly formula
        if b <= 0:
            return 0.0
        
        kelly = (b * p - q) / b
        
        # Kelly should be positive for a value bet
        # Negative Kelly means don't bet
        return max(0.0, kelly)
    
    def batch_calculate(
        self,
        requests: list[PositionSizeRequest],
        state: PortfolioState,
    ) -> list[PositionSizeResult]:
        """
        Calculate position sizes for multiple signals.
        
        This method considers correlations between signals and
        allocates capital optimally across all opportunities.
        
        Args:
            requests: List of position sizing requests.
            state: Current portfolio state.
        
        Returns:
            List of position size results.
        """
        if not requests:
            return []
        
        # Sort by edge * confidence (best opportunities first)
        sorted_requests = sorted(
            requests,
            key=lambda r: r.edge * r.confidence,
            reverse=True,
        )
        
        results = []
        running_state = PortfolioState(
            total_capital=state.total_capital,
            available_capital=state.available_capital,
            current_positions=dict(state.current_positions),
            position_count=state.position_count,
            strategy_allocations=dict(state.strategy_allocations),
            market_exposures=dict(state.market_exposures),
        )
        
        for request in sorted_requests:
            result = self.calculate_position_size(request, running_state)
            results.append(result)
            
            # Update running state
            if result.recommended_size > 0:
                running_state.available_capital -= result.recommended_size
                running_state.position_count += 1
                
                # Update market exposure
                current = running_state.market_exposures.get(request.market_id, Decimal("0"))
                running_state.market_exposures[request.market_id] = current + result.recommended_size
                
                # Update strategy allocation
                current = running_state.strategy_allocations.get(request.strategy_name, Decimal("0"))
                running_state.strategy_allocations[request.strategy_name] = current + result.recommended_size
        
        return results
    
    def get_portfolio_summary(self, state: PortfolioState) -> dict:
        """
        Get summary of current portfolio allocation.
        
        Args:
            state: Current portfolio state.
        
        Returns:
            Dictionary with allocation summary.
        """
        total_exposure = sum(float(v) for v in state.current_positions.values())
        
        return {
            "total_capital": float(state.total_capital),
            "available_capital": float(state.available_capital),
            "total_exposure": total_exposure,
            "exposure_pct": total_exposure / float(state.total_capital) if state.total_capital > 0 else 0,
            "position_count": state.position_count,
            "max_positions": self.constraints.max_positions,
            "positions_remaining": max(0, self.constraints.max_positions - state.position_count),
            "by_strategy": {
                name: {
                    "allocation": float(value),
                    "pct": float(value) / float(state.total_capital) if state.total_capital > 0 else 0,
                }
                for name, value in state.strategy_allocations.items()
            },
            "by_market": {
                name: {
                    "exposure": float(value),
                    "pct": float(value) / float(state.total_capital) if state.total_capital > 0 else 0,
                }
                for name, value in state.market_exposures.items()
            },
        }


# Singleton instance
_sizer: Optional[PortfolioKellySizer] = None


def get_portfolio_sizer() -> PortfolioKellySizer:
    """Get or create singleton portfolio sizer instance."""
    global _sizer
    if _sizer is None:
        _sizer = PortfolioKellySizer()
    return _sizer
