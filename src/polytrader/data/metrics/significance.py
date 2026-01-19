"""
Statistical significance testing for edge calculations.

"Have you backtested this? What's your Sharpe on out-of-sample data? 
What's the statistical significance?" - Jim Simons

Implements rigorous statistical tests to verify that observed edges are
not due to random chance.
"""

from __future__ import annotations

import math
import statistics
from decimal import Decimal
from typing import Optional

import numpy as np
from scipy import stats

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class SignificanceTester:
    """Statistical significance testing for trading edges.
    
    Ensures that observed edges pass rigorous statistical tests before
    being used for real money trading.
    """

    @staticmethod
    def calculate_edge_t_statistic(
        returns: list[float],
        expected_return: float = 0.0
    ) -> Optional[float]:
        """Calculate t-statistic for edge significance.
        
        Tests null hypothesis: true edge = 0 (no edge)
        Alternative: true edge ≠ 0 (we have an edge)
        
        t = (mean_return - expected_return) / (std_error)
        where std_error = std_dev / sqrt(n)
        
        Args:
            returns: List of bet returns.
            expected_return: Expected return under null hypothesis (default 0).
            
        Returns:
            T-statistic (larger absolute value = more significant).
        """
        if not returns or len(returns) < 2:
            return None
        
        n = len(returns)
        mean_return = statistics.mean(returns)
        std_dev = statistics.stdev(returns)
        
        if std_dev == 0:
            return None
        
        std_error = std_dev / math.sqrt(n)
        t_stat = (mean_return - expected_return) / std_error
        
        logger.debug(
            "t_statistic_calculated",
            t_stat=t_stat,
            n=n,
            mean_return=mean_return
        )
        
        return t_stat

    @staticmethod
    def calculate_edge_p_value(
        returns: list[float],
        expected_return: float = 0.0,
        two_tailed: bool = True
    ) -> Optional[float]:
        """Calculate p-value for edge significance.
        
        P-value: Probability of observing this edge (or more extreme) 
        if true edge is zero (null hypothesis).
        
        Interpretation:
        - p < 0.01: Highly significant (99% confidence)
        - p < 0.05: Significant (95% confidence) - **minimum for trading**
        - p < 0.10: Marginally significant
        - p >= 0.10: Not significant (could be luck)
        
        Args:
            returns: List of bet returns.
            expected_return: Expected return under null hypothesis.
            two_tailed: If True, test for edge in either direction.
            
        Returns:
            P-value (lower = more significant).
        """
        if not returns or len(returns) < 2:
            return None
        
        n = len(returns)
        t_stat = SignificanceTester.calculate_edge_t_statistic(returns, expected_return)
        
        if t_stat is None:
            return None
        
        # Degrees of freedom
        df = n - 1
        
        # Calculate p-value using t-distribution
        if two_tailed:
            p_value = 2 * (1 - stats.t.cdf(abs(t_stat), df))
        else:
            p_value = 1 - stats.t.cdf(t_stat, df)
        
        logger.debug(
            "p_value_calculated",
            p_value=p_value,
            t_stat=t_stat,
            n=n,
            significant=p_value < 0.05
        )
        
        return p_value

    @staticmethod
    def calculate_confidence_interval(
        returns: list[float],
        confidence_level: float = 0.95
    ) -> Optional[tuple[float, float]]:
        """Calculate confidence interval for edge.
        
        95% CI means: We're 95% confident the true edge falls within this range.
        
        If 0 is within the CI, the edge is not statistically significant.
        
        Args:
            returns: List of bet returns.
            confidence_level: Confidence level (default 0.95 for 95% CI).
            
        Returns:
            Tuple of (lower_bound, upper_bound) or None.
        """
        if not returns or len(returns) < 2:
            return None
        
        n = len(returns)
        mean_return = statistics.mean(returns)
        std_dev = statistics.stdev(returns)
        std_error = std_dev / math.sqrt(n)
        
        # Critical value from t-distribution
        alpha = 1 - confidence_level
        df = n - 1
        t_critical = stats.t.ppf(1 - alpha / 2, df)
        
        # Confidence interval
        margin_of_error = t_critical * std_error
        lower_bound = mean_return - margin_of_error
        upper_bound = mean_return + margin_of_error
        
        logger.debug(
            "confidence_interval_calculated",
            lower=lower_bound,
            upper=upper_bound,
            mean=mean_return,
            confidence=confidence_level
        )
        
        return (lower_bound, upper_bound)

    @staticmethod
    def calculate_sharpe_ratio_significance(
        returns: list[float],
        risk_free_rate: float = 0.0
    ) -> dict:
        """Test statistical significance of Sharpe ratio.
        
        Calculates Sharpe ratio and its statistical significance.
        
        Null hypothesis: Sharpe ratio = 0 (no risk-adjusted edge)
        
        Args:
            returns: List of bet returns.
            risk_free_rate: Risk-free rate (default 0).
            
        Returns:
            Dictionary with sharpe_ratio, t_stat, p_value, significant.
        """
        if not returns or len(returns) < 2:
            return {}
        
        n = len(returns)
        excess_returns = [r - risk_free_rate for r in returns]
        
        mean_excess = statistics.mean(excess_returns)
        std_excess = statistics.stdev(excess_returns)
        
        if std_excess == 0:
            return {}
        
        # Sharpe ratio
        sharpe_ratio = mean_excess / std_excess
        
        # Annualize (assuming returns are per-bet, not per-period)
        # For proper annualization, need to know bet frequency
        annualized_sharpe = sharpe_ratio * math.sqrt(252)  # Assume daily-equivalent
        
        # Statistical significance
        # Under null (Sharpe = 0), t-stat = Sharpe * sqrt(n)
        t_stat = sharpe_ratio * math.sqrt(n)
        df = n - 1
        p_value = 2 * (1 - stats.t.cdf(abs(t_stat), df))
        
        result = {
            'sharpe_ratio': sharpe_ratio,
            'annualized_sharpe': annualized_sharpe,
            't_statistic': t_stat,
            'p_value': p_value,
            'sample_size': n,
            'significant': p_value < 0.05
        }
        
        logger.debug(
            "sharpe_significance_calculated",
            sharpe=sharpe_ratio,
            p_value=p_value,
            significant=result['significant']
        )
        
        return result

    @staticmethod
    def calculate_overfitting_score(
        in_sample_returns: list[float],
        out_of_sample_returns: list[float]
    ) -> Optional[float]:
        """Calculate overfitting score (ratio of IS/OOS Sharpe).
        
        Overfitting Score = Out-of-Sample Sharpe / In-Sample Sharpe
        
        Interpretation:
        - Score ≈ 1.0: Model generalizes well (GOOD)
        - Score < 0.8: Significant overfitting (BAD)
        - Score > 1.0: Model improves OOS (GREAT, but rare)
        
        Jim Simons: "No model goes live until it passes 3-year backtest."
        
        Args:
            in_sample_returns: Returns on training data.
            out_of_sample_returns: Returns on test data.
            
        Returns:
            Overfitting score (closer to 1.0 is better).
        """
        if not in_sample_returns or not out_of_sample_returns:
            return None
        
        if len(in_sample_returns) < 2 or len(out_of_sample_returns) < 2:
            return None
        
        # Calculate in-sample Sharpe
        is_mean = statistics.mean(in_sample_returns)
        is_std = statistics.stdev(in_sample_returns)
        
        if is_std == 0:
            return None
        
        is_sharpe = is_mean / is_std
        
        # Calculate out-of-sample Sharpe
        oos_mean = statistics.mean(out_of_sample_returns)
        oos_std = statistics.stdev(out_of_sample_returns)
        
        if oos_std == 0:
            return None
        
        oos_sharpe = oos_mean / oos_std
        
        # Overfitting score
        if is_sharpe == 0:
            return None
        
        overfitting_score = oos_sharpe / is_sharpe
        
        logger.info(
            "overfitting_score_calculated",
            score=overfitting_score,
            is_sharpe=is_sharpe,
            oos_sharpe=oos_sharpe,
            degradation=1.0 - overfitting_score
        )
        
        return overfitting_score

    @staticmethod
    def minimum_sample_size_for_significance(
        expected_edge: float,
        std_dev: float,
        significance_level: float = 0.05,
        power: float = 0.80
    ) -> int:
        """Calculate minimum sample size needed for statistical significance.
        
        Tells you: "How many bets do I need to prove this edge is real?"
        
        Args:
            expected_edge: Expected edge per bet.
            std_dev: Standard deviation of returns.
            significance_level: Alpha (default 0.05 for 95% confidence).
            power: Statistical power (default 0.80 for 80% chance of detecting edge).
            
        Returns:
            Minimum number of bets needed.
        """
        if expected_edge == 0 or std_dev == 0:
            return float('inf')
        
        # Effect size (Cohen's d)
        effect_size = expected_edge / std_dev
        
        # Critical values
        z_alpha = stats.norm.ppf(1 - significance_level / 2)
        z_beta = stats.norm.ppf(power)
        
        # Sample size formula
        n = ((z_alpha + z_beta) / effect_size) ** 2
        
        return math.ceil(n)

    @staticmethod
    def calculate_all_significance_metrics(
        returns: list[float],
        in_sample_returns: Optional[list[float]] = None,
        out_of_sample_returns: Optional[list[float]] = None
    ) -> dict:
        """Calculate all statistical significance metrics.
        
        Args:
            returns: All returns (for basic stats).
            in_sample_returns: Training data returns (optional).
            out_of_sample_returns: Test data returns (optional).
            
        Returns:
            Dictionary with all significance metrics.
        """
        metrics = {}
        
        if not returns or len(returns) < 2:
            return metrics
        
        # Basic significance tests
        metrics['sample_size'] = len(returns)
        metrics['edge_t_statistic'] = SignificanceTester.calculate_edge_t_statistic(returns)
        metrics['edge_p_value'] = SignificanceTester.calculate_edge_p_value(returns)
        
        # Confidence interval
        ci = SignificanceTester.calculate_confidence_interval(returns)
        if ci:
            metrics['confidence_interval_95_lower'], metrics['confidence_interval_95_upper'] = ci
        
        # Sharpe significance
        sharpe_stats = SignificanceTester.calculate_sharpe_ratio_significance(returns)
        metrics.update(sharpe_stats)
        
        # Overfitting score (if IS/OOS data provided)
        if in_sample_returns and out_of_sample_returns:
            metrics['overfitting_score'] = SignificanceTester.calculate_overfitting_score(
                in_sample_returns, out_of_sample_returns
            )
            
            # Calculate separate Sharpe ratios
            if len(in_sample_returns) >= 2:
                is_mean = statistics.mean(in_sample_returns)
                is_std = statistics.stdev(in_sample_returns)
                metrics['in_sample_sharpe'] = is_mean / is_std if is_std > 0 else None
            
            if len(out_of_sample_returns) >= 2:
                oos_mean = statistics.mean(out_of_sample_returns)
                oos_std = statistics.stdev(out_of_sample_returns)
                metrics['out_of_sample_sharpe'] = oos_mean / oos_std if oos_std > 0 else None
            
            if metrics.get('in_sample_sharpe') and metrics.get('out_of_sample_sharpe'):
                metrics['sharpe_degradation'] = 1.0 - (
                    metrics['out_of_sample_sharpe'] / metrics['in_sample_sharpe']
                )
        
        # Statistical significance flag
        metrics['is_statistically_significant'] = (
            metrics.get('edge_p_value') is not None and
            metrics['edge_p_value'] < 0.05
        )
        
        logger.info(
            "significance_metrics_calculated",
            sample_size=metrics['sample_size'],
            p_value=metrics.get('edge_p_value'),
            significant=metrics.get('is_statistically_significant')
        )
        
        return metrics
