"""
Portfolio Kelly optimizer.

Solves for optimal Kelly fractions across all active bets simultaneously
using numerical optimization.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.core.exceptions import OptimizationError
from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix

logger = get_logger(__name__)

# Try to import scipy, fall back to simple optimization if not available
try:
    from scipy.optimize import minimize
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False
    logger.warning("scipy not available, using simplified optimization")


class PortfolioKellyOptimizer:
    """Optimize Kelly fractions across portfolio of bets.
    
    Solves the portfolio Kelly optimization problem:
    Maximize: E[log(1 + Σ f_i * R_i)]
    Subject to constraints on fractions.
    """

    def __init__(self, config: KellyConfig):
        """Initialize optimizer.
        
        Args:
            config: Kelly configuration.
        """
        self.config = config

    def optimize(
        self,
        active_bets: list[ActiveBet],
        correlation_matrix: CorrelationMatrix,
        variances: np.ndarray,
    ) -> np.ndarray:
        """Optimize Kelly fractions for portfolio.
        
        Args:
            active_bets: List of active bets.
            correlation_matrix: Correlation matrix.
            variances: Variance vector for each bet.
        
        Returns:
            Optimal Kelly fractions (one per bet).
        
        Raises:
            OptimizationError: If optimization fails.
        """
        if not active_bets:
            return np.array([])
        
        if len(variances) != len(active_bets):
            raise OptimizationError(
                f"Variance vector length ({len(variances)}) does not match "
                f"number of bets ({len(active_bets)})"
            )
        
        if len(correlation_matrix.bet_ids) != len(active_bets):
            raise OptimizationError(
                f"Correlation matrix size ({len(correlation_matrix.bet_ids)}) "
                f"does not match number of bets ({len(active_bets)})"
            )
        
        n = len(active_bets)
        
        # Calculate expected returns for each bet
        expected_returns = np.array([self._calculate_expected_return(bet) for bet in active_bets])
        
        # Calculate covariance matrix
        covariance_matrix = correlation_matrix.to_covariance(variances)
        
        # Use scipy if available, otherwise use simplified method
        if SCIPY_AVAILABLE and n > 1:
            return self._optimize_scipy(
                expected_returns, covariance_matrix, active_bets
            )
        else:
            return self._optimize_simplified(active_bets, expected_returns)

    def _calculate_expected_return(self, bet: ActiveBet) -> float:
        """Calculate expected return for a bet, adjusted for transaction costs.
        
        For binary bets:
        - If win: return = (1/entry_price - 1) = (1-price)/price
        - If lose: return = -1
        
        With transaction costs, both outcomes are reduced by fee rate.
        
        Expected return = p * (win_return - fee) + (1-p) * (loss_return - fee)
        = p * win_return + (1-p) * loss_return - fee
        
        Args:
            bet: Active bet.
        
        Returns:
            Expected return after transaction costs.
        """
        price = float(bet.entry_price)
        prob = bet.calibrated_probability
        fee_rate = self.config.transaction_cost_rate
        
        if price <= 0:
            return 0.0
        
        win_return = (1.0 - price) / price
        loss_return = -1.0
        
        # Expected return before fees
        expected_before_fees = prob * win_return + (1 - prob) * loss_return
        
        # Subtract transaction cost (applies to both outcomes)
        expected_after_fees = expected_before_fees - fee_rate
        
        return expected_after_fees

    def _optimize_scipy(
        self,
        expected_returns: np.ndarray,
        covariance_matrix: np.ndarray,
        active_bets: list[ActiveBet],
    ) -> np.ndarray:
        """Optimize using scipy.optimize.
        
        Args:
            expected_returns: Expected return vector.
            covariance_matrix: Covariance matrix.
            active_bets: Active bets.
        
        Returns:
            Optimal fractions.
        """
        n = len(active_bets)
        
        # Objective: maximize E[log(1 + Σ f_i * R_i)]
        # For small fractions, this approximates: Σ f_i * E[R_i] - 0.5 * Σ f_i * f_j * Cov(R_i, R_j)
        def objective(fractions: np.ndarray) -> float:
            """Negative log utility (we minimize negative)."""
            # Expected log return approximation
            expected_log_return = np.dot(fractions, expected_returns)
            
            # Risk penalty (variance of portfolio)
            risk_penalty = 0.5 * np.dot(fractions, np.dot(covariance_matrix, fractions))
            
            # Return negative (we minimize)
            return -(expected_log_return - risk_penalty)
        
        # Constraints
        constraints = []
        
        # Bounds: 0 <= f_i <= max_bet_fraction
        bounds = [(0.0, self.config.max_bet_fraction) for _ in range(n)]
        
        # Constraint: sum of fractions <= max_total_exposure
        def total_exposure_constraint(fractions: np.ndarray) -> float:
            return self.config.max_total_exposure - np.sum(fractions)
        
        constraints.append({"type": "ineq", "fun": total_exposure_constraint})
        
        # Initial guess: equal fractions up to max
        initial = np.ones(n) * min(
            self.config.max_total_exposure / n, self.config.max_bet_fraction
        )
        
        try:
            result = minimize(
                objective,
                initial,
                method="SLSQP",
                bounds=bounds,
                constraints=constraints,
                options={"maxiter": 1000, "ftol": 1e-6},
            )
            
            if result.success:
                optimal = result.x
                # Ensure non-negative and within bounds
                optimal = np.clip(optimal, 0.0, self.config.max_bet_fraction)
                
                logger.debug(
                    "portfolio_optimized",
                    method="scipy",
                    total_fraction=float(np.sum(optimal)),
                    max_fraction=float(np.max(optimal)),
                )
                
                return optimal
            else:
                logger.warning(
                    "optimization_failed",
                    message=result.message,
                    falling_back_to_simplified=True,
                )
                return self._optimize_simplified(active_bets, expected_returns)
        
        except Exception as e:
            logger.error(
                "optimization_error",
                error=str(e),
                falling_back_to_simplified=True,
            )
            return self._optimize_simplified(active_bets, expected_returns)

    def _optimize_simplified(
        self, active_bets: list[ActiveBet], expected_returns: np.ndarray
    ) -> np.ndarray:
        """Simplified optimization without scipy.
        
        Uses greedy allocation based on edge (expected return).
        
        Args:
            active_bets: Active bets.
            expected_returns: Expected return vector.
        
        Returns:
            Optimal fractions.
        """
        n = len(active_bets)
        fractions = np.zeros(n)
        
        # Calculate edges (expected returns)
        edges = expected_returns.copy()
        
        # Filter out negative edges
        positive_edges = edges > self.config.min_edge_threshold
        
        if not np.any(positive_edges):
            # No positive edges
            return fractions
        
        # Sort by edge (descending)
        sorted_indices = np.argsort(edges)[::-1]
        
        # Allocate greedily
        remaining_exposure = self.config.max_total_exposure
        
        for idx in sorted_indices:
            if not positive_edges[idx]:
                continue
            
            # Calculate Kelly fraction for this bet (fee-adjusted)
            bet = active_bets[idx]
            kelly_frac = bet.calculate_kelly_fraction(
                transaction_cost_rate=self.config.transaction_cost_rate
            )
            
            # Cap by per-bet max and remaining exposure
            allocation = min(
                kelly_frac,
                self.config.max_bet_fraction,
                remaining_exposure,
            )
            
            if allocation > 0:
                fractions[idx] = allocation
                remaining_exposure -= allocation
        
        logger.debug(
            "portfolio_optimized",
            method="simplified",
            total_fraction=float(np.sum(fractions)),
            bets_allocated=int(np.sum(fractions > 0)),
        )
        
        return fractions
