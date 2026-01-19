"""
Non-linear correlation detection using mutual information.

Captures non-linear dependencies, threshold effects, and regime changes
that Pearson correlation misses.
"""

from __future__ import annotations

from typing import Optional
import math

import numpy as np
from sklearn.feature_selection import mutual_info_regression

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class NonLinearCorrelationEstimator:
    """
    Estimates non-linear dependencies using mutual information.
    
    Mutual Information I(X;Y) measures how much knowing X reduces 
    uncertainty about Y. Captures non-linear relationships that
    Pearson correlation (linear only) would miss.
    
    Example use cases:
    - Threshold effects: "Trump wins → Crypto pumps" only above certain threshold
    - Regime changes: Correlation changes in different market conditions
    - Non-monotonic relationships: U-shaped or inverted U-shaped dependencies
    """
    
    def __init__(
        self,
        n_neighbors: int = 3,
        min_observations: int = 20,
    ):
        """Initialize estimator.
        
        Args:
            n_neighbors: Number of neighbors for MI estimation (lower = less smooth).
            min_observations: Minimum observations required for reliable MI.
        """
        self.n_neighbors = n_neighbors
        self.min_observations = min_observations
    
    def compute_mutual_information(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
    ) -> Optional[float]:
        """
        Compute mutual information between two return series.
        
        MI is always non-negative. Higher values indicate stronger dependency
        (linear or non-linear).
        
        Args:
            returns1: First return series.
            returns2: Second return series.
        
        Returns:
            MI score [0, 1] where 0 = independent, 1 = perfect dependency.
            Returns None if insufficient data.
        """
        if len(returns1) < self.min_observations or len(returns2) < self.min_observations:
            logger.debug(
                "insufficient_observations_for_mi",
                returns1_len=len(returns1),
                returns2_len=len(returns2),
                min_required=self.min_observations,
            )
            return None
        
        # Align series to same length
        min_len = min(len(returns1), len(returns2))
        returns1_aligned = returns1[-min_len:]
        returns2_aligned = returns2[-min_len:]
        
        # Check for constant series (zero variance)
        if np.std(returns1_aligned) == 0 or np.std(returns2_aligned) == 0:
            logger.debug("constant_series_detected", msg="Cannot compute MI for constant series")
            return 0.0
        
        try:
            # Compute MI using sklearn
            # MI is in nats (natural logarithm), we'll normalize it
            mi_score = mutual_info_regression(
                returns1_aligned.reshape(-1, 1),
                returns2_aligned,
                n_neighbors=self.n_neighbors,
                random_state=42,  # Reproducibility
            )[0]
            
            # Normalize by entropy of Y for bounded [0, 1] interpretation
            # MI(X;Y) / H(Y) gives normalized MI
            h_y = self._entropy(returns2_aligned)
            
            if h_y > 0:
                normalized_mi = mi_score / h_y
                # Clip to [0, 1] range
                normalized_mi = float(np.clip(normalized_mi, 0.0, 1.0))
            else:
                normalized_mi = 0.0
            
            logger.debug(
                "mutual_information_computed",
                mi_raw=mi_score,
                mi_normalized=normalized_mi,
                entropy_y=h_y,
                observations=min_len,
            )
            
            return normalized_mi
            
        except Exception as e:
            logger.warning(
                "mutual_information_computation_failed",
                error=str(e),
            )
            return None
    
    def _entropy(self, data: np.ndarray, bins: int = 10) -> float:
        """
        Calculate Shannon entropy of data.
        
        H(X) = -Σ p(x) log p(x)
        
        Args:
            data: Data array.
            bins: Number of bins for histogram estimation.
        
        Returns:
            Entropy in nats.
        """
        # Discretize data into bins
        hist, _ = np.histogram(data, bins=bins, density=True)
        
        # Remove zero probabilities (log(0) undefined)
        hist = hist[hist > 0]
        
        # Normalize to get probabilities
        bin_width = (np.max(data) - np.min(data)) / bins
        probabilities = hist * bin_width
        
        # Calculate entropy
        entropy = -np.sum(probabilities * np.log(probabilities))
        
        return float(entropy)
    
    def compare_linear_vs_nonlinear(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
    ) -> Optional[dict]:
        """
        Compare Pearson (linear) vs MI (captures all dependencies).
        
        If MI is significantly higher than |Pearson|, a non-linear
        relationship exists.
        
        Args:
            returns1: First return series.
            returns2: Second return series.
        
        Returns:
            Dictionary with:
                - pearson: Pearson correlation [-1, 1]
                - mutual_info: Normalized MI [0, 1]
                - nonlinearity_detected: True if MI >> |Pearson|
                - correlation_type: 'linear', 'non-linear', or 'weak'
            Returns None if insufficient data.
        """
        # Compute Pearson correlation
        if len(returns1) < 2 or len(returns2) < 2:
            return None
        
        # Align series
        min_len = min(len(returns1), len(returns2))
        returns1_aligned = returns1[-min_len:]
        returns2_aligned = returns2[-min_len:]
        
        # Pearson correlation
        if np.std(returns1_aligned) > 0 and np.std(returns2_aligned) > 0:
            pearson = float(np.corrcoef(returns1_aligned, returns2_aligned)[0, 1])
            
            # Handle NaN
            if np.isnan(pearson):
                pearson = 0.0
        else:
            pearson = 0.0
        
        # Compute MI
        mi = self.compute_mutual_information(returns1_aligned, returns2_aligned)
        
        if mi is None:
            return None
        
        # Detect non-linearity
        # If MI is significantly higher than |Pearson|, non-linearity exists
        # Threshold: MI > |Pearson| + 0.2
        pearson_abs = abs(pearson)
        nonlinearity_threshold = 0.2
        
        nonlinear = mi > (pearson_abs + nonlinearity_threshold)
        
        # Classify correlation type
        if mi < 0.1:
            correlation_type = 'weak'
        elif nonlinear:
            correlation_type = 'non-linear'
        else:
            correlation_type = 'linear'
        
        result = {
            'pearson': pearson,
            'mutual_info': mi,
            'nonlinearity_detected': nonlinear,
            'correlation_type': correlation_type,
            'nonlinearity_strength': max(0.0, mi - pearson_abs),  # How much MI exceeds Pearson
        }
        
        logger.info(
            "linear_vs_nonlinear_comparison",
            **result,
        )
        
        return result
    
    def detect_threshold_effect(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
        n_quantiles: int = 4,
    ) -> Optional[dict]:
        """
        Detect threshold effects in correlation.
        
        Checks if correlation changes significantly across different
        quantiles of returns1.
        
        Example: "Trump wins" might only affect crypto when probability > 60%
        
        Args:
            returns1: First return series (predictor).
            returns2: Second return series (response).
            n_quantiles: Number of quantiles to split data into.
        
        Returns:
            Dictionary with quantile-specific correlations and threshold detection.
            Returns None if insufficient data.
        """
        if len(returns1) < self.min_observations or len(returns2) < self.min_observations:
            return None
        
        # Align series
        min_len = min(len(returns1), len(returns2))
        returns1_aligned = returns1[-min_len:]
        returns2_aligned = returns2[-min_len:]
        
        # Calculate quantile thresholds
        quantiles = np.linspace(0, 1, n_quantiles + 1)
        thresholds = np.quantile(returns1_aligned, quantiles)
        
        # Calculate correlation in each quantile
        quantile_correlations = []
        
        for i in range(n_quantiles):
            mask = (returns1_aligned >= thresholds[i]) & (returns1_aligned < thresholds[i + 1])
            
            if i == n_quantiles - 1:  # Last quantile includes upper bound
                mask = (returns1_aligned >= thresholds[i]) & (returns1_aligned <= thresholds[i + 1])
            
            if np.sum(mask) < 5:  # Need at least 5 observations per quantile
                quantile_correlations.append(0.0)
                continue
            
            r1_q = returns1_aligned[mask]
            r2_q = returns2_aligned[mask]
            
            if np.std(r1_q) > 0 and np.std(r2_q) > 0:
                corr_q = float(np.corrcoef(r1_q, r2_q)[0, 1])
                if not np.isnan(corr_q):
                    quantile_correlations.append(corr_q)
                else:
                    quantile_correlations.append(0.0)
            else:
                quantile_correlations.append(0.0)
        
        # Detect threshold effect: Large variance in correlations across quantiles
        corr_variance = np.var(quantile_correlations)
        threshold_detected = corr_variance > 0.1  # Significant variation
        
        result = {
            'quantile_correlations': quantile_correlations,
            'correlation_variance': float(corr_variance),
            'threshold_detected': threshold_detected,
            'strongest_quantile': int(np.argmax(np.abs(quantile_correlations))),
            'weakest_quantile': int(np.argmin(np.abs(quantile_correlations))),
        }
        
        if threshold_detected:
            logger.info(
                "threshold_effect_detected",
                correlation_variance=corr_variance,
                quantile_correlations=quantile_correlations,
            )
        
        return result
    
    def calculate_rank_correlation(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
    ) -> Optional[float]:
        """
        Calculate Spearman rank correlation.
        
        Captures monotonic (but not necessarily linear) relationships.
        Useful as middle ground between Pearson and MI.
        
        Args:
            returns1: First return series.
            returns2: Second return series.
        
        Returns:
            Spearman correlation [-1, 1] or None if insufficient data.
        """
        if len(returns1) < self.min_observations or len(returns2) < self.min_observations:
            return None
        
        # Align series
        min_len = min(len(returns1), len(returns2))
        returns1_aligned = returns1[-min_len:]
        returns2_aligned = returns2[-min_len:]
        
        try:
            from scipy.stats import spearmanr
            
            spearman_corr, p_value = spearmanr(returns1_aligned, returns2_aligned)
            
            logger.debug(
                "rank_correlation_computed",
                spearman=spearman_corr,
                p_value=p_value,
            )
            
            return float(spearman_corr)
            
        except Exception as e:
            logger.warning(
                "rank_correlation_computation_failed",
                error=str(e),
            )
            return None
    
    def get_best_correlation_measure(
        self,
        returns1: np.ndarray,
        returns2: np.ndarray,
    ) -> dict:
        """
        Determine the best correlation measure for this pair.
        
        Returns all measures and recommends which to use.
        
        Args:
            returns1: First return series.
            returns2: Second return series.
        
        Returns:
            Dictionary with all measures and recommendation.
        """
        comparison = self.compare_linear_vs_nonlinear(returns1, returns2)
        
        if comparison is None:
            return {
                'recommended_measure': 'insufficient_data',
                'recommended_value': 0.0,
                'measures': {},
            }
        
        spearman = self.calculate_rank_correlation(returns1, returns2)
        threshold_analysis = self.detect_threshold_effect(returns1, returns2)
        
        # Determine recommendation
        if comparison['correlation_type'] == 'non-linear':
            recommended_measure = 'mutual_information'
            recommended_value = comparison['mutual_info']
        elif comparison['correlation_type'] == 'linear':
            recommended_measure = 'pearson'
            recommended_value = comparison['pearson']
        else:  # weak
            recommended_measure = 'none'
            recommended_value = 0.0
        
        # If threshold effect detected, flag it
        if threshold_analysis and threshold_analysis['threshold_detected']:
            recommended_measure = f"{recommended_measure}_with_threshold_effect"
        
        return {
            'recommended_measure': recommended_measure,
            'recommended_value': float(recommended_value),
            'measures': {
                'pearson': comparison['pearson'],
                'mutual_info': comparison['mutual_info'],
                'spearman': spearman if spearman is not None else 0.0,
            },
            'nonlinearity_detected': comparison['nonlinearity_detected'],
            'threshold_effect': threshold_analysis,
        }
