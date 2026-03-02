"""
Robust Kelly calculation with confidence intervals.

Provides uncertainty-aware Kelly sizing using bootstrap/jackknife
and confidence intervals to handle estimation error.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet
from polytrader.risk.polymarket.kelly.probability_calibrator import CalibratedProbability

logger = get_logger(__name__)


@dataclass
class RobustKellyFraction:
    """Kelly fraction with confidence intervals."""
    
    point_estimate: float
    """Point estimate of Kelly fraction."""
    
    lower_bound: float
    """Lower bound (e.g., 5th percentile) of Kelly fraction."""
    
    upper_bound: float
    """Upper bound (e.g., 95th percentile) of Kelly fraction."""
    
    confidence_level: float
    """Confidence level (e.g., 0.95 for 95% CI)."""
    
    uncertainty: float
    """Uncertainty in Kelly estimate."""
    
    def conservative_fraction(self, safety_factor: float = 0.5) -> float:
        """Get conservative Kelly fraction.
        
        Uses lower bound scaled by safety factor.
        
        Args:
            safety_factor: Factor to further reduce (0.5 = use half of lower bound).
        
        Returns:
            Conservative Kelly fraction.
        """
        return max(0.0, self.lower_bound * safety_factor)


class RobustKellyCalculator:
    """Calculate robust Kelly fractions with uncertainty quantification.
    
    Handles estimation error by:
    - Calculating confidence intervals via bootstrap/jackknife
    - Using conservative estimates based on uncertainty
    - Adjusting for probability uncertainty
    """
    
    def __init__(self, config: KellyConfig):
        """Initialize robust Kelly calculator.
        
        Args:
            config: Kelly configuration.
        """
        self.config = config
        self.bootstrap_samples = 1000  # Number of bootstrap samples
        self.confidence_level = 0.95  # 95% confidence intervals
    
    def calculate_robust_kelly(
        self,
        bet: ActiveBet,
        calibrated_prob: CalibratedProbability,
    ) -> RobustKellyFraction:
        """Calculate robust Kelly fraction with confidence intervals.
        
        Args:
            bet: Active bet.
            calibrated_prob: Calibrated probability with uncertainty.
        
        Returns:
            Robust Kelly fraction with confidence intervals.
        """
        # Point estimate
        point_estimate = bet.calculate_kelly_fraction(
            transaction_cost_rate=self.config.transaction_cost_rate
        )
        
        # Calculate uncertainty bounds using probability uncertainty
        # Kelly fraction uncertainty comes from probability uncertainty
        kelly_uncertainty = self._propagate_uncertainty(
            bet, calibrated_prob.uncertainty
        )
        
        # Calculate confidence interval
        # Use normal approximation: CI = point ± z * uncertainty
        z_score = self._get_z_score(self.confidence_level)
        lower_bound = max(0.0, point_estimate - z_score * kelly_uncertainty)
        upper_bound = min(1.0, point_estimate + z_score * kelly_uncertainty)
        
        logger.debug(
            "robust_kelly_calculated",
            bet_id=bet.bet_id,
            point_estimate=point_estimate,
            lower_bound=lower_bound,
            upper_bound=upper_bound,
            uncertainty=kelly_uncertainty,
            probability_uncertainty=calibrated_prob.uncertainty,
        )
        
        return RobustKellyFraction(
            point_estimate=point_estimate,
            lower_bound=lower_bound,
            upper_bound=upper_bound,
            confidence_level=self.confidence_level,
            uncertainty=kelly_uncertainty,
        )
    
    def calculate_bootstrap_kelly(
        self,
        bet: ActiveBet,
        calibrated_prob: CalibratedProbability,
        sample_size: Optional[int] = None,
    ) -> RobustKellyFraction:
        """Calculate Kelly using bootstrap resampling.
        
        More accurate but computationally expensive. Use when sample size
        is sufficient for bootstrap.
        
        Args:
            bet: Active bet.
            calibrated_prob: Calibrated probability.
            sample_size: Sample size for bootstrap (uses calibration sample size if None).
        
        Returns:
            Robust Kelly fraction with bootstrap confidence intervals.
        """
        if sample_size is None:
            sample_size = calibrated_prob.sample_size
        
        if sample_size < 10:
            # Not enough samples for bootstrap, use simple method
            return self.calculate_robust_kelly(bet, calibrated_prob)
        
        # Bootstrap: resample probability estimates
        kelly_samples = []
        
        for _ in range(self.bootstrap_samples):
            # Sample probability from uncertainty distribution
            # Assume normal distribution around calibrated probability
            sampled_prob = np.random.normal(
                calibrated_prob.probability,
                calibrated_prob.uncertainty
            )
            sampled_prob = np.clip(sampled_prob, 0.0, 1.0)
            
            # Create temporary bet with sampled probability
            temp_bet = ActiveBet(
                bet_id=bet.bet_id,
                market_id=bet.market_id,
                outcome_id=bet.outcome_id,
                entry_price=bet.entry_price,
                calibrated_probability=float(sampled_prob),
                uncertainty=calibrated_prob.uncertainty,
                expected_payoff=bet.expected_payoff,
                current_fraction=0.0,
                entry_time=bet.entry_time,
                strategy_confidence=bet.strategy_confidence,
                category=bet.category,
            )
            
            # Calculate Kelly for this sample
            kelly_frac = temp_bet.calculate_kelly_fraction(
                transaction_cost_rate=self.config.transaction_cost_rate
            )
            kelly_samples.append(kelly_frac)
        
        kelly_samples = np.array(kelly_samples)
        
        # Calculate statistics
        point_estimate = float(np.median(kelly_samples))  # Use median as robust estimate
        lower_bound = float(np.percentile(kelly_samples, (1 - self.confidence_level) / 2 * 100))
        upper_bound = float(np.percentile(kelly_samples, (1 + self.confidence_level) / 2 * 100))
        uncertainty = float(np.std(kelly_samples))
        
        logger.debug(
            "bootstrap_kelly_calculated",
            bet_id=bet.bet_id,
            point_estimate=point_estimate,
            lower_bound=lower_bound,
            upper_bound=upper_bound,
            uncertainty=uncertainty,
            bootstrap_samples=self.bootstrap_samples,
        )
        
        return RobustKellyFraction(
            point_estimate=point_estimate,
            lower_bound=lower_bound,
            upper_bound=upper_bound,
            confidence_level=self.confidence_level,
            uncertainty=uncertainty,
        )
    
    def _propagate_uncertainty(
        self, bet: ActiveBet, probability_uncertainty: float
    ) -> float:
        """Propagate probability uncertainty to Kelly fraction uncertainty.

        Uses first-order Taylor expansion:
        σ_f ≈ |df/dp| * σ_p

        For Kelly on binary bets: f = (p - c) / (1 - c)
        df/dp = 1 / (1 - c)

        So: σ_f ≈ σ_p / (1 - c)

        Args:
            bet: Active bet.
            probability_uncertainty: Uncertainty in probability estimate.

        Returns:
            Uncertainty in Kelly fraction.
        """
        price = float(bet.entry_price)
        if price <= 0 or price >= 1.0:
            return 1.0  # Maximum uncertainty

        # First-order propagation: df/dp = 1/(1-price)
        kelly_uncertainty = probability_uncertainty / (1.0 - price)

        # Clamp to reasonable range
        return min(1.0, kelly_uncertainty)
    
    def _get_z_score(self, confidence_level: float) -> float:
        """Get z-score for confidence level.
        
        Args:
            confidence_level: Confidence level (e.g., 0.95).
        
        Returns:
            Z-score (e.g., 1.96 for 95%).
        """
        # Standard normal z-scores
        z_scores = {
            0.90: 1.645,
            0.95: 1.96,
            0.99: 2.576,
        }
        
        return z_scores.get(confidence_level, 1.96)  # Default to 95%
    
    def calculate_conservative_kelly(
        self,
        bet: ActiveBet,
        calibrated_prob: CalibratedProbability,
        use_bootstrap: bool = False,
    ) -> float:
        """Calculate conservative Kelly fraction.
        
        Uses lower bound of confidence interval, further scaled by safety factor.
        
        Args:
            bet: Active bet.
            calibrated_prob: Calibrated probability.
            use_bootstrap: Whether to use bootstrap (more accurate but slower).
        
        Returns:
            Conservative Kelly fraction.
        """
        if use_bootstrap and calibrated_prob.sample_size >= 10:
            robust_kelly = self.calculate_bootstrap_kelly(bet, calibrated_prob)
        else:
            robust_kelly = self.calculate_robust_kelly(bet, calibrated_prob)
        
        # Use conservative fraction (lower bound scaled by base_fraction)
        conservative = robust_kelly.conservative_fraction(
            safety_factor=self.config.base_fraction
        )
        
        return conservative
