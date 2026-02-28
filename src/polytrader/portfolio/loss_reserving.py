"""
Loss Reserving - Insurance-Style Position Valuation.

Applies insurance loss reserving concepts to prediction market positions:
- Reserve for potential losses
- Mark-to-model when liquidity is low
- Conservative valuation principles

In insurance:
- Loss reserves = estimated future claim payments
- IBNR = Incurred But Not Reported losses
- Reserve margin = safety buffer

In prediction markets:
- Loss reserve = potential position loss
- Illiquidity adjustment = mark-to-model when market thin
- Reserve margin = buffer for adverse outcomes

Applications:
- More accurate portfolio valuation
- Conservative risk assessment
- Early warning for illiquid positions
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class Position:
    """Position for reserving analysis."""
    market_id: str
    outcome_id: str
    direction: str  # "YES" or "NO"
    size: float  # Dollar amount
    entry_price: float
    current_price: float
    liquidity: float  # Market liquidity
    time_to_resolution_days: float


@dataclass
class ReserveAnalysis:
    """Loss reserve analysis for a position."""
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Position values
    market_value: float  # Value at current market price
    model_value: float  # Value at model-estimated price
    reserve_value: float  # Conservative valuation
    
    # Reserve components
    liquidity_reserve: float  # Reserve for illiquidity
    uncertainty_reserve: float  # Reserve for model uncertainty
    total_reserve: float  # Total reserve amount
    
    # Reserve ratio
    reserve_ratio: float  # reserve / position_size
    
    # Valuation method
    valuation_method: str  # "mark_to_market" or "mark_to_model"
    
    # Warning
    is_illiquid: bool = False
    warning_message: Optional[str] = None


class LossReserving:
    """
    Insurance-style loss reserving for prediction market positions.
    
    Key Concepts:
    1. Mark-to-Market: Use market price when liquidity is sufficient
    2. Mark-to-Model: Use model price when market is illiquid
    3. Reserve Margin: Add buffer for adverse outcomes
    
    Reserve Calculation:
    - Liquidity Reserve = (model_loss - market_loss) * illiquidity_factor
    - Uncertainty Reserve = position_size * uncertainty_factor * time_factor
    - Total Reserve = max(market_loss, model_loss) + uncertainty_reserve
    
    Valuation:
    - If liquidity >= threshold: mark_to_market
    - If liquidity < threshold: mark_to_model
    - Always add reserve margin for conservative valuation
    """
    
    def __init__(
        self,
        liquidity_threshold: float = 1000.0,  # Minimum liquidity for MTM
        reserve_margin_pct: float = 0.05,  # 5% reserve margin
        uncertainty_factor: float = 0.10,  # 10% uncertainty factor
        max_reserve_pct: float = 0.30,  # Maximum reserve as % of position
    ):
        """
        Initialize the LossReserving system.
        
        Args:
            liquidity_threshold: Minimum liquidity for mark-to-market
            reserve_margin_pct: Base reserve margin percentage
            uncertainty_factor: Factor for uncertainty reserve
            max_reserve_pct: Maximum reserve as percentage of position
        """
        self.liquidity_threshold = liquidity_threshold
        self.reserve_margin_pct = reserve_margin_pct
        self.uncertainty_factor = uncertainty_factor
        self.max_reserve_pct = max_reserve_pct
        self.logger = logger
    
    def calculate_reserve(
        self,
        position: Position,
        model_price: Optional[float] = None
    ) -> ReserveAnalysis:
        """
        Calculate loss reserve for a position.
        
        Args:
            position: Position to analyze
            model_price: Model-estimated fair price (optional)
            
        Returns:
            ReserveAnalysis with reserve details
        """
        # Use current price as model price if not provided
        if model_price is None:
            model_price = position.current_price
        
        # Calculate market and model values
        if position.direction == "YES":
            market_value = position.size * (position.current_price / position.entry_price - 1)
            model_value = position.size * (model_price / position.entry_price - 1)
        else:  # NO position
            market_value = position.size * (1 - position.current_price / position.entry_price)
            model_value = position.size * (1 - model_price / position.entry_price)
        
        # Determine valuation method
        is_illiquid = position.liquidity < self.liquidity_threshold
        valuation_method = "mark_to_model" if is_illiquid else "mark_to_market"
        
        # Calculate liquidity reserve
        liquidity_reserve = self._calculate_liquidity_reserve(
            position, model_value, market_value
        )
        
        # Calculate uncertainty reserve
        uncertainty_reserve = self._calculate_uncertainty_reserve(position)
        
        # Total reserve
        total_reserve = liquidity_reserve + uncertainty_reserve
        
        # Cap at maximum
        max_reserve = position.size * self.max_reserve_pct
        total_reserve = min(total_reserve, max_reserve)
        
        # Conservative valuation (use worse of market or model, minus reserve)
        base_value = min(market_value, model_value) if is_illiquid else market_value
        reserve_value = base_value - total_reserve
        
        # Reserve ratio
        reserve_ratio = total_reserve / position.size if position.size > 0 else 0
        
        # Warning
        warning = None
        if is_illiquid:
            warning = f"Position is illiquid (liquidity ${position.liquidity:.0f} < ${self.liquidity_threshold:.0f})"
        elif reserve_ratio > 0.15:
            warning = f"High reserve ratio ({reserve_ratio:.1%}) indicates elevated risk"
        
        return ReserveAnalysis(
            market_id=position.market_id,
            outcome_id=position.outcome_id,
            timestamp=datetime.now(timezone.utc),
            market_value=market_value,
            model_value=model_value,
            reserve_value=reserve_value,
            liquidity_reserve=liquidity_reserve,
            uncertainty_reserve=uncertainty_reserve,
            total_reserve=total_reserve,
            reserve_ratio=reserve_ratio,
            valuation_method=valuation_method,
            is_illiquid=is_illiquid,
            warning_message=warning
        )
    
    def _calculate_liquidity_reserve(
        self,
        position: Position,
        model_value: float,
        market_value: float
    ) -> float:
        """
        Calculate reserve for illiquidity.
        
        Higher when:
        - Liquidity is low
        - Model and market values diverge
        """
        if position.liquidity >= self.liquidity_threshold:
            # Sufficient liquidity - minimal reserve
            return position.size * self.reserve_margin_pct * 0.5
        
        # Illiquidity factor (0-1, higher = more illiquid)
        illiquidity_factor = 1 - (position.liquidity / self.liquidity_threshold)
        
        # Value divergence
        value_diff = abs(model_value - market_value)
        
        # Reserve = base margin + illiquidity adjustment + divergence
        base_reserve = position.size * self.reserve_margin_pct
        illiquidity_adjustment = position.size * illiquidity_factor * 0.10
        divergence_reserve = value_diff * 0.5  # 50% of divergence
        
        return base_reserve + illiquidity_adjustment + divergence_reserve
    
    def _calculate_uncertainty_reserve(
        self,
        position: Position
    ) -> float:
        """
        Calculate reserve for model uncertainty.
        
        Higher when:
        - More time to resolution (more can go wrong)
        - Position is larger
        - Price is near 0.5 (maximum uncertainty)
        """
        # Time factor (more time = more uncertainty)
        time_factor = min(position.time_to_resolution_days / 30, 1.0)
        
        # Price uncertainty (maximum at 0.5)
        price_uncertainty = position.current_price * (1 - position.current_price)
        normalized_uncertainty = price_uncertainty / 0.25  # 0.25 is max at p=0.5
        
        # Combined uncertainty reserve
        uncertainty_reserve = (
            position.size *
            self.uncertainty_factor *
            time_factor *
            normalized_uncertainty
        )
        
        return uncertainty_reserve
    
    def mark_to_model(
        self,
        position: Position,
        model_price: float
    ) -> float:
        """
        Use model price when liquidity is below threshold.
        
        Args:
            position: Position to value
            model_price: Model-estimated fair price
            
        Returns:
            Model-based position value
        """
        if position.direction == "YES":
            return position.size * (model_price / position.entry_price - 1)
        else:
            return position.size * (1 - model_price / position.entry_price)
    
    def calculate_portfolio_reserves(
        self,
        positions: List[Position],
        model_prices: Optional[Dict[str, float]] = None
    ) -> Dict[str, float]:
        """
        Calculate reserves for entire portfolio.
        
        Args:
            positions: List of positions
            model_prices: Optional model prices by market_id
            
        Returns:
            Portfolio-level reserve metrics
        """
        model_prices = model_prices or {}
        
        total_size = 0.0
        total_reserve = 0.0
        total_market_value = 0.0
        total_reserve_value = 0.0
        illiquid_count = 0
        
        for position in positions:
            model_price = model_prices.get(position.market_id)
            analysis = self.calculate_reserve(position, model_price)
            
            total_size += position.size
            total_reserve += analysis.total_reserve
            total_market_value += analysis.market_value
            total_reserve_value += analysis.reserve_value
            
            if analysis.is_illiquid:
                illiquid_count += 1
        
        return {
            "total_position_size": total_size,
            "total_reserve": total_reserve,
            "total_market_value": total_market_value,
            "total_reserve_value": total_reserve_value,
            "aggregate_reserve_ratio": total_reserve / total_size if total_size > 0 else 0,
            "illiquid_position_count": illiquid_count,
            "illiquid_position_pct": illiquid_count / len(positions) if positions else 0,
            "positions_analyzed": len(positions),
        }
    
    def should_mark_to_model(
        self,
        liquidity: float
    ) -> bool:
        """Check if position should be marked to model."""
        return liquidity < self.liquidity_threshold
    
    def get_reserve_recommendation(
        self,
        analysis: ReserveAnalysis
    ) -> str:
        """Get recommendation based on reserve analysis."""
        if analysis.reserve_ratio > 0.20:
            return "HIGH_RISK: Consider reducing position"
        elif analysis.is_illiquid:
            return "ILLIQUID: Mark-to-model applied, exit may be difficult"
        elif analysis.reserve_ratio > 0.10:
            return "ELEVATED_RESERVE: Monitor closely"
        else:
            return "NORMAL: Reserve within acceptable range"
