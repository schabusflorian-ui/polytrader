"""
Probability calibration for Kelly bet sizing.

Calibrates strategy-provided probabilities using historical performance data
and Bayesian updating to improve accuracy.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from polytrader.core.exceptions import CalibrationError
from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.signals.polymarket.strategy_performance import (
    StrategyPerformance,
    StrategyPerformanceTracker,
)

logger = get_logger(__name__)


@dataclass
class CalibratedProbability:
    """Calibrated probability with uncertainty estimate."""

    probability: float
    """Calibrated win probability [0.0, 1.0]."""
    
    uncertainty: float
    """Uncertainty in probability estimate (σ_p) [0.0, 1.0]."""
    
    calibration_method: str
    """Method used for calibration (e.g., 'historical', 'bayesian', 'raw')."""
    
    sample_size: int = 0
    """Number of samples used for calibration."""


class ProbabilityCalibrator:
    """Calibrate strategy-provided probabilities using historical performance.
    
    Calibration improves bet sizing by adjusting strategy confidence scores
    based on actual historical win rates. This accounts for overconfidence
    or underconfidence in strategy predictions.
    """

    def __init__(
        self,
        config: KellyConfig,
        performance_tracker: Optional[StrategyPerformanceTracker] = None,
    ):
        """Initialize calibrator.
        
        Args:
            config: Kelly configuration.
            performance_tracker: Optional strategy performance tracker.
                If None, uses raw probabilities without calibration.
        """
        self.config = config
        self.performance_tracker = performance_tracker

    def calibrate(
        self,
        strategy_name: str,
        raw_probability: float,
        strategy_confidence: float = 1.0,
    ) -> CalibratedProbability:
        """Calibrate a probability estimate.
        
        Args:
            strategy_name: Name of strategy providing the probability.
            raw_probability: Raw probability estimate from strategy [0.0, 1.0].
            strategy_confidence: Strategy confidence score [0.0, 1.0].
        
        Returns:
            Calibrated probability with uncertainty estimate.
        
        Raises:
            CalibrationError: If calibration fails.
        """
        if not strategy_name:
            raise CalibrationError("strategy_name cannot be empty")
        
        if not isinstance(raw_probability, (int, float)):
            raise CalibrationError(f"raw_probability must be numeric, got {type(raw_probability)}")
        
        if not 0.0 <= strategy_confidence <= 1.0:
            raise CalibrationError(
                f"strategy_confidence must be in [0.0, 1.0], got {strategy_confidence}"
            )
        
        # Clamp probability to valid range
        raw_probability = max(0.0, min(1.0, raw_probability))
        
        # If no performance tracker, use raw probability with high uncertainty
        if self.performance_tracker is None:
            return CalibratedProbability(
                probability=raw_probability,
                uncertainty=0.2,  # High uncertainty when no history
                calibration_method="raw",
                sample_size=0,
            )
        
        # Get historical performance
        performance = self.performance_tracker.get_performance(strategy_name)
        
        if performance is None or performance.total_trades < self.config.min_calibration_samples:
            # Not enough samples, use conservative calibration
            return self._conservative_calibration(
                raw_probability, strategy_confidence, performance
            )
        
        # Use historical win rate for calibration
        historical_win_rate = performance.win_rate
        
        # Blend strategy probability with historical win rate
        # p_calibrated = α * p_strategy + (1-α) * p_historical
        alpha = self.config.calibration_alpha
        calibrated_prob = alpha * raw_probability + (1 - alpha) * historical_win_rate
        
        # Estimate uncertainty based on sample size
        uncertainty = self._estimate_uncertainty(
            performance.total_trades, calibrated_prob
        )
        
        # Apply confidence adjustment
        # Lower confidence increases uncertainty
        uncertainty *= (2.0 - strategy_confidence)
        
        # Clamp to valid range
        calibrated_prob = max(0.0, min(1.0, calibrated_prob))
        uncertainty = max(0.0, min(1.0, uncertainty))
        
        logger.debug(
            "probability_calibrated",
            strategy_name=strategy_name,
            raw_probability=raw_probability,
            calibrated_probability=calibrated_prob,
            historical_win_rate=historical_win_rate,
            uncertainty=uncertainty,
            sample_size=performance.total_trades,
        )
        
        return CalibratedProbability(
            probability=calibrated_prob,
            uncertainty=uncertainty,
            calibration_method="historical",
            sample_size=performance.total_trades,
        )

    def calibrate_bayesian(
        self,
        strategy_name: str,
        raw_probability: float,
        prior_alpha: float = 1.0,
        prior_beta: float = 1.0,
    ) -> CalibratedProbability:
        """Calibrate using Bayesian updating with beta prior.
        
        Uses beta-binomial conjugate prior for probability estimation.
        
        Args:
            strategy_name: Name of strategy.
            raw_probability: Raw probability estimate.
            prior_alpha: Beta prior alpha parameter (default: uniform prior).
            prior_beta: Beta prior beta parameter (default: uniform prior).
        
        Returns:
            Calibrated probability with uncertainty.
        """
        if self.performance_tracker is None:
            return CalibratedProbability(
                probability=raw_probability,
                uncertainty=0.2,
                calibration_method="bayesian_no_data",
                sample_size=0,
            )
        
        performance = self.performance_tracker.get_performance(strategy_name)
        
        if performance is None or performance.total_trades == 0:
            # No data, use prior
            posterior_alpha = prior_alpha
            posterior_beta = prior_beta
            sample_size = 0
        else:
            # Update prior with observed wins and losses
            wins = performance.profitable_trades
            losses = performance.total_trades - wins
            posterior_alpha = prior_alpha + wins
            posterior_beta = prior_beta + losses
            sample_size = performance.total_trades
        
        # Posterior mean is alpha / (alpha + beta)
        calibrated_prob = posterior_alpha / (posterior_alpha + posterior_beta)
        
        # Posterior variance for uncertainty
        # Var(p) = (alpha * beta) / ((alpha + beta)^2 * (alpha + beta + 1))
        total = posterior_alpha + posterior_beta
        if total > 1:
            variance = (posterior_alpha * posterior_beta) / (
                total * total * (total + 1)
            )
            uncertainty = np.sqrt(variance)
        else:
            uncertainty = 0.5  # High uncertainty with weak prior
        
        # Blend with strategy probability using config alpha
        alpha = self.config.calibration_alpha
        calibrated_prob = alpha * raw_probability + (1 - alpha) * calibrated_prob
        
        calibrated_prob = max(0.0, min(1.0, calibrated_prob))
        uncertainty = max(0.0, min(1.0, uncertainty))
        
        logger.debug(
            "probability_calibrated_bayesian",
            strategy_name=strategy_name,
            raw_probability=raw_probability,
            calibrated_probability=calibrated_prob,
            posterior_alpha=posterior_alpha,
            posterior_beta=posterior_beta,
            uncertainty=uncertainty,
        )
        
        return CalibratedProbability(
            probability=calibrated_prob,
            uncertainty=uncertainty,
            calibration_method="bayesian",
            sample_size=sample_size,
        )

    def _conservative_calibration(
        self,
        raw_probability: float,
        strategy_confidence: float,
        performance: Optional[StrategyPerformance],
    ) -> CalibratedProbability:
        """Apply conservative calibration when sample size is insufficient.
        
        Args:
            raw_probability: Raw probability.
            strategy_confidence: Strategy confidence.
            performance: Optional performance data.
        
        Returns:
            Conservatively calibrated probability.
        """
        # Use raw probability but with high uncertainty
        # Shrink towards 0.5 (no edge) when confidence is low
        if strategy_confidence < 0.5:
            # Low confidence: shrink towards neutral
            calibrated_prob = 0.5 + (raw_probability - 0.5) * strategy_confidence
        else:
            calibrated_prob = raw_probability
        
        # High uncertainty when we don't have enough data
        uncertainty = 0.3 * (2.0 - strategy_confidence)
        
        sample_size = performance.total_trades if performance else 0
        
        return CalibratedProbability(
            probability=max(0.0, min(1.0, calibrated_prob)),
            uncertainty=max(0.0, min(1.0, uncertainty)),
            calibration_method="conservative",
            sample_size=sample_size,
        )

    def _estimate_uncertainty(self, sample_size: int, probability: float) -> float:
        """Estimate uncertainty in probability based on sample size.
        
        Uses binomial standard error: σ = sqrt(p * (1-p) / n)
        
        Args:
            sample_size: Number of samples.
            probability: Estimated probability.
        
        Returns:
            Uncertainty estimate [0.0, 1.0].
        """
        if sample_size <= 0:
            return 0.5  # Maximum uncertainty
        
        # Binomial standard error
        variance = probability * (1 - probability) / sample_size
        std_error = np.sqrt(variance)
        
        # Clamp to reasonable range
        return min(0.5, std_error * 2)  # 2-sigma for conservative estimate
