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
    
    PROFESSIONAL ENHANCEMENT: Arbitrage-aware optimization with correlation clustering.
    
    Key insight: Statistical arbitrage opportunities cluster in time and are often
    correlated (same underlying cause). Ignoring this correlation leads to over-betting.
    
    Example:
        - 5 crypto markets all show 2% arbitrage (same fed announcement)
        - All crypto markets are 0.7 correlated
        - Single-bet Kelly: 5x @ 10% = 50% of capital
        - Portfolio Kelly: 25% of capital (50% reduction for safety)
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
        
        PROFESSIONAL ENHANCEMENT: Correlation-adjusted sizing for arbitrage.
        
        When multiple arbitrage opportunities exist simultaneously (common during
        market events), they're often correlated. This correlation must be accounted
        for in position sizing to avoid excessive risk.
        
        Formula:
            f* = (C^-1 * μ) / (1 + λ)
            where:
                C = covariance matrix (correlation × variance)
                μ = edge vector
                λ = risk aversion parameter
        
        Args:
            active_bets: List of active bets.
            correlation_matrix: Correlation matrix.
            variances: Variance vector for each bet.
        
        Returns:
            Optimal Kelly fractions (one per bet), correlation-adjusted.
        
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
    
    def optimize_arbitrage_portfolio(
        self,
        arbitrage_opportunities: list[dict],
        correlation_matrix: Optional[CorrelationMatrix] = None,
        account_equity: Decimal = Decimal("10000"),
    ) -> dict[str, Decimal]:
        """
        Optimize portfolio sizing for correlated arbitrage opportunities.
        
        PROFESSIONAL ENHANCEMENT: Arbitrage-specific optimization.
        
        Key insight: Statistical arbitrage opportunities cluster in time (same event causes
        multiple mispricings) and are often correlated. Ignoring this correlation leads to
        over-betting and excessive risk.
        
        Example scenario:
        - Fed announces rate hike
        - 5 crypto markets show 2% statistical arbitrage
        - All crypto markets are 0.7 correlated
        - Naive approach: 5x @ 10% each = 50% of capital
        - Correlation-adjusted: 25% total (50% reduction for safety)
        
        Formula:
            f* = (C^-1 * μ) / (1 + λ)
            where:
                C = correlation matrix
                μ = edge vector
                λ = risk aversion parameter (default 1.0)
        
        Args:
            arbitrage_opportunities: List of arbitrage opportunity dicts with:
                - market_id: Market identifier
                - edge: Expected edge (e.g., 0.02 for 2%)
                - volatility: Expected volatility (optional)
                - arbitrage_type: Type of arbitrage
            correlation_matrix: Correlation matrix (optional, will estimate if None).
            account_equity: Total account equity.
        
        Returns:
            Dictionary mapping market_id to optimal position size (as Decimal).
        """
        if not arbitrage_opportunities:
            return {}
        
        n = len(arbitrage_opportunities)
        market_ids = [opp["market_id"] for opp in arbitrage_opportunities]
        edges = np.array([float(opp.get("edge", 0.02)) for opp in arbitrage_opportunities])
        
        # Estimate volatilities if not provided
        volatilities = np.array([
            float(opp.get("volatility", 0.05))  # Default 5% volatility
            for opp in arbitrage_opportunities
        ])
        
        # Build correlation matrix if not provided
        if correlation_matrix is None:
            # Estimate correlation from arbitrage types
            correlation_matrix_array = self._estimate_arbitrage_correlations(
                arbitrage_opportunities
            )
        else:
            correlation_matrix_array = correlation_matrix.matrix
        
        # Build covariance matrix
        # Cov(i,j) = Corr(i,j) * Vol(i) * Vol(j)
        cov_matrix = np.zeros((n, n))
        for i in range(n):
            for j in range(n):
                cov_matrix[i, j] = (
                    correlation_matrix_array[i, j] * volatilities[i] * volatilities[j]
                )
        
        # Portfolio optimization with correlation adjustment
        try:
            # Solve: f* = C^-1 * μ
            # Add small regularization for numerical stability
            regularization = np.eye(n) * 0.001
            cov_matrix_reg = cov_matrix + regularization
            
            # Invert covariance matrix
            cov_inv = np.linalg.inv(cov_matrix_reg)
            
            # Optimal fractions (before scaling)
            optimal_fractions_raw = np.dot(cov_inv, edges)
            
            # Apply Kelly fraction (half Kelly for safety)
            kelly_fraction = 0.5
            optimal_fractions = optimal_fractions_raw * kelly_fraction
            
            # Enforce constraints
            # 1. Non-negative
            optimal_fractions = np.maximum(optimal_fractions, 0.0)
            
            # 2. Per-bet maximum
            max_per_bet = float(self.config.max_bet_fraction)
            optimal_fractions = np.minimum(optimal_fractions, max_per_bet)
            
            # 3. Total exposure maximum
            total_exposure = np.sum(optimal_fractions)
            if total_exposure > self.config.max_total_exposure:
                scale_factor = self.config.max_total_exposure / total_exposure
                optimal_fractions = optimal_fractions * scale_factor
            
        except np.linalg.LinAlgError:
            # Fallback: simplified sizing without correlation
            logger.warning(
                "correlation_matrix_inversion_failed",
                message="Falling back to simplified sizing",
            )
            # Simple Kelly: f = edge / variance
            variances = volatilities ** 2
            optimal_fractions = edges / (variances * 2.0)  # Half Kelly
            optimal_fractions = np.minimum(optimal_fractions, max_per_bet)
        
        # Convert to position sizes
        position_sizes = {}
        total_fraction_used = 0.0
        
        for i, market_id in enumerate(market_ids):
            fraction = optimal_fractions[i]
            position_size = Decimal(str(fraction)) * account_equity
            position_sizes[market_id] = position_size
            total_fraction_used += fraction
        
        logger.info(
            "arbitrage_portfolio_optimized",
            num_opportunities=n,
            total_edge=float(np.sum(edges)),
            avg_correlation=float(np.mean(correlation_matrix_array[np.triu_indices(n, k=1)])) if n > 1 else 0.0,
            total_fraction_used=total_fraction_used,
            largest_position_pct=float(np.max(optimal_fractions)) if len(optimal_fractions) > 0 else 0.0,
        )
        
        return position_sizes
    
    def _estimate_arbitrage_correlations(
        self,
        arbitrage_opportunities: list[dict],
    ) -> np.ndarray:
        """
        Estimate correlation matrix from arbitrage opportunity characteristics.
        
        Heuristics:
        - Same arbitrage type → higher correlation
        - Same category → higher correlation
        - Same time window → higher correlation
        
        Args:
            arbitrage_opportunities: List of arbitrage opportunities.
        
        Returns:
            Estimated correlation matrix (n x n).
        """
        n = len(arbitrage_opportunities)
        corr_matrix = np.eye(n)  # Start with identity (1.0 on diagonal)
        
        for i in range(n):
            for j in range(i+1, n):
                opp_i = arbitrage_opportunities[i]
                opp_j = arbitrage_opportunities[j]
                
                # Base correlation
                correlation = 0.3  # Default moderate correlation
                
                # Same arbitrage type → higher correlation
                if opp_i.get("arbitrage_type") == opp_j.get("arbitrage_type"):
                    correlation += 0.2
                
                # Same category → higher correlation
                if opp_i.get("category") == opp_j.get("category"):
                    correlation += 0.15
                
                # Statistical arbitrage often clusters (same market event)
                if opp_i.get("arbitrage_type") == "statistical":
                    correlation += 0.15
                
                # Cap correlation at 0.9 (never assume perfect correlation)
                correlation = min(0.9, correlation)
                
                # Symmetric
                corr_matrix[i, j] = correlation
                corr_matrix[j, i] = correlation
        
        return corr_matrix