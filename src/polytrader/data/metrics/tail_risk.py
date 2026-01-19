"""
Tail risk measurement for fat-tailed distributions.

"Your VaR will blow up in the next Black Swan. You need Expected Shortfall, 
not VaR. And stop using Sharpe ratio!" - Nassim Taleb

Implements robust tail risk metrics that account for fat-tailed distributions
common in prediction markets.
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


class TailRiskAnalyzer:
    """Fat-tailed distribution risk analysis.
    
    Prediction markets exhibit fat tails - extreme outcomes occur more
    frequently than normal distribution predicts. Standard VaR underestimates
    tail risk. Use Expected Shortfall instead.
    """

    @staticmethod
    def calculate_expected_shortfall(
        returns: list[float],
        confidence_level: float = 0.95
    ) -> Optional[float]:
        """Calculate Expected Shortfall (ES) / Conditional VaR (CVaR).
        
        ES is Taleb-approved alternative to VaR. It measures the average
        loss BEYOND the VaR threshold.
        
        Example: If VaR95 = 5% loss, ES95 might be 8% loss.
        ES is always >= VaR and provides better tail risk estimate.
        
        Args:
            returns: List of returns (negative = loss).
            confidence_level: Confidence level (default 0.95 for 95%).
            
        Returns:
            Expected Shortfall (positive number = expected loss in tail).
        """
        if not returns or len(returns) < 10:
            return None
        
        sorted_returns = sorted(returns)
        n = len(sorted_returns)
        
        # Find VaR threshold
        var_idx = int(n * (1 - confidence_level))
        
        # ES = average of returns beyond VaR
        tail_returns = sorted_returns[:var_idx + 1]
        
        if not tail_returns:
            return None
        
        expected_shortfall = abs(statistics.mean(tail_returns))
        
        logger.debug(
            "expected_shortfall_calculated",
            es=expected_shortfall,
            confidence=confidence_level,
            n_tail=len(tail_returns)
        )
        
        return expected_shortfall

    @staticmethod
    def calculate_tail_index(returns: list[float]) -> Optional[float]:
        """Calculate tail index (Pareto alpha parameter).
        
        Measures "heaviness" of tails. Lower alpha = fatter tails.
        
        Interpretation:
        - alpha > 4: Thin tails (close to normal)
        - alpha = 2-4: Moderate fat tails
        - alpha < 2: Very fat tails (undefined variance!)
        - alpha ≈ 1.5: Common in financial markets
        
        Args:
            returns: List of returns.
            
        Returns:
            Tail index (lower = fatter tails).
        """
        if not returns or len(returns) < 30:
            return None
        
        # Use Hill estimator for tail index
        sorted_returns = sorted([abs(r) for r in returns], reverse=True)
        
        # Use top 10% for tail estimation
        k = max(3, len(sorted_returns) // 10)
        tail_returns = sorted_returns[:k]
        
        if not tail_returns or tail_returns[0] == 0:
            return None
        
        # Hill estimator: alpha = 1 / (mean(log(X_i / X_k)))
        log_ratios = [math.log(x / tail_returns[-1]) for x in tail_returns[:-1]]
        
        if not log_ratios:
            return None
        
        mean_log_ratio = statistics.mean(log_ratios)
        
        if mean_log_ratio == 0:
            return None
        
        tail_index = 1.0 / mean_log_ratio
        
        logger.debug(
            "tail_index_calculated",
            alpha=tail_index,
            interpretation="fat_tails" if tail_index < 3 else "thin_tails"
        )
        
        return tail_index

    @staticmethod
    def calculate_kurtosis(returns: list[float]) -> Optional[float]:
        """Calculate excess kurtosis (fat tails indicator).
        
        Excess Kurtosis = kurtosis - 3
        
        Interpretation:
        - Excess kurtosis = 0: Normal distribution
        - Excess kurtosis > 0: Fat tails (leptokurtic)
        - Excess kurtosis < 0: Thin tails (platykurtic)
        - Excess kurtosis > 3: Very fat tails (common in finance)
        
        Args:
            returns: List of returns.
            
        Returns:
            Excess kurtosis.
        """
        if not returns or len(returns) < 4:
            return None
        
        n = len(returns)
        mean = statistics.mean(returns)
        std = statistics.stdev(returns)
        
        if std == 0:
            return None
        
        # Fourth moment
        fourth_moment = sum(((r - mean) / std) ** 4 for r in returns) / n
        
        # Excess kurtosis
        excess_kurtosis = fourth_moment - 3
        
        logger.debug(
            "kurtosis_calculated",
            excess_kurtosis=excess_kurtosis,
            interpretation="fat_tails" if excess_kurtosis > 0 else "thin_tails"
        )
        
        return excess_kurtosis

    @staticmethod
    def calculate_max_loss_potential(
        returns: list[float],
        horizon_days: int = 30,
        confidence: float = 0.99
    ) -> Optional[float]:
        """Calculate maximum potential loss over horizon.
        
        Uses fat-tailed distribution to estimate worst-case scenario.
        
        More conservative than VaR - accounts for fat tails.
        
        Args:
            returns: List of returns.
            horizon_days: Time horizon in days.
            confidence: Confidence level (default 0.99 for 99%).
            
        Returns:
            Maximum potential loss (as positive number).
        """
        if not returns or len(returns) < 10:
            return None
        
        # Fit Student's t-distribution (fat tails)
        try:
            params = stats.t.fit(returns)
            df, loc, scale = params
            
            # Calculate VaR using t-distribution
            var = abs(stats.t.ppf(1 - confidence, df, loc=loc, scale=scale))
            
            # Scale to horizon (square root of time)
            horizon_scaled_var = var * math.sqrt(horizon_days)
            
            logger.debug(
                "max_loss_potential_calculated",
                max_loss=horizon_scaled_var,
                horizon_days=horizon_days,
                confidence=confidence
            )
            
            return horizon_scaled_var
            
        except Exception as e:
            logger.error("max_loss_calculation_failed", error=str(e))
            return None

    @staticmethod
    def calculate_gain_to_pain_ratio(returns: list[float]) -> Optional[float]:
        """Calculate Gain-to-Pain ratio (Taleb-approved alternative to Sharpe).
        
        Gain-to-Pain = Sum(positive returns) / Sum(abs(negative returns))
        
        Better than Sharpe because:
        - Doesn't assume normality
        - Focuses on actual gains vs actual losses
        - More intuitive interpretation
        
        Interpretation:
        - Ratio > 2.0: Excellent (gains 2x losses)
        - Ratio > 1.5: Good
        - Ratio > 1.0: Profitable
        - Ratio < 1.0: Losing money
        
        Args:
            returns: List of returns.
            
        Returns:
            Gain-to-pain ratio.
        """
        if not returns:
            return None
        
        gains = sum(r for r in returns if r > 0)
        pains = sum(abs(r) for r in returns if r < 0)
        
        if pains == 0:
            # All wins, no losses
            return float('inf') if gains > 0 else None
        
        ratio = gains / pains
        
        logger.debug("gain_to_pain_calculated", ratio=ratio)
        
        return ratio

    @staticmethod
    def calculate_ulcer_index(equity_curve: list[float]) -> Optional[float]:
        """Calculate Ulcer Index (measures drawdown pain).
        
        Ulcer Index = sqrt(mean(drawdown²))
        
        Focuses on downside volatility and duration of drawdowns.
        Better risk measure than standard deviation for Taleb-style analysis.
        
        Args:
            equity_curve: Cumulative equity over time.
            
        Returns:
            Ulcer Index (lower is better).
        """
        if not equity_curve or len(equity_curve) < 2:
            return None
        
        # Calculate drawdowns
        drawdowns = []
        peak = equity_curve[0]
        
        for equity in equity_curve:
            peak = max(peak, equity)
            if peak > 0:
                drawdown = ((peak - equity) / peak) * 100
                drawdowns.append(drawdown)
        
        if not drawdowns:
            return None
        
        # Ulcer Index = RMS of drawdowns
        ulcer_index = math.sqrt(sum(d ** 2 for d in drawdowns) / len(drawdowns))
        
        logger.debug("ulcer_index_calculated", ulcer=ulcer_index)
        
        return ulcer_index

    @staticmethod
    def calculate_calmar_ratio(
        returns: list[float],
        max_drawdown: float
    ) -> Optional[float]:
        """Calculate Calmar ratio (return / max drawdown).
        
        Calmar Ratio = Annualized Return / Maximum Drawdown
        
        Taleb-approved alternative to Sharpe. Penalizes strategies with
        large drawdowns.
        
        Interpretation:
        - Calmar > 3.0: Excellent
        - Calmar > 1.0: Good
        - Calmar < 1.0: Poor (drawdown too large)
        
        Args:
            returns: List of returns.
            max_drawdown: Maximum observed drawdown (as decimal, e.g., 0.20 for 20%).
            
        Returns:
            Calmar ratio.
        """
        if not returns or max_drawdown == 0:
            return None
        
        # Annualized return
        mean_return = statistics.mean(returns)
        annualized_return = mean_return * 252  # Assume daily-equivalent
        
        # Calmar ratio
        calmar = annualized_return / max_drawdown
        
        logger.debug("calmar_ratio_calculated", calmar=calmar)
        
        return calmar

    @staticmethod
    def calculate_omega_ratio(
        returns: list[float],
        threshold: float = 0.0
    ) -> Optional[float]:
        """Calculate Omega ratio (probability-weighted gains/losses).
        
        Omega = P(gain > threshold) / P(loss < threshold)
        
        Takes full distribution into account, not just mean and variance.
        Taleb-approved because it captures tail behavior.
        
        Interpretation:
        - Omega > 2.0: Excellent
        - Omega > 1.5: Good
        - Omega > 1.0: Profitable
        - Omega < 1.0: Losing strategy
        
        Args:
            returns: List of returns.
            threshold: Return threshold (default 0 for gain/loss).
            
        Returns:
            Omega ratio.
        """
        if not returns:
            return None
        
        gains = sum(max(0, r - threshold) for r in returns)
        losses = sum(max(0, threshold - r) for r in returns)
        
        if losses == 0:
            return float('inf') if gains > 0 else None
        
        omega = gains / losses
        
        logger.debug("omega_ratio_calculated", omega=omega, threshold=threshold)
        
        return omega

    @staticmethod
    def calculate_all_tail_risk_metrics(
        returns: list[float],
        equity_curve: Optional[list[float]] = None,
        max_drawdown: Optional[float] = None
    ) -> dict:
        """Calculate all tail risk metrics.
        
        Args:
            returns: List of returns.
            equity_curve: Cumulative equity curve (optional, for ulcer index).
            max_drawdown: Maximum drawdown (optional, for Calmar ratio).
            
        Returns:
            Dictionary with all tail risk metrics.
        """
        metrics = {}
        
        if not returns or len(returns) < 2:
            return metrics
        
        # Expected Shortfall (Taleb-approved VaR replacement)
        metrics['expected_shortfall_95'] = TailRiskAnalyzer.calculate_expected_shortfall(
            returns, 0.95
        )
        metrics['expected_shortfall_99'] = TailRiskAnalyzer.calculate_expected_shortfall(
            returns, 0.99
        )
        
        # Tail heaviness indicators
        metrics['tail_index'] = TailRiskAnalyzer.calculate_tail_index(returns)
        metrics['kurtosis'] = TailRiskAnalyzer.calculate_kurtosis(returns)
        
        # Maximum loss potential
        metrics['max_loss_potential_30d'] = TailRiskAnalyzer.calculate_max_loss_potential(
            returns, horizon_days=30
        )
        
        # Taleb-approved ratios (alternatives to Sharpe)
        metrics['gain_to_pain_ratio'] = TailRiskAnalyzer.calculate_gain_to_pain_ratio(returns)
        metrics['omega_ratio'] = TailRiskAnalyzer.calculate_omega_ratio(returns)
        
        # Ulcer index (if equity curve provided)
        if equity_curve:
            metrics['ulcer_index'] = TailRiskAnalyzer.calculate_ulcer_index(equity_curve)
        
        # Calmar ratio (if max drawdown provided)
        if max_drawdown:
            metrics['calmar_ratio'] = TailRiskAnalyzer.calculate_calmar_ratio(
                returns, max_drawdown
            )
        
        # Fat tails indicator
        if metrics.get('tail_index'):
            metrics['has_fat_tails'] = metrics['tail_index'] < 3.0
        
        if metrics.get('kurtosis'):
            metrics['excess_kurtosis_high'] = metrics['kurtosis'] > 1.0
        
        logger.info(
            "tail_risk_metrics_calculated",
            es95=metrics.get('expected_shortfall_95'),
            tail_index=metrics.get('tail_index'),
            gain_to_pain=metrics.get('gain_to_pain_ratio')
        )
        
        return metrics
