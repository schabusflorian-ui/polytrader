"""
Hierarchical Risk Parity (HRP) engine.

Based on:
"Building Diversified Portfolios that Outperform Out-of-Sample"
by Marcos López de Prado (2016)

HRP constructs portfolios by:
1. Clustering assets by correlation (hierarchical clustering)
2. Building a dendrogram showing relationships
3. Allocating risk equally across tree branches (not across assets)
4. Using recursive bisection for top-down allocation
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from polytrader.core.exceptions import OptimizationError
from polytrader.core.logging import get_logger
from polytrader.portfolio.models import PortfolioConstraints

logger = get_logger(__name__)

# Try to import scipy for hierarchical clustering
try:
    from scipy.cluster.hierarchy import dendrogram, linkage
    from scipy.spatial.distance import squareform
    
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False
    logger.warning("scipy not available, HRP will use fallback equal-weight allocation")


class HRPEngine:
    """
    Hierarchical Risk Parity portfolio optimizer.
    
    Uses hierarchical clustering to group correlated assets and allocates
    risk equally across clusters using recursive bisection.
    """
    
    def __init__(self):
        """Initialize HRP engine."""
        if not SCIPY_AVAILABLE:
            logger.warning(
                "hrp_scipy_unavailable",
                message="scipy not installed, will use equal-weight fallback",
            )
    
    def calculate_weights(
        self,
        expected_returns: np.ndarray,
        covariance_matrix: np.ndarray,
        constraints: Optional[PortfolioConstraints] = None,
    ) -> np.ndarray:
        """
        Calculate HRP portfolio weights.
        
        Args:
            expected_returns: Expected return for each asset (not used in pure HRP,
                but kept for API compatibility).
            covariance_matrix: Covariance matrix (n_assets x n_assets).
            constraints: Optional constraints (min/max weights).
        
        Returns:
            weights: Portfolio weights (sums to 1.0).
        
        Raises:
            OptimizationError: If optimization fails.
        """
        n_assets = covariance_matrix.shape[0]
        
        if n_assets == 0:
            return np.array([])
        
        if n_assets == 1:
            # Single asset: 100% weight
            return np.array([1.0])
        
        # Validate covariance matrix
        if covariance_matrix.shape != (n_assets, n_assets):
            raise OptimizationError(
                f"Covariance matrix shape {covariance_matrix.shape} does not match "
                f"number of assets {n_assets}"
            )
        
        # Check if scipy is available
        if not SCIPY_AVAILABLE:
            logger.warning(
                "hrp_fallback",
                message="Using equal-weight allocation (scipy unavailable)",
                n_assets=n_assets,
            )
            return self._equal_weight_fallback(n_assets)
        
        try:
            # Step 1: Compute correlation matrix from covariance
            correlation_matrix = self._cov_to_corr(covariance_matrix)
            
            # Step 2: Compute distance matrix (1 - correlation)
            distance_matrix = np.sqrt(0.5 * (1 - correlation_matrix))
            
            # Ensure distance matrix is valid
            distance_matrix = np.nan_to_num(distance_matrix, nan=1.0, posinf=1.0, neginf=0.0)
            distance_matrix = np.clip(distance_matrix, 0.0, 1.0)
            
            # Step 3: Hierarchical clustering
            # Use 'single' linkage (minimum distance between clusters)
            linkage_matrix = linkage(
                squareform(distance_matrix),
                method='single',
            )
            
            # Step 4: Get sorted asset order (quasi-diagonalization)
            sorted_indices = self._get_quasi_diag_order(linkage_matrix)
            
            # Step 5: Recursive bisection to get weights
            weights = self._recursive_bisection(
                covariance_matrix,
                sorted_indices,
            )
            
            # Step 6: Apply constraints if provided
            if constraints:
                weights = self._apply_constraints(weights, constraints)
            
            # Normalize to ensure sum to 1.0
            weights_sum = np.sum(weights)
            if weights_sum > 0:
                weights = weights / weights_sum
            else:
                # All weights are zero, fall back to equal weight
                weights = self._equal_weight_fallback(n_assets)
            
            logger.debug(
                "hrp_weights_calculated",
                n_assets=n_assets,
                total_weight=float(np.sum(weights)),
                max_weight=float(np.max(weights)),
                min_weight=float(np.min(weights)),
            )
            
            return weights
        
        except Exception as e:
            logger.error(
                "hrp_calculation_error",
                error=str(e),
                n_assets=n_assets,
                falling_back_to_equal_weight=True,
            )
            return self._equal_weight_fallback(n_assets)
    
    def _cov_to_corr(self, cov_matrix: np.ndarray) -> np.ndarray:
        """Convert covariance matrix to correlation matrix.
        
        Args:
            cov_matrix: Covariance matrix.
        
        Returns:
            Correlation matrix.
        """
        std_devs = np.sqrt(np.diag(cov_matrix))
        
        # Handle zero standard deviations
        std_devs = np.where(std_devs == 0, 1.0, std_devs)
        
        corr_matrix = cov_matrix / np.outer(std_devs, std_devs)
        
        # Ensure valid correlation matrix ([-1, 1] range)
        corr_matrix = np.clip(corr_matrix, -1.0, 1.0)
        
        return corr_matrix
    
    def _get_quasi_diag_order(self, linkage_matrix: np.ndarray) -> list[int]:
        """
        Get asset ordering from hierarchical clustering.
        
        This orders assets so that similar assets are adjacent (quasi-diagonalization).
        
        Args:
            linkage_matrix: Linkage matrix from hierarchical clustering.
        
        Returns:
            List of asset indices in quasi-diagonal order.
        """
        dendro = dendrogram(linkage_matrix, no_plot=True)
        return dendro['leaves']
    
    def _recursive_bisection(
        self,
        cov_matrix: np.ndarray,
        sorted_indices: list[int],
    ) -> np.ndarray:
        """
        Recursively allocate weights using risk parity.
        
        Algorithm:
        1. Split assets into two clusters
        2. Allocate between clusters inversely proportional to cluster variance
        3. Recursively allocate within each cluster
        
        Args:
            cov_matrix: Covariance matrix.
            sorted_indices: Asset indices in quasi-diagonal order.
        
        Returns:
            Weight vector (n_assets).
        """
        n_assets = len(sorted_indices)
        weights = np.ones(n_assets)
        
        # Recursive helper updates weights in place
        self._recursive_bisection_helper(
            cov_matrix,
            sorted_indices,
            weights,
        )
        
        # Normalize to sum to 1
        weights_sum = np.sum(weights)
        if weights_sum > 0:
            weights = weights / weights_sum
        
        return weights
    
    def _recursive_bisection_helper(
        self,
        cov_matrix: np.ndarray,
        indices: list[int],
        weights: np.ndarray,
    ):
        """Recursive helper for bisection.
        
        Updates weights in place by recursively splitting clusters.
        
        Args:
            cov_matrix: Covariance matrix.
            indices: Asset indices for current cluster.
            weights: Weight vector (updated in place).
        """
        if len(indices) == 1:
            # Base case: single asset, weight already set
            return
        
        # Split into two halves
        mid = len(indices) // 2
        left_indices = indices[:mid]
        right_indices = indices[mid:]
        
        # Calculate variance of each cluster
        left_var = self._cluster_variance(cov_matrix, left_indices)
        right_var = self._cluster_variance(cov_matrix, right_indices)
        
        # Allocate inversely proportional to variance (risk parity)
        # Higher variance cluster gets lower weight
        total_var = left_var + right_var
        
        if total_var > 0:
            # Weight inversely proportional to variance
            left_weight = 1.0 - (left_var / total_var)
            right_weight = 1.0 - (right_var / total_var)
            
            # Normalize
            total = left_weight + right_weight
            if total > 0:
                left_weight /= total
                right_weight /= total
            else:
                # Equal split if both weights are zero
                left_weight = 0.5
                right_weight = 0.5
        else:
            # Equal split if total variance is zero
            left_weight = 0.5
            right_weight = 0.5
        
        # Apply weights to clusters
        for idx in left_indices:
            weights[idx] *= left_weight
        for idx in right_indices:
            weights[idx] *= right_weight
        
        # Recurse on each cluster
        self._recursive_bisection_helper(cov_matrix, left_indices, weights)
        self._recursive_bisection_helper(cov_matrix, right_indices, weights)
    
    def _cluster_variance(
        self,
        cov_matrix: np.ndarray,
        indices: list[int],
    ) -> float:
        """
        Calculate variance of a cluster (equal-weighted).
        
        Args:
            cov_matrix: Covariance matrix.
            indices: Asset indices in cluster.
        
        Returns:
            Cluster variance.
        """
        if len(indices) == 1:
            # Single asset variance
            idx = indices[0]
            return float(cov_matrix[idx, idx])
        
        # Equal-weighted portfolio of assets in cluster
        n = len(indices)
        cluster_cov = cov_matrix[np.ix_(indices, indices)]
        
        # Variance of equal-weighted portfolio = (1/n^2) * sum(all covariances)
        cluster_var = np.sum(cluster_cov) / (n ** 2)
        
        return max(0.0, float(cluster_var))
    
    def _apply_constraints(
        self,
        weights: np.ndarray,
        constraints: PortfolioConstraints,
    ) -> np.ndarray:
        """
        Apply min/max weight constraints.
        
        Note: This is a simple heuristic (clip and renormalize), not guaranteed optimal.
        For strict optimization with constraints, use quadratic programming.
        
        Args:
            weights: Original weights.
            constraints: Portfolio constraints.
        
        Returns:
            Adjusted weights.
        """
        adjusted_weights = weights.copy()
        
        # Apply max weight constraint
        if constraints.max_weight is not None:
            adjusted_weights = np.minimum(adjusted_weights, constraints.max_weight)
        
        # Apply min weight constraint (set small weights to zero)
        if constraints.min_weight is not None:
            # Set weights below minimum to zero
            adjusted_weights = np.where(
                adjusted_weights < constraints.min_weight,
                0.0,
                adjusted_weights,
            )
        
        # Renormalize
        weights_sum = np.sum(adjusted_weights)
        if weights_sum > 0:
            adjusted_weights = adjusted_weights / weights_sum
        else:
            # All weights were below minimum, distribute equally above minimum
            if constraints.min_weight and constraints.min_weight > 0:
                n_assets = len(weights)
                max_positions = int(1.0 / constraints.min_weight)
                if n_assets <= max_positions:
                    adjusted_weights = np.ones(n_assets) / n_assets
                else:
                    # Too many assets for minimum constraint, select top N
                    top_n = max_positions
                    top_indices = np.argsort(weights)[-top_n:]
                    adjusted_weights = np.zeros(len(weights))
                    adjusted_weights[top_indices] = 1.0 / top_n
        
        return adjusted_weights
    
    def _equal_weight_fallback(self, n_assets: int) -> np.ndarray:
        """Fallback to equal-weight allocation.
        
        Args:
            n_assets: Number of assets.
        
        Returns:
            Equal-weight vector.
        """
        if n_assets == 0:
            return np.array([])
        return np.ones(n_assets) / n_assets
