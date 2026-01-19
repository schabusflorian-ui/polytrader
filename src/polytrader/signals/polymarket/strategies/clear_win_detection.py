"""
Clear Win Detection Strategy.

Identifies markets where one outcome is heavily favored:
- Low margin between outcomes (one outcome clearly winning)
- High probability, low price (market inefficiency)
- Exploits clear mispricing opportunities
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.risk.polymarket.edge_calculator import EdgeCalculator
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class ClearWinDetection(BaseStrategy):
    """Clear win detection strategy.
    
    This strategy identifies markets where one outcome is heavily favored
    but the market price doesn't fully reflect this. It looks for:
    - Low margin between outcomes (one outcome clearly winning)
    - High probability outcome with low price (mispricing)
    - Clear market inefficiencies
    
    Strategy Logic:
    1. Check all outcomes for the market
    2. Calculate margin between outcomes
    3. Identify if one outcome is heavily favored (low margin)
    4. Check if favored outcome has high probability but low price
    5. Generate signal if clear mispricing detected
    
    Example:
        ```python
        strategy = ClearWinDetection(
            max_margin=0.15,  # Max 15% margin between outcomes
            min_probability=0.75,  # Favored outcome must be >75% likely
            min_edge_threshold=0.05,
        )
        
        result = strategy.analyze(market, market_data, context)
        ```
    """

    def __init__(
        self,
        max_margin: float = 0.15,
        min_probability: float = 0.75,
        min_edge_threshold: float = 0.05,
        min_liquidity: Decimal = Decimal("10000"),
    ):
        """Initialize clear win detection strategy.
        
        Args:
            max_margin: Maximum margin between outcomes (default 0.15 = 15%).
                       Lower = more clear winner.
            min_probability: Minimum probability for favored outcome (default 0.75).
            min_edge_threshold: Minimum edge percentage to consider (default 5%).
            min_liquidity: Minimum market liquidity in USD (default $10k).
        """
        self.max_margin = max_margin
        self.min_probability = min_probability
        self.min_edge_threshold = min_edge_threshold
        self.min_liquidity = min_liquidity
        self.edge_calculator = EdgeCalculator(min_edge_threshold=min_edge_threshold)

    @property
    def name(self) -> str:
        """Strategy name."""
        return "clear_win_detection"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"

    def _calculate_margin(self, prices: list[float]) -> float:
        """Calculate margin between highest and second-highest price.
        
        Args:
            prices: List of outcome prices.
        
        Returns:
            Margin as float (0.0 to 1.0).
        """
        if len(prices) < 2:
            return 1.0  # Only one outcome = 100% margin
        
        sorted_prices = sorted(prices, reverse=True)
        highest = sorted_prices[0]
        second_highest = sorted_prices[1] if len(sorted_prices) > 1 else 0.0
        
        # Margin = difference between top two outcomes
        margin = highest - second_highest
        
        return margin

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market and detect clear win opportunities.
        
        Args:
            market: Market to analyze.
            market_data: Market data (should contain outcomes).
            context: Strategy context.
        
        Returns:
            Strategy result with signals if clear win detected.
        """
        signals = []
        confidence = 0.0

        # Check if we have outcomes
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            logger.debug(
                "no_outcomes",
                market_id=market.id,
                strategy=self.name,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "no_outcomes"},
                metadata={},
                timestamp=datetime.utcnow(),
            )

        # Check liquidity
        if market.liquidity and market.liquidity < self.min_liquidity:
            logger.debug(
                "insufficient_liquidity",
                market_id=market.id,
                liquidity=float(market.liquidity),
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"liquidity": "insufficient"},
                metadata={},
                timestamp=datetime.utcnow(),
            )

        # Get all outcome prices
        outcome_prices = []
        for outcome in market_data.all_outcomes:
            price = float(outcome.price)
            if 0 < price < 1:  # Valid price range
                outcome_prices.append((outcome, price))

        if len(outcome_prices) < 2:
            # Need at least 2 outcomes to calculate margin
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "insufficient_outcomes"},
                metadata={},
                timestamp=datetime.utcnow(),
            )

        # Sort by price (highest first)
        outcome_prices.sort(key=lambda x: x[1], reverse=True)
        
        # Get top outcome (favored outcome)
        top_outcome, top_price = outcome_prices[0]
        second_price = outcome_prices[1][1] if len(outcome_prices) > 1 else 0.0
        
        # Calculate margin
        margin = top_price - second_price

        # Check if margin is low enough (clear winner)
        if margin > self.max_margin:
            logger.debug(
                "margin_too_high",
                market_id=market.id,
                margin=margin,
                max_margin=self.max_margin,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"margin": "too_high"},
                metadata={
                    "margin": str(margin),
                    "top_price": str(top_price),
                },
                timestamp=datetime.utcnow(),
            )

        # Check if top outcome has sufficient probability
        if top_price < self.min_probability:
            logger.debug(
                "probability_too_low",
                market_id=market.id,
                top_price=top_price,
                min_probability=self.min_probability,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"probability": "too_low"},
                metadata={
                    "top_price": str(top_price),
                    "min_probability": str(self.min_probability),
                },
                timestamp=datetime.utcnow(),
            )

        # Estimate true probability (for binary markets, if top outcome is >75%,
        # it's likely even higher in reality due to market inefficiency)
        # Use a conservative estimate: true_prob = top_price * 1.1 (max 0.95)
        estimated_true_prob = min(0.95, top_price * 1.1)
        
        # Calculate edge
        edge_calc = self.edge_calculator.calculate_edge(
            strategy_probability=estimated_true_prob,
            market_price=Decimal(str(top_price)),
            direction=SignalDirection.LONG,
            min_edge_threshold=self.min_edge_threshold,
        )

        # Check if this is a value bet
        if not edge_calc.is_value_bet:
            logger.debug(
                "not_value_bet",
                market_id=market.id,
                edge=edge_calc.edge_percentage,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"edge": "insufficient"},
                metadata={
                    "estimated_prob": str(estimated_true_prob),
                    "market_price": str(top_price),
                    "edge_pct": str(edge_calc.edge_percentage),
                },
                timestamp=datetime.utcnow(),
            )

        # Generate signal for the favored outcome
        # Signal strength based on margin (lower margin = stronger signal)
        # and edge percentage
        margin_factor = 1.0 - (margin / self.max_margin)  # 0 to 1, higher is better
        edge_factor = min(1.0, abs(edge_calc.edge_percentage) / 20.0)  # Scale edge
        signal_strength = (margin_factor * 0.5 + edge_factor * 0.5)
        confidence = min(1.0, signal_strength)

        signal = Signal(
            market_id=market.id,
            outcome_id=top_outcome.id,  # Use actual outcome ID!
            direction=SignalDirection.LONG,
            strength=signal_strength,
            source=self.name,
            metadata={
                "estimated_prob": str(estimated_true_prob),
                "market_price": str(top_price),
                "margin": str(margin),
                "edge": str(edge_calc.edge),
                "edge_pct": str(edge_calc.edge_percentage),
                "expected_value": str(edge_calc.expected_value),
            },
        )

        signals.append(signal)

        logger.info(
            "clear_win_signal_generated",
            market_id=market.id,
            outcome_id=top_outcome.id,
            top_price=top_price,
            margin=margin,
            edge=edge_calc.edge_percentage,
            confidence=confidence,
        )

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "condition": "clear_win",
                "margin": margin,
                "top_probability": top_price,
                "edge_pct": edge_calc.edge_percentage,
            },
            metadata={
                "estimated_prob": str(estimated_true_prob),
                "market_price": str(top_price),
                "margin": str(margin),
                "edge": str(edge_calc.edge),
                "edge_pct": str(edge_calc.edge_percentage),
                "expected_value": str(edge_calc.expected_value),
                "second_price": str(second_price),
            },
            timestamp=datetime.utcnow(),
        )
