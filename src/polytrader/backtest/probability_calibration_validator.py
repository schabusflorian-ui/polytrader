"""
Probability calibration validation for Kelly bet sizing.

Validates how well probability estimates match actual outcomes through
calibration curve analysis and Brier score calculation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, list, Union

import numpy as np

from polytrader.analytics.ic_calculator import TradeOutcome
from polytrader.backtest.historical_bet_loader import HistoricalBet
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class BinCalibrationResult:
    """Calibration result for a single confidence bin."""

    bin_range: tuple[float, float]
    """Confidence bin range (e.g., (0.5, 0.6))."""
    
    predicted_avg: float
    """Average predicted probability in this bin."""
    
    actual_win_rate: float
    """Actual win rate for bets in this bin."""
    
    sample_size: int
    """Number of bets in this bin."""
    
    calibration_error: float
    """Calibration error: |predicted_avg - actual_win_rate|."""
    
    overconfident: bool
    """True if predicted > actual (overconfident)."""
    
    underconfident: bool
    """True if predicted < actual (underconfident)."""


@dataclass
class CalibrationReport:
    """Complete calibration validation report."""

    overall_brier_score: float
    """Overall Brier score (lower is better)."""
    
    calibration_error: float
    """Mean absolute calibration error."""
    
    by_confidence_bin: dict[str, BinCalibrationResult]
    """Calibration results by confidence bin."""
    
    by_strategy: dict[str, dict]
    """Calibration results by strategy."""
    
    recommendations: list[str]
    """Recommendations for improving calibration."""


class ProbabilityCalibrationValidator:
    """Validate probability calibration accuracy."""

    def __init__(self):
        """Initialize calibration validator."""
        pass

    def validate_calibration(
        self,
        bets: list[Union[TradeOutcome, HistoricalBet]],
        confidence_bins: Optional[list[tuple[float, float]]] = None,
    ) -> CalibrationReport:
        """Validate probability calibration.
        
        Analyzes how well predicted probabilities match actual outcomes
        through calibration curve analysis.
        
        Args:
            bets: List of historical bets with predicted probabilities and outcomes.
            confidence_bins: Optional list of bin ranges. Default: 10 bins from 0.5 to 1.0.
        
        Returns:
            CalibrationReport with validation results.
        """
        if not bets:
            logger.warning("no_bets_provided_for_calibration")
            return self._create_empty_report()
        
        # Default bins: 50-60%, 60-70%, ..., 90-100%
        if confidence_bins is None:
            confidence_bins = [
                (0.5, 0.6),
                (0.6, 0.7),
                (0.7, 0.8),
                (0.8, 0.9),
                (0.9, 1.0),
            ]
        
        # Extract predicted probabilities and actual outcomes
        # Note: TradeOutcome doesn't have predicted_prob, so we need to get it from signals
        # For now, assume we have a way to get predicted probabilities
        predicted_probs = []
        actual_outcomes = []
        
        for bet in bets:
            # Get predicted probability from bet attributes
            # HistoricalBet has estimated_probability, TradeOutcome may have predicted_probability
            predicted_prob = getattr(bet, 'predicted_probability', None) or getattr(bet, 'estimated_probability', None)
            if predicted_prob is None:
                # Try to infer from entry/exit prices if available
                # For prediction markets: if entry < 0.5 and exit = 1.0, predicted was > 0.5
                if hasattr(bet, 'entry_price') and hasattr(bet, 'exit_price'):
                    # Simplified: use entry price as proxy for predicted probability
                    predicted_prob = bet.entry_price
                else:
                    continue
            
            # Actual outcome: positive return = win
            actual_outcome = bet.return_pct > 0
            
            predicted_probs.append(predicted_prob)
            actual_outcomes.append(actual_outcome)
        
        if not predicted_probs:
            logger.warning("no_predicted_probabilities_found")
            return self._create_empty_report()
        
        # Calculate overall Brier score
        brier_score = self.calculate_brier_score(predicted_probs, actual_outcomes)
        
        # Calculate mean absolute calibration error
        calibration_error = self._calculate_calibration_error(predicted_probs, actual_outcomes)
        
        # Analyze by confidence bin
        by_bin = {}
        for bin_range in confidence_bins:
            bin_result = self.analyze_calibration_by_bin(bets, bin_range)
            bin_key = f"{int(bin_range[0]*100)}-{int(bin_range[1]*100)}%"
            by_bin[bin_key] = bin_result
        
        # Analyze by strategy
        by_strategy = self._analyze_by_strategy(bets, predicted_probs, actual_outcomes)
        
        # Generate recommendations
        recommendations = self._generate_recommendations(by_bin, by_strategy, brier_score)
        
        return CalibrationReport(
            overall_brier_score=brier_score,
            calibration_error=calibration_error,
            by_confidence_bin=by_bin,
            by_strategy=by_strategy,
            recommendations=recommendations,
        )

    def calculate_brier_score(
        self,
        predicted_probs: list[float],
        actual_outcomes: list[bool],
    ) -> float:
        """Calculate Brier score (calibration accuracy metric).
        
        Brier score = mean((predicted_prob - actual_outcome)^2)
        
        Lower is better. Perfect calibration = 0.0.
        Random guessing = 0.25.
        
        Args:
            predicted_probs: List of predicted probabilities [0.0, 1.0].
            actual_outcomes: List of actual outcomes (True/False).
        
        Returns:
            Brier score (0.0 to 1.0).
        """
        if len(predicted_probs) != len(actual_outcomes):
            raise ValueError("predicted_probs and actual_outcomes must have same length")
        
        if not predicted_probs:
            return 0.0
        
        # Convert outcomes to 0/1
        outcomes = [1.0 if outcome else 0.0 for outcome in actual_outcomes]
        
        # Calculate squared errors
        squared_errors = [(p - o) ** 2 for p, o in zip(predicted_probs, outcomes)]
        
        # Brier score is mean squared error
        brier_score = np.mean(squared_errors)
        
        return float(brier_score)

    def analyze_calibration_by_bin(
        self,
        bets: list[Union[TradeOutcome, HistoricalBet]],
        bin_range: tuple[float, float],
    ) -> BinCalibrationResult:
        """Analyze calibration for a specific confidence bin.
        
        Args:
            bets: List of historical bets.
            bin_range: Confidence bin range (e.g., (0.7, 0.8)).
        
        Returns:
            BinCalibrationResult for this bin.
        """
        bin_min, bin_max = bin_range
        
        # Filter bets in this bin
        bin_bets = []
        for bet in bets:
            predicted_prob = getattr(bet, 'predicted_probability', None) or getattr(bet, 'estimated_probability', None)
            if predicted_prob is None:
                # Try entry price as proxy
                if hasattr(bet, 'entry_price'):
                    predicted_prob = bet.entry_price
                else:
                    continue
            if bin_min <= predicted_prob < bin_max:
                bin_bets.append(bet)
        
        if not bin_bets:
            return BinCalibrationResult(
                bin_range=bin_range,
                predicted_avg=(bin_min + bin_max) / 2.0,
                actual_win_rate=0.0,
                sample_size=0,
                calibration_error=0.0,
                overconfident=False,
                underconfident=False,
            )
        
            # Calculate average predicted probability
            predicted_probs = []
            for bet in bin_bets:
                prob = getattr(bet, 'predicted_probability', None) or getattr(bet, 'estimated_probability', None)
                if prob is None and hasattr(bet, 'entry_price'):
                    prob = bet.entry_price
                if prob is not None:
                    predicted_probs.append(prob)
            predicted_avg = np.mean(predicted_probs) if predicted_probs else (bin_min + bin_max) / 2.0
        
        # Calculate actual win rate
        wins = sum(1 for bet in bin_bets if bet.return_pct > 0)
        actual_win_rate = wins / len(bin_bets)
        
        # Calculate calibration error
        calibration_error = abs(predicted_avg - actual_win_rate)
        
        # Determine if overconfident or underconfident
        overconfident = predicted_avg > actual_win_rate
        underconfident = predicted_avg < actual_win_rate
        
        return BinCalibrationResult(
            bin_range=bin_range,
            predicted_avg=float(predicted_avg),
            actual_win_rate=float(actual_win_rate),
            sample_size=len(bin_bets),
            calibration_error=float(calibration_error),
            overconfident=overconfident,
            underconfident=underconfident,
        )

    def _calculate_calibration_error(
        self,
        predicted_probs: list[float],
        actual_outcomes: list[bool],
    ) -> float:
        """Calculate mean absolute calibration error.
        
        Args:
            predicted_probs: List of predicted probabilities.
            actual_outcomes: List of actual outcomes.
        
        Returns:
            Mean absolute calibration error.
        """
        if not predicted_probs:
            return 0.0
        
        # Bin predictions and calculate error per bin
        bins = [(0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.0)]
        errors = []
        
        for bin_min, bin_max in bins:
            bin_indices = [
                i for i, p in enumerate(predicted_probs)
                if bin_min <= p < bin_max
            ]
            
            if not bin_indices:
                continue
            
            bin_predicted = np.mean([predicted_probs[i] for i in bin_indices])
            bin_actual = np.mean([1.0 if actual_outcomes[i] else 0.0 for i in bin_indices])
            
            errors.append(abs(bin_predicted - bin_actual))
        
        return float(np.mean(errors)) if errors else 0.0

    def _analyze_by_strategy(
        self,
        bets: list[TradeOutcome],
        predicted_probs: list[float],
        actual_outcomes: list[bool],
    ) -> dict[str, dict]:
        """Analyze calibration by strategy.
        
        Args:
            bets: List of bets.
            predicted_probs: Predicted probabilities.
            actual_outcomes: Actual outcomes.
        
        Returns:
            Dictionary mapping strategy name to calibration metrics.
        """
        by_strategy = {}
        
        # Group bets by strategy
        strategy_bets = {}
        for i, bet in enumerate(bets):
            strategy = bet.strategy_name
            if strategy not in strategy_bets:
                strategy_bets[strategy] = []
            strategy_bets[strategy].append((i, bet))
        
        # Calculate metrics per strategy
        for strategy, strategy_bet_list in strategy_bets.items():
            indices = [idx for idx, _ in strategy_bet_list]
            strategy_predicted = [predicted_probs[i] for i in indices]
            strategy_actual = [actual_outcomes[i] for i in indices]
            
            brier_score = self.calculate_brier_score(strategy_predicted, strategy_actual)
            
            # Check if overconfident
            avg_predicted = np.mean(strategy_predicted)
            avg_actual = np.mean([1.0 if a else 0.0 for a in strategy_actual])
            overconfident = avg_predicted > avg_actual
            
            by_strategy[strategy] = {
                "brier_score": float(brier_score),
                "overconfident": overconfident,
                "avg_predicted": float(avg_predicted),
                "avg_actual": float(avg_actual),
                "sample_size": len(strategy_bet_list),
            }
        
        return by_strategy

    def _generate_recommendations(
        self,
        by_bin: dict[str, BinCalibrationResult],
        by_strategy: dict[str, dict],
        brier_score: float,
    ) -> list[str]:
        """Generate calibration improvement recommendations.
        
        Args:
            by_bin: Calibration results by bin.
            by_strategy: Calibration results by strategy.
            brier_score: Overall Brier score.
        
        Returns:
            List of recommendation strings.
        """
        recommendations = []
        
        # Check overall Brier score
        if brier_score > 0.3:
            recommendations.append(
                f"CRITICAL: Overall Brier score ({brier_score:.3f}) > 0.3 indicates poor calibration. "
                "Consider reducing calibration_alpha to trust historical performance more."
            )
        
        # Check for overconfident strategies
        for strategy, metrics in by_strategy.items():
            if metrics.get("overconfident", False):
                recommendations.append(
                    f"Strategy '{strategy}' is overconfident by "
                    f"{abs(metrics['avg_predicted'] - metrics['avg_actual'])*100:.1f}%. "
                    "Recommend reducing calibration_alpha for this strategy."
                )
        
        # Check high-confidence bins
        for bin_key, bin_result in by_bin.items():
            if bin_result.sample_size > 10:  # Only if sufficient samples
                if bin_result.overconfident and bin_result.calibration_error > 0.1:
                    recommendations.append(
                        f"High-confidence bin ({bin_key}) is overconfident. "
                        f"Predicted {bin_result.predicted_avg:.2f} but actual {bin_result.actual_win_rate:.2f}. "
                        "Consider reducing confidence estimates."
                    )
        
        if not recommendations:
            recommendations.append("Calibration looks good. No major issues detected.")
        
        return recommendations

    def _create_empty_report(self) -> CalibrationReport:
        """Create empty calibration report.
        
        Returns:
            Empty CalibrationReport.
        """
        return CalibrationReport(
            overall_brier_score=0.0,
            calibration_error=0.0,
            by_confidence_bin={},
            by_strategy={},
            recommendations=["No data available for calibration validation."],
        )
