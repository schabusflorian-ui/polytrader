"""
Probability calibration system.

Implements rigorous probability calibration metrics as demanded by Jim Simons:
- Brier score (accuracy of probability predictions)
- Log score (proper scoring rule)
- Expected Calibration Error (ECE)
- Isotonic regression calibration

"Show me out-of-sample results with statistical significance. No model goes 
live until it passes 3-year backtest." - Jim Simons
"""

from __future__ import annotations

import math
import numpy as np
from decimal import Decimal
from typing import Optional
from scipy.stats import spearmanr

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class ProbabilityCalibrator:
    """Calibrate probability estimates using historical resolutions.
    
    Implements professional-grade calibration metrics used by quantitative
    trading firms like Renaissance Technologies.
    """

    def __init__(self):
        """Initialize calibrator."""
        self.calibration_map = {}  # Maps raw predictions to calibrated probabilities

    def calculate_brier_score(
        self,
        predictions: list[float],
        outcomes: list[bool]
    ) -> float:
        """Calculate Brier score - mean squared error of probability predictions.
        
        Brier Score = (1/N) * Σ(prediction - outcome)²
        
        Range: 0 (perfect) to 1 (worst possible)
        Good score: < 0.15
        Random guessing: 0.25
        
        Args:
            predictions: Predicted probabilities (0-1).
            outcomes: Actual outcomes (0 or 1).
            
        Returns:
            Brier score (lower is better).
        """
        if not predictions or len(predictions) != len(outcomes):
            return None
        
        n = len(predictions)
        squared_errors = [
            (pred - (1.0 if outcome else 0.0)) ** 2
            for pred, outcome in zip(predictions, outcomes)
        ]
        
        brier_score = sum(squared_errors) / n
        
        logger.debug("brier_score_calculated", score=brier_score, n=n)
        return brier_score

    def calculate_log_score(
        self,
        predictions: list[float],
        outcomes: list[bool]
    ) -> float:
        """Calculate logarithmic scoring rule (proper scoring rule).
        
        Log Score = (1/N) * Σ[outcome * log(pred) + (1-outcome) * log(1-pred)]
        
        Range: -∞ (worst) to 0 (perfect)
        Higher is better (less negative).
        
        This is a "proper scoring rule" - it incentivizes honest probability
        estimates. Used by prediction market researchers.
        
        Args:
            predictions: Predicted probabilities (0-1).
            outcomes: Actual outcomes (0 or 1).
            
        Returns:
            Log score (higher/less negative is better).
        """
        if not predictions or len(predictions) != len(outcomes):
            return None
        
        # Clip predictions to avoid log(0)
        epsilon = 1e-15
        clipped_preds = [max(epsilon, min(1 - epsilon, pred)) for pred in predictions]
        
        n = len(predictions)
        log_scores = []
        
        for pred, outcome in zip(clipped_preds, outcomes):
            if outcome:
                score = math.log(pred)
            else:
                score = math.log(1 - pred)
            log_scores.append(score)
        
        log_score = sum(log_scores) / n
        
        logger.debug("log_score_calculated", score=log_score, n=n)
        return log_score

    def calculate_expected_calibration_error(
        self,
        predictions: list[float],
        outcomes: list[bool],
        n_bins: int = 10
    ) -> float:
        """Calculate Expected Calibration Error (ECE).
        
        ECE measures the difference between predicted probabilities and
        actual frequencies within bins.
        
        Process:
        1. Bin predictions into intervals (e.g., [0-0.1], [0.1-0.2], ...)
        2. Calculate average prediction and actual frequency per bin
        3. Weight by number of samples in each bin
        4. Sum absolute differences
        
        Range: 0 (perfect calibration) to 1 (worst)
        Good score: < 0.05
        
        Args:
            predictions: Predicted probabilities (0-1).
            outcomes: Actual outcomes (0 or 1).
            n_bins: Number of bins (default 10).
            
        Returns:
            ECE score (lower is better).
        """
        if not predictions or len(predictions) != len(outcomes):
            return None
        
        n = len(predictions)
        
        # Create bins
        bin_boundaries = [i / n_bins for i in range(n_bins + 1)]
        bin_lowers = bin_boundaries[:-1]
        bin_uppers = bin_boundaries[1:]
        
        ece = 0.0
        
        for bin_lower, bin_upper in zip(bin_lowers, bin_uppers):
            # Find predictions in this bin
            in_bin = [
                (pred, outcome)
                for pred, outcome in zip(predictions, outcomes)
                if bin_lower <= pred < bin_upper or (bin_upper == 1.0 and pred == 1.0)
            ]
            
            if not in_bin:
                continue
            
            # Calculate accuracy (actual frequency) and confidence (avg prediction)
            bin_preds = [pred for pred, _ in in_bin]
            bin_outcomes = [1.0 if outcome else 0.0 for _, outcome in in_bin]
            
            confidence = sum(bin_preds) / len(bin_preds)
            accuracy = sum(bin_outcomes) / len(bin_outcomes)
            
            # Weight by proportion of samples in this bin
            weight = len(in_bin) / n
            
            # Add weighted absolute difference
            ece += weight * abs(confidence - accuracy)
        
        logger.debug("ece_calculated", score=ece, n=n, n_bins=n_bins)
        return ece

    def isotonic_regression_calibration(
        self,
        predictions: list[float],
        outcomes: list[bool]
    ) -> dict[float, float]:
        """Calibrate probabilities using isotonic regression.
        
        Isotonic regression finds the best monotonic (non-decreasing) mapping
        from raw predictions to calibrated probabilities that minimizes squared error.
        
        This is the gold standard for probability calibration in quantitative finance.
        
        Args:
            predictions: Predicted probabilities (0-1).
            outcomes: Actual outcomes (0 or 1).
            
        Returns:
            Dictionary mapping raw predictions to calibrated probabilities.
        """
        if not predictions or len(predictions) != len(outcomes):
            return {}
        
        try:
            from sklearn.isotonic import IsotonicRegression
            
            # Convert outcomes to 0/1
            y = np.array([1.0 if o else 0.0 for o in outcomes])
            X = np.array(predictions)
            
            # Fit isotonic regression
            iso_reg = IsotonicRegression(out_of_bounds='clip')
            calibrated = iso_reg.fit_transform(X, y)
            
            # Create mapping from unique predictions to calibrated values
            calibration_map = {}
            for pred, calib in zip(predictions, calibrated):
                if pred not in calibration_map:
                    calibration_map[pred] = calib
            
            self.calibration_map = calibration_map
            
            logger.info(
                "isotonic_calibration_fitted",
                n_samples=len(predictions),
                n_unique_preds=len(calibration_map)
            )
            
            return calibration_map
            
        except ImportError:
            logger.warning("sklearn_not_available", message="Cannot perform isotonic regression")
            return {}

    def calibrate_probability(self, raw_probability: float) -> float:
        """Apply calibration to a raw probability.
        
        Args:
            raw_probability: Uncalibrated probability (0-1).
            
        Returns:
            Calibrated probability (0-1).
        """
        if not self.calibration_map:
            # No calibration available, return raw probability
            return raw_probability
        
        # Find nearest calibrated value
        if raw_probability in self.calibration_map:
            return self.calibration_map[raw_probability]
        
        # Interpolate between nearest values
        sorted_keys = sorted(self.calibration_map.keys())
        
        if raw_probability <= sorted_keys[0]:
            return self.calibration_map[sorted_keys[0]]
        if raw_probability >= sorted_keys[-1]:
            return self.calibration_map[sorted_keys[-1]]
        
        # Linear interpolation
        for i in range(len(sorted_keys) - 1):
            if sorted_keys[i] <= raw_probability <= sorted_keys[i + 1]:
                k1, k2 = sorted_keys[i], sorted_keys[i + 1]
                v1, v2 = self.calibration_map[k1], self.calibration_map[k2]
                
                # Linear interpolation
                weight = (raw_probability - k1) / (k2 - k1)
                return v1 + weight * (v2 - v1)
        
        return raw_probability

    def calculate_calibration_metrics(
        self,
        predictions: list[float],
        outcomes: list[bool]
    ) -> dict:
        """Calculate all calibration metrics.
        
        Args:
            predictions: Predicted probabilities (0-1).
            outcomes: Actual outcomes (0 or 1).
            
        Returns:
            Dictionary with all calibration metrics.
        """
        metrics = {}
        
        if not predictions or not outcomes or len(predictions) != len(outcomes):
            return metrics
        
        # Brier score
        metrics['brier_score'] = self.calculate_brier_score(predictions, outcomes)
        
        # Log score
        metrics['log_score'] = self.calculate_log_score(predictions, outcomes)
        
        # Expected Calibration Error
        metrics['expected_calibration_error'] = self.calculate_expected_calibration_error(
            predictions, outcomes
        )
        
        # Calculate calibration curve data (for plotting)
        metrics['calibration_curve'] = self._calculate_calibration_curve(
            predictions, outcomes
        )
        
        # Fit isotonic regression for future calibration
        self.isotonic_regression_calibration(predictions, outcomes)
        
        logger.info(
            "calibration_metrics_calculated",
            brier_score=metrics.get('brier_score'),
            ece=metrics.get('expected_calibration_error'),
            n=len(predictions)
        )
        
        return metrics

    def _calculate_calibration_curve(
        self,
        predictions: list[float],
        outcomes: list[bool],
        n_bins: int = 10
    ) -> dict:
        """Calculate calibration curve data for plotting.
        
        Returns:
            Dictionary with 'predicted' and 'actual' lists for each bin.
        """
        bin_boundaries = [i / n_bins for i in range(n_bins + 1)]
        bin_lowers = bin_boundaries[:-1]
        bin_uppers = bin_boundaries[1:]
        
        predicted_probs = []
        actual_frequencies = []
        
        for bin_lower, bin_upper in zip(bin_lowers, bin_uppers):
            in_bin = [
                (pred, outcome)
                for pred, outcome in zip(predictions, outcomes)
                if bin_lower <= pred < bin_upper or (bin_upper == 1.0 and pred == 1.0)
            ]
            
            if not in_bin:
                continue
            
            bin_preds = [pred for pred, _ in in_bin]
            bin_outcomes = [1.0 if outcome else 0.0 for _, outcome in in_bin]
            
            predicted_probs.append(sum(bin_preds) / len(bin_preds))
            actual_frequencies.append(sum(bin_outcomes) / len(bin_outcomes))
        
        return {
            'predicted': predicted_probs,
            'actual': actual_frequencies,
            'n_bins': n_bins
        }
