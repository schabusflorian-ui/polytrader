"""
Multiple Comparison Correction for Backtesting.

Prevents false discoveries when testing multiple strategies/parameters
by controlling family-wise error rate (FWER) or false discovery rate (FDR).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Sequence

import numpy as np

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class CorrectionResult:
    """Result of multiple comparison correction."""

    original_p_values: list[float]
    """Original p-values before correction."""
    
    adjusted_p_values: list[float]
    """Adjusted p-values after correction."""
    
    significant: list[bool]
    """Which tests are significant after correction."""
    
    method: str
    """Correction method used."""
    
    alpha: float
    """Significance level."""
    
    n_significant_original: int
    """Number significant before correction."""
    
    n_significant_corrected: int
    """Number significant after correction."""


@dataclass
class PermutationTestResult:
    """Result of permutation test."""

    observed_statistic: float
    """Observed test statistic."""
    
    null_distribution: np.ndarray
    """Null distribution from permutations."""
    
    p_value: float
    """P-value from permutation test."""
    
    significant: bool
    """Whether test is significant."""
    
    n_permutations: int
    """Number of permutations."""


@dataclass
class RealityCheckResult:
    """Result of White's Reality Check bootstrap."""

    best_strategy_statistic: float
    """Best strategy performance statistic."""
    
    p_value: float
    """P-value for best strategy being significant."""
    
    significant: bool
    """Whether best strategy is significantly better than benchmark."""
    
    null_distribution: np.ndarray
    """Bootstrap null distribution."""


