"""
Tail risk manager for Kelly bet sizing.

Handles fat-tail distributions, calculates VaR/CVaR, and adjusts
Kelly fractions for tail risk.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig

logger = get_logger(__name__)


@dataclass
class TailRiskMetrics:
    """Tail risk metrics for a bet or portfolio."""
    
    var_95: float
    """Value at Risk at 95% confidence."""
    
    cvar_95: float
    """Conditional VaR (Expected Shortfall) at 95% confidence."""
    
    tail_index: float
    """Tail index (alpha) for fat-tail distribution.
    
    Lower values indicate fatter tails. Normal distribution has infinite tail index.
    """
    
    is_fat_tailed: bool
    """Whether distribution has fat tails."""
    
    risk_of_ruin: float
    """Probability of ruin (bankroll going to zero)."""


class TailRiskManager:
    """Manage tail risk for Kelly bet sizing.
    
    Handles:
    - Fat-tail distribution modeling
    - VaR and CVaR calculation
    - Tail-adjusted Kelly fractions
    - Risk of ruin estimation
    """
    
    def __init__(self, config: KellyConfig):
        """Initialize tail risk manager.
        
        Args:
            config: Kelly configuration.
        """
        self.config = config
        self.var_confidence = 0.95  # 95% VaR
        self.fat_tail_threshold = 3.0  # Tail index < 3.0 indicates fat tails
    
    def calculate_tail_metrics(
        self,
        returns: np.ndarray,
        kelly_fraction: float,
    ) -> TailRiskMetrics:
        """Calculate tail risk metrics.
        
        Args:
            returns: Historical or simulated returns.
            kelly_fraction: Kelly fraction to analyze.
        
        Returns:
            Tail risk metrics.
        """
        if len(returns) == 0:
            # No data, return conservative estimates
            return TailRiskMetrics(
                var_95=0.5,  # 50% VaR
                cvar_95=0.6,  # 60% CVaR
                tail_index=2.0,  # Fat tail
                is_fat_tailed=True,
                risk_of_ruin=0.1,  # 10% risk of ruin
            )
        
        # Calculate VaR (Value at Risk) - reported as positive loss
        var_percentile = float(np.percentile(returns, (1 - self.var_confidence) * 100))
        var_95 = abs(var_percentile)  # VaR is reported as positive loss
        
        # Calculate CVaR (Conditional VaR / Expected Shortfall)
        # Average of returns below VaR threshold
        threshold = var_percentile  # Use original percentile for filtering
        tail_returns = returns[returns <= threshold]
        if len(tail_returns) > 0:
            cvar_95 = abs(float(np.mean(tail_returns)))  # CVaR also reported as positive
        else:
            cvar_95 = var_95
        
        # Estimate tail index using Hill estimator
        tail_index = self._estimate_tail_index(returns)
        is_fat_tailed = tail_index < self.fat_tail_threshold
        
        # Estimate risk of ruin
        risk_of_ruin = self._estimate_risk_of_ruin(returns, kelly_fraction)
        
        return TailRiskMetrics(
            var_95=var_95,
            cvar_95=cvar_95,
            tail_index=tail_index,
            is_fat_tailed=is_fat_tailed,
            risk_of_ruin=risk_of_ruin,
        )
    
    def calculate_tail_adjusted_kelly(
        self,
        kelly_fraction: float,
        tail_metrics: TailRiskMetrics,
        confidence_level: float = 0.95,
    ) -> float:
        """Adjust Kelly fraction for tail risk.
        
        Reduces Kelly fraction when tail risk is high.
        
        Args:
            kelly_fraction: Original Kelly fraction.
            tail_metrics: Tail risk metrics.
            confidence_level: Confidence level for adjustment.
        
        Returns:
            Tail-adjusted Kelly fraction.
        """
        if kelly_fraction <= 0:
            return 0.0
        
        adjustment_factor = 1.0
        
        # Adjust for fat tails
        if tail_metrics.is_fat_tailed:
            # Fat tails: reduce Kelly (less aggressively for paper trading)
            # Tail index < 3.0 means fatter tails
            # Raised minimum from 0.3 to 0.5 for paper trading
            fat_tail_penalty = max(0.5, tail_metrics.tail_index / 3.0)
            adjustment_factor *= fat_tail_penalty
            logger.debug(
                "fat_tail_adjustment",
                tail_index=tail_metrics.tail_index,
                fat_tail_penalty=fat_tail_penalty,
                adjustment_factor=adjustment_factor,
            )

        # Adjust for high CVaR (expected shortfall)
        # If CVaR is very negative, reduce Kelly
        if tail_metrics.cvar_95 < -0.3:  # >30% expected loss in tail (raised from 20%)
            cvar_penalty = 1.0 + tail_metrics.cvar_95  # Reduces factor
            adjustment_factor *= max(0.4, cvar_penalty)  # Raised min from 0.2 to 0.4
            logger.debug(
                "cvar_adjustment",
                cvar_95=tail_metrics.cvar_95,
                cvar_penalty=cvar_penalty,
                adjustment_factor=adjustment_factor,
            )

        # Adjust for risk of ruin
        if tail_metrics.risk_of_ruin > 0.02:  # >2% risk of ruin (raised from 1%)
            ruin_penalty = 1.0 - (tail_metrics.risk_of_ruin * 5)  # Reduced scale from 10x to 5x
            adjustment_factor *= max(0.3, ruin_penalty)  # Raised min from 0.1 to 0.3
            logger.debug(
                "ruin_risk_adjustment",
                risk_of_ruin=tail_metrics.risk_of_ruin,
                ruin_penalty=ruin_penalty,
                adjustment_factor=adjustment_factor,
            )
        
        adjusted_kelly = kelly_fraction * adjustment_factor
        
        logger.info(
            "kelly_tail_adjusted",
            original_kelly=kelly_fraction,
            adjusted_kelly=adjusted_kelly,
            adjustment_factor=adjustment_factor,
            tail_index=tail_metrics.tail_index,
            is_fat_tailed=tail_metrics.is_fat_tailed,
            cvar_95=tail_metrics.cvar_95,
            risk_of_ruin=tail_metrics.risk_of_ruin,
        )
        
        return max(0.0, min(1.0, adjusted_kelly))
    
    def _estimate_tail_index(self, returns: np.ndarray) -> float:
        """Estimate tail index using Hill estimator.
        
        Tail index (alpha) characterizes tail heaviness:
        - alpha > 3: thin tails (normal-like)
        - 2 < alpha < 3: moderate tails
        - alpha < 2: fat tails (infinite variance)
        
        Args:
            returns: Return series.
        
        Returns:
            Tail index estimate.
        """
        if len(returns) < 10:
            return 2.0  # Conservative: assume fat tails
        
        # Sort returns (ascending, so negatives are first)
        sorted_returns = np.sort(returns)
        
        # Use top 10% of tail (most negative returns)
        tail_size = max(5, int(len(returns) * 0.1))
        tail_returns = sorted_returns[:tail_size]
        
        # Hill estimator requires positive values
        # For negative returns, use absolute value
        tail_abs = np.abs(tail_returns)
        
        if np.any(tail_abs <= 0):
            return 2.0  # Conservative estimate
        
        # Hill estimator: alpha = 1 / mean(log(x_i / x_min))
        x_min = np.min(tail_abs)
        if x_min <= 0:
            return 2.0
        
        log_ratios = np.log(tail_abs / x_min)
        if np.any(np.isinf(log_ratios)) or np.any(np.isnan(log_ratios)):
            return 2.0
        
        mean_log_ratio = np.mean(log_ratios)
        if mean_log_ratio <= 0:
            return 2.0
        
        tail_index = 1.0 / mean_log_ratio
        
        # Clamp to reasonable range
        return float(np.clip(tail_index, 1.0, 10.0))
    
    def _estimate_risk_of_ruin(
        self, returns: np.ndarray, kelly_fraction: float
    ) -> float:
        """Estimate risk of ruin (probability of bankroll going to zero).
        
        Uses simplified model: risk increases with Kelly fraction and
        negative tail returns.
        
        Args:
            returns: Return series.
            kelly_fraction: Kelly fraction.
        
        Returns:
            Estimated risk of ruin [0.0, 1.0].
        """
        if len(returns) == 0 or kelly_fraction <= 0:
            return 0.0
        
        # Simple heuristic: risk of ruin increases with:
        # 1. Kelly fraction (higher = more risk)
        # 2. Frequency of large losses
        # 3. Magnitude of losses
        
        # Count large losses (>50% loss)
        large_losses = np.sum(returns < -0.5)
        large_loss_rate = large_losses / len(returns)
        
        # Average loss magnitude
        negative_returns = returns[returns < 0]
        if len(negative_returns) > 0:
            avg_loss = float(np.mean(np.abs(negative_returns)))
        else:
            avg_loss = 0.0
        
        # Risk of ruin approximation
        # Higher Kelly fraction = higher risk
        # More/larger losses = higher risk
        risk = min(1.0, kelly_fraction * 0.5 + large_loss_rate * 0.3 + avg_loss * 0.2)
        
        return float(risk)
    
    def simulate_portfolio_returns(
        self,
        kelly_fractions: np.ndarray,
        expected_returns: np.ndarray,
        covariance_matrix: np.ndarray,
        num_simulations: int = 10000,
    ) -> np.ndarray:
        """Simulate portfolio returns for tail risk analysis.
        
        Args:
            kelly_fractions: Kelly fractions for each bet.
            expected_returns: Expected returns.
            covariance_matrix: Covariance matrix.
            num_simulations: Number of Monte Carlo simulations.
        
        Returns:
            Simulated portfolio returns.
        """
        n = len(kelly_fractions)
        
        if n == 0:
            return np.array([])
        
        # Generate multivariate normal returns
        # Note: This assumes normal distribution. For fat tails, use t-distribution.
        portfolio_returns = np.zeros(num_simulations)
        
        for i in range(num_simulations):
            # Sample returns from multivariate normal
            sampled_returns = np.random.multivariate_normal(
                expected_returns, covariance_matrix
            )
            
            # Portfolio return = sum of (fraction * return)
            portfolio_return = np.dot(kelly_fractions, sampled_returns)
            portfolio_returns[i] = portfolio_return
        
        return portfolio_returns
