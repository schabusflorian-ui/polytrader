"""
Bootstrap Analysis for Backtesting.

Provides non-parametric confidence intervals for performance metrics
using bootstrap resampling, including block bootstrap for time-series data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Callable, Optional, Sequence

import numpy as np

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class BootstrapResult:
    """Result of bootstrap analysis."""

    point_estimate: float
    """Original metric value."""
    
    lower_bound: float
    """Lower confidence interval bound."""
    
    upper_bound: float
    """Upper confidence interval bound."""
    
    confidence_level: float
    """Confidence level (e.g., 0.95)."""
    
    std_error: float
    """Bootstrap standard error."""
    
    n_bootstrap: int
    """Number of bootstrap iterations."""
    
    bootstrap_distribution: np.ndarray
    """Full bootstrap distribution."""
    
    bias: float
    """Bootstrap bias estimate."""


@dataclass
class BootstrapComparison:
    """Result of comparing two metrics via bootstrap."""

    difference: float
    """Observed difference (metric_a - metric_b)."""
    
    ci_lower: float
    """Lower CI for difference."""
    
    ci_upper: float
    """Upper CI for difference."""
    
    p_value: float
    """P-value for difference != 0."""
    
    significant: bool
    """Whether difference is statistically significant."""


class BootstrapAnalyzer:
    """Bootstrap analysis for robust confidence intervals.
    
    Supports:
    - Standard bootstrap (i.i.d. assumption)
    - Block bootstrap (for time-series data)
    - Circular block bootstrap
    - Stationary bootstrap
    """
    
    def __init__(
        self,
        n_bootstrap: int = 1000,
        confidence_level: float = 0.95,
        random_seed: Optional[int] = None,
    ):
        """Initialize bootstrap analyzer.
        
        Args:
            n_bootstrap: Number of bootstrap iterations.
            confidence_level: Confidence level for intervals.
            random_seed: Seed for reproducibility.
        """
        self.n_bootstrap = n_bootstrap
        self.confidence_level = confidence_level
        self.random_seed = random_seed
        
        if random_seed is not None:
            np.random.seed(random_seed)
    
    def bootstrap_metric(
        self,
        data: Sequence[float],
        metric_func: Callable[[Sequence[float]], float],
        method: str = "percentile",
    ) -> BootstrapResult:
        """Calculate bootstrap confidence interval for a metric.
        
        Args:
            data: Data to bootstrap.
            metric_func: Function to calculate metric from data.
            method: CI method ('percentile', 'bca', 'basic').
        
        Returns:
            Bootstrap result with confidence interval.
        """
        if len(data) == 0:
            return self._empty_result()
        
        data_array = np.array(data)
        n = len(data_array)
        
        # Original metric
        original_metric = metric_func(data_array)
        
        # Bootstrap resampling
        bootstrap_metrics = np.zeros(self.n_bootstrap)
        for i in range(self.n_bootstrap):
            indices = np.random.randint(0, n, size=n)
            sample = data_array[indices]
            bootstrap_metrics[i] = metric_func(sample)
        
        # Calculate confidence interval
        alpha = 1 - self.confidence_level
        
        if method == "percentile":
            lower = np.percentile(bootstrap_metrics, alpha / 2 * 100)
            upper = np.percentile(bootstrap_metrics, (1 - alpha / 2) * 100)
        elif method == "basic":
            lower = 2 * original_metric - np.percentile(bootstrap_metrics, (1 - alpha / 2) * 100)
            upper = 2 * original_metric - np.percentile(bootstrap_metrics, alpha / 2 * 100)
        elif method == "bca":
            lower, upper = self._bca_interval(data_array, metric_func, bootstrap_metrics, alpha)
        else:
            raise ValueError(f"Unknown method: {method}")
        
        # Calculate bias
        bias = np.mean(bootstrap_metrics) - original_metric
        
        result = BootstrapResult(
            point_estimate=float(original_metric),
            lower_bound=float(lower),
            upper_bound=float(upper),
            confidence_level=self.confidence_level,
            std_error=float(np.std(bootstrap_metrics)),
            n_bootstrap=self.n_bootstrap,
            bootstrap_distribution=bootstrap_metrics,
            bias=float(bias),
        )
        
        logger.debug(
            "bootstrap_complete",
            metric=float(original_metric),
            ci_lower=float(lower),
            ci_upper=float(upper),
            method=method,
        )
        
        return result
    
    def block_bootstrap_metric(
        self,
        data: Sequence[float],
        metric_func: Callable[[Sequence[float]], float],
        block_size: Optional[int] = None,
        method: str = "moving",
    ) -> BootstrapResult:
        """Block bootstrap for time-series data.
        
        Preserves temporal structure by resampling blocks.
        
        Args:
            data: Time-series data to bootstrap.
            metric_func: Function to calculate metric.
            block_size: Size of blocks. If None, auto-calculate.
            method: 'moving' (overlapping) or 'non-overlapping'.
        
        Returns:
            Bootstrap result with confidence interval.
        """
        if len(data) == 0:
            return self._empty_result()
        
        data_array = np.array(data)
        n = len(data_array)
        
        # Auto-calculate block size if not provided
        if block_size is None:
            # Rule of thumb: n^(1/3)
            block_size = max(2, int(n ** (1 / 3)))
        
        # Original metric
        original_metric = metric_func(data_array)
        
        # Block bootstrap resampling
        bootstrap_metrics = np.zeros(self.n_bootstrap)
        
        if method == "moving":
            # Moving (overlapping) blocks
            n_blocks = n - block_size + 1
            for i in range(self.n_bootstrap):
                # Number of blocks needed
                n_blocks_needed = int(np.ceil(n / block_size))
                
                # Sample block starting positions
                block_starts = np.random.randint(0, n_blocks, size=n_blocks_needed)
                
                # Construct bootstrap sample
                sample_parts = []
                for start in block_starts:
                    sample_parts.append(data_array[start:start + block_size])
                sample = np.concatenate(sample_parts)[:n]
                
                bootstrap_metrics[i] = metric_func(sample)
        else:
            # Non-overlapping blocks
            n_complete_blocks = n // block_size
            for i in range(self.n_bootstrap):
                # Sample block indices
                block_indices = np.random.randint(0, n_complete_blocks, size=n_complete_blocks)
                
                # Construct bootstrap sample
                sample_parts = []
                for idx in block_indices:
                    start = idx * block_size
                    sample_parts.append(data_array[start:start + block_size])
                sample = np.concatenate(sample_parts)
                
                bootstrap_metrics[i] = metric_func(sample)
        
        # Calculate confidence interval
        alpha = 1 - self.confidence_level
        lower = np.percentile(bootstrap_metrics, alpha / 2 * 100)
        upper = np.percentile(bootstrap_metrics, (1 - alpha / 2) * 100)
        bias = np.mean(bootstrap_metrics) - original_metric
        
        result = BootstrapResult(
            point_estimate=float(original_metric),
            lower_bound=float(lower),
            upper_bound=float(upper),
            confidence_level=self.confidence_level,
            std_error=float(np.std(bootstrap_metrics)),
            n_bootstrap=self.n_bootstrap,
            bootstrap_distribution=bootstrap_metrics,
            bias=float(bias),
        )
        
        logger.debug(
            "block_bootstrap_complete",
            metric=float(original_metric),
            ci_lower=float(lower),
            ci_upper=float(upper),
            block_size=block_size,
            method=method,
        )
        
        return result
    
    def bootstrap_sharpe(
        self,
        returns: Sequence[float],
        risk_free_rate: float = 0.0,
        annualization_factor: float = 252,
        use_block_bootstrap: bool = True,
        block_size: Optional[int] = None,
    ) -> BootstrapResult:
        """Bootstrap confidence interval for Sharpe ratio.
        
        Args:
            returns: Return series.
            risk_free_rate: Risk-free rate (annualized).
            annualization_factor: Factor to annualize (252 for daily).
            use_block_bootstrap: Whether to use block bootstrap (recommended).
            block_size: Block size for block bootstrap.
        
        Returns:
            Bootstrap result for Sharpe ratio.
        """
        def sharpe_func(r: Sequence[float]) -> float:
            r = np.array(r)
            if len(r) == 0 or np.std(r) == 0:
                return 0.0
            excess_return = np.mean(r) - risk_free_rate / annualization_factor
            return float(excess_return / np.std(r) * np.sqrt(annualization_factor))
        
        if use_block_bootstrap:
            return self.block_bootstrap_metric(returns, sharpe_func, block_size)
        else:
            return self.bootstrap_metric(returns, sharpe_func)
    
    def bootstrap_sortino(
        self,
        returns: Sequence[float],
        target_return: float = 0.0,
        annualization_factor: float = 252,
        use_block_bootstrap: bool = True,
    ) -> BootstrapResult:
        """Bootstrap confidence interval for Sortino ratio.
        
        Args:
            returns: Return series.
            target_return: Target return for downside deviation.
            annualization_factor: Annualization factor.
            use_block_bootstrap: Whether to use block bootstrap.
        
        Returns:
            Bootstrap result for Sortino ratio.
        """
        def sortino_func(r: Sequence[float]) -> float:
            r = np.array(r)
            if len(r) == 0:
                return 0.0
            excess_return = np.mean(r) - target_return
            downside = r[r < target_return]
            if len(downside) == 0 or np.std(downside) == 0:
                return float("inf") if excess_return > 0 else 0.0
            downside_std = np.std(downside)
            return float(excess_return / downside_std * np.sqrt(annualization_factor))
        
        if use_block_bootstrap:
            return self.block_bootstrap_metric(returns, sortino_func)
        else:
            return self.bootstrap_metric(returns, sortino_func)
    
    def bootstrap_max_drawdown(
        self,
        equity_curve: Sequence[float],
        use_block_bootstrap: bool = True,
        block_size: Optional[int] = None,
    ) -> BootstrapResult:
        """Bootstrap confidence interval for maximum drawdown.
        
        Args:
            equity_curve: Equity values over time.
            use_block_bootstrap: Whether to use block bootstrap.
            block_size: Block size for block bootstrap.
        
        Returns:
            Bootstrap result for max drawdown.
        """
        def max_drawdown_func(equity: Sequence[float]) -> float:
            equity = np.array(equity)
            if len(equity) == 0:
                return 0.0
            peak = np.maximum.accumulate(equity)
            drawdown = (peak - equity) / peak
            return float(np.max(drawdown))
        
        # For max drawdown, we need to reconstruct paths
        # Convert to returns, bootstrap returns, reconstruct equity
        equity_array = np.array(equity_curve)
        if len(equity_array) < 2:
            return self._empty_result()
        
        returns = np.diff(equity_array) / equity_array[:-1]
        
        def drawdown_from_returns(r: Sequence[float]) -> float:
            r = np.array(r)
            # Reconstruct equity curve
            equity = np.cumprod(1 + r)
            return max_drawdown_func(equity)
        
        if use_block_bootstrap:
            return self.block_bootstrap_metric(returns, drawdown_from_returns, block_size)
        else:
            return self.bootstrap_metric(returns, drawdown_from_returns)
    
    def bootstrap_win_rate(
        self,
        outcomes: Sequence[bool],
    ) -> BootstrapResult:
        """Bootstrap confidence interval for win rate.
        
        Args:
            outcomes: Boolean outcomes (True = win, False = loss).
        
        Returns:
            Bootstrap result for win rate.
        """
        def win_rate_func(o: Sequence[float]) -> float:
            o = np.array(o)
            if len(o) == 0:
                return 0.0
            return float(np.mean(o))
        
        outcomes_float = [1.0 if o else 0.0 for o in outcomes]
        return self.bootstrap_metric(outcomes_float, win_rate_func)
    
    def compare_metrics(
        self,
        data_a: Sequence[float],
        data_b: Sequence[float],
        metric_func: Callable[[Sequence[float]], float],
    ) -> BootstrapComparison:
        """Compare two metrics using bootstrap.
        
        Tests whether metric_a - metric_b is significantly different from zero.
        
        Args:
            data_a: First dataset.
            data_b: Second dataset.
            metric_func: Function to calculate metric.
        
        Returns:
            Bootstrap comparison result.
        """
        data_a = np.array(data_a)
        data_b = np.array(data_b)
        
        # Original difference
        metric_a = metric_func(data_a)
        metric_b = metric_func(data_b)
        observed_diff = metric_a - metric_b
        
        # Bootstrap the difference
        diff_distribution = np.zeros(self.n_bootstrap)
        
        for i in range(self.n_bootstrap):
            # Resample each dataset
            sample_a = data_a[np.random.randint(0, len(data_a), size=len(data_a))]
            sample_b = data_b[np.random.randint(0, len(data_b), size=len(data_b))]
            
            diff_distribution[i] = metric_func(sample_a) - metric_func(sample_b)
        
        # Confidence interval
        alpha = 1 - self.confidence_level
        ci_lower = np.percentile(diff_distribution, alpha / 2 * 100)
        ci_upper = np.percentile(diff_distribution, (1 - alpha / 2) * 100)
        
        # P-value (proportion of bootstrap samples on opposite side of zero)
        if observed_diff >= 0:
            p_value = np.mean(diff_distribution <= 0) * 2
        else:
            p_value = np.mean(diff_distribution >= 0) * 2
        p_value = min(p_value, 1.0)
        
        return BootstrapComparison(
            difference=float(observed_diff),
            ci_lower=float(ci_lower),
            ci_upper=float(ci_upper),
            p_value=float(p_value),
            significant=ci_lower > 0 or ci_upper < 0,  # CI doesn't include zero
        )
    
    def _bca_interval(
        self,
        data: np.ndarray,
        metric_func: Callable,
        bootstrap_metrics: np.ndarray,
        alpha: float,
    ) -> tuple[float, float]:
        """Calculate BCa (bias-corrected and accelerated) confidence interval."""
        from scipy.stats import norm
        
        n = len(data)
        original_metric = metric_func(data)
        
        # Bias correction
        z0 = norm.ppf(np.mean(bootstrap_metrics < original_metric))
        
        # Acceleration (jackknife estimate)
        jackknife_metrics = np.zeros(n)
        for i in range(n):
            jackknife_data = np.concatenate([data[:i], data[i+1:]])
            jackknife_metrics[i] = metric_func(jackknife_data)
        
        jackknife_mean = np.mean(jackknife_metrics)
        numerator = np.sum((jackknife_mean - jackknife_metrics) ** 3)
        denominator = 6 * (np.sum((jackknife_mean - jackknife_metrics) ** 2) ** 1.5)
        
        if denominator == 0:
            a = 0.0
        else:
            a = numerator / denominator
        
        # Adjusted percentiles
        z_alpha = norm.ppf(alpha / 2)
        z_1_alpha = norm.ppf(1 - alpha / 2)
        
        alpha_1 = norm.cdf(z0 + (z0 + z_alpha) / (1 - a * (z0 + z_alpha)))
        alpha_2 = norm.cdf(z0 + (z0 + z_1_alpha) / (1 - a * (z0 + z_1_alpha)))
        
        lower = np.percentile(bootstrap_metrics, alpha_1 * 100)
        upper = np.percentile(bootstrap_metrics, alpha_2 * 100)
        
        return float(lower), float(upper)
    
    def _empty_result(self) -> BootstrapResult:
        """Create empty bootstrap result."""
        return BootstrapResult(
            point_estimate=0.0,
            lower_bound=0.0,
            upper_bound=0.0,
            confidence_level=self.confidence_level,
            std_error=0.0,
            n_bootstrap=0,
            bootstrap_distribution=np.array([]),
            bias=0.0,
        )
