"""
Factor Interactions Generator.

Creates interaction terms from base factors:
- Multiplicative interactions: momentum × liquidity
- Ratio interactions: momentum / volatility  
- Nonlinear transformations: momentum², |momentum|
- Lagged factors (placeholder for historical factor values)

These interaction terms can capture nonlinear relationships and factor synergies
that individual factors may miss.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
import math

from polytrader.core.logging import get_logger
from polytrader.analytics.factors.factor_calculator import MarketFactors

logger = get_logger(__name__)


@dataclass
class InteractionFactors:
    """Interaction and nonlinear factor terms.
    
    These factors are derived from combinations of base factors
    to capture synergies, ratios, and nonlinear effects.
    """
    
    # Multiplicative interactions
    momentum_x_liquidity: Optional[float] = None
    """Momentum × Liquidity: High momentum in liquid markets may be more reliable."""
    
    momentum_x_volume: Optional[float] = None
    """Momentum × Volume: Price moves with volume confirmation."""
    
    liquidity_x_volume: Optional[float] = None
    """Liquidity × Volume: Market activity quality."""
    
    smart_money_x_whale: Optional[float] = None
    """Smart Money × Whale Activity: Professional trader convergence."""
    
    quality_x_liquidity: Optional[float] = None
    """Quality × Liquidity: High quality liquid markets."""
    
    flow_x_momentum: Optional[float] = None
    """Flow Imbalance × Momentum: Order flow confirming price trend."""
    
    volatility_x_liquidity: Optional[float] = None
    """Volatility × Liquidity: Volatile but tradeable markets."""
    
    # Ratio interactions
    momentum_over_volatility: Optional[float] = None
    """Momentum / Volatility: Risk-adjusted momentum (Sharpe-like)."""
    
    volume_over_liquidity: Optional[float] = None
    """Volume / Liquidity: Turnover ratio."""
    
    smart_money_over_crowding: Optional[float] = None
    """Smart Money / Crowding: Smart money signal adjusted for crowding."""
    
    # Nonlinear transformations
    momentum_squared: Optional[float] = None
    """Momentum²: Captures acceleration/strong trends."""
    
    momentum_abs: Optional[float] = None
    """|Momentum|: Magnitude regardless of direction."""
    
    volatility_squared: Optional[float] = None
    """Volatility²: Extreme volatility indicator."""
    
    liquidity_log: Optional[float] = None
    """log(Liquidity + 1): Diminishing returns to liquidity."""
    
    # Sign-based factors
    momentum_positive: Optional[float] = None
    """1 if momentum > 0, else 0: Directional indicator."""
    
    flow_aligned_with_momentum: Optional[float] = None
    """1 if flow and momentum have same sign, else 0."""
    
    # Composite factors
    quality_composite: Optional[float] = None
    """Weighted combination of quality signals."""
    
    smart_money_composite: Optional[float] = None
    """Weighted combination of smart money signals."""


class FactorInteractionGenerator:
    """Generates interaction terms from base factors.
    
    Supports:
    - Multiplicative interactions (A × B)
    - Ratio interactions (A / B with safety for division)
    - Nonlinear transforms (A², |A|, log(A))
    - Composite factors (weighted sums)
    """
    
    def __init__(
        self,
        interaction_weights: Optional[Dict[str, float]] = None,
        clip_percentiles: Tuple[float, float] = (1.0, 99.0)
    ):
        """Initialize interaction generator.
        
        Args:
            interaction_weights: Weights for composite factors
            clip_percentiles: Percentiles for outlier clipping (default 1st/99th)
        """
        self.interaction_weights = interaction_weights or self._default_weights()
        self.clip_percentiles = clip_percentiles
        
        logger.info("factor_interaction_generator_initialized")
    
    def generate_interactions(
        self,
        base_factors: MarketFactors
    ) -> InteractionFactors:
        """Generate all interaction terms from base factors.
        
        Args:
            base_factors: Base MarketFactors to derive interactions from
        
        Returns:
            InteractionFactors with all interaction terms populated
        """
        interactions = InteractionFactors()
        
        # Extract base values with None handling
        momentum = base_factors.momentum_factor
        liquidity = base_factors.liquidity_factor
        volume = base_factors.volume_factor
        volatility = base_factors.volatility_factor
        smart_money = base_factors.smart_money_factor
        whale_activity = base_factors.whale_activity_factor
        quality = base_factors.quality_factor
        flow_imbalance = base_factors.flow_imbalance_factor
        crowding = base_factors.crowding_risk_factor
        
        # === Multiplicative Interactions ===
        interactions.momentum_x_liquidity = self._safe_multiply(momentum, liquidity)
        interactions.momentum_x_volume = self._safe_multiply(momentum, volume)
        interactions.liquidity_x_volume = self._safe_multiply(liquidity, volume)
        interactions.smart_money_x_whale = self._safe_multiply(smart_money, whale_activity)
        interactions.quality_x_liquidity = self._safe_multiply(quality, liquidity)
        interactions.flow_x_momentum = self._safe_multiply(flow_imbalance, momentum)
        interactions.volatility_x_liquidity = self._safe_multiply(volatility, liquidity)
        
        # === Ratio Interactions ===
        interactions.momentum_over_volatility = self._safe_divide(momentum, volatility)
        interactions.volume_over_liquidity = self._safe_divide(volume, liquidity)
        interactions.smart_money_over_crowding = self._safe_divide(
            smart_money, crowding, default_denominator=0.5
        )
        
        # === Nonlinear Transformations ===
        if momentum is not None:
            interactions.momentum_squared = momentum ** 2
            interactions.momentum_abs = abs(momentum)
            interactions.momentum_positive = 1.0 if momentum > 0 else 0.0
        
        if volatility is not None:
            interactions.volatility_squared = volatility ** 2
        
        if liquidity is not None and liquidity > 0:
            interactions.liquidity_log = math.log(liquidity + 1)
        
        # === Sign-Based Factors ===
        if momentum is not None and flow_imbalance is not None:
            same_sign = (momentum > 0 and flow_imbalance > 0) or \
                        (momentum < 0 and flow_imbalance < 0)
            interactions.flow_aligned_with_momentum = 1.0 if same_sign else 0.0
        
        # === Composite Factors ===
        interactions.quality_composite = self._compute_quality_composite(base_factors)
        interactions.smart_money_composite = self._compute_smart_money_composite(base_factors)
        
        return interactions
    
    def generate_interaction_factor_names(self) -> List[str]:
        """Get list of all interaction factor names for IC analysis."""
        return [
            # Multiplicative
            "momentum_x_liquidity",
            "momentum_x_volume",
            "liquidity_x_volume",
            "smart_money_x_whale",
            "quality_x_liquidity",
            "flow_x_momentum",
            "volatility_x_liquidity",
            # Ratios
            "momentum_over_volatility",
            "volume_over_liquidity",
            "smart_money_over_crowding",
            # Nonlinear
            "momentum_squared",
            "momentum_abs",
            "volatility_squared",
            "liquidity_log",
            # Sign-based
            "momentum_positive",
            "flow_aligned_with_momentum",
            # Composites
            "quality_composite",
            "smart_money_composite",
        ]
    
    def get_interaction_value(
        self,
        interactions: InteractionFactors,
        factor_name: str
    ) -> Optional[float]:
        """Extract a specific interaction factor value.
        
        Args:
            interactions: InteractionFactors instance
            factor_name: Name of the interaction factor
        
        Returns:
            Factor value or None if not available
        """
        return getattr(interactions, factor_name, None)
    
    # === Private Helper Methods ===
    
    def _safe_multiply(
        self,
        a: Optional[float],
        b: Optional[float]
    ) -> Optional[float]:
        """Safely multiply two values, handling None."""
        if a is None or b is None:
            return None
        return a * b
    
    def _safe_divide(
        self,
        numerator: Optional[float],
        denominator: Optional[float],
        default_denominator: float = 1.0
    ) -> Optional[float]:
        """Safely divide two values, handling None and division by zero.
        
        Args:
            numerator: Numerator value
            denominator: Denominator value
            default_denominator: Value to use if denominator is 0 or very small
        
        Returns:
            Division result or None if numerator is None
        """
        if numerator is None:
            return None
        if denominator is None or abs(denominator) < 1e-8:
            denominator = default_denominator
        return numerator / denominator
    
    def _compute_quality_composite(
        self,
        factors: MarketFactors
    ) -> Optional[float]:
        """Compute weighted quality composite factor.
        
        Combines:
        - quality_factor (direct quality)
        - manipulation_risk_factor (inverted)
        - liquidity_score (microstructure quality)
        """
        weights = self.interaction_weights.get("quality_composite", {})
        
        components = []
        total_weight = 0.0
        
        # Quality factor (positive is good)
        if factors.quality_factor is not None:
            w = weights.get("quality_factor", 0.4)
            components.append(factors.quality_factor * w)
            total_weight += w
        
        # Manipulation risk (invert: lower is better)
        if factors.manipulation_risk_factor is not None:
            w = weights.get("manipulation_risk", 0.3)
            components.append((1.0 - factors.manipulation_risk_factor) * w)
            total_weight += w
        
        # Liquidity score (positive is good)
        if factors.liquidity_score is not None:
            w = weights.get("liquidity_score", 0.3)
            components.append(factors.liquidity_score * w)
            total_weight += w
        
        if total_weight == 0:
            return None
        
        return sum(components) / total_weight
    
    def _compute_smart_money_composite(
        self,
        factors: MarketFactors
    ) -> Optional[float]:
        """Compute weighted smart money composite factor.
        
        Combines:
        - smart_money_factor
        - whale_activity_factor
        - tier_performance_factor
        - smart_money_momentum_factor
        """
        weights = self.interaction_weights.get("smart_money_composite", {})
        
        components = []
        total_weight = 0.0
        
        # Smart money factor
        if factors.smart_money_factor is not None:
            w = weights.get("smart_money", 0.3)
            components.append(factors.smart_money_factor * w)
            total_weight += w
        
        # Whale activity
        if factors.whale_activity_factor is not None:
            w = weights.get("whale_activity", 0.25)
            components.append(factors.whale_activity_factor * w)
            total_weight += w
        
        # Tier performance
        if factors.tier_performance_factor is not None:
            w = weights.get("tier_performance", 0.25)
            components.append(factors.tier_performance_factor * w)
            total_weight += w
        
        # Smart money momentum (scale from [-1, 1] to [0, 1])
        if factors.smart_money_momentum_factor is not None:
            w = weights.get("smart_money_momentum", 0.2)
            normalized = (factors.smart_money_momentum_factor + 1) / 2
            components.append(normalized * w)
            total_weight += w
        
        if total_weight == 0:
            return None
        
        return sum(components) / total_weight
    
    def _default_weights(self) -> Dict[str, Dict[str, float]]:
        """Default weights for composite factors."""
        return {
            "quality_composite": {
                "quality_factor": 0.4,
                "manipulation_risk": 0.3,
                "liquidity_score": 0.3,
            },
            "smart_money_composite": {
                "smart_money": 0.3,
                "whale_activity": 0.25,
                "tier_performance": 0.25,
                "smart_money_momentum": 0.2,
            },
        }


def generate_all_interactions_for_market(
    base_factors: MarketFactors
) -> Tuple[MarketFactors, InteractionFactors]:
    """Convenience function to generate interactions for a single market.
    
    Args:
        base_factors: Base MarketFactors
    
    Returns:
        Tuple of (original factors, interaction factors)
    """
    generator = FactorInteractionGenerator()
    interactions = generator.generate_interactions(base_factors)
    return base_factors, interactions
