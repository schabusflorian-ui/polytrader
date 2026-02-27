"""
Smart Money Following Strategy - Trades when whales and profitable traders enter markets.

This strategy uses the smart money factor from factor analysis to identify markets
where successful traders are active. It aims to capture alpha by following the
informed traders' positioning.

**Key Insight**: Whale traders and consistently profitable traders often have
better information or models. Following their entry/exit can provide edge.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class SmartMoneyFollowingStrategy(BaseStrategy):
    """
    Follow smart money (whales and profitable traders) into markets.
    
    Signal Logic:
    1. Require high smart money factor (> 0.6)
    2. Require active whale presence (whale_activity_factor > 0.5)
    3. Check market quality (quality_factor > 0.5 to avoid manipulation)
    4. Look for positive flow imbalance (buying pressure)
    5. Trade in direction of smart money flow
    
    Parameters:
    - min_smart_money_factor: Minimum smart money presence (default: 0.6)
    - min_whale_activity: Minimum whale activity level (default: 0.5)
    - min_quality_factor: Minimum market quality (default: 0.5)
    - min_flow_imbalance: Minimum flow imbalance for entry (default: 0.2)
    - confidence_multiplier: Multiplier for factor scores (default: 1.5)
    """
    
    def __init__(
        self,
        min_smart_money_factor: float = 0.6,
        min_whale_activity: float = 0.5,
        min_quality_factor: float = 0.5,
        min_flow_imbalance: float = 0.2,
        confidence_multiplier: float = 1.5,
    ):
        """Initialize Smart Money Following Strategy.
        
        Args:
            min_smart_money_factor: Minimum smart money factor to trade.
            min_whale_activity: Minimum whale activity level.
            min_quality_factor: Minimum quality factor to avoid manipulation.
            min_flow_imbalance: Minimum flow imbalance to enter.
            confidence_multiplier: Multiplier for confidence calculation.
        """
        super().__init__()
        self.name = "smart_money_following"
        self.version = "1.0.0"
        self.description = "Follows smart money (whales and profitable traders) into high-quality markets"
        
        self.min_smart_money_factor = min_smart_money_factor
        self.min_whale_activity = min_whale_activity
        self.min_quality_factor = min_quality_factor
        self.min_flow_imbalance = min_flow_imbalance
        self.confidence_multiplier = confidence_multiplier
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for smart money following opportunities.
        
        Args:
            market: Market to analyze.
            market_data: Market data.
            context: Strategy context (includes factor scores).
        
        Returns:
            Strategy result with signals.
        """
        # Check if factor scores are available
        if not context.factor_scores:
            logger.debug(
                "factors_unavailable_using_fallback",
                strategy=self.name,
                market_id=market.id,
            )
            return self._analyze_without_factors(market, market_data, context)
        
        factors = context.factor_scores
        
        # Filter 1: Check smart money factor
        if factors.smart_money_factor is None or factors.smart_money_factor < self.min_smart_money_factor:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Smart money factor too low: {factors.smart_money_factor}",
            )
        
        # Filter 2: Check whale activity
        if factors.whale_activity_factor is None or factors.whale_activity_factor < self.min_whale_activity:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Whale activity too low: {factors.whale_activity_factor}",
            )
        
        # Filter 3: Check market quality (avoid manipulated markets)
        if factors.quality_factor is not None and factors.quality_factor < self.min_quality_factor:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Market quality too low: {factors.quality_factor}",
            )
        
        # Filter 4: Check flow imbalance (smart money direction)
        if factors.flow_imbalance_factor is None:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason="Flow imbalance not available",
            )
        
        if abs(factors.flow_imbalance_factor) < self.min_flow_imbalance:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Flow imbalance too weak: {factors.flow_imbalance_factor}",
            )
        
        # Determine direction based on flow imbalance
        # Positive flow = buying pressure = LONG
        # Negative flow = selling pressure = SHORT
        direction = SignalDirection.LONG if factors.flow_imbalance_factor > 0 else SignalDirection.SHORT
        
        # Calculate confidence
        # Combine smart money factor, whale activity, and flow strength
        confidence = min(
            1.0,
            (
                factors.smart_money_factor * 0.4 +
                factors.whale_activity_factor * 0.3 +
                abs(factors.flow_imbalance_factor) * 0.3
            ) * self.confidence_multiplier
        )
        
        # Get primary outcome
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason="No outcomes available",
            )
        
        primary_outcome = market_data.all_outcomes[0]
        
        # Calculate estimated probability
        # Start with market price, adjust based on flow direction
        market_price = float(primary_outcome.price or 0.5)
        
        if direction == SignalDirection.LONG:
            # Smart money buying → increase probability estimate
            estimated_probability = min(0.95, market_price + abs(factors.flow_imbalance_factor) * 0.1)
        else:
            # Smart money selling → decrease probability estimate
            estimated_probability = max(0.05, market_price - abs(factors.flow_imbalance_factor) * 0.1)
        
        # Create signal
        signal = Signal(
            market_id=market.id,
            outcome_id=primary_outcome.id,
            direction=direction,
            strength=confidence,
            confidence=confidence,
            metadata={
                "strategy": self.name,
                "smart_money_factor": factors.smart_money_factor,
                "whale_activity_factor": factors.whale_activity_factor,
                "quality_factor": factors.quality_factor,
                "flow_imbalance_factor": factors.flow_imbalance_factor,
                "estimated_probability": estimated_probability,
                "market_price": market_price,
                "fair_value": str(self.estimate_fair_value(market_price, direction, confidence)),
            },
        )

        logger.info(
            "smart_money_signal_generated",
            market_id=market.id,
            direction=direction.value,
            confidence=f"{confidence:.2f}",
            smart_money=f"{factors.smart_money_factor:.2f}",
            whale_activity=f"{factors.whale_activity_factor:.2f}",
            flow_imbalance=f"{factors.flow_imbalance_factor:.2f}",
        )
        
        return StrategyResult(
            strategy_name=self.name,
            market_id=market.id,
            signals=[signal],
            confidence=confidence,
            metadata={
                "factors_used": ["smart_money", "whale_activity", "quality", "flow_imbalance"],
                "estimated_probability": estimated_probability,
            },
        )

    def _analyze_without_factors(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Fallback analysis when factor scores are not available.

        Smart money strategy fundamentally requires factor scores
        (smart_money, whale_activity, flow_imbalance) to identify smart money positioning.
        Without these factors, we cannot generate meaningful signals.
        """
        logger.debug(
            "cannot_analyze_without_factors",
            strategy=self.name,
            market_id=market.id,
            reason="Smart money and flow factors required for smart money strategy",
        )

        return StrategyResult.no_signal(
            strategy_name=self.name,
            market_id=market.id,
            reason="Factor scores required for smart money analysis",
        )
