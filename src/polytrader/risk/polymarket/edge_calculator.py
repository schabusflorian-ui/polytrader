"""
Edge calculation for prediction markets.

Implements true edge calculation (probability - market_price) as recommended by Ed Thorp.
Edge is the difference between our estimated probability and the market-implied probability.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.types import SignalDirection

logger = get_logger(__name__)


@dataclass
class EdgeCalculation:
    """Result of edge calculation."""

    strategy_probability: float
    """Strategy's estimated probability of outcome [0.0, 1.0]."""

    market_price: Decimal
    """Market-implied probability (current price) [0.0, 1.0]."""

    edge: float
    """True edge: strategy_probability - market_price.
    
    Positive edge means we think the market is underpricing the outcome.
    Negative edge means we think the market is overpricing the outcome.
    """

    expected_value: float
    """Expected value of the bet.
    
    For LONG: EV = prob * (1 - price) - (1 - prob) * price
    For SHORT: EV = prob * price - (1 - prob) * (1 - price)
    """

    edge_percentage: float
    """Edge as percentage of market price.
    
    edge_percentage = edge / market_price * 100
    """

    is_value_bet: bool
    """Whether this is a value bet (positive expected value)."""

    min_edge_threshold: float
    """Minimum edge threshold used for filtering."""


class EdgeCalculator:
    """Calculate true edge for prediction market bets.
    
    Edge is the difference between our estimated probability and the market price.
    This is the foundation for proper Kelly bet sizing.
    """

    def __init__(self, min_edge_threshold: float = 5.0):
        """Initialize edge calculator.

        Args:
            min_edge_threshold: Minimum edge percentage to consider a value bet.
                Accepts both decimal form (0.05 = 5%) and percent form (5.0 = 5%).
                Values < 1.0 are auto-normalized to percent form. Default is 5%.
        """
        # Auto-normalize: config files and strategies use decimal form (0.05 = 5%),
        # but edge_percentage comparison is in percent form (5.0 = 5%).
        # Matches the conversion in integrated_strategy_evaluator.py.
        if min_edge_threshold < 1.0:
            logger.debug(
                "edge_threshold_auto_normalized",
                raw=min_edge_threshold,
                normalized=min_edge_threshold * 100.0,
            )
            min_edge_threshold = min_edge_threshold * 100.0
        self.min_edge_threshold = min_edge_threshold

    def calculate_edge(
        self,
        strategy_probability: float,
        market_price: Decimal,
        direction: SignalDirection,
        min_edge_threshold: Optional[float] = None,
    ) -> EdgeCalculation:
        """Calculate true edge for a bet.
        
        Args:
            strategy_probability: Strategy's estimated probability [0.0, 1.0].
            market_price: Current market price (market-implied probability) [0.0, 1.0].
            direction: Signal direction (LONG or SHORT).
            min_edge_threshold: Optional override for minimum edge threshold.
        
        Returns:
            EdgeCalculation with edge, expected value, and value bet status.
        
        Raises:
            ValueError: If probability or price is outside [0.0, 1.0].
        """
        # Validate inputs
        if not 0.0 <= strategy_probability <= 1.0:
            raise ValueError(f"strategy_probability must be in [0.0, 1.0], got {strategy_probability}")
        
        price_float = float(market_price)
        if not 0.0 <= price_float <= 1.0:
            raise ValueError(f"market_price must be in [0.0, 1.0], got {price_float}")

        # Calculate edge (difference between our probability and market price)
        edge = strategy_probability - price_float

        # Calculate expected value based on direction
        if direction == SignalDirection.LONG:
            # Buying at price P, win if outcome occurs
            # Payoff if win: 1 - P (we paid P, get 1 if outcome occurs)
            # Loss if lose: -P (we paid P, get 0 if outcome doesn't occur)
            # EV = prob * (1 - P) - (1 - prob) * P
            expected_value = strategy_probability * (1.0 - price_float) - (1.0 - strategy_probability) * price_float
        else:  # SHORT
            # Selling at price P, win if outcome doesn't occur
            # Payoff if win: P (we received P, pay 0 if outcome doesn't occur)
            # Loss if lose: -(1 - P) (we received P, pay 1 if outcome occurs)
            # EV = prob * P - (1 - prob) * (1 - P)
            expected_value = strategy_probability * price_float - (1.0 - strategy_probability) * (1.0 - price_float)

        # Calculate edge percentage
        if price_float > 0:
            edge_percentage = (edge / price_float) * 100.0
        else:
            edge_percentage = float('inf') if edge > 0 else float('-inf')

        # Check if this is a value bet
        # threshold is in percent form (5.0 = 5%), edge_percentage is also in percent form (5.0 = 5%)
        threshold = min_edge_threshold if min_edge_threshold is not None else self.min_edge_threshold
        is_value_bet = expected_value > 0 and abs(edge_percentage) >= threshold

        # Zero edge detection and warning
        if abs(edge) < 0.0001:  # Essentially zero
            logger.warning(
                "zero_edge_detected",
                strategy_prob=strategy_probability,
                market_price=price_float,
                edge=edge,
                edge_pct=edge_percentage,
                warning="Strategy probability equals market price - no edge detected. This may indicate insufficient data for probability estimation.",
            )

        if abs(edge_percentage) > 100.0:
            logger.warning(
                "extreme_edge_detected",
                strategy_prob=strategy_probability,
                market_price=price_float,
                edge_pct=edge_percentage,
                direction=direction.value,
            )

        logger.debug(
            "edge_calculated",
            strategy_prob=strategy_probability,
            market_price=price_float,
            edge=edge,
            edge_pct=edge_percentage,
            expected_value=expected_value,
            is_value_bet=is_value_bet,
            direction=direction.value,
        )

        return EdgeCalculation(
            strategy_probability=strategy_probability,
            market_price=market_price,
            edge=edge,
            expected_value=expected_value,
            edge_percentage=edge_percentage,
            is_value_bet=is_value_bet,
            min_edge_threshold=threshold,
        )

    def calculate_binary_kelly_fraction(
        self,
        edge_calculation: EdgeCalculation,
        direction: SignalDirection,
    ) -> float:
        """Calculate Kelly fraction for binary outcome.
        
        For binary outcomes, Kelly fraction is:
        f = (p - q) / b
        
        Where:
        - p = win probability
        - q = 1 - p = lose probability
        - b = odds ratio
        
        For LONG: b = (1 - price) / price
        For SHORT: b = price / (1 - price)
        
        Args:
            edge_calculation: Edge calculation result.
            direction: Signal direction.
        
        Returns:
            Kelly fraction [0.0, 1.0]. Negative values indicate no bet.
        """
        prob = edge_calculation.strategy_probability
        price = float(edge_calculation.market_price)
        
        if direction == SignalDirection.LONG:
            # Buying: odds ratio = (1 - price) / price
            if price <= 0 or price >= 1:
                return 0.0
            odds_ratio = (1.0 - price) / price
            # Kelly: f = (p - q) / b = (p - (1-p)) / b = (2p - 1) / b
            kelly = (prob - (1.0 - prob)) / odds_ratio
            # Simplified: f = (2p - 1) * price / (1 - price)
            kelly = (2.0 * prob - 1.0) * price / (1.0 - price)
        else:  # SHORT
            # Selling: odds ratio = price / (1 - price)
            if price <= 0 or price >= 1:
                return 0.0
            odds_ratio = price / (1.0 - price)
            # Kelly: f = (p - q) / b
            # For SHORT, we win if outcome doesn't occur, so p = 1 - prob
            kelly = ((1.0 - prob) - prob) / odds_ratio
            # Simplified: f = (1 - 2p) * (1 - price) / price
            kelly = (1.0 - 2.0 * prob) * (1.0 - price) / price

        # Clamp to [0, 1] - negative means no bet
        kelly = max(0.0, min(1.0, kelly))

        logger.debug(
            "kelly_fraction_calculated",
            kelly_fraction=kelly,
            direction=direction.value,
            prob=prob,
            price=price,
        )

        return kelly

    def filter_by_edge(
        self,
        edge_calculations: list[EdgeCalculation],
        min_edge_threshold: Optional[float] = None,
    ) -> list[EdgeCalculation]:
        """Filter edge calculations by minimum edge threshold.
        
        Args:
            edge_calculations: List of edge calculations.
            min_edge_threshold: Optional override for minimum edge threshold.
        
        Returns:
            Filtered list of value bets.
        """
        threshold = min_edge_threshold or self.min_edge_threshold
        value_bets = [
            calc for calc in edge_calculations
            if calc.is_value_bet and abs(calc.edge_percentage) >= threshold
        ]

        logger.debug(
            "edge_filtered",
            input_count=len(edge_calculations),
            output_count=len(value_bets),
            threshold=threshold,
        )

        return value_bets
