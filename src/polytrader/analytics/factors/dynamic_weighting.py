"""
Dynamic Factor Weighting for Polymarket.

Adjusts factor weights based on market regime - professional quant approach.
Different market conditions require different factor importance.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Optional

from polytrader.analytics.factors.factor_calculator import MarketFactors
from polytrader.core.logging import get_logger
from polytrader.core.types import MarketRegime as UnifiedMarketRegime

logger = get_logger(__name__)


class MarketRegime(str, Enum):
    """Market regime types."""
    VOLATILE = "VOLATILE"  # High volatility, uncertainty
    STABLE = "STABLE"  # Low volatility, trending
    CROWDED = "CROWDED"  # High whale concentration
    EFFICIENT = "EFFICIENT"  # Tight spreads, high volume
    INEFFICIENT = "INEFFICIENT"  # Wide spreads, low volume
    UNKNOWN = "UNKNOWN"  # Cannot determine

    def to_unified(self) -> UnifiedMarketRegime:
        """Convert to unified MarketRegime from core.types.

        Returns:
            Unified MarketRegime enum value.
        """
        mapping = {
            MarketRegime.VOLATILE: UnifiedMarketRegime.VOLATILE,
            MarketRegime.STABLE: UnifiedMarketRegime.STABLE,
            MarketRegime.CROWDED: UnifiedMarketRegime.INEFFICIENT,  # Crowded ≈ Inefficient
            MarketRegime.EFFICIENT: UnifiedMarketRegime.EFFICIENT,
            MarketRegime.INEFFICIENT: UnifiedMarketRegime.INEFFICIENT,
            MarketRegime.UNKNOWN: UnifiedMarketRegime.UNKNOWN,
        }
        return mapping.get(self, UnifiedMarketRegime.NORMAL)


@dataclass
class WeightedFactorScore:
    """Factor score with regime-adjusted weights."""
    
    composite_score: float  # 0-1, weighted composite
    regime: MarketRegime  # Detected regime
    factor_contributions: Dict[str, float]  # Individual contributions
    weights_used: Dict[str, float]  # Weights applied


class DynamicFactorWeighter:
    """
    Adjusts factor weights based on market regime.
    
    Professional Quant Insight:
    Factor importance is NOT constant. It changes with market conditions.
    
    Example - 2008 Financial Crisis:
    - Momentum factors stopped working (regime changed)
    - Liquidity factors became critical
    - Smart money factors gained importance
    
    Example - 2020 COVID:
    - Crowding risk exploded (everyone long tech)
    - Sentiment divergence became key signal
    - Traditional value factors failed
    
    Don't use fixed weights. Adapt to current conditions.
    """
    
    # Professional quant factor weights by regime
    # Based on academic research and practitioner experience
    REGIME_WEIGHTS = {
        MarketRegime.VOLATILE: {
            # In volatility, trust informed traders, avoid momentum
            'smart_money_factor': 0.30,  # Trust whales more
            'sentiment_divergence_factor': 0.25,  # Look for mispricings
            'crowding_risk_factor': 0.20,  # Avoid crowded trades
            'whale_activity_factor': 0.15,
            'tier_performance_factor': 0.05,
            'smart_money_momentum_factor': 0.05,
            # Traditional factors less important
            'momentum_factor': 0.00,  # Momentum breaks down
            'liquidity_factor': 0.00,
            'volume_factor': 0.00,
        },
        
        MarketRegime.STABLE: {
            # In stability, traditional factors work, use all
            'liquidity_factor': 0.20,  # Focus on execution
            'volume_factor': 0.15,
            'smart_money_factor': 0.15,
            'momentum_factor': 0.15,  # Works in trending
            'sentiment_divergence_factor': 0.10,
            'whale_activity_factor': 0.10,
            'crowding_risk_factor': 0.08,
            'tier_performance_factor': 0.07,
        },
        
        MarketRegime.CROWDED: {
            # When crowded, crowding risk is primary concern
            'crowding_risk_factor': 0.40,  # Primary concern
            'sentiment_divergence_factor': 0.25,  # Look for exits
            'smart_money_momentum_factor': 0.20,  # Watch for whale exits
            'liquidity_factor': 0.15,  # Need liquidity to exit
            # Ignore everything else
            'smart_money_factor': 0.00,
            'whale_activity_factor': 0.00,
        },
        
        MarketRegime.EFFICIENT: {
            # Efficient markets: look for edge, avoid consensus
            'sentiment_divergence_factor': 0.30,  # Find disagreement
            'tier_performance_factor': 0.25,  # Follow proven edge
            'smart_money_momentum_factor': 0.20,  # Recent activity
            'crowding_risk_factor': 0.15,
            'liquidity_factor': 0.10,
        },
        
        MarketRegime.INEFFICIENT: {
            # Inefficient markets: smart money has bigger edge
            'smart_money_factor': 0.35,  # Whales have info advantage
            'whale_activity_factor': 0.25,
            'sentiment_divergence_factor': 0.20,
            'tier_performance_factor': 0.10,
            'liquidity_factor': 0.10,  # Execution matters
        },
        
        MarketRegime.UNKNOWN: {
            # Balanced approach when uncertain
            'smart_money_factor': 0.20,
            'sentiment_divergence_factor': 0.15,
            'whale_activity_factor': 0.15,
            'liquidity_factor': 0.15,
            'momentum_factor': 0.10,
            'crowding_risk_factor': 0.10,
            'tier_performance_factor': 0.10,
            'volume_factor': 0.05,
        },
    }
    
    # IC-based blending ratio: 30% IC-optimized weights, 70% regime weights
    IC_BLEND_RATIO = 0.3

    def __init__(self, ic_weight_overrides: Optional[Dict[str, float]] = None):
        """Initialize the dynamic factor weighter.

        Args:
            ic_weight_overrides: Optional IC-optimized factor weights.
                When provided, blended with regime weights at IC_BLEND_RATIO.
                When None/empty, pure regime weights are used (equal weight fallback).
        """
        self.logger = logger
        self.ic_weight_overrides: Dict[str, float] = ic_weight_overrides or {}

    def update_ic_weights(self, weights: Dict[str, float]) -> None:
        """Update IC-optimized weight overrides at runtime.

        Called by RecalibrationOrchestrator subscriber when IC-based
        weights are updated (hourly/daily recalibration).

        Args:
            weights: New IC-optimized factor weights.
        """
        self.ic_weight_overrides = weights
        self.logger.info(
            "ic_weight_overrides_updated",
            num_factors=len(weights),
            factors=list(weights.keys()),
        )

    def calculate_composite_score(
        self,
        factors: MarketFactors,
        regime: MarketRegime
    ) -> WeightedFactorScore:
        """
        Calculate weighted composite score based on regime.

        When IC weight overrides are available, blends regime-based weights
        with IC-optimized weights (30% IC, 70% regime by default).

        Args:
            factors: Market factors
            regime: Detected market regime

        Returns:
            WeightedFactorScore with composite and breakdown
        """
        weights = self._get_blended_weights(regime)
        
        score = 0.0
        contributions = {}
        total_weight = 0.0
        
        for factor_name, weight in weights.items():
            factor_value = getattr(factors, factor_name, None)
            
            if factor_value is not None and weight > 0:
                contribution = factor_value * weight
                score += contribution
                contributions[factor_name] = contribution
                total_weight += weight
        
        # Normalize if weights don't sum to 1
        if total_weight > 0 and abs(total_weight - 1.0) > 0.01:
            score = score / total_weight
            contributions = {k: v / total_weight for k, v in contributions.items()}
        
        self.logger.debug(
            "composite_score_calculated",
            regime=regime.value,
            score=f"{score:.3f}",
            top_contributors=[
                f"{k}: {v:.3f}" 
                for k, v in sorted(contributions.items(), key=lambda x: abs(x[1]), reverse=True)[:3]
            ]
        )
        
        return WeightedFactorScore(
            composite_score=score,
            regime=regime,
            factor_contributions=contributions,
            weights_used=weights
        )
    
    def _get_blended_weights(self, regime: MarketRegime) -> Dict[str, float]:
        """Get factor weights blended from regime defaults and IC overrides.

        Blends regime-based weights (70%) with IC-optimized weights (30%).
        Falls back to pure regime weights when IC overrides are unavailable.

        Args:
            regime: Current market regime.

        Returns:
            Blended weight dictionary, normalized to sum to 1.0.
        """
        regime_weights = self.REGIME_WEIGHTS.get(
            regime, self.REGIME_WEIGHTS[MarketRegime.UNKNOWN]
        )

        if not self.ic_weight_overrides:
            return regime_weights

        # Blend: (1 - ratio) * regime + ratio * IC
        blend = self.IC_BLEND_RATIO
        all_factors = set(regime_weights.keys()) | set(self.ic_weight_overrides.keys())
        blended = {}
        for factor in all_factors:
            rw = regime_weights.get(factor, 0.0)
            iw = self.ic_weight_overrides.get(factor, 0.0)
            blended[factor] = (1 - blend) * rw + blend * iw

        # Renormalize to sum to 1.0
        total = sum(blended.values())
        if total > 0:
            blended = {f: w / total for f, w in blended.items()}

        return blended

    def detect_regime(
        self,
        factors: MarketFactors,
        volatility_threshold: float = 0.3,
        crowding_threshold: float = 0.6,
        efficiency_threshold: float = 0.7
    ) -> MarketRegime:
        """
        Detect current market regime based on factors.
        
        Args:
            factors: Market factors
            volatility_threshold: Threshold for volatile regime
            crowding_threshold: Threshold for crowded regime
            efficiency_threshold: Threshold for efficient regime
            
        Returns:
            Detected MarketRegime
        """
        # Priority 1: Check crowding (most important for risk)
        if factors.crowding_risk_factor is not None:
            if factors.crowding_risk_factor > crowding_threshold:
                return MarketRegime.CROWDED
        
        # Priority 2: Check volatility
        if factors.volatility_factor is not None:
            if factors.volatility_factor > volatility_threshold:
                return MarketRegime.VOLATILE
        
        # Priority 3: Check efficiency (liquidity + volume + spreads)
        if (factors.liquidity_factor is not None and 
            factors.volume_factor is not None):
            # High liquidity + high volume = efficient
            efficiency_proxy = (factors.liquidity_factor + factors.volume_factor) / 2
            if efficiency_proxy > efficiency_threshold:
                return MarketRegime.EFFICIENT
            elif efficiency_proxy < (1 - efficiency_threshold):
                return MarketRegime.INEFFICIENT
        
        # Priority 4: Default to stable if low volatility
        if factors.volatility_factor is not None:
            if factors.volatility_factor < volatility_threshold / 2:
                return MarketRegime.STABLE
        
        # Unknown regime
        return MarketRegime.UNKNOWN
    
    def get_factor_importance(
        self,
        regime: MarketRegime,
        top_n: int = 5
    ) -> list[tuple[str, float]]:
        """
        Get top N most important factors for a regime.
        
        Professional insight: Know what matters in current conditions.
        
        Args:
            regime: Market regime
            top_n: Number of top factors to return
            
        Returns:
            List of (factor_name, weight) sorted by importance
        """
        weights = self.REGIME_WEIGHTS.get(regime, self.REGIME_WEIGHTS[MarketRegime.UNKNOWN])
        
        sorted_weights = sorted(
            weights.items(),
            key=lambda x: x[1],
            reverse=True
        )
        
        return sorted_weights[:top_n]
    
    def should_use_factor(
        self,
        factor_name: str,
        regime: MarketRegime,
        min_weight: float = 0.05
    ) -> bool:
        """
        Determine if a factor should be used in current regime.
        
        Args:
            factor_name: Name of factor
            regime: Current regime
            min_weight: Minimum weight to consider using
            
        Returns:
            True if factor is important in this regime
        """
        weights = self.REGIME_WEIGHTS.get(regime, self.REGIME_WEIGHTS[MarketRegime.UNKNOWN])
        weight = weights.get(factor_name, 0.0)
        
        return weight >= min_weight
    
    def explain_regime(
        self,
        regime: MarketRegime
    ) -> dict:
        """
        Explain what a regime means and how to trade it.
        
        Professional quant guidance.
        
        Args:
            regime: Market regime
            
        Returns:
            Dictionary with explanation and recommendations
        """
        explanations = {
            MarketRegime.VOLATILE: {
                'description': 'High uncertainty, rapid price changes',
                'key_factors': ['smart_money_factor', 'sentiment_divergence_factor', 'crowding_risk_factor'],
                'avoid_factors': ['momentum_factor'],
                'recommendation': 'Trust informed traders, avoid momentum, reduce size',
                'risk_level': 'HIGH',
                'typical_causes': 'News events, earnings, political uncertainty'
            },
            
            MarketRegime.STABLE: {
                'description': 'Low volatility, trending markets',
                'key_factors': ['liquidity_factor', 'momentum_factor', 'smart_money_factor'],
                'avoid_factors': [],
                'recommendation': 'Use all factors, momentum works, normal sizing',
                'risk_level': 'LOW',
                'typical_causes': 'Clear trends, stable conditions'
            },
            
            MarketRegime.CROWDED: {
                'description': 'Many whales in same position - exit risk!',
                'key_factors': ['crowding_risk_factor', 'smart_money_momentum_factor', 'liquidity_factor'],
                'avoid_factors': ['smart_money_factor', 'whale_activity_factor'],
                'recommendation': 'REDUCE SIZE OR EXIT - crowding kills alpha',
                'risk_level': 'EXTREME',
                'typical_causes': 'Herding, popular trade, late to party'
            },
            
            MarketRegime.EFFICIENT: {
                'description': 'Tight spreads, high volume - hard to beat',
                'key_factors': ['sentiment_divergence_factor', 'tier_performance_factor'],
                'avoid_factors': [],
                'recommendation': 'Look for disagreement, need proven edge',
                'risk_level': 'MODERATE',
                'typical_causes': 'Mature markets, high participation'
            },
            
            MarketRegime.INEFFICIENT: {
                'description': 'Wide spreads, low volume - smart money has edge',
                'key_factors': ['smart_money_factor', 'whale_activity_factor'],
                'avoid_factors': [],
                'recommendation': 'Follow whales, they have info advantage',
                'risk_level': 'LOW',
                'typical_causes': 'New markets, low awareness'
            },
            
            MarketRegime.UNKNOWN: {
                'description': 'Cannot determine regime - use balanced approach',
                'key_factors': ['smart_money_factor', 'sentiment_divergence_factor'],
                'avoid_factors': [],
                'recommendation': 'Balanced weights, normal risk management',
                'risk_level': 'MODERATE',
                'typical_causes': 'Mixed signals, transitioning'
            },
        }
        
        return explanations.get(regime, explanations[MarketRegime.UNKNOWN])
