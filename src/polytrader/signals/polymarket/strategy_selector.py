"""
Strategy selector meta-strategy.

Selects optimal strategies based on market conditions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.signals.polymarket.market_conditions import (
    MarketConditionAnalyzer,
    MarketConditions,
    MarketRegime,
    VolatilityLevel,
)
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

logger = get_logger(__name__)


@dataclass
class StrategySelection:
    """Strategy selection result."""

    strategy_name: str
    """Name of selected strategy."""
    
    priority_score: float
    """Priority score (0.0 to 1.0, higher = better fit)."""
    
    reason: str
    """Reason for selection."""


class StrategySelector:
    """Meta-strategy for selecting optimal strategies.
    
    This meta-strategy analyzes market conditions and selects the most
    appropriate strategies for the current market state.
    
    Selection modes:
    - Per Signal: Evaluate before each signal generation
    - Periodic: Re-evaluate every N minutes
    - Event-Driven: Re-evaluate on market condition changes
    - Hybrid: Combination of above
    """

    def __init__(
        self,
        registry: StrategyRegistry,
        condition_analyzer: Optional[MarketConditionAnalyzer] = None,
    ):
        """Initialize strategy selector.
        
        Args:
            registry: Strategy registry.
            condition_analyzer: Optional market condition analyzer.
        """
        self.registry = registry
        self.condition_analyzer = condition_analyzer or MarketConditionAnalyzer()

    def select_strategies(
        self,
        market: Market,
        market_conditions: MarketConditions,
        available_strategies: Optional[list[str]] = None,
    ) -> list[StrategySelection]:
        """Select best strategies for current market conditions.
        
        Args:
            market: Market being analyzed.
            market_conditions: Analyzed market conditions.
            available_strategies: Optional list of strategy names to consider.
                If None, considers all registered strategies.
        
        Returns:
            List of selected strategies with priority scores, sorted by priority.
        """
        if available_strategies is None:
            available_strategies = self.registry.list_all()
        
        selections = []
        
        for strategy_name in available_strategies:
            metadata = self.registry.get_metadata(strategy_name)
            if metadata is None:
                continue
            
            # Create temporary instance to evaluate
            try:
                strategy = self.registry.create_instance(strategy_name)
                fit_score = self.evaluate_strategy_fit(
                    strategy, market_conditions, metadata.tags
                )
                
                if fit_score > 0.0:  # Only include strategies with positive fit
                    reason = self._generate_reason(
                        strategy_name, market_conditions, fit_score, metadata.tags
                    )
                    selections.append(
                        StrategySelection(
                            strategy_name=strategy_name,
                            priority_score=fit_score,
                            reason=reason,
                        )
                    )
            except Exception as e:
                logger.warning(
                    "strategy_evaluation_failed",
                    strategy_name=strategy_name,
                    error=str(e),
                )
                continue
        
        # Sort by priority score (highest first)
        selections.sort(key=lambda x: x.priority_score, reverse=True)
        
        logger.debug(
            "strategies_selected",
            market_id=market.id,
            count=len(selections),
            top_strategies=[s.strategy_name for s in selections[:3]],
        )
        
        return selections

    def evaluate_strategy_fit(
        self,
        strategy: BaseStrategy,
        market_conditions: MarketConditions,
        strategy_tags: Optional[list[str]] = None,
    ) -> float:
        """Evaluate how well strategy fits current conditions.
        
        Args:
            strategy: Strategy to evaluate.
            market_conditions: Current market conditions.
            strategy_tags: Optional tags for the strategy.
        
        Returns:
            Fit score (0.0 to 1.0, where 1.0 is perfect fit).
        """
        fit_score = 0.5  # Base score
        
        # Evaluate based on market regime
        if market_conditions.market_regime == MarketRegime.TRENDING:
            if "trend" in (strategy_tags or []):
                fit_score += 0.3
            elif "momentum" in (strategy_tags or []):
                fit_score += 0.2
        elif market_conditions.market_regime == MarketRegime.RANGING:
            if "mean_reversion" in (strategy_tags or []):
                fit_score += 0.3
            elif "arbitrage" in (strategy_tags or []):
                fit_score += 0.2
        elif market_conditions.market_regime == MarketRegime.VOLATILE:
            if "volatility" in (strategy_tags or []):
                fit_score += 0.3
            elif "arbitrage" in (strategy_tags or []):
                fit_score += 0.2
        
        # Evaluate based on volatility
        if market_conditions.volatility_level == VolatilityLevel.HIGH:
            if "volatility" in (strategy_tags or []):
                fit_score += 0.2
        elif market_conditions.volatility_level == VolatilityLevel.LOW:
            if "trend" in (strategy_tags or []):
                fit_score += 0.2
        
        # Evaluate based on liquidity
        if market_conditions.liquidity_level.value == "high":
            # High liquidity is good for most strategies
            fit_score += 0.1
        elif market_conditions.liquidity_level.value == "low":
            # Low liquidity reduces fit for most strategies
            fit_score -= 0.2
        
        # Evaluate based on arbitrage opportunities
        if market_conditions.arbitrage_opportunities:
            if "arbitrage" in (strategy_tags or []):
                fit_score += 0.3
        
        # Normalize to [0.0, 1.0]
        fit_score = max(0.0, min(1.0, fit_score))
        
        return fit_score

    def _generate_reason(
        self,
        strategy_name: str,
        market_conditions: MarketConditions,
        fit_score: float,
        tags: Optional[list[str]],
    ) -> str:
        """Generate human-readable reason for selection.
        
        Args:
            strategy_name: Strategy name.
            market_conditions: Market conditions.
            fit_score: Fit score.
            tags: Strategy tags.
        
        Returns:
            Reason string.
        """
        reasons = []
        
        if market_conditions.market_regime == MarketRegime.TRENDING:
            reasons.append("trending market")
        elif market_conditions.market_regime == MarketRegime.RANGING:
            reasons.append("ranging market")
        elif market_conditions.market_regime == MarketRegime.VOLATILE:
            reasons.append("volatile market")
        
        if market_conditions.arbitrage_opportunities:
            reasons.append("arbitrage opportunities")
        
        if reasons:
            return f"Selected for {' and '.join(reasons)} (fit: {fit_score:.2f})"
        else:
            return f"General fit: {fit_score:.2f}"
