"""
Bayesian edge calibration for robust edge estimation.

Prevents overconfidence in strategies with limited track records by shrinking
observed edges toward a conservative prior.
"""

from __future__ import annotations

import math
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.edge_estimation_models import CalibratedEdge

logger = get_logger(__name__)


class BayesianEdgeCalibrator:
    """Bayesian shrinkage for edge estimates.
    
    Prevents overconfidence in strategies with limited track record.
    Uses empirical Bayes approach: shrink toward prior based on sample size.
    """
    
    def __init__(
        self,
        prior_edge: float = 0.0,
        prior_strength: float = 10.0,
        min_sample_for_trust: int = 20,
    ):
        """Initialize Bayesian calibrator.

        Args:
            prior_edge: Prior belief about edge (typically 0.0 = no edge).
            prior_strength: Strength of prior (equivalent sample size).
                Higher = more shrinkage. Reduced from 20 to 10 for paper trading
                to allow strategies to demonstrate edge faster.
            min_sample_for_trust: Minimum samples before we start trusting observed edge.
                Reduced from 50 to 20 for paper trading.
        """
        self.prior_edge = prior_edge
        self.prior_strength = prior_strength
        self.min_sample_for_trust = min_sample_for_trust
    
    def calibrate_with_prior(
        self,
        observed_edge: float,
        sample_size: int,
        prior_edge: Optional[float] = None,
        prior_strength: Optional[float] = None,
    ) -> CalibratedEdge:
        """Shrink observed edge toward prior based on sample size.
        
        Formula:
        calibrated = (observed * n + prior * strength) / (n + strength)
        
        Where:
        - n = sample_size (number of trades)
        - strength = prior_strength (equivalent sample size of prior)
        
        Example:
        - Observed edge: 8% after 10 trades
        - Prior edge: 0% with strength 20
        - Calibrated: (0.08*10 + 0*20)/(10+20) = 2.67%
        
        This prevents betting big on lucky streaks!
        
        Args:
            observed_edge: Observed edge from historical data.
            sample_size: Number of observations (trades).
            prior_edge: Override default prior edge.
            prior_strength: Override default prior strength.
        
        Returns:
            CalibratedEdge with shrinkage applied.
        """
        if prior_edge is None:
            prior_edge = self.prior_edge
        
        if prior_strength is None:
            prior_strength = self.prior_strength
        
        # Calculate shrinkage factor (how much we trust the data)
        total_weight = sample_size + prior_strength
        data_weight = sample_size / total_weight if total_weight > 0 else 0
        shrinkage_factor = 1.0 - data_weight  # How much we shrink toward prior
        
        # Calculate calibrated edge
        if total_weight > 0:
            calibrated_edge = (
                observed_edge * sample_size + prior_edge * prior_strength
            ) / total_weight
        else:
            calibrated_edge = prior_edge
        
        # Estimate uncertainty using Wilson score interval approach
        uncertainty = self.estimate_uncertainty(
            sample_size=sample_size,
            observed_edge=observed_edge,
            calibrated_edge=calibrated_edge,
        )
        
        # Calculate 95% confidence intervals
        # Use t-distribution for small samples, normal for large
        if sample_size < 30:
            # Conservative: wider intervals for small samples
            z_score = 2.5  # Roughly t(10) at 95%
        else:
            z_score = 1.96  # Normal at 95%
        
        margin = z_score * uncertainty
        lower_bound = calibrated_edge - margin
        upper_bound = calibrated_edge + margin
        
        result = CalibratedEdge(
            observed_edge=observed_edge,
            calibrated_edge=calibrated_edge,
            prior_edge=prior_edge,
            sample_size=sample_size,
            prior_strength=prior_strength,
            shrinkage_factor=shrinkage_factor,
            uncertainty=uncertainty,
            confidence_intervals=(lower_bound, upper_bound),
        )
        
        logger.debug(
            "edge_calibrated",
            observed=f"{observed_edge:.4f}",
            calibrated=f"{calibrated_edge:.4f}",
            sample_size=sample_size,
            shrinkage=f"{shrinkage_factor:.2f}",
            uncertainty=f"{uncertainty:.4f}",
        )
        
        return result
    
    def estimate_uncertainty(
        self,
        sample_size: int,
        observed_edge: float,
        calibrated_edge: float,
    ) -> float:
        """Estimate uncertainty in edge estimate.
        
        Uses a combination of:
        1. Sampling uncertainty (decreases with sample size)
        2. Estimation uncertainty (based on edge variance)
        
        Args:
            sample_size: Number of observations.
            observed_edge: Observed edge.
            calibrated_edge: Calibrated edge.
        
        Returns:
            Uncertainty estimate (standard error).
        """
        if sample_size == 0:
            return 1.0  # Maximum uncertainty
        
        # Base uncertainty from sample size
        # For binary outcomes, variance ~ p(1-p)
        # Assume worst case: p = 0.5, variance = 0.25
        # Standard error = sqrt(variance / n)
        base_uncertainty = math.sqrt(0.25 / sample_size)
        
        # Adjust for edge magnitude (higher edges = more uncertainty)
        edge_adjustment = 1.0 + abs(calibrated_edge)
        
        uncertainty = base_uncertainty * edge_adjustment
        
        # Additional uncertainty from shrinkage
        # If we shrunk a lot, we're uncertain
        shrinkage_uncertainty = abs(observed_edge - calibrated_edge)
        
        # Combine uncertainties (root sum of squares)
        total_uncertainty = math.sqrt(
            uncertainty ** 2 + shrinkage_uncertainty ** 2
        )
        
        # Cap at reasonable maximum
        return min(total_uncertainty, 0.5)
    
    def calculate_confidence_intervals_bootstrap(
        self,
        edges: list[float],
        confidence_level: float = 0.95,
        num_bootstrap: int = 1000,
    ) -> tuple[float, float, float]:
        """Calculate confidence intervals using bootstrap.
        
        More accurate for small samples with non-normal distributions.
        
        Args:
            edges: List of observed edges.
            confidence_level: Confidence level (e.g., 0.95 for 95%).
            num_bootstrap: Number of bootstrap samples.
        
        Returns:
            Tuple of (lower_bound, median, upper_bound).
        """
        if not edges:
            return (0.0, 0.0, 0.0)
        
        import random
        
        # Bootstrap resampling
        bootstrap_means = []
        n = len(edges)
        
        for _ in range(num_bootstrap):
            # Resample with replacement
            sample = random.choices(edges, k=n)
            bootstrap_means.append(sum(sample) / len(sample))
        
        # Calculate percentiles
        bootstrap_means.sort()
        alpha = 1.0 - confidence_level
        lower_idx = int(num_bootstrap * alpha / 2)
        upper_idx = int(num_bootstrap * (1 - alpha / 2))
        median_idx = int(num_bootstrap * 0.5)
        
        lower_bound = bootstrap_means[lower_idx]
        median = bootstrap_means[median_idx]
        upper_bound = bootstrap_means[upper_idx]
        
        logger.debug(
            "bootstrap_confidence_intervals",
            sample_size=n,
            num_bootstrap=num_bootstrap,
            lower=f"{lower_bound:.4f}",
            median=f"{median:.4f}",
            upper=f"{upper_bound:.4f}",
        )
        
        return (lower_bound, median, upper_bound)
    
    def adjust_for_regime_uncertainty(
        self,
        calibrated: CalibratedEdge,
        regime_sample_size: int,
        regime_edge: Optional[float] = None,
    ) -> CalibratedEdge:
        """Further adjust for regime-specific uncertainty.
        
        If we have regime-specific data, blend it with overall calibrated edge.
        
        Args:
            calibrated: Initial calibrated edge.
            regime_sample_size: Sample size in current regime.
            regime_edge: Observed edge in current regime (if available).
        
        Returns:
            Further calibrated edge incorporating regime information.
        """
        if regime_edge is None:
            # No regime-specific data, just increase uncertainty
            adjusted_uncertainty = calibrated.uncertainty * (1.0 + 0.5 / max(1, regime_sample_size))
            
            margin = 1.96 * adjusted_uncertainty
            new_intervals = (
                calibrated.calibrated_edge - margin,
                calibrated.calibrated_edge + margin,
            )
            
            return CalibratedEdge(
                observed_edge=calibrated.observed_edge,
                calibrated_edge=calibrated.calibrated_edge,
                prior_edge=calibrated.prior_edge,
                sample_size=calibrated.sample_size,
                prior_strength=calibrated.prior_strength,
                shrinkage_factor=calibrated.shrinkage_factor,
                uncertainty=adjusted_uncertainty,
                confidence_intervals=new_intervals,
            )
        
        # Blend overall calibrated edge with regime-specific edge
        # Weight by sample sizes
        overall_weight = calibrated.sample_size
        regime_weight = regime_sample_size
        total_weight = overall_weight + regime_weight
        
        if total_weight > 0:
            blended_edge = (
                calibrated.calibrated_edge * overall_weight +
                regime_edge * regime_weight
            ) / total_weight
        else:
            blended_edge = calibrated.calibrated_edge
        
        # Uncertainty increases if edges disagree
        disagreement = abs(calibrated.calibrated_edge - regime_edge)
        adjusted_uncertainty = math.sqrt(
            calibrated.uncertainty ** 2 + (disagreement / 2) ** 2
        )
        
        margin = 1.96 * adjusted_uncertainty
        new_intervals = (
            blended_edge - margin,
            blended_edge + margin,
        )
        
        logger.debug(
            "regime_adjusted",
            overall_edge=f"{calibrated.calibrated_edge:.4f}",
            regime_edge=f"{regime_edge:.4f}",
            blended=f"{blended_edge:.4f}",
            regime_sample=regime_sample_size,
        )
        
        return CalibratedEdge(
            observed_edge=calibrated.observed_edge,
            calibrated_edge=blended_edge,
            prior_edge=calibrated.prior_edge,
            sample_size=calibrated.sample_size + regime_sample_size,
            prior_strength=calibrated.prior_strength,
            shrinkage_factor=calibrated.shrinkage_factor,
            uncertainty=adjusted_uncertainty,
            confidence_intervals=new_intervals,
        )
    
    def should_trust_edge(
        self,
        calibrated: CalibratedEdge,
        min_edge: float = 0.02,
        min_confidence: float = 0.7,
    ) -> bool:
        """Determine if we should trust this edge for trading.
        
        Args:
            calibrated: Calibrated edge.
            min_edge: Minimum edge threshold.
            min_confidence: Minimum confidence (= 1 - uncertainty).
        
        Returns:
            True if edge is reliable enough for trading.
        """
        # Check if lower bound exceeds minimum
        if calibrated.confidence_intervals[0] < min_edge:
            return False
        
        # Check if uncertainty is acceptable
        confidence = 1.0 - calibrated.uncertainty
        if confidence < min_confidence:
            return False
        
        # Check if we have minimum sample size
        if calibrated.sample_size < self.min_sample_for_trust:
            return False
        
        return True
