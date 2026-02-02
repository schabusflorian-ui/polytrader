"""
Bet sizing interface for Kelly criterion integration.

Defines interfaces for future Kelly criterion bet sizing engine.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Optional

from polytrader.core.models import Position, Signal
from polytrader.core.models_polymarket import Market, OrderbookSnapshot


@dataclass
class BetSizingRequest:
    """Request for bet sizing calculation.
    
    This is passed to the bet sizing engine (Kelly criterion) to calculate
    optimal position size. The engine combines:
    - Strategy confidence (from strategy analysis)
    - Kelly criterion (optimal bet size based on edge)
    - Risk limits (from risk manager)
    """

    signal: Signal
    """Trading signal."""
    
    strategy_confidence: float
    """Strategy confidence score [0.0, 1.0].
    
    This comes from the strategy's analysis. Higher confidence means
    the strategy is more certain about the signal.
    """
    
    account_equity: Decimal
    """Current account equity."""
    
    market: Market
    """Market being traded."""
    
    current_positions: dict[str, Position]
    """Current positions by market_id."""
    
    entry_price: Decimal
    """Expected entry price."""
    
    win_probability: Optional[float] = None
    """Estimated win probability [0.0, 1.0].
    
    If provided, used by Kelly criterion. If None, Kelly engine will estimate.
    """
    
    expected_payoff: Optional[float] = None
    """Expected payoff ratio.
    
    If provided, used by Kelly criterion. If None, Kelly engine will estimate.
    """
    
    orderbook: Optional[OrderbookSnapshot] = None
    """Current orderbook snapshot.
    
    Used for liquidity analysis, slippage calculation, and market impact.
    If None, engine will use conservative estimates.
    """

    priority: Optional[float] = None
    """Agent 07 market priority (0.0 = avoid, 1.0 = target). Scales Kelly when use_efficiency_aware_sizing."""

    efficiency_score: Optional[float] = None
    """Agent 07 efficiency score (0.0 = inefficient, 1.0 = efficient). Optional for sizing."""

    market_regime: Optional[str] = None
    """Agent 07 MarketRegime (e.g. inefficient, efficient, bot_dominated). For edge context."""

    edge_pct: Optional[float] = None
    """Strategy-reported edge as percentage (e.g. 5.0 = 5%). Used for sizing when present."""

    regime_size_multiplier: Optional[float] = None
    """Strategy-reported regime size multiplier (0–1). Scales Kelly when present (e.g. SEMI_EFFICIENT)."""

    max_hold_hours: Optional[float] = None
    """Suggested max hold in hours for time-based exit. Propagated to order metadata for execution."""


@dataclass
class BetSizingResult:
    """Result from bet sizing engine.
    
    Contains the recommended position size and how it was calculated.
    """

    recommended_size: Decimal
    """Recommended position size in outcome tokens."""
    
    kelly_fraction: float
    """Kelly fraction (0.0 to 1.0).
    
    The fraction of capital that Kelly criterion recommends.
    """
    
    confidence_adjusted: float
    """Confidence-adjusted Kelly fraction.
    
    This is kelly_fraction * strategy_confidence.
    """
    
    risk_metrics: dict[str, Any]
    """Additional risk metrics.
    
    Examples:
        - max_loss: Maximum possible loss
        - expected_return: Expected return
        - sharpe_estimate: Estimated Sharpe ratio
    """
    
    calculation_method: str
    """Method used for calculation (e.g., 'kelly_full', 'kelly_fractional')."""
    
    warnings: list[str] = None
    """Warnings about the calculation (e.g., 'high_risk', 'low_confidence')."""


class BetSizingEngine:
    """Bet sizing engine interface.
    
    This is the interface that the Kelly criterion engine will implement.
    For now, this is a placeholder that will be implemented later.
    """

    def calculate_position_size(
        self, request: BetSizingRequest
    ) -> BetSizingResult:
        """Calculate optimal position size using Kelly criterion.
        
        Args:
            request: Bet sizing request.
        
        Returns:
            Bet sizing result with recommended position size.
        
        Raises:
            NotImplementedError: This is a placeholder for future implementation.
        """
        raise NotImplementedError(
            "BetSizingEngine is a placeholder. Kelly criterion engine will be implemented separately."
        )
