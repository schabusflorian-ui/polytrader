"""
Tail dependency modeling using copulas and crisis correlation analysis.

Models correlation during extreme events (tail risk) which is typically
higher than normal correlation. Critical for proper risk management during
market crashes.
"""

from __future__ import annotations

from typing import Optional
import math

import numpy as np
from scipy import stats

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class TailDependencyEstimator:
    """
    Models tail dependency using crisis correlation analysis.
    
    Tail dependency = correlation during extreme events (market crashes).
    Standard Pearson correlation underestimates risk in tails because:
    1. Correlations increase during crises (flight to quality)
    2. Extreme events are more correlated than normal events
    3. Portfolio blow-ups happen in the tails, not in normal times
    
    This implementation uses empirical tail correlation rather than
    full copula fitting (which requires more data and is computationally expensive).
    """
    
    def __init__(
        self,
        crisis_quantile: float = 0.05,  # Bottom 5% = crisis
        min_crisis_observations: int = 5,
    ):
        """Initialize estimator.
        
        Args:
            crisis_quantile: Define crisis as bottom X% of returns.
            min_crisis_observations: Minimum crisis observations for reliable estimate.
        """
        self.crisis_quantile = crisis_quantile
        self.min_crisis_observations = min_crisis_observations
    
    def calculate_crisis_correlation(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
        quantile: Optional[float] = None,
    ) -> Optional[float]:
        """
        Calculate correlation during crisis periods.
        
        Crisis = periods when either return is in bottom quantile.
        Typically, correlation is higher during crises.
        
        Args:
            returns1: First return series.
            returns2: Second return series.
            quantile: Crisis quantile (uses default if None).
        
        Returns:
            Crisis correlation, or None if insufficient data.
        """
        if quantile is None:
            quantile = self.crisis_quantile
        
        if len(returns1) < 20 or len(returns2) < 20:
            return None
        
        # Align series
        min_len = min(len(returns1), len(returns2))
        returns1_aligned = returns1[-min_len:]
        returns2_aligned = returns2[-min_len:]
        
        # Identify crisis periods (either return in bottom quantile)
        threshold1 = np.quantile(returns1_aligned, quantile)
        threshold2 = np.quantile(returns2_aligned, quantile)
        
        crisis_mask = (returns1_aligned <= threshold1) | (returns2_aligned <= threshold2)
        
        if np.sum(crisis_mask) < self.min_crisis_observations:
            logger.debug(
                "insufficient_crisis_observations",
                crisis_count=np.sum(crisis_mask),
                min_required=self.min_crisis_observations,
            )
            return None
        
        # Calculate correlation during crisis
        crisis_returns1 = returns1_aligned[crisis_mask]
        crisis_returns2 = returns2_aligned[crisis_mask]
        
        if np.std(crisis_returns1) > 0 and np.std(crisis_returns2) > 0:
            crisis_corr = float(np.corrcoef(crisis_returns1, crisis_returns2)[0, 1])
            
            if not np.isnan(crisis_corr):
                logger.debug(
                    "crisis_correlation_calculated",
                    crisis_corr=crisis_corr,
                    crisis_observations=np.sum(crisis_mask),
                    quantile=quantile,
                )
                return crisis_corr
        
        return None
    
    def calculate_calm_correlation(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
        quantile: Optional[float] = None,
    ) -> Optional[float]:
        """
        Calculate correlation during calm periods (opposite of crisis).
        
        Calm = periods when both returns are NOT in bottom quantile.
        
        Args:
            returns1: First return series.
            returns2: Second return series.
            quantile: Crisis quantile (calm is opposite).
        
        Returns:
            Calm correlation, or None if insufficient data.
        """
        if quantile is None:
            quantile = self.crisis_quantile
        
        if len(returns1) < 20 or len(returns2) < 20:
            return None
        
        # Align series
        min_len = min(len(returns1), len(returns2))
        returns1_aligned = returns1[-min_len:]
        returns2_aligned = returns2[-min_len:]
        
        # Identify calm periods (both returns NOT in bottom quantile)
        threshold1 = np.quantile(returns1_aligned, quantile)
        threshold2 = np.quantile(returns2_aligned, quantile)
        
        calm_mask = (returns1_aligned > threshold1) & (returns2_aligned > threshold2)
        
        if np.sum(calm_mask) < 10:
            return None
        
        # Calculate correlation during calm
        calm_returns1 = returns1_aligned[calm_mask]
        calm_returns2 = returns2_aligned[calm_mask]
        
        if np.std(calm_returns1) > 0 and np.std(calm_returns2) > 0:
            calm_corr = float(np.corrcoef(calm_returns1, calm_returns2)[0, 1])
            
            if not np.isnan(calm_corr):
                return calm_corr
        
        return None
    
    def compare_crisis_vs_calm(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
    ) -> Optional[dict]:
        """
        Compare correlation in crisis vs calm periods.
        
        Args:
            returns1: First return series.
            returns2: Second return series.
        
        Returns:
            Dictionary with crisis, calm, and overall correlations.
        """
        # Overall correlation
        if len(returns1) < 2 or len(returns2) < 2:
            return None
        
        min_len = min(len(returns1), len(returns2))
        returns1_aligned = returns1[-min_len:]
        returns2_aligned = returns2[-min_len:]
        
        if np.std(returns1_aligned) > 0 and np.std(returns2_aligned) > 0:
            overall_corr = float(np.corrcoef(returns1_aligned, returns2_aligned)[0, 1])
        else:
            overall_corr = 0.0
        
        # Crisis correlation
        crisis_corr = self.calculate_crisis_correlation(returns1, returns2)
        
        # Calm correlation
        calm_corr = self.calculate_calm_correlation(returns1, returns2)
        
        if crisis_corr is None or calm_corr is None:
            return None
        
        # Calculate tail dependency strength
        # Positive value = correlation increases in crisis
        tail_dependency_strength = crisis_corr - calm_corr
        
        result = {
            'overall_correlation': overall_corr,
            'crisis_correlation': crisis_corr,
            'calm_correlation': calm_corr,
            'tail_dependency_strength': tail_dependency_strength,
            'crisis_multiplier': crisis_corr / overall_corr if overall_corr != 0 else 1.0,
        }
        
        if tail_dependency_strength > 0.1:
            logger.info(
                "significant_tail_dependency_detected",
                **result,
            )
        
        return result
    
    def calculate_lower_tail_dependence(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
        quantile: float = 0.05,
    ) -> Optional[float]:
        """
        Calculate lower tail dependence coefficient.
        
        λ_L = P(Y ≤ q | X ≤ q) where q is the quantile threshold.
        
        Measures: Given X is in crisis, what's the probability Y is also in crisis?
        
        Args:
            returns1: First return series (X).
            returns2: Second return series (Y).
            quantile: Tail quantile.
        
        Returns:
            Lower tail dependence coefficient [0, 1], or None if insufficient data.
        """
        if len(returns1) < 20 or len(returns2) < 20:
            return None
        
        # Align series
        min_len = min(len(returns1), len(returns2))
        returns1_aligned = returns1[-min_len:]
        returns2_aligned = returns2[-min_len:]
        
        # Calculate thresholds
        threshold1 = np.quantile(returns1_aligned, quantile)
        threshold2 = np.quantile(returns2_aligned, quantile)
        
        # Count observations
        x_in_tail = returns1_aligned <= threshold1
        y_in_tail = returns2_aligned <= threshold2
        both_in_tail = x_in_tail & y_in_tail
        
        # P(Y in tail | X in tail) = P(both in tail) / P(X in tail)
        p_x_in_tail = np.mean(x_in_tail)
        p_both_in_tail = np.mean(both_in_tail)
        
        if p_x_in_tail > 0:
            tail_dependence = p_both_in_tail / p_x_in_tail
        else:
            tail_dependence = 0.0
        
        logger.debug(
            "lower_tail_dependence_calculated",
            tail_dependence=tail_dependence,
            quantile=quantile,
        )
        
        return float(tail_dependence)
    
    def estimate_tail_adjusted_correlation(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
        regime: str = "calm",
    ) -> Optional[float]:
        """
        Estimate correlation adjusted for current regime.
        
        Args:
            returns1: First return series.
            returns2: Second return series.
            regime: Current market regime ("calm", "volatile", "crisis").
        
        Returns:
            Regime-adjusted correlation, or None if insufficient data.
        """
        comparison = self.compare_crisis_vs_calm(returns1, returns2)
        
        if comparison is None:
            # Fallback to overall correlation
            if len(returns1) >= 2 and len(returns2) >= 2:
                min_len = min(len(returns1), len(returns2))
                returns1_aligned = returns1[-min_len:]
                returns2_aligned = returns2[-min_len:]
                
                if np.std(returns1_aligned) > 0 and np.std(returns2_aligned) > 0:
                    return float(np.corrcoef(returns1_aligned, returns2_aligned)[0, 1])
            return None
        
        # Select correlation based on regime
        if regime == "crisis":
            correlation = comparison['crisis_correlation']
        elif regime == "volatile":
            # Interpolate between calm and crisis
            correlation = (
                0.6 * comparison['calm_correlation'] +
                0.4 * comparison['crisis_correlation']
            )
        else:  # calm
            correlation = comparison['calm_correlation']
        
        logger.debug(
            "tail_adjusted_correlation_estimated",
            regime=regime,
            correlation=correlation,
            overall=comparison['overall_correlation'],
        )
        
        return float(correlation)
    
    def calculate_exceedance_correlation(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
        threshold_std: float = 2.0,
    ) -> Optional[float]:
        """
        Calculate correlation during large moves (exceedances).
        
        Exceedance = returns beyond threshold_std standard deviations.
        
        Args:
            returns1: First return series.
            returns2: Second return series.
            threshold_std: Threshold in standard deviations.
        
        Returns:
            Exceedance correlation, or None if insufficient data.
        """
        if len(returns1) < 20 or len(returns2) < 20:
            return None
        
        # Align series
        min_len = min(len(returns1), len(returns2))
        returns1_aligned = returns1[-min_len:]
        returns2_aligned = returns2[-min_len:]
        
        # Calculate thresholds (mean ± threshold_std * std)
        mean1, std1 = np.mean(returns1_aligned), np.std(returns1_aligned)
        mean2, std2 = np.mean(returns2_aligned), np.std(returns2_aligned)
        
        # Identify exceedances (large moves in either direction)
        exceedance_mask = (
            (np.abs(returns1_aligned - mean1) > threshold_std * std1) |
            (np.abs(returns2_aligned - mean2) > threshold_std * std2)
        )
        
        if np.sum(exceedance_mask) < self.min_crisis_observations:
            return None
        
        # Calculate correlation during exceedances
        exc_returns1 = returns1_aligned[exceedance_mask]
        exc_returns2 = returns2_aligned[exceedance_mask]
        
        if np.std(exc_returns1) > 0 and np.std(exc_returns2) > 0:
            exc_corr = float(np.corrcoef(exc_returns1, exc_returns2)[0, 1])
            
            if not np.isnan(exc_corr):
                logger.debug(
                    "exceedance_correlation_calculated",
                    exceedance_corr=exc_corr,
                    exceedance_count=np.sum(exceedance_mask),
                    threshold_std=threshold_std,
                )
                return exc_corr
        
        return None
    
    def get_tail_risk_multiplier(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
        current_regime: str = "calm",
    ) -> float:
        """
        Get multiplier to apply to base correlation for tail risk.
        
        Args:
            returns1: First return series.
            returns2: Second return series.
            current_regime: Current market regime.
        
        Returns:
            Multiplier [1.0, 2.0] to apply to base correlation.
        """
        comparison = self.compare_crisis_vs_calm(returns1, returns2)
        
        if comparison is None:
            # No tail dependency data, use regime defaults
            regime_multipliers = {
                'calm': 1.0,
                'volatile': 1.2,
                'crisis': 1.5,
            }
            return regime_multipliers.get(current_regime, 1.0)
        
        # Use actual tail dependency strength
        tail_strength = comparison['tail_dependency_strength']
        
        if current_regime == "crisis":
            # Use crisis correlation directly
            multiplier = comparison['crisis_multiplier']
        elif current_regime == "volatile":
            # Interpolate
            multiplier = 1.0 + 0.5 * (comparison['crisis_multiplier'] - 1.0)
        else:  # calm
            multiplier = 1.0
        
        # Clip to reasonable range
        multiplier = max(1.0, min(2.0, multiplier))
        
        logger.debug(
            "tail_risk_multiplier_calculated",
            regime=current_regime,
            multiplier=multiplier,
            tail_strength=tail_strength,
        )
        
        return float(multiplier)
