"""
Strategy context model.

Provides context information to strategies about account state, positions, and risk limits.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional, TYPE_CHECKING

from polytrader.core.models import Position
from polytrader.signals.polymarket.market_conditions import MarketConditions

if TYPE_CHECKING:
    from polytrader.analytics.factors.factor_calculator import MarketFactors
    from polytrader.analytics.ic_calculator import ICAnalysis
    from polytrader.portfolio.strategy_context import PortfolioState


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
    
    portfolio_state: Optional["PortfolioState"] = None
    """Portfolio state for HRP-aware strategies.
    
    Provides visibility into category exposures, portfolio variance,
    and rebalancing status. Strategies can use this to self-regulate
    and avoid generating signals in crowded categories.
    
    Available when HRP portfolio optimization is enabled.
    """
    
    # Factor analysis enrichment (optional)
    factor_scores: Optional["MarketFactors"] = None
    """Factor scores for the current market (smart money, whale activity, quality, etc.).
    
    Available when factor analysis is enabled in TradePlanner.
    Provides access to 17+ factors including:
    - Smart money factor (whale/profitable trader presence)
    - Whale activity factor (large trader interest)
    - Quality factor (resolution quality)
    - Flow imbalance (buy/sell pressure)
    - Orderbook pressure (bid/ask depth imbalance)
    - Correlation factor (correlation to related markets)
    """
    
    correlation_to_portfolio: Optional[float] = None
    """Correlation between this market and existing portfolio.
    
    Available when correlation analysis is enabled.
    Range: -1.0 to 1.0
    """
    
    ic_metrics: Optional["ICAnalysis"] = None
    """IC metrics for the strategy being used (if available).
    
    Provides information about the strategy's predictive power:
    - IC (Information Coefficient)
    - Statistical significance
    - Win rate
    - Sharpe ratio
    """

    # Agent 08 time decay / convergence (optional)
    convergence_rate: Optional[float] = None
    """Expected price convergence rate (price change per hour). Set when entry timing is used."""
    optimal_entry_window: Optional[tuple[datetime, datetime]] = None
    """(earliest, latest) recommended entry window. Set when entry timing is used."""
    expected_hold_time: Optional[timedelta] = None
    """Expected hold time for positions in this market. Set when entry timing is used."""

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
