"""
Strategy context model.

Provides context information to strategies about account state, positions, and risk limits.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.core.models import Position
from polytrader.signals.polymarket.market_conditions import MarketConditions


@dataclass
class RiskLimits:
    """Risk limits for strategy context."""

    max_position_size: Decimal
    """Maximum position size allowed."""
    
    max_category_exposure: Decimal
    """Maximum exposure per market category."""
    
    risk_per_trade: Decimal
    """Risk per trade as percentage of equity."""
    
    max_drawdown: Decimal
    """Maximum drawdown threshold."""


@dataclass
class StrategyContext:
    """Context provided to strategies during analysis.
    
    This context gives strategies information about:
    - Account state (equity, available capital)
    - Current positions
    - Risk limits
    - Market conditions (from meta-strategy)
    
    Strategies can use this context to:
    - Avoid over-leveraging
    - Consider existing positions
    - Adjust confidence based on available capital
    - Respect risk limits
    """

    account_equity: Decimal
    """Current account equity."""
    
    current_positions: dict[str, Position]
    """Current positions by market_id.
    
    Strategies can check if they already have positions in a market
    and adjust their signals accordingly.
    """
    
    risk_limits: RiskLimits
    """Risk management limits."""
    
    market_conditions: Optional[MarketConditions] = None
    """Market conditions analyzed by meta-strategy.
    
    None if meta-strategy hasn't analyzed yet.
    """
    
    available_capital: Decimal = Decimal("0")
    """Available capital for new positions.
    
    Calculated as: account_equity - margin_used
    """
    
    def get_position(self, market_id: str) -> Optional[Position]:
        """Get position for a specific market.
        
        Args:
            market_id: Market ID to check.
            
        Returns:
            Position if exists, None otherwise.
        """
        return self.current_positions.get(market_id)
    
    def has_position(self, market_id: str) -> bool:
        """Check if there's an existing position in a market.
        
        Args:
            market_id: Market ID to check.
            
        Returns:
            True if position exists.
        """
        return market_id in self.current_positions
