"""
Portfolio variance calculation and enforcement for Kelly bet sizing.

Calculates total portfolio variance considering correlations and enforces
variance thresholds to prevent portfolio blow-ups from correlated bets.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix

logger = get_logger(__name__)


class PortfolioVarianceCalculator:
    """Calculate and enforce portfolio variance constraints.
    
    Portfolio variance = Σ_i Σ_j w_i w_j σ_i σ_j ρ_ij
    
    where:
    - w_i = position weight (fraction of bankroll)
    - σ_i = market volatility (std dev of returns)
    - ρ_ij = correlation between markets i and j
    """

    def __init__(self, config: KellyConfig):
        """Initialize calculator.
        
        Args:
            config: Kelly configuration.
        """
        self.config = config

    def calculate_portfolio_variance(
        self,
        positions: list[ActiveBet],
        correlations: CorrelationMatrix,
        variances: np.ndarray,
        bankroll: float = 1.0,
    ) -> float:
        """Calculate total portfolio variance.
        
        Uses modern portfolio theory to calculate portfolio variance
        from individual variances and pairwise correlations.
        
        Args:
            positions: List of active bets/positions.
            correlations: Correlation matrix.
            variances: Variance vector for each position.
            bankroll: Total bankroll (default 1.0 for fraction calculation).
        
        Returns:
            Portfolio variance (as fraction of bankroll squared).
        """
        if not positions or len(positions) == 0:
            return 0.0
        
        if len(positions) != len(variances):
            logger.error(
                "variance_length_mismatch",
                positions_count=len(positions),
                variances_count=len(variances),
            )
            return 0.0
        
        # Calculate position weights from current_fraction
        # current_fraction is the Kelly fraction [0, 1] for each position
        weights = np.array([float(bet.current_fraction) for bet in positions])
        
        if np.sum(weights) == 0:
            return 0.0
        
        # Calculate standard deviations from variances
        std_devs = np.sqrt(variances)
        
        # Get correlation matrix as numpy array
        corr_matrix = correlations.matrix
        
        # Ensure correlation matrix size matches
        if corr_matrix.shape[0] != len(positions):
            logger.warning(
                "correlation_matrix_size_mismatch",
                expected=len(positions),
                actual=corr_matrix.shape[0],
            )
            # Fall back to identity matrix (uncorrelated)
            corr_matrix = np.eye(len(positions))
        
        # Portfolio variance formula: w^T * Σ * w
        # where Σ is the covariance matrix
        # Σ_ij = σ_i * σ_j * ρ_ij
        portfolio_var = 0.0
        
        for i in range(len(positions)):
            for j in range(len(positions)):
                w_i = weights[i]
                w_j = weights[j]
                sigma_i = std_devs[i]
                sigma_j = std_devs[j]
                rho_ij = corr_matrix[i, j]
                
                portfolio_var += w_i * w_j * sigma_i * sigma_j * rho_ij
        
        logger.debug(
            "portfolio_variance_calculated",
            num_positions=len(positions),
            total_weight=float(np.sum(weights)),
            variance=portfolio_var,
        )
        
        return max(0.0, portfolio_var)  # Ensure non-negative

    def calculate_max_variance_threshold(
        self,
        kelly_fraction: Optional[float] = None,
    ) -> float:
        """Calculate maximum acceptable portfolio variance.
        
        Rule of thumb: Portfolio variance should not exceed (kelly_fraction)^2.
        This ensures we don't take on more risk than Kelly criterion allows.
        
        Args:
            kelly_fraction: Kelly fraction (uses config if None).
        
        Returns:
            Maximum variance threshold.
        """
        if kelly_fraction is None:
            kelly_fraction = self.config.base_fraction
        
        max_var = kelly_fraction ** 2
        
        # Can also use config setting directly
        if hasattr(self.config, 'max_portfolio_variance'):
            max_var = self.config.max_portfolio_variance
        
        return max_var

    def check_variance_constraint(
        self,
        portfolio_variance: float,
        max_variance: Optional[float] = None,
    ) -> tuple[bool, float]:
        """Check if portfolio variance is within acceptable limits.
        
        Args:
            portfolio_variance: Current portfolio variance.
            max_variance: Maximum allowed variance (uses config if None).
        
        Returns:
            Tuple of (within_limit, scale_factor_if_needed).
            - within_limit: True if variance is acceptable.
            - scale_factor: Factor to scale positions down if needed (< 1.0).
                          Returns 1.0 if no scaling needed.
        """
        if max_variance is None:
            max_variance = self.calculate_max_variance_threshold()
        
        if portfolio_variance <= max_variance:
            return True, 1.0
        
        # Calculate scale factor: sqrt(max_var / current_var)
        # This ensures scaled_variance = current_variance * scale^2 = max_variance
        scale_factor = math.sqrt(max_variance / portfolio_variance)
        
        logger.warning(
            "portfolio_variance_exceeded",
            current_variance=portfolio_variance,
            max_variance=max_variance,
            scale_factor=scale_factor,
        )
        
        return False, scale_factor

    def calculate_marginal_variance_impact(
        self,
        existing_positions: list[ActiveBet],
        new_bet: ActiveBet,
        correlations: CorrelationMatrix,
        variances: np.ndarray,
        bankroll: float = 1.0,  # Legacy parameter, kept for compatibility
    ) -> float:
        """Calculate how much adding a new bet would increase portfolio variance.
        
        Useful for checking variance before adding a position.
        
        Args:
            existing_positions: Current positions.
            new_bet: Proposed new bet.
            correlations: Correlation matrix (including new bet).
            variances: Variance vector (including new bet).
            bankroll: Legacy parameter (not used, positions use current_fraction).
        
        Returns:
            Change in portfolio variance from adding the new bet.
        """
        # Calculate current variance
        current_var = self.calculate_portfolio_variance(
            existing_positions, correlations, variances[:len(existing_positions)]
        )
        
        # Calculate variance with new bet
        all_positions = existing_positions + [new_bet]
        new_var = self.calculate_portfolio_variance(
            all_positions, correlations, variances
        )
        
        marginal_impact = new_var - current_var
        
        logger.debug(
            "marginal_variance_impact",
            current_variance=current_var,
            new_variance=new_var,
            marginal_impact=marginal_impact,
            new_bet_fraction=float(new_bet.current_fraction),
        )
        
        return marginal_impact

    def count_highly_correlated_positions(
        self,
        positions: list[ActiveBet],
        correlations: CorrelationMatrix,
        threshold: Optional[float] = None,
    ) -> dict[str, int]:
        """Count highly correlated position pairs.
        
        Args:
            positions: List of positions.
            correlations: Correlation matrix.
            threshold: Correlation threshold (uses config if None).
        
        Returns:
            Dictionary with:
            - 'total_pairs': Total highly correlated pairs
            - 'positions_involved': Number of positions involved
        """
        if threshold is None:
            threshold = self.config.high_correlation_threshold
        
        corr_matrix = correlations.matrix
        n = len(positions)
        
        high_corr_count = 0
        positions_with_high_corr = set()
        
        for i in range(n):
            for j in range(i + 1, n):
                if abs(corr_matrix[i, j]) >= threshold:
                    high_corr_count += 1
                    positions_with_high_corr.add(i)
                    positions_with_high_corr.add(j)
        
        result = {
            'total_pairs': high_corr_count,
            'positions_involved': len(positions_with_high_corr),
        }
        
        if high_corr_count > 0:
            logger.info(
                "high_correlation_detected",
                pairs=high_corr_count,
                positions_involved=len(positions_with_high_corr),
                threshold=threshold,
            )
        
        return result
