"""
Quality Market Selector Strategy - Filters for high-quality, low-manipulation-risk markets.

This strategy uses quality and manipulation risk factors to identify clean markets
with reliable resolution history. It combines quality filtering with momentum signals.

**Key Insight**: Not all prediction markets are created equal. Markets with clean
resolution history and low manipulation risk offer better risk-adjusted returns.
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


class QualityMarketSelectorStrategy(BaseStrategy):
    """
    Select high-quality markets with momentum signals.
    
    Signal Logic:
    1. Filter for high quality factor (> 0.7)
    2. Filter out high manipulation risk (< 0.3)
    3. Look for positive momentum (> 2%)
    4. Check liquidity is adequate
    5. Use market profitability factor as additional confirmation
    
    Parameters:
    - min_quality_factor: Minimum quality factor (default: 0.7)
    - max_manipulation_risk: Maximum manipulation risk (default: 0.3)
    - min_momentum_pct: Minimum 7-day momentum % (default: 2.0)
    - min_market_profitability: Minimum historical profitability (default: 0.3)
    - use_profitability_filter: Whether to require profitability data (default: False)
    """
    
    def __init__(
        self,
        min_quality_factor: float = 0.7,
        max_manipulation_risk: float = 0.3,
        min_momentum_pct: float = 2.0,
        min_market_profitability: float = 0.3,
        use_profitability_filter: bool = False,
    ):
        """Initialize Quality Market Selector Strategy.
        
        Args:
            min_quality_factor: Minimum quality factor.
            max_manipulation_risk: Maximum manipulation risk.
            min_momentum_pct: Minimum momentum percentage.
            min_market_profitability: Minimum profitability factor.
            use_profitability_filter: Whether to filter by profitability.
        """
        super().__init__()
        self.name = "quality_market_selector"
        self.version = "1.0.0"
        self.description = "Selects high-quality, low-manipulation markets with momentum"
        
        self.min_quality_factor = min_quality_factor
        self.max_manipulation_risk = max_manipulation_risk
        self.min_momentum_pct = min_momentum_pct
        self.min_market_profitability = min_market_profitability
        self.use_profitability_filter = use_profitability_filter
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for quality and momentum.
        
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
                "no_factor_scores_available",
                strategy=self.name,
                market_id=market.id,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason="Factor scores not available",
            )
        
        factors = context.factor_scores
        
        # Filter 1: Check quality factor
        if factors.quality_factor is None or factors.quality_factor < self.min_quality_factor:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Quality factor too low: {factors.quality_factor}",
            )
        
        # Filter 2: Check manipulation risk
        if factors.manipulation_risk_factor is not None and factors.manipulation_risk_factor > self.max_manipulation_risk:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Manipulation risk too high: {factors.manipulation_risk_factor}",
            )
        
        # Filter 3: Check momentum
        if factors.momentum_factor is None or factors.momentum_factor < self.min_momentum_pct:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Momentum too low: {factors.momentum_factor}%",
            )
        
        # Filter 4: Optional profitability filter
        if self.use_profitability_filter:
            if factors.market_profitability_factor is None or factors.market_profitability_factor < self.min_market_profitability:
                return StrategyResult.no_signal(
                    strategy_name=self.name,
                    market_id=market.id,
                    reason=f"Market profitability too low: {factors.market_profitability_factor}",
                )
        
        # Signal direction: LONG (follow momentum)
        direction = SignalDirection.LONG
        
        # Calculate confidence
        # Combine quality, momentum strength, and inverse of manipulation risk
        quality_score = factors.quality_factor
        momentum_score = min(1.0, abs(factors.momentum_factor) / 10.0)  # Normalize to [0, 1]
        manipulation_penalty = 1.0 - (factors.manipulation_risk_factor or 0.0)
        
        confidence = min(
            1.0,
            (
                quality_score * 0.4 +
                momentum_score * 0.3 +
                manipulation_penalty * 0.3
            )
        )
        
        # Boost confidence if profitability data is good
        if factors.market_profitability_factor is not None and factors.market_profitability_factor > 0.5:
            confidence = min(1.0, confidence * 1.1)
        
        # Get primary outcome
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason="No outcomes available",
            )
        
        primary_outcome = market_data.all_outcomes[0]
        
        # Calculate estimated probability
        # Start with market price, adjust based on momentum
        market_price = float(primary_outcome.price or 0.5)
        momentum_adjustment = factors.momentum_factor / 100.0  # Convert % to decimal
        estimated_probability = min(0.95, max(0.05, market_price + momentum_adjustment * 0.5))
        
        # Create signal
        signal = Signal(
            market_id=market.id,
            outcome_id=primary_outcome.id,
            direction=direction,
            strength=confidence,
            confidence=confidence,
            metadata={
                "strategy": self.name,
                "quality_factor": factors.quality_factor,
                "manipulation_risk_factor": factors.manipulation_risk_factor,
                "momentum_factor": factors.momentum_factor,
                "market_profitability_factor": factors.market_profitability_factor,
                "estimated_probability": estimated_probability,
                "market_price": market_price,
                "fair_value": str(self.estimate_fair_value(market_price, direction, confidence)),
            },
        )

        logger.info(
            "quality_selector_signal_generated",
            market_id=market.id,
            direction=direction.value,
            confidence=f"{confidence:.2f}",
            quality=f"{factors.quality_factor:.2f}",
            manipulation_risk=f"{factors.manipulation_risk_factor or 0:.2f}",
            momentum=f"{factors.momentum_factor:.1f}%",
        )
        
        return StrategyResult(
            strategy_name=self.name,
            market_id=market.id,
            signals=[signal],
            confidence=confidence,
            metadata={
                "factors_used": ["quality", "manipulation_risk", "momentum", "market_profitability"],
                "estimated_probability": estimated_probability,
            },
        )
