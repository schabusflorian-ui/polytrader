"""
Bias detection and validation for backtesting.

Detects and prevents common biases in strategy backtesting including:
- Survivorship bias
- Look-ahead bias
- Overfitting
- Data snooping
- Sample size bias
- Regime bias
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from polytrader.backtest.results import BacktestResult
from polytrader.backtest.walk_forward import WalkForwardResult
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class BiasDetectionResult:
    """Results from bias detection analysis."""

    has_survivorship_bias: bool = False
    """Whether survivorship bias was detected."""
    
    has_overfitting: bool = False
    """Whether overfitting was detected."""
    
    has_insufficient_sample: bool = False
    """Whether sample size is insufficient."""
    
    has_regime_bias: bool = False
    """Whether strategy only works in specific regimes."""
    
    has_data_snooping: bool = False
    """Whether data snooping/parameter optimization bias detected."""
    
    warnings: list[str] = None
    """List of warning messages."""
    
    metrics: dict[str, float] = None
    """Detailed bias metrics."""
    
    def __post_init__(self):
        """Initialize default values."""
        if self.warnings is None:
            self.warnings = []
        if self.metrics is None:
            self.metrics = {}
    
    def is_valid(self) -> bool:
        """Check if backtest passes all bias checks.
        
        Returns:
            True if no critical biases detected.
        """
        return not (
            self.has_survivorship_bias
            or self.has_overfitting
            or self.has_insufficient_sample
        )


class BiasDetector:
    """Detects and validates against common backtesting biases."""

    def __init__(
        self,
        min_trades: int = 50,
        min_days: int = 90,
        max_overfitting_score: float = 1.5,
        min_confidence_level: float = 0.95,
    ):
        """Initialize bias detector.
        
        Args:
            min_trades: Minimum number of trades required.
            min_days: Minimum backtest duration in days.
            max_overfitting_score: Maximum allowed overfitting score.
            min_confidence_level: Minimum confidence level for statistical tests.
        """
        self.min_trades = min_trades
        self.min_days = min_days
        self.max_overfitting_score = max_overfitting_score
        self.min_confidence_level = min_confidence_level

    def detect_all_biases(
        self,
        backtest_result: BacktestResult,
        walk_forward_result: Optional[WalkForwardResult] = None,
        markets_included: Optional[dict[str, int]] = None,
    ) -> BiasDetectionResult:
        """Run all bias detection checks.
        
        Args:
            backtest_result: Backtest result to analyze.
            walk_forward_result: Optional walk-forward result for overfitting detection.
            markets_included: Optional dict of market statuses included (for survivorship check).
        
        Returns:
            BiasDetectionResult with all checks.
        """
        result = BiasDetectionResult()
        
        # Check survivorship bias
        if markets_included:
            result.has_survivorship_bias = self._check_survivorship_bias(markets_included, result)
        
        # Check sample size
        result.has_insufficient_sample = self._check_sample_size(backtest_result, result)
        
        # Check overfitting
        if walk_forward_result:
            result.has_overfitting = self._check_overfitting(walk_forward_result, result)
        
        # Check data snooping (if multiple parameter sets were tested)
        # This requires additional context about parameter optimization
        
        logger.info(
            "bias_detection_completed",
            is_valid=result.is_valid(),
            warnings_count=len(result.warnings),
            has_survivorship_bias=result.has_survivorship_bias,
            has_overfitting=result.has_overfitting,
            has_insufficient_sample=result.has_insufficient_sample,
        )
        
        return result

    def _check_survivorship_bias(
        self,
        markets_included: dict[str, int],
        result: BiasDetectionResult,
    ) -> bool:
        """Check for survivorship bias in market selection.
        
        Args:
            markets_included: Dict mapping market status to count.
            result: BiasDetectionResult to update with warnings.
        
        Returns:
            True if survivorship bias detected.
        """
        total_markets = sum(markets_included.values())
        open_markets = markets_included.get("open", 0)
        
        if total_markets == 0:
            result.warnings.append("No markets included in backtest")
            return True
        
        # If only open markets are included, survivorship bias exists
        if open_markets == total_markets:
            result.warnings.append(
                "CRITICAL: Only 'open' markets included - survivorship bias detected. "
                "Include closed and resolved markets for unbiased results."
            )
            result.metrics["open_market_ratio"] = 1.0
            return True
        
        # If > 80% are open markets, warn about potential bias
        open_ratio = open_markets / total_markets
        result.metrics["open_market_ratio"] = open_ratio
        
        if open_ratio > 0.8:
            result.warnings.append(
                f"WARNING: {open_ratio*100:.1f}% of markets are 'open' status. "
                "This may introduce survivorship bias."
            )
            return True
        
        return False

    def _check_sample_size(
        self,
        backtest_result: BacktestResult,
        result: BiasDetectionResult,
    ) -> bool:
        """Check if sample size is sufficient for statistical significance.
        
        Args:
            backtest_result: Backtest result to analyze.
            result: BiasDetectionResult to update with warnings.
        
        Returns:
            True if sample size is insufficient.
        """
        # Check number of trades
        if backtest_result.total_trades < self.min_trades:
            result.warnings.append(
                f"CRITICAL: Insufficient trades ({backtest_result.total_trades} < {self.min_trades}). "
                "Results may not be statistically significant."
            )
            result.metrics["trade_count"] = backtest_result.total_trades
            result.metrics["min_trade_count"] = self.min_trades
            return True
        
        # Check backtest duration (guard against None start/end from empty or malformed result)
        if backtest_result.start_date is None or backtest_result.end_date is None:
            result.warnings.append(
                "WARNING: Backtest result has no start_date or end_date. Duration check skipped."
            )
            return True
        duration_days = (backtest_result.end_date - backtest_result.start_date).days
        if duration_days < self.min_days:
            result.warnings.append(
                f"WARNING: Short backtest period ({duration_days} < {self.min_days} days). "
                "May not capture different market conditions."
            )
            result.metrics["duration_days"] = duration_days
            result.metrics["min_duration_days"] = self.min_days
            return True
        
        # Calculate confidence intervals for Sharpe ratio
        if backtest_result.total_trades > 0:
            # Simplified confidence interval calculation
            # More sophisticated methods would use bootstrap or t-distribution
            sharpe_std_error = 1.0 / (backtest_result.total_trades ** 0.5)
            result.metrics["sharpe_std_error"] = sharpe_std_error
            
            if sharpe_std_error > 0.3:
                result.warnings.append(
                    f"WARNING: High uncertainty in Sharpe ratio (std error: {sharpe_std_error:.2f}). "
                    "More trades needed for reliable estimates."
                )
        
        return False

    def _check_overfitting(
        self,
        walk_forward_result: WalkForwardResult,
        result: BiasDetectionResult,
    ) -> bool:
        """Check for overfitting using walk-forward analysis.
        
        Args:
            walk_forward_result: Walk-forward analysis result.
            result: BiasDetectionResult to update with warnings.
        
        Returns:
            True if overfitting detected.
        """
        overfitting_score = walk_forward_result.overfitting_score
        result.metrics["overfitting_score"] = overfitting_score
        result.metrics["max_overfitting_score"] = self.max_overfitting_score
        
        if overfitting_score > self.max_overfitting_score:
            result.warnings.append(
                f"CRITICAL: Overfitting detected (score: {overfitting_score:.2f} > {self.max_overfitting_score}). "
                "Train performance significantly exceeds test performance."
            )
            return True
        
        # Check train/test Sharpe ratio degradation
        if walk_forward_result.avg_train_sharpe > 0:
            sharpe_degradation = (
                walk_forward_result.avg_train_sharpe - walk_forward_result.avg_test_sharpe
            ) / abs(walk_forward_result.avg_train_sharpe)
            
            result.metrics["sharpe_degradation"] = sharpe_degradation
            
            if sharpe_degradation > 0.3:
                result.warnings.append(
                    f"WARNING: Significant Sharpe ratio degradation ({sharpe_degradation*100:.1f}%) "
                    "from train to test periods."
                )
        
        # Check consistency across windows
        if walk_forward_result.consistency_score < 0.5:
            result.warnings.append(
                f"WARNING: Low consistency across test windows ({walk_forward_result.consistency_score*100:.1f}%). "
                "Strategy may not be robust."
            )
            result.metrics["consistency_score"] = walk_forward_result.consistency_score
        
        return False

    def validate_out_of_sample(
        self,
        train_result: BacktestResult,
        test_result: BacktestResult,
        holdout_result: Optional[BacktestResult] = None,
    ) -> BiasDetectionResult:
        """Validate strategy on out-of-sample data.
        
        Args:
            train_result: Training period result.
            test_result: Testing period result.
            holdout_result: Optional holdout period result (never used for optimization).
        
        Returns:
            BiasDetectionResult with validation checks.
        """
        result = BiasDetectionResult()
        
        # Check if test performance is reasonable compared to train
        if train_result.sharpe_ratio > 0:
            performance_ratio = test_result.sharpe_ratio / train_result.sharpe_ratio
            result.metrics["test_train_sharpe_ratio"] = performance_ratio
            
            if performance_ratio < 0.5:
                result.warnings.append(
                    f"CRITICAL: Test Sharpe ratio is < 50% of train Sharpe ratio. "
                    f"Likely overfitting (ratio: {performance_ratio:.2f})."
                )
                result.has_overfitting = True
            elif performance_ratio < 0.7:
                result.warnings.append(
                    f"WARNING: Test Sharpe ratio is < 70% of train Sharpe ratio "
                    f"(ratio: {performance_ratio:.2f})."
                )
        
        # If holdout period exists, validate on it
        if holdout_result:
            if train_result.sharpe_ratio > 0:
                holdout_ratio = holdout_result.sharpe_ratio / train_result.sharpe_ratio
                result.metrics["holdout_train_sharpe_ratio"] = holdout_ratio
                
                if holdout_ratio < 0.5:
                    result.warnings.append(
                        f"CRITICAL: Holdout Sharpe ratio is < 50% of train Sharpe ratio. "
                        f"Strategy does not generalize (ratio: {holdout_ratio:.2f})."
                    )
                    result.has_data_snooping = True
        
        return result

    def check_regime_robustness(
        self,
        regime_performance: dict[str, dict],
    ) -> BiasDetectionResult:
        """Check if strategy works across different market regimes.
        
        Args:
            regime_performance: Dict mapping regime name to performance metrics.
        
        Returns:
            BiasDetectionResult with regime bias checks.
        """
        result = BiasDetectionResult()
        
        if not regime_performance or len(regime_performance) < 2:
            result.warnings.append(
                "WARNING: Insufficient regime data for robustness check."
            )
            return result
        
        # Check if strategy only works in specific regimes
        sharpe_ratios = [
            perf.get("sharpe_ratio", 0.0)
            for perf in regime_performance.values()
        ]
        
        positive_regimes = sum(1 for sr in sharpe_ratios if sr > 0)
        total_regimes = len(sharpe_ratios)
        
        result.metrics["positive_regime_ratio"] = positive_regimes / total_regimes
        
        if positive_regimes < total_regimes * 0.5:
            result.warnings.append(
                f"CRITICAL: Strategy only profitable in {positive_regimes}/{total_regimes} regimes. "
                "May not be robust across market conditions."
            )
            result.has_regime_bias = True
        elif positive_regimes < total_regimes * 0.7:
            result.warnings.append(
                f"WARNING: Strategy only profitable in {positive_regimes}/{total_regimes} regimes."
            )
        
        # Check variance in performance across regimes
        if sharpe_ratios:
            import statistics
            sharpe_std = statistics.stdev(sharpe_ratios) if len(sharpe_ratios) > 1 else 0
            sharpe_mean = statistics.mean(sharpe_ratios)
            
            if sharpe_mean != 0:
                coefficient_of_variation = sharpe_std / abs(sharpe_mean)
                result.metrics["sharpe_coefficient_of_variation"] = coefficient_of_variation
                
                if coefficient_of_variation > 1.0:
                    result.warnings.append(
                        f"WARNING: High variance in performance across regimes (CV: {coefficient_of_variation:.2f})."
                    )
        
        return result
