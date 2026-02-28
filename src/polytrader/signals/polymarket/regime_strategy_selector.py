"""
Regime Strategy Selector - Select Strategies Based on Market Regime.

Dynamically selects and weights strategies based on current and
expected market regimes using the Markov Regime Model.

Key Features:
1. Regime-based strategy selection
2. Transition probability weighting
3. Regime hedge allocation
4. Smooth transitions between allocations

Inspired by Bill Benter's dynamic model updating approach.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

from polytrader.analytics.regime.markov_regime_model import (
    MarkovRegimeModel,
    MarketRegime,
    RegimeState,
)
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class RegimeStrategyAllocation:
    """Strategy allocation based on regime analysis."""
    timestamp: datetime
    
    # Current regime
    regime: MarketRegime
    regime_confidence: float
    
    # Strategy weights
    strategy_weights: Dict[str, float]  # Strategy name -> weight (sum to 1)
    
    # Confidence and hedging
    confidence_multiplier: float  # Overall confidence (0-1)
    transition_hedge_allocation: float  # % allocated to hedge regime change
    
    # Expected regime duration
    expected_regime_duration_days: float
    
    # Next regime probabilities
    next_regime_probs: Dict[MarketRegime, float] = field(default_factory=dict)


@dataclass
class StrategyConfig:
    """Configuration for a strategy."""
    name: str
    optimal_regimes: List[MarketRegime]  # Regimes where strategy performs best
    avoid_regimes: List[MarketRegime]  # Regimes to avoid
    base_weight: float = 0.0  # Default weight
    max_weight: float = 0.5  # Maximum allocation


class RegimeStrategySelector:
    """
    Select and weight strategies based on current and expected regime.
    
    Uses Markov Regime Model to:
    1. Detect current regime
    2. Forecast regime transitions
    3. Blend strategies for current and expected regimes
    4. Calculate hedge allocation for regime uncertainty
    
    Methodology:
    - Current regime strategies weighted by P(stay in regime)
    - Transitional strategies weighted by P(transition to new regime)
    - Hedge allocation increases when transition probability is high
    """
    
    # Define optimal strategies per regime
    DEFAULT_REGIME_STRATEGIES = {
        MarketRegime.CALM: {
            "mean_reversion": 0.35,
            "market_making": 0.30,
            "arbitrage": 0.25,
            "momentum": 0.10,
        },
        MarketRegime.TRENDING: {
            "momentum": 0.40,
            "trend_following": 0.30,
            "information_flow": 0.20,
            "mean_reversion": 0.10,
        },
        MarketRegime.VOLATILE: {
            "tail_risk": 0.35,
            "volatility_trading": 0.30,
            "arbitrage": 0.25,
            "mean_reversion": 0.10,
        },
        MarketRegime.CRISIS: {
            "tail_risk": 0.50,
            "hedging": 0.30,
            "cash": 0.20,
        },
        MarketRegime.EFFICIENT: {
            "market_making": 0.40,
            "arbitrage": 0.40,
            "value": 0.20,
        },
        MarketRegime.INEFFICIENT: {
            "value": 0.40,
            "information": 0.30,
            "mean_reversion": 0.30,
        },
    }
    
    # Transition hedge strategies (used when regime change is likely)
    TRANSITION_HEDGE_STRATEGIES = {
        "balanced": 0.40,
        "cash": 0.30,
        "tail_risk": 0.30,
    }
    
    def __init__(
        self,
        regime_model: Optional[MarkovRegimeModel] = None,
        min_hedge_allocation: float = 0.05,  # 5% minimum hedge
        max_hedge_allocation: float = 0.30,  # 30% maximum hedge
        transition_threshold: float = 0.30,  # Transition prob to trigger hedge
        custom_regime_strategies: Optional[Dict[MarketRegime, Dict[str, float]]] = None,
    ):
        """
        Initialize the RegimeStrategySelector.
        
        Args:
            regime_model: Markov regime model (created if None)
            min_hedge_allocation: Minimum hedge allocation
            max_hedge_allocation: Maximum hedge allocation
            transition_threshold: Probability threshold for hedging
            custom_regime_strategies: Override default strategies per regime
        """
        self.regime_model = regime_model or MarkovRegimeModel()
        self.min_hedge_allocation = min_hedge_allocation
        self.max_hedge_allocation = max_hedge_allocation
        self.transition_threshold = transition_threshold
        
        # Use custom or default strategies
        self.regime_strategies = custom_regime_strategies or self.DEFAULT_REGIME_STRATEGIES
        
        self.logger = logger
    
    def select_strategies(
        self,
        regime_state: RegimeState
    ) -> RegimeStrategyAllocation:
        """
        Select strategies based on current regime and transition probabilities.
        
        Blends:
        - Current regime strategies (weighted by P(stay))
        - Transitional strategies (weighted by P(transition))
        
        Args:
            regime_state: Current regime state from Markov model
            
        Returns:
            RegimeStrategyAllocation with optimal weights
        """
        current_regime = regime_state.current_regime
        
        # Get stay probability
        stay_prob = regime_state.transition_probabilities.get(
            current_regime, {}
        ).get(current_regime, 0.8)
        
        # Calculate transition probabilities
        transition_probs = {}
        for regime in MarketRegime:
            if regime != current_regime:
                prob = regime_state.transition_probabilities.get(
                    current_regime, {}
                ).get(regime, 0.0)
                transition_probs[regime] = prob
        
        # Get current regime strategies
        current_strategies = self.regime_strategies.get(
            current_regime,
            {"balanced": 1.0}
        )
        
        # Blend with potential transition regimes
        blended_strategies = self._blend_strategies(
            current_strategies,
            stay_prob,
            transition_probs
        )
        
        # Calculate hedge allocation
        hedge_allocation = self._calculate_hedge_allocation(
            stay_prob,
            transition_probs
        )
        
        # Apply hedge to strategy weights
        if hedge_allocation > 0:
            # Reduce strategy weights to make room for hedge
            scale_factor = 1 - hedge_allocation
            blended_strategies = {
                k: v * scale_factor for k, v in blended_strategies.items()
            }
            
            # Add hedge strategies
            for hedge_strategy, weight in self.TRANSITION_HEDGE_STRATEGIES.items():
                current = blended_strategies.get(hedge_strategy, 0)
                blended_strategies[hedge_strategy] = current + weight * hedge_allocation
        
        # Calculate confidence multiplier
        confidence_multiplier = self._calculate_confidence_multiplier(
            regime_state.confidence,
            stay_prob
        )
        
        # Get next regime probabilities
        next_regime_probs = self.regime_model.forecast_regime_probability(
            current_regime, horizon_days=7
        )
        
        return RegimeStrategyAllocation(
            timestamp=datetime.now(timezone.utc),
            regime=current_regime,
            regime_confidence=regime_state.confidence,
            strategy_weights=blended_strategies,
            confidence_multiplier=confidence_multiplier,
            transition_hedge_allocation=hedge_allocation,
            expected_regime_duration_days=regime_state.expected_duration_days,
            next_regime_probs=next_regime_probs
        )
    
    def _blend_strategies(
        self,
        current_strategies: Dict[str, float],
        stay_prob: float,
        transition_probs: Dict[MarketRegime, float]
    ) -> Dict[str, float]:
        """Blend strategies based on transition probabilities."""
        blended = {}
        
        # Add current regime strategies weighted by stay probability
        for strategy, weight in current_strategies.items():
            blended[strategy] = weight * stay_prob
        
        # Add strategies from potential transition regimes
        for regime, trans_prob in transition_probs.items():
            if trans_prob < 0.05:  # Ignore very low probability transitions
                continue
            
            regime_strategies = self.regime_strategies.get(regime, {})
            
            for strategy, weight in regime_strategies.items():
                current = blended.get(strategy, 0)
                blended[strategy] = current + weight * trans_prob
        
        # Normalize to sum to 1
        total = sum(blended.values())
        if total > 0:
            blended = {k: v / total for k, v in blended.items()}
        
        return blended
    
    def _calculate_hedge_allocation(
        self,
        stay_prob: float,
        transition_probs: Dict[MarketRegime, float]
    ) -> float:
        """
        Calculate hedge allocation based on regime uncertainty.
        
        Higher allocation when:
        - Stay probability is low
        - Multiple transition outcomes are possible
        - Transition to adverse regime is likely
        """
        # Base hedge from transition probability
        transition_prob = 1 - stay_prob
        
        if transition_prob < self.transition_threshold:
            # Low transition probability = minimum hedge
            return self.min_hedge_allocation
        
        # Calculate entropy of transition distribution
        entropy = 0
        for prob in transition_probs.values():
            if prob > 0:
                entropy -= prob * (prob if prob < 1 else 1)
        
        # Higher entropy = more uncertainty = more hedge
        entropy_factor = min(entropy / 0.5, 1.0)  # Normalize
        
        # Check for adverse regime transitions
        adverse_prob = transition_probs.get(MarketRegime.CRISIS, 0) + \
                       transition_probs.get(MarketRegime.VOLATILE, 0)
        
        adverse_factor = min(adverse_prob * 2, 1.0)  # Double weight for adverse
        
        # Calculate final hedge allocation
        hedge = (
            self.min_hedge_allocation +
            (self.max_hedge_allocation - self.min_hedge_allocation) *
            (transition_prob * 0.4 + entropy_factor * 0.3 + adverse_factor * 0.3)
        )
        
        return min(hedge, self.max_hedge_allocation)
    
    def _calculate_confidence_multiplier(
        self,
        regime_confidence: float,
        stay_prob: float
    ) -> float:
        """
        Calculate confidence multiplier for position sizing.
        
        Lower confidence when:
        - Regime classification is uncertain
        - Regime is likely to change
        """
        # Base confidence from regime detection
        base = regime_confidence
        
        # Adjust for regime stability
        stability_factor = stay_prob
        
        # Combined confidence
        confidence = base * (0.5 + 0.5 * stability_factor)
        
        return max(0.3, min(1.0, confidence))
    
    def calculate_regime_hedge(
        self,
        regime_state: RegimeState
    ) -> float:
        """
        Calculate allocation to hedge regime change.
        
        Higher allocation when:
        - Expected duration is low
        - Transition probabilities are high
        - Current positions are regime-dependent
        
        Args:
            regime_state: Current regime state
            
        Returns:
            Hedge allocation as fraction of portfolio
        """
        # Get stay probability
        stay_prob = regime_state.transition_probabilities.get(
            regime_state.current_regime, {}
        ).get(regime_state.current_regime, 0.8)
        
        # Get transition probabilities
        transition_probs = {}
        for regime in MarketRegime:
            if regime != regime_state.current_regime:
                prob = regime_state.transition_probabilities.get(
                    regime_state.current_regime, {}
                ).get(regime, 0.0)
                transition_probs[regime] = prob
        
        return self._calculate_hedge_allocation(stay_prob, transition_probs)
    
    def get_strategy_for_regime(
        self,
        regime: MarketRegime
    ) -> Dict[str, float]:
        """Get optimal strategy weights for a specific regime."""
        return self.regime_strategies.get(regime, {"balanced": 1.0})
    
    def update_regime_strategies(
        self,
        regime: MarketRegime,
        strategies: Dict[str, float]
    ) -> None:
        """Update strategy weights for a specific regime."""
        # Normalize to sum to 1
        total = sum(strategies.values())
        if total > 0:
            strategies = {k: v / total for k, v in strategies.items()}
        
        self.regime_strategies[regime] = strategies
        
        self.logger.info(
            "regime_strategies_updated",
            regime=regime.value,
            strategies=strategies
        )