class MultipleComparisonCorrector:
    """Correct for multiple comparisons in backtesting.
    
    Methods:
    - Bonferroni: Conservative, controls FWER
    - Benjamini-Hochberg: Less conservative, controls FDR
    - Holm-Bonferroni: Stepwise, controls FWER
    - Permutation test: Non-parametric, robust
    - White's Reality Check: Bootstrap for best strategy
    """
    
    def __init__(self, alpha: float = 0.05, random_seed: Optional[int] = None):
        """Initialize corrector.
        
        Args:
            alpha: Significance level.
            random_seed: Seed for reproducibility.
        """
        self.alpha = alpha
        self.random_seed = random_seed
        if random_seed is not None:
            np.random.seed(random_seed)
    
    def bonferroni(
        self,
        p_values: Sequence[float],
        alpha: Optional[float] = None,
    ) -> CorrectionResult:
        """Apply Bonferroni correction.
        
        Most conservative. Controls family-wise error rate (FWER).
        Adjusted p-value = p * n_tests
        
        Args:
            p_values: Original p-values.
            alpha: Significance level (default: self.alpha).
        
        Returns:
            Correction result.
        """
        alpha = alpha or self.alpha
        p_values = list(p_values)
        n = len(p_values)
        
        if n == 0:
            return self._empty_result("bonferroni", alpha)
        
        # Adjust p-values
        adjusted = [min(p * n, 1.0) for p in p_values]
        significant = [p < alpha for p in adjusted]
        
        result = CorrectionResult(
            original_p_values=p_values,
            adjusted_p_values=adjusted,
            significant=significant,
            method="bonferroni",
            alpha=alpha,
            n_significant_original=sum(p < alpha for p in p_values),
            n_significant_corrected=sum(significant),
        )
        
        logger.info(
            "bonferroni_correction",
            n_tests=n,
            original_significant=result.n_significant_original,
            corrected_significant=result.n_significant_corrected,
        )
        
        return result
    
    def benjamini_hochberg(
        self,
        p_values: Sequence[float],
        alpha: Optional[float] = None,
    ) -> CorrectionResult:
        """Apply Benjamini-Hochberg FDR correction.
        
        Less conservative than Bonferroni. Controls false discovery rate (FDR).
        
        Args:
            p_values: Original p-values.
            alpha: Significance level (default: self.alpha).
        
        Returns:
            Correction result.
        """
        alpha = alpha or self.alpha
        p_values = list(p_values)
        n = len(p_values)
        
        if n == 0:
            return self._empty_result("benjamini_hochberg", alpha)
        
        # Sort p-values with original indices
        sorted_indices = np.argsort(p_values)
        sorted_p = [p_values[i] for i in sorted_indices]
        
        # Calculate adjusted p-values
        adjusted_sorted = [0.0] * n
        for i in range(n - 1, -1, -1):
            if i == n - 1:
                adjusted_sorted[i] = sorted_p[i]
            else:
                adjusted_sorted[i] = min(
                    sorted_p[i] * n / (i + 1),
                    adjusted_sorted[i + 1]
                )
            adjusted_sorted[i] = min(adjusted_sorted[i], 1.0)
        
        # Map back to original order
        adjusted = [0.0] * n
        for i, idx in enumerate(sorted_indices):
            adjusted[idx] = adjusted_sorted[i]
        
        significant = [p < alpha for p in adjusted]
        
        result = CorrectionResult(
            original_p_values=p_values,
            adjusted_p_values=adjusted,
            significant=significant,
            method="benjamini_hochberg",
            alpha=alpha,
            n_significant_original=sum(p < alpha for p in p_values),
            n_significant_corrected=sum(significant),
        )
        
        logger.info(
            "bh_correction",
            n_tests=n,
            original_significant=result.n_significant_original,
            corrected_significant=result.n_significant_corrected,
        )
        
        return result
    
    def holm_bonferroni(
        self,
        p_values: Sequence[float],
        alpha: Optional[float] = None,
    ) -> CorrectionResult:
        """Apply Holm-Bonferroni stepwise correction.
        
        Less conservative than Bonferroni but still controls FWER.
        
        Args:
            p_values: Original p-values.
            alpha: Significance level (default: self.alpha).
        
        Returns:
            Correction result.
        """
        alpha = alpha or self.alpha
        p_values = list(p_values)
        n = len(p_values)
        
        if n == 0:
            return self._empty_result("holm_bonferroni", alpha)
        
        # Sort p-values with original indices
        sorted_indices = np.argsort(p_values)
        sorted_p = [p_values[i] for i in sorted_indices]
        
        # Calculate adjusted p-values (stepwise)
        adjusted_sorted = [0.0] * n
        for i in range(n):
            adjusted_sorted[i] = sorted_p[i] * (n - i)
            if i > 0:
                adjusted_sorted[i] = max(adjusted_sorted[i], adjusted_sorted[i - 1])
            adjusted_sorted[i] = min(adjusted_sorted[i], 1.0)
        
        # Map back to original order
        adjusted = [0.0] * n
        for i, idx in enumerate(sorted_indices):
            adjusted[idx] = adjusted_sorted[i]
        
        significant = [p < alpha for p in adjusted]
        
        result = CorrectionResult(
            original_p_values=p_values,
            adjusted_p_values=adjusted,
            significant=significant,
            method="holm_bonferroni",
            alpha=alpha,
            n_significant_original=sum(p < alpha for p in p_values),
            n_significant_corrected=sum(significant),
        )
        
        logger.info(
            "holm_correction",
            n_tests=n,
            original_significant=result.n_significant_original,
            corrected_significant=result.n_significant_corrected,
        )
        
        return result
    
    def permutation_test(
        self,
        group_a: Sequence[float],
        group_b: Sequence[float],
        statistic_func: Optional[callable] = None,
        n_permutations: int = 10000,
        alternative: str = "two_sided",
    ) -> PermutationTestResult:
        """Permutation test for comparing two groups.
        
        Non-parametric test that doesn't assume distribution.
        
        Args:
            group_a: First group values.
            group_b: Second group values.
            statistic_func: Function to calculate test statistic.
                           Default: difference of means.
            n_permutations: Number of permutations.
            alternative: 'two_sided', 'greater', or 'less'.
        
        Returns:
            Permutation test result.
        """
        group_a = np.array(group_a)
        group_b = np.array(group_b)
        
        if statistic_func is None:
            def statistic_func(a, b):
                return np.mean(a) - np.mean(b)
        
        # Observed statistic
        observed = statistic_func(group_a, group_b)
        
        # Combined data
        combined = np.concatenate([group_a, group_b])
        n_a = len(group_a)
        
        # Permutation distribution
        null_distribution = np.zeros(n_permutations)
        for i in range(n_permutations):
            np.random.shuffle(combined)
            perm_a = combined[:n_a]
            perm_b = combined[n_a:]
            null_distribution[i] = statistic_func(perm_a, perm_b)
        
        # Calculate p-value
        if alternative == "two_sided":
            p_value = np.mean(np.abs(null_distribution) >= np.abs(observed))
        elif alternative == "greater":
            p_value = np.mean(null_distribution >= observed)
        elif alternative == "less":
            p_value = np.mean(null_distribution <= observed)
        else:
            raise ValueError(f"Unknown alternative: {alternative}")
        
        result = PermutationTestResult(
            observed_statistic=float(observed),
            null_distribution=null_distribution,
            p_value=float(p_value),
            significant=p_value < self.alpha,
            n_permutations=n_permutations,
        )
        
        logger.debug(
            "permutation_test",
            observed=float(observed),
            p_value=float(p_value),
            significant=result.significant,
        )
        
        return result
    
    def reality_check_bootstrap(
        self,
        strategy_returns: dict[str, Sequence[float]],
        benchmark_returns: Sequence[float],
        n_bootstrap: int = 1000,
        statistic: str = "sharpe",
    ) -> RealityCheckResult:
        """White's Reality Check for multiple strategy comparison.
        
        Tests if the best strategy is significantly better than benchmark,
        accounting for data snooping from testing multiple strategies.
        
        Args:
            strategy_returns: Dict of strategy_name -> returns.
            benchmark_returns: Benchmark returns.
            n_bootstrap: Number of bootstrap iterations.
            statistic: 'sharpe', 'mean', or 'sortino'.
        
        Returns:
            Reality check result.
        """
        benchmark = np.array(benchmark_returns)
        n = len(benchmark)
        
        # Calculate statistic function
        if statistic == "sharpe":
            def calc_stat(returns):
                if np.std(returns) == 0:
                    return 0.0
                return np.mean(returns) / np.std(returns) * np.sqrt(252)
        elif statistic == "mean":
            def calc_stat(returns):
                return np.mean(returns)
        elif statistic == "sortino":
            def calc_stat(returns):
                downside = returns[returns < 0]
                if len(downside) == 0 or np.std(downside) == 0:
                    return np.inf if np.mean(returns) > 0 else 0.0
                return np.mean(returns) / np.std(downside) * np.sqrt(252)
        else:
            raise ValueError(f"Unknown statistic: {statistic}")
        
        # Calculate excess statistics for each strategy
        excess_stats = {}
        for name, returns in strategy_returns.items():
            returns = np.array(returns)
            strategy_stat = calc_stat(returns)
            benchmark_stat = calc_stat(benchmark[:len(returns)])
            excess_stats[name] = strategy_stat - benchmark_stat
        
        # Best strategy statistic
        best_stat = max(excess_stats.values())
        
        # Bootstrap null distribution
        null_distribution = np.zeros(n_bootstrap)
        
        for i in range(n_bootstrap):
            # Resample indices
            indices = np.random.randint(0, n, size=n)
            
            # Calculate max excess statistic under null
            max_excess = -np.inf
            for name, returns in strategy_returns.items():
                returns = np.array(returns)
                sample_strategy = returns[indices[:len(returns)]]
                sample_benchmark = benchmark[indices]
                
                excess = calc_stat(sample_strategy) - calc_stat(sample_benchmark)
                max_excess = max(max_excess, excess)
            
            # Center the distribution (null hypothesis: no excess)
            null_distribution[i] = max_excess - best_stat
        
        # P-value: proportion of bootstrap maxima >= observed best
        p_value = np.mean(null_distribution + best_stat >= best_stat)
        
        result = RealityCheckResult(
            best_strategy_statistic=float(best_stat),
            p_value=float(p_value),
            significant=p_value < self.alpha,
            null_distribution=null_distribution,
        )
        
        logger.info(
            "reality_check",
            best_statistic=float(best_stat),
            p_value=float(p_value),
            significant=result.significant,
            n_strategies=len(strategy_returns),
        )
        
        return result
    
    def correct_ic_pvalues(
        self,
        factor_names: list[str],
        ic_values: list[float],
        ic_std_errors: list[float],
        method: str = "benjamini_hochberg",
    ) -> dict[str, dict]:
        """Correct p-values for multiple factor IC tests.
        
        Args:
            factor_names: Names of factors.
            ic_values: IC point estimates.
            ic_std_errors: Standard errors of IC estimates.
            method: Correction method.
        
        Returns:
            Dict with factor results including corrected p-values.
        """
        from scipy import stats
        
        # Calculate t-statistics and p-values
        n = len(factor_names)
        t_stats = []
        p_values = []
        
        for ic, se in zip(ic_values, ic_std_errors):
            if se == 0:
                t_stat = np.inf if ic != 0 else 0.0
                p_val = 0.0 if ic != 0 else 1.0
            else:
                t_stat = ic / se
                p_val = 2 * (1 - stats.t.cdf(abs(t_stat), df=100))  # Approximate df
            t_stats.append(t_stat)
            p_values.append(p_val)
        
        # Apply correction
        if method == "bonferroni":
            correction = self.bonferroni(p_values)
        elif method == "benjamini_hochberg":
            correction = self.benjamini_hochberg(p_values)
        elif method == "holm_bonferroni":
            correction = self.holm_bonferroni(p_values)
        else:
            raise ValueError(f"Unknown method: {method}")
        
        # Build results
        results = {}
        for i, name in enumerate(factor_names):
            results[name] = {
                "ic": ic_values[i],
                "se": ic_std_errors[i],
                "t_stat": t_stats[i],
                "p_value": p_values[i],
                "p_value_adjusted": correction.adjusted_p_values[i],
                "significant": correction.significant[i],
            }
        
        return results
    
    def _empty_result(self, method: str, alpha: float) -> CorrectionResult:
        """Create empty correction result."""
        return CorrectionResult(
            original_p_values=[],
            adjusted_p_values=[],
            significant=[],
            method=method,
            alpha=alpha,
            n_significant_original=0,
            n_significant_corrected=0,
        )
