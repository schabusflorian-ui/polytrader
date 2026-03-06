"""
Walk-forward analysis for backtesting.

Prevents overfitting by testing strategies on rolling windows with separate
training and testing periods.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.results import BacktestResult
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

try:
    from scipy import stats
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False

logger = get_logger(__name__)

if not SCIPY_AVAILABLE:
    logger.warning("scipy_not_available", message="Statistical tests require scipy")


@dataclass
class WalkForwardWindow:
    """A single walk-forward window with train and test periods."""

    train_start: datetime
    train_end: datetime
    test_start: datetime
    test_end: datetime
    train_result: Optional[BacktestResult] = None
    test_result: Optional[BacktestResult] = None

    @property
    def train_funnel(self):
        """Signal funnel from training backtest (if available)."""
        if self.train_result and self.train_result.signal_funnel:
            return self.train_result.signal_funnel
        return None

    @property
    def test_funnel(self):
        """Signal funnel from testing backtest (if available)."""
        if self.test_result and self.test_result.signal_funnel:
            return self.test_result.signal_funnel
        return None


@dataclass
class WalkForwardResult:
    """Results from walk-forward analysis."""

    windows: list[WalkForwardWindow] = field(default_factory=list)
    train_results: list[BacktestResult] = field(default_factory=list)
    test_results: list[BacktestResult] = field(default_factory=list)
    
    # Aggregated metrics
    avg_train_return: Decimal = Decimal("0")
    avg_test_return: Decimal = Decimal("0")
    avg_train_sharpe: float = 0.0
    avg_test_sharpe: float = 0.0
    avg_train_max_dd: Decimal = Decimal("0")
    avg_test_max_dd: Decimal = Decimal("0")
    
    # Overfitting detection
    overfitting_score: float = 0.0
    """Ratio of train to test performance. > 1.5 indicates overfitting."""
    
    consistency_score: float = 0.0
    """Percentage of windows where test performance is positive."""
    
    # Statistical significance
    train_test_pvalue: float = 0.0
    """P-value for train vs test performance difference (t-test)."""
    
    confidence_intervals: dict[str, tuple[float, float]] = None
    """95% confidence intervals for key metrics."""
    
    permutation_pvalue: float = 0.0
    """P-value from permutation test for strategy significance."""

    # Strategy degradation detection
    sharpe_trend_slope: float = 0.0
    """Slope of OOS Sharpe across windows (negative = degrading)."""

    sharpe_trend_r2: float = 0.0
    """R-squared of the Sharpe trend line. High R² + negative slope = systematic decay."""

    degradation_detected: bool = False
    """True when edge is decaying (negative slope with R² > 0.3)."""

    # Anchored window mode
    is_anchored: bool = False
    """True if this result used anchored (expanding) training windows."""


class WalkForwardAnalyzer:
    """Walk-forward analysis for strategy validation."""

    def __init__(
        self,
        engine: Optional[BacktestEngine] = None,
        config: Optional[BacktestConfig] = None,
    ) -> None:
        """Initialize walk-forward analyzer.

        Args:
            engine: BacktestEngine instance (creates new if None).
            config: Backtest configuration (uses defaults if None).
        """
        self.engine = engine or BacktestEngine(config=config)
        self.config = config or BacktestConfig()

    def run_walk_forward(
        self,
        strategies: list[BaseStrategy],
        start_date: datetime,
        end_date: datetime,
        train_period: timedelta,
        test_period: timedelta,
        step_size: Optional[timedelta] = None,
        initial_capital: Decimal = Decimal("10000"),
        anchored: bool = False,
        markets_override: Optional[list] = None,
        max_markets: Optional[int] = None,
    ) -> WalkForwardResult:
        """Run walk-forward analysis.

        Args:
            strategies: List of strategies to test.
            start_date: Start date for analysis.
            end_date: End date for analysis.
            train_period: Duration of training period (initial size for anchored).
            test_period: Duration of testing period.
            step_size: Step size for sliding window (defaults to test_period).
            initial_capital: Starting capital for each window.
            anchored: If True, use expanding (anchored) training windows.
                Train always starts at start_date, giving each successive
                window more training data.  More realistic for production
                where you retrain on all available history.
            markets_override: Optional list of Market objects to restrict
                backtests to specific markets.

        Returns:
            WalkForwardResult with all window results and aggregated metrics.
        """
        if step_size is None:
            step_size = test_period

        logger.info(
            "walk_forward_started",
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            train_period_days=train_period.days,
            test_period_days=test_period.days,
            step_size_days=step_size.days,
            anchored=anchored,
        )

        windows = []
        train_results = []
        test_results = []

        # Generate windows
        current_start = start_date
        window_num = 0

        while current_start < end_date:
            if anchored:
                # Anchored: train always starts at start_date, grows each window
                train_start = start_date
                train_end = current_start + train_period
            else:
                # Sliding: fixed-size train window moves forward
                train_start = current_start
                train_end = train_start + train_period
            test_start = train_end
            test_end = test_start + test_period

            # Skip if test period extends beyond end_date
            if test_end > end_date:
                break

            window = WalkForwardWindow(
                train_start=train_start,
                train_end=train_end,
                test_start=test_start,
                test_end=test_end,
            )

            logger.info(
                "walk_forward_window",
                window_num=window_num,
                train_start=train_start.isoformat(),
                train_end=train_end.isoformat(),
                test_start=test_start.isoformat(),
                test_end=test_end.isoformat(),
            )

            # Run training backtest
            try:
                train_result = self.engine.run_backtest(
                    strategies=strategies,
                    start_date=train_start,
                    end_date=train_end,
                    initial_capital=initial_capital,
                    markets_override=markets_override,
                    max_markets=max_markets,
                )
                window.train_result = train_result
                train_results.append(train_result)
            except Exception as e:
                logger.error(
                    "walk_forward_train_failed",
                    window_num=window_num,
                    error=str(e),
                )
                current_start += step_size
                window_num += 1
                continue

            # Run testing backtest
            try:
                test_result = self.engine.run_backtest(
                    strategies=strategies,
                    start_date=test_start,
                    end_date=test_end,
                    initial_capital=initial_capital,
                    markets_override=markets_override,
                    max_markets=max_markets,
                )
                window.test_result = test_result
                test_results.append(test_result)
            except Exception as e:
                logger.error(
                    "walk_forward_test_failed",
                    window_num=window_num,
                    error=str(e),
                )
                current_start += step_size
                window_num += 1
                continue

            windows.append(window)

            # Advance to next window
            current_start += step_size
            window_num += 1

        # Calculate aggregated metrics
        result = self._aggregate_results(
            windows, train_results, test_results, is_anchored=anchored,
        )

        logger.info(
            "walk_forward_completed",
            total_windows=len(windows),
            avg_train_return=str(result.avg_train_return),
            avg_test_return=str(result.avg_test_return),
            overfitting_score=result.overfitting_score,
            sharpe_trend_slope=result.sharpe_trend_slope,
            degradation_detected=result.degradation_detected,
            is_anchored=result.is_anchored,
        )

        return result

    def _aggregate_results(
        self,
        windows: list[WalkForwardWindow],
        train_results: list[BacktestResult],
        test_results: list[BacktestResult],
        is_anchored: bool = False,
    ) -> WalkForwardResult:
        """Aggregate results from all windows.

        Args:
            windows: List of walk-forward windows.
            train_results: List of training results.
            test_results: List of testing results.
            is_anchored: Whether anchored (expanding) windows were used.

        Returns:
            WalkForwardResult with aggregated metrics.
        """
        if not train_results or not test_results:
            return WalkForwardResult(
                windows=windows,
                train_results=train_results,
                test_results=test_results,
                is_anchored=is_anchored,
            )

        # Calculate average metrics
        avg_train_return = sum(
            r.total_return for r in train_results
        ) / Decimal(str(len(train_results)))

        avg_test_return = sum(
            r.total_return for r in test_results
        ) / Decimal(str(len(test_results)))

        avg_train_sharpe = sum(r.sharpe_ratio for r in train_results) / len(
            train_results
        )
        avg_test_sharpe = sum(r.sharpe_ratio for r in test_results) / len(
            test_results
        )

        avg_train_max_dd = sum(r.max_drawdown for r in train_results) / Decimal(
            str(len(train_results))
        )
        avg_test_max_dd = sum(r.max_drawdown for r in test_results) / Decimal(
            str(len(test_results))
        )

        # Calculate overfitting score
        # Overfitting = train looks MUCH BETTER than test.
        # Only meaningful when train is positive (has apparent edge).
        # When train is negative, there's no edge to overfit — score 0.
        # Previous abs() approach produced false positives when both
        # train and test were negative (G-061).
        if avg_train_sharpe <= 0:
            sharpe_ratio = 0.0
        elif avg_test_sharpe > 0:
            sharpe_ratio = avg_train_sharpe / avg_test_sharpe
        else:
            sharpe_ratio = float("inf")

        if float(avg_train_return) <= 0:
            return_ratio = 0.0
        elif float(avg_test_return) > 0:
            return_ratio = float(avg_train_return / avg_test_return)
        else:
            return_ratio = float("inf")

        overfitting_score = max(return_ratio, sharpe_ratio)

        # Calculate consistency score
        # Percentage of windows where test performance is positive
        positive_tests = sum(1 for r in test_results if r.total_return > 0)
        consistency_score = positive_tests / len(test_results) if test_results else 0.0

        # Calculate statistical significance
        train_test_pvalue = self._calculate_train_test_pvalue(train_results, test_results)
        confidence_intervals = self._calculate_confidence_intervals(train_results, test_results)
        permutation_pvalue = self._calculate_permutation_pvalue(train_results, test_results)

        # Detect strategy degradation across OOS windows
        slope, r2, degraded = self._detect_degradation(test_results)

        return WalkForwardResult(
            windows=windows,
            train_results=train_results,
            test_results=test_results,
            avg_train_return=avg_train_return,
            avg_test_return=avg_test_return,
            avg_train_sharpe=avg_train_sharpe,
            avg_test_sharpe=avg_test_sharpe,
            avg_train_max_dd=avg_train_max_dd,
            avg_test_max_dd=avg_test_max_dd,
            overfitting_score=overfitting_score,
            consistency_score=consistency_score,
            train_test_pvalue=train_test_pvalue,
            confidence_intervals=confidence_intervals or {},
            permutation_pvalue=permutation_pvalue,
            sharpe_trend_slope=slope,
            sharpe_trend_r2=r2,
            degradation_detected=degraded,
            is_anchored=is_anchored,
        )

    def analyze_overfitting(self, result: WalkForwardResult) -> dict:
        """Analyze overfitting patterns in walk-forward results.

        Args:
            result: WalkForwardResult to analyze.

        Returns:
            Dictionary with overfitting analysis.
        """
        if not result.train_results or not result.test_results:
            return {"overfitting_detected": False, "reason": "Insufficient data"}

        # Check for large performance gaps
        performance_gaps = []
        for train, test in zip(result.train_results, result.test_results):
            if test.total_return != 0:
                gap = abs(train.total_return / test.total_return)
            else:
                gap = float("inf") if train.total_return != 0 else 0.0
            performance_gaps.append(gap)

        avg_gap = sum(performance_gaps) / len(performance_gaps) if performance_gaps else 0.0

        # Check Sharpe ratio degradation
        sharpe_degradation = []
        for train, test in zip(result.train_results, result.test_results):
            if train.sharpe_ratio != 0:
                degradation = (train.sharpe_ratio - test.sharpe_ratio) / abs(
                    train.sharpe_ratio
                )
            else:
                degradation = 0.0
            sharpe_degradation.append(degradation)

        avg_sharpe_degradation = (
            sum(sharpe_degradation) / len(sharpe_degradation)
            if sharpe_degradation
            else 0.0
        )

        # Determine if overfitting is detected
        overfitting_detected = (
            result.overfitting_score > 1.5
            or avg_gap > 2.0
            or avg_sharpe_degradation > 0.3
        )

        return {
            "overfitting_detected": overfitting_detected,
            "overfitting_score": result.overfitting_score,
            "avg_performance_gap": avg_gap,
            "avg_sharpe_degradation": avg_sharpe_degradation,
            "consistency_score": result.consistency_score,
            "severity": (
                "high"
                if result.overfitting_score > 2.0
                else "medium"
                if result.overfitting_score > 1.5
                else "low"
            ),
        }

    def generate_walk_forward_report(self, result: WalkForwardResult) -> str:
        """Generate text report for walk-forward analysis.

        Args:
            result: WalkForwardResult to report on.

        Returns:
            Formatted text report.
        """
        report_lines = []
        report_lines.append("=" * 80)
        report_lines.append("WALK-FORWARD ANALYSIS REPORT")
        report_lines.append("=" * 80)
        report_lines.append("")

        # Summary
        report_lines.append("SUMMARY")
        report_lines.append("-" * 80)
        report_lines.append(f"Total Windows: {len(result.windows)}")
        report_lines.append(f"Window Mode: {'Anchored (expanding)' if result.is_anchored else 'Sliding'}")
        report_lines.append(f"Average Train Return: ${result.avg_train_return:,.2f}")
        report_lines.append(f"Average Test Return: ${result.avg_test_return:,.2f}")
        report_lines.append(f"Average Train Sharpe: {result.avg_train_sharpe:.2f}")
        report_lines.append(f"Average Test Sharpe: {result.avg_test_sharpe:.2f}")
        report_lines.append(f"Average Train Max DD: ${result.avg_train_max_dd:,.2f}")
        report_lines.append(f"Average Test Max DD: ${result.avg_test_max_dd:,.2f}")
        report_lines.append("")

        # Overfitting analysis
        overfitting_analysis = self.analyze_overfitting(result)
        report_lines.append("OVERFITTING ANALYSIS")
        report_lines.append("-" * 80)
        report_lines.append(
            f"Overfitting Detected: {overfitting_analysis['overfitting_detected']}"
        )
        report_lines.append(f"Overfitting Score: {overfitting_analysis['overfitting_score']:.2f}")
        report_lines.append(
            f"Severity: {overfitting_analysis['severity'].upper()}"
        )
        report_lines.append(f"Consistency Score: {result.consistency_score:.2%}")
        report_lines.append("")

        # Degradation analysis
        report_lines.append("STRATEGY DEGRADATION")
        report_lines.append("-" * 80)
        report_lines.append(f"OOS Sharpe Trend Slope: {result.sharpe_trend_slope:.4f}")
        report_lines.append(f"Trend R-squared: {result.sharpe_trend_r2:.4f}")
        if result.degradation_detected:
            report_lines.append(
                "WARNING: Strategy degradation detected — "
                "OOS Sharpe is declining across windows."
            )
        else:
            report_lines.append("No systematic degradation detected.")
        report_lines.append("")

        # Window-by-window breakdown
        report_lines.append("WINDOW BREAKDOWN")
        report_lines.append("-" * 80)
        for i, window in enumerate(result.windows):
            if window.train_result and window.test_result:
                report_lines.append(f"Window {i + 1}:")
                report_lines.append(
                    f"  Train: {window.train_start.date()} to {window.train_end.date()}"
                )
                report_lines.append(
                    f"  Test: {window.test_start.date()} to {window.test_end.date()}"
                )
                report_lines.append(
                    f"  Train Return: ${window.train_result.total_return:,.2f} "
                    f"(Sharpe: {window.train_result.sharpe_ratio:.2f})"
                )
                report_lines.append(
                    f"  Test Return: ${window.test_result.total_return:,.2f} "
                    f"(Sharpe: {window.test_result.sharpe_ratio:.2f})"
                )
                # Per-window funnel diagnostics
                test_funnel = window.test_funnel
                if test_funnel:
                    summary = test_funnel.summary_dict()
                    report_lines.append(
                        f"  Funnel: {summary['markets_evaluated']} markets → "
                        f"{summary['raw_signals']} signals → "
                        f"{summary['orders_created']} orders → "
                        f"{summary['fills_executed']} fills"
                    )
                    report_lines.append(
                        f"  Biggest Drop: {summary['biggest_drop']}"
                    )
                report_lines.append("")

        report_lines.append("=" * 80)

        return "\n".join(report_lines)

    def _calculate_train_test_pvalue(
        self,
        train_results: list[BacktestResult],
        test_results: list[BacktestResult],
    ) -> float:
        """Calculate p-value for train vs test performance difference.

        Args:
            train_results: Training results.
            test_results: Testing results.

        Returns:
            P-value from t-test.
        """
        if not SCIPY_AVAILABLE or len(train_results) < 2 or len(test_results) < 2:
            return 0.0

        train_returns = [float(r.total_return) for r in train_results]
        test_returns = [float(r.total_return) for r in test_results]

        # Perform t-test
        t_stat, p_value = stats.ttest_ind(train_returns, test_returns)

        return float(p_value)

    def _calculate_confidence_intervals(
        self,
        train_results: list[BacktestResult],
        test_results: list[BacktestResult],
    ) -> dict[str, tuple[float, float]]:
        """Calculate 95% confidence intervals for key metrics.

        Args:
            train_results: Training results.
            test_results: Testing results.

        Returns:
            Dictionary of metric -> (lower, upper) confidence interval.
        """
        if not train_results or not test_results:
            return {}

        intervals = {}

        # Return confidence intervals
        train_returns = [float(r.total_return) for r in train_results]
        test_returns = [float(r.total_return) for r in test_results]

        if train_returns:
            train_mean = np.mean(train_returns)
            train_std = np.std(train_returns)
            train_se = train_std / np.sqrt(len(train_returns))
            intervals["train_return"] = (
                float(train_mean - 1.96 * train_se),
                float(train_mean + 1.96 * train_se),
            )

        if test_returns:
            test_mean = np.mean(test_returns)
            test_std = np.std(test_returns)
            test_se = test_std / np.sqrt(len(test_returns))
            intervals["test_return"] = (
                float(test_mean - 1.96 * test_se),
                float(test_mean + 1.96 * test_se),
            )

        # Sharpe ratio confidence intervals
        train_sharpes = [r.sharpe_ratio for r in train_results]
        test_sharpes = [r.sharpe_ratio for r in test_results]

        if train_sharpes:
            train_sharpe_mean = np.mean(train_sharpes)
            train_sharpe_std = np.std(train_sharpes)
            train_sharpe_se = train_sharpe_std / np.sqrt(len(train_sharpes))
            intervals["train_sharpe"] = (
                float(train_sharpe_mean - 1.96 * train_sharpe_se),
                float(train_sharpe_mean + 1.96 * train_sharpe_se),
            )

        if test_sharpes:
            test_sharpe_mean = np.mean(test_sharpes)
            test_sharpe_std = np.std(test_sharpes)
            test_sharpe_se = test_sharpe_std / np.sqrt(len(test_sharpes))
            intervals["test_sharpe"] = (
                float(test_sharpe_mean - 1.96 * test_sharpe_se),
                float(test_sharpe_mean + 1.96 * test_sharpe_se),
            )

        return intervals

    def _calculate_permutation_pvalue(
        self,
        train_results: list[BacktestResult],
        test_results: list[BacktestResult],
    ) -> float:
        """Calculate p-value from permutation test.

        Args:
            train_results: Training results.
            test_results: Testing results.

        Returns:
            P-value from permutation test.
        """
        if not train_results or not test_results:
            return 0.0

        train_returns = [float(r.total_return) for r in train_results]
        test_returns = [float(r.total_return) for r in test_results]

        # Observed difference
        observed_diff = abs(np.mean(train_returns) - np.mean(test_returns))

        # Permutation test: shuffle labels and calculate difference
        all_returns = train_returns + test_returns
        n_permutations = min(1000, len(all_returns) * 10)  # Limit for performance

        extreme_count = 0
        for _ in range(n_permutations):
            np.random.shuffle(all_returns)
            perm_train = all_returns[:len(train_returns)]
            perm_test = all_returns[len(train_returns):]
            perm_diff = abs(np.mean(perm_train) - np.mean(perm_test))
            
            if perm_diff >= observed_diff:
                extreme_count += 1

        p_value = extreme_count / n_permutations if n_permutations > 0 else 0.0

        return float(p_value)

    def _detect_degradation(
        self,
        test_results: list[BacktestResult],
    ) -> tuple[float, float, bool]:
        """Detect strategy performance degradation across OOS windows.

        Fits a linear regression on window-index vs OOS Sharpe ratio.
        A negative slope with high R² indicates systematic decay of edge.

        Args:
            test_results: Out-of-sample results in chronological order.

        Returns:
            Tuple of (slope, r_squared, degradation_detected).
        """
        if len(test_results) < 3:
            return 0.0, 0.0, False

        sharpes = np.array([r.sharpe_ratio for r in test_results])
        x = np.arange(len(sharpes), dtype=float)

        # Simple linear regression: sharpe = slope * window_index + intercept
        x_mean = np.mean(x)
        y_mean = np.mean(sharpes)

        ss_xy = np.sum((x - x_mean) * (sharpes - y_mean))
        ss_xx = np.sum((x - x_mean) ** 2)

        if ss_xx == 0:
            return 0.0, 0.0, False

        slope = float(ss_xy / ss_xx)
        intercept = float(y_mean - slope * x_mean)

        # Calculate R²
        y_pred = slope * x + intercept
        ss_res = np.sum((sharpes - y_pred) ** 2)
        ss_tot = np.sum((sharpes - y_mean) ** 2)

        r_squared = float(1.0 - ss_res / ss_tot) if ss_tot > 0 else 0.0

        # Degradation: negative slope with meaningful fit
        degraded = slope < 0 and r_squared > 0.3

        logger.info(
            "degradation_analysis",
            slope=round(slope, 4),
            r_squared=round(r_squared, 4),
            degradation_detected=degraded,
            num_windows=len(test_results),
        )

        return slope, r_squared, degraded
