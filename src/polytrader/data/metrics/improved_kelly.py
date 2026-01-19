"""
Improved Kelly criterion for correlated bets.

"Kelly for single bet is naive. You have multiple correlated positions.
Use multibet Kelly or you'll overbet and get ruined." - Ed Thorp

Implements portfolio Kelly that accounts for correlations between bets.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
from scipy.optimize import minimize

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class ImprovedKellyCalculator:
    """Calculate optimal Kelly fractions for portfolio of correlated bets.
    
    Ed Thorp: "The sum of individual Kelly bets can exceed 100% of bankroll
    if bets are positively correlated. This will ruin you."
    """

    @staticmethod
    def calculate_single_bet_kelly(
        edge: float,
        odds: float
    ) -> float:
        """Calculate Kelly fraction for single bet.
        
        Kelly = (edge * (odds + 1) - 1) / odds
        or equivalently: Kelly = edge / odds
        
        Args:
            edge: Expected edge (win_prob - implied_prob).
            odds: Decimal odds (e.g., 2.0 for even money).
            
        Returns:
            Kelly fraction (0-1).
        """
        if edge <= 0 or odds <= 0:
            return 0.0
        
        kelly = edge / odds
        
        # Cap at 1.0 (100% of bankroll)
        kelly = min(1.0, max(0.0, kelly))
        
        return kelly

    @staticmethod
    def calculate_multibet_kelly(
        edges: list[float],
        odds: list[float],
        correlation_matrix: Optional[np.ndarray] = None
    ) -> list[float]:
        """Calculate optimal Kelly fractions for multiple correlated bets.
        
        For correlated bets, optimal Kelly is MUCH smaller than sum of
        individual Kellys.
        
        Uses mean-variance optimization with Kelly objective.
        
        Args:
            edges: List of edges for each bet.
            odds: List of odds for each bet.
            correlation_matrix: Correlation matrix (n x n). If None, assumes independent.
            
        Returns:
            List of optimal Kelly fractions.
        """
        n = len(edges)
        
        if n == 0:
            return []
        
        if len(edges) != len(odds):
            logger.error("edges_odds_mismatch", n_edges=len(edges), n_odds=len(odds))
            return [0.0] * n
        
        # If no correlation matrix provided, assume independence
        if correlation_matrix is None:
            correlation_matrix = np.eye(n)
        
        # Validate correlation matrix
        if correlation_matrix.shape != (n, n):
            logger.error("invalid_correlation_matrix", shape=correlation_matrix.shape, expected=(n, n))
            return [0.0] * n
        
        # Convert to numpy arrays
        edges_arr = np.array(edges)
        odds_arr = np.array(odds)
        
        # Covariance matrix from correlation and odds
        # Variance of each bet ≈ odds^2 (simplified)
        std_devs = odds_arr
        cov_matrix = np.outer(std_devs, std_devs) * correlation_matrix
        
        try:
            # Solve for optimal Kelly using quadratic programming
            # Maximize: f'x - 0.5 * x'Cx
            # where f = edges, C = covariance matrix, x = Kelly fractions
            
            # Use scipy minimize (negative for maximization)
            def objective(x):
                return -(np.dot(edges_arr, x) - 0.5 * np.dot(x, np.dot(cov_matrix, x)))
            
            # Constraints: each fraction between 0 and 1, sum < 1
            bounds = [(0, 1) for _ in range(n)]
            constraints = {'type': 'ineq', 'fun': lambda x: 1.0 - np.sum(x)}
            
            # Initial guess: individual Kellys scaled down
            x0 = np.array([min(0.1, e / o) for e, o in zip(edges, odds)])
            
            # Optimize
            result = minimize(objective, x0, method='SLSQP', bounds=bounds, constraints=constraints)
            
            if result.success:
                kelly_fractions = result.x.tolist()
            else:
                logger.warning("multibet_kelly_optimization_failed", message=result.message)
                # Fallback: individual Kellys scaled by correlation
                avg_correlation = np.mean(np.abs(correlation_matrix - np.eye(n)))
                scale_factor = 1.0 / (1.0 + avg_correlation)
                kelly_fractions = [
                    min(1.0, e / o * scale_factor) for e, o in zip(edges, odds)
                ]
            
            logger.info(
                "multibet_kelly_calculated",
                n_bets=n,
                total_allocation=sum(kelly_fractions),
                avg_correlation=np.mean(correlation_matrix[np.triu_indices(n, k=1)])
            )
            
            return kelly_fractions
            
        except Exception as e:
            logger.error("multibet_kelly_error", error=str(e))
            # Fallback: conservative individual Kellys
            return [max(0.0, e / o * 0.5) for e, o in zip(edges, odds)]

    @staticmethod
    def calculate_fractional_kelly(
        kelly: float,
        safety_factor: float = 0.25
    ) -> float:
        """Apply fractional Kelly for safety.
        
        Fractional Kelly = Kelly * safety_factor
        
        Recommended safety factors:
        - 1.0: Full Kelly (aggressive, Taleb would never recommend)
        - 0.5: Half Kelly (aggressive but safer)
        - 0.25: Quarter Kelly (Taleb's recommendation)
        - 0.10: Very conservative
        
        Args:
            kelly: Full Kelly fraction.
            safety_factor: Fraction of Kelly to use (default 0.25).
            
        Returns:
            Fractional Kelly.
        """
        fractional = kelly * safety_factor
        
        logger.debug(
            "fractional_kelly_calculated",
            full_kelly=kelly,
            fractional_kelly=fractional,
            safety_factor=safety_factor
        )
        
        return fractional

    @staticmethod
    def calculate_kelly_with_estimation_error(
        kelly: float,
        edge_uncertainty: float
    ) -> float:
        """Reduce Kelly for estimation uncertainty.
        
        If you're not certain about your edge estimate, reduce Kelly.
        
        Adjusted Kelly = Kelly * (1 - uncertainty)
        
        Args:
            kelly: Estimated Kelly fraction.
            edge_uncertainty: Uncertainty in edge estimate (0-1).
                             0 = perfectly certain, 1 = completely uncertain.
            
        Returns:
            Uncertainty-adjusted Kelly.
        """
        if edge_uncertainty < 0 or edge_uncertainty > 1:
            logger.warning("invalid_uncertainty", uncertainty=edge_uncertainty)
            edge_uncertainty = min(1.0, max(0.0, edge_uncertainty))
        
        adjusted_kelly = kelly * (1.0 - edge_uncertainty)
        
        logger.debug(
            "kelly_adjusted_for_uncertainty",
            original_kelly=kelly,
            adjusted_kelly=adjusted_kelly,
            uncertainty=edge_uncertainty
        )
        
        return adjusted_kelly

    @staticmethod
    def calculate_correlation_adjusted_kelly(
        individual_kellys: list[float],
        correlation_matrix: np.ndarray
    ) -> list[float]:
        """Adjust individual Kellys for portfolio correlation.
        
        Simple heuristic: reduce each Kelly by correlation factor.
        
        Args:
            individual_kellys: List of individual Kelly fractions.
            correlation_matrix: Correlation matrix between bets.
            
        Returns:
            Correlation-adjusted Kelly fractions.
        """
        n = len(individual_kellys)
        
        if correlation_matrix.shape != (n, n):
            logger.error("correlation_matrix_size_mismatch")
            return individual_kellys
        
        # Average absolute correlation (excluding diagonal)
        if n > 1:
            avg_correlation = np.mean(np.abs(correlation_matrix[np.triu_indices(n, k=1)]))
        else:
            avg_correlation = 0.0
        
        # Reduction factor based on correlation
        # High correlation = more reduction
        reduction_factor = 1.0 / (1.0 + avg_correlation)
        
        adjusted_kellys = [k * reduction_factor for k in individual_kellys]
        
        logger.info(
            "correlation_adjusted_kellys",
            n_bets=n,
            avg_correlation=avg_correlation,
            reduction_factor=reduction_factor,
            sum_before=sum(individual_kellys),
            sum_after=sum(adjusted_kellys)
        )
        
        return adjusted_kellys

    @staticmethod
    def calculate_practical_kelly(
        edge: float,
        odds: float,
        edge_uncertainty: float = 0.2,
        correlation: float = 0.3,
        safety_factor: float = 0.25
    ) -> float:
        """Calculate practical Kelly for real-world trading.
        
        Applies all safety adjustments:
        1. Start with single-bet Kelly
        2. Adjust for estimation uncertainty
        3. Adjust for correlation with other bets
        4. Apply fractional Kelly (0.25x)
        
        This is what you should actually use in production.
        
        Args:
            edge: Expected edge.
            odds: Decimal odds.
            edge_uncertainty: Uncertainty in edge estimate (default 0.2 = 20%).
            correlation: Average correlation with other bets (default 0.3).
            safety_factor: Fractional Kelly multiplier (default 0.25).
            
        Returns:
            Practical Kelly fraction for real-world use.
        """
        # Step 1: Calculate base Kelly
        kelly = ImprovedKellyCalculator.calculate_single_bet_kelly(edge, odds)
        
        # Step 2: Adjust for estimation uncertainty
        kelly = ImprovedKellyCalculator.calculate_kelly_with_estimation_error(
            kelly, edge_uncertainty
        )
        
        # Step 3: Adjust for correlation
        correlation_factor = 1.0 / (1.0 + correlation)
        kelly *= correlation_factor
        
        # Step 4: Apply fractional Kelly
        practical_kelly = ImprovedKellyCalculator.calculate_fractional_kelly(
            kelly, safety_factor
        )
        
        logger.info(
            "practical_kelly_calculated",
            base_kelly=edge / odds if odds > 0 else 0,
            practical_kelly=practical_kelly,
            adjustments=f"uncertainty={edge_uncertainty}, correlation={correlation}, safety={safety_factor}"
        )
        
        return practical_kelly

    @staticmethod
    def calculate_all_kelly_variants(
        edge: float,
        odds: float,
        edge_uncertainty: float = 0.2,
        correlation: float = 0.3
    ) -> dict:
        """Calculate all Kelly variants for comparison.
        
        Shows how different adjustments affect Kelly sizing.
        
        Args:
            edge: Expected edge.
            odds: Decimal odds.
            edge_uncertainty: Uncertainty in edge estimate.
            correlation: Average correlation with portfolio.
            
        Returns:
            Dictionary with all Kelly variants.
        """
        kellys = {}
        
        # Full Kelly (naive)
        kellys['full_kelly'] = ImprovedKellyCalculator.calculate_single_bet_kelly(edge, odds)
        
        # Half Kelly
        kellys['half_kelly'] = kellys['full_kelly'] * 0.5
        
        # Quarter Kelly (Taleb recommendation)
        kellys['quarter_kelly'] = kellys['full_kelly'] * 0.25
        
        # Uncertainty-adjusted Kelly
        kellys['uncertainty_adjusted_kelly'] = ImprovedKellyCalculator.calculate_kelly_with_estimation_error(
            kellys['full_kelly'], edge_uncertainty
        )
        
        # Correlation-adjusted Kelly
        kellys['correlation_adjusted_kelly'] = kellys['full_kelly'] / (1.0 + correlation)
        
        # Practical Kelly (all adjustments)
        kellys['practical_kelly'] = ImprovedKellyCalculator.calculate_practical_kelly(
            edge, odds, edge_uncertainty, correlation, safety_factor=0.25
        )
        
        # Recommendations
        kellys['recommended'] = kellys['practical_kelly']
        kellys['conservative'] = kellys['practical_kelly'] * 0.5
        kellys['aggressive'] = min(kellys['half_kelly'], 0.50)  # Never exceed 50%
        
        # Summary
        kellys['reduction_from_full'] = 1.0 - (kellys['practical_kelly'] / kellys['full_kelly']) if kellys['full_kelly'] > 0 else 0
        
        logger.info(
            "kelly_variants_calculated",
            full=kellys['full_kelly'],
            practical=kellys['practical_kelly'],
            reduction_pct=kellys['reduction_from_full'] * 100
        )
        
        return kellys
