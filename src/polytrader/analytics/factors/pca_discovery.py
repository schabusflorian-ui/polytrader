"""
PCA Factor Discovery for Polymarket Markets.

Uses Principal Component Analysis to discover latent factors from market returns.
Interprets factors by correlating with market characteristics.

Adapted from Agent 14 prompt and Investment Project patterns.
"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional

import numpy as np
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler

from polytrader.analytics.factors.factor_calculator import MarketFactors
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class PCAFactorDiscovery:
    """
    Discovers latent factors using Principal Component Analysis.
    
    This class analyzes the covariance structure of market returns to identify
    common factors driving returns across markets. It then interprets these
    factors by correlating them with market characteristics.
    """

    def __init__(self, n_components: int = 5):
        """
        Initialize the PCA Factor Discovery.
        
        Args:
            n_components: Number of principal components to extract
        """
        self.n_components = n_components
        self.pca: Optional[PCA] = None
        self.scaler: Optional[StandardScaler] = None
        self.market_ids: List[str] = []
        self.logger = logger

    def fit(
        self,
        market_returns: Dict[str, np.ndarray],
        market_factors: Dict[str, MarketFactors],
    ) -> None:
        """
        Fit PCA model to discover latent factors.
        
        Args:
            market_returns: Dictionary mapping market_id to array of daily returns
            market_factors: Dictionary mapping market_id to MarketFactors
        """
        # Align data: Create matrix of returns (markets × time)
        self.market_ids = list(market_returns.keys())
        
        if len(self.market_ids) < self.n_components:
            raise ValueError(
                f"Need at least {self.n_components} markets for PCA, got {len(self.market_ids)}"
            )
        
        # Find minimum length across all return series
        min_length = min(len(market_returns[mid]) for mid in self.market_ids)
        
        if min_length < 30:
            raise ValueError(
                f"Need at least 30 time periods for PCA, got {min_length}"
            )
        
        # Build return matrix (n_days × n_markets)
        # Truncate all series to min_length
        return_matrix = np.array([
            market_returns[market_id][:min_length]
            for market_id in self.market_ids
        ]).T  # Transpose so rows are time periods
        
        self.logger.info(
            "pca_fitting",
            n_markets=len(self.market_ids),
            n_periods=return_matrix.shape[0],
            n_components=self.n_components,
        )
        
        # Standardize returns
        self.scaler = StandardScaler()
        scaled_returns = self.scaler.fit_transform(return_matrix)
        
        # Fit PCA
        self.pca = PCA(n_components=self.n_components)
        self.pca.fit(scaled_returns)
        
        explained_variance = self.pca.explained_variance_ratio_.tolist()
        total_variance = sum(explained_variance)
        
        self.logger.info(
            "pca_factors_discovered",
            n_components=self.n_components,
            explained_variance=explained_variance,
            total_variance_explained=total_variance,
        )

    def get_factor_loadings(
        self,
        market_id: str,
        market_returns: Dict[str, np.ndarray],
    ) -> Optional[np.ndarray]:
        """
        Get factor loadings for a specific market.
        
        Args:
            market_id: Market identifier
            market_returns: Dictionary of market returns (must match fit() data)
            
        Returns:
            Array of loadings for each principal component, or None if market not found
        """
        if self.pca is None:
            raise ValueError("PCA model not fitted yet. Call fit() first.")
        
        if market_id not in self.market_ids:
            return None
        
        # Find market index
        market_idx = self.market_ids.index(market_id)
        
        # Get loadings (components_[i, j] = loading of market j on factor i)
        loadings = self.pca.components_[:, market_idx]
        
        return loadings

    def interpret_factors(
        self,
        market_factors: Dict[str, MarketFactors],
    ) -> Dict:
        """
        Attempt to interpret what each PCA factor represents.
        
        Method: Correlate factor loadings with market characteristics.
        
        Args:
            market_factors: Dictionary mapping market_id to MarketFactors
            
        Returns:
            Dictionary with interpretations for each factor
        """
        if self.pca is None:
            raise ValueError("PCA model not fitted yet. Call fit() first.")
        
        # Get characteristic matrix (markets × characteristics)
        characteristics = []
        char_names = [
            'liquidity',
            'volume',
            'time_to_close',
            'is_politics',
            'is_crypto',
            'is_sports',
            'momentum',
            'volatility',
        ]
        
        for market_id in self.market_ids:
            if market_id not in market_factors:
                # Use zeros for missing factor data
                characteristics.append([0.0] * len(char_names))
                continue
            
            factors = market_factors[market_id]
            characteristics.append([
                factors.liquidity_factor or 0.0,
                factors.volume_factor or 0.0,
                factors.time_to_close_factor or 0.0,
                factors.is_politics,
                factors.is_crypto,
                factors.is_sports,
                factors.momentum_factor or 0.0,
                factors.volatility_factor or 0.0,
            ])
        
        char_matrix = np.array(characteristics)
        
        # Interpret each factor
        interpretations = {}
        
        for i in range(self.n_components):
            # Get loadings for this factor
            loadings = self.pca.components_[i, :]
            
            # Correlate with each characteristic
            correlations = {}
            
            for j, char_name in enumerate(char_names):
                char_values = char_matrix[:, j]
                
                # Skip if characteristic has no variance
                if np.std(char_values) < 1e-6:
                    correlations[char_name] = 0.0
                    continue
                
                # Calculate correlation
                corr = np.corrcoef(loadings, char_values)[0, 1]
                correlations[char_name] = float(corr) if not np.isnan(corr) else 0.0
            
            # Find strongest correlation
            strongest = max(correlations.items(), key=lambda x: abs(x[1]))
            
            interpretations[f"Factor_{i + 1}"] = {
                'explained_variance': float(self.pca.explained_variance_ratio_[i]),
                'strongest_correlation': {
                    'characteristic': strongest[0],
                    'correlation': strongest[1],
                },
                'all_correlations': correlations,
            }
        
        self.logger.info(
            "factors_interpreted",
            interpretations={
                f"Factor_{i + 1}": {
                    'name': interpretations[f"Factor_{i + 1}"]['strongest_correlation']['characteristic'],
                    'var_explained': interpretations[f"Factor_{i + 1}"]['explained_variance'],
                }
                for i in range(self.n_components)
            },
        )
        
        return interpretations

    def transform(
        self,
        market_returns: Dict[str, np.ndarray],
    ) -> np.ndarray:
        """
        Transform market returns into factor space.
        
        Args:
            market_returns: Dictionary mapping market_id to returns array
            
        Returns:
            Factor scores matrix (n_periods × n_components)
        """
        if self.pca is None or self.scaler is None:
            raise ValueError("PCA model not fitted yet. Call fit() first.")
        
        # Align markets to training order
        min_length = min(len(market_returns[mid]) for mid in self.market_ids if mid in market_returns)
        
        return_matrix = np.array([
            market_returns[market_id][:min_length]
            for market_id in self.market_ids
            if market_id in market_returns
        ]).T
        
        # Standardize and transform
        scaled_returns = self.scaler.transform(return_matrix)
        factor_scores = self.pca.transform(scaled_returns)
        
        return factor_scores

    def get_factor_returns(
        self,
        market_returns: Dict[str, np.ndarray],
    ) -> Dict[str, np.ndarray]:
        """
        Calculate factor returns (time series of factor portfolio returns).
        
        This constructs mimicking portfolios for each principal component.
        
        Args:
            market_returns: Dictionary mapping market_id to returns array
            
        Returns:
            Dictionary mapping factor name to time series of returns
        """
        if self.pca is None:
            raise ValueError("PCA model not fitted yet. Call fit() first.")
        
        # Get factor scores (factor exposures over time)
        factor_scores = self.transform(market_returns)
        
        # Factor returns are the factor scores themselves (principal components)
        # Each column represents a factor's return time series
        factor_returns = {}
        
        for i in range(self.n_components):
            factor_returns[f"PC{i + 1}"] = factor_scores[:, i]
        
        return factor_returns

    def explained_variance_ratio(self) -> Optional[np.ndarray]:
        """
        Get the explained variance ratio for each component.
        
        Returns:
            Array of explained variance ratios, or None if not fitted
        """
        if self.pca is None:
            return None
        
        return self.pca.explained_variance_ratio_

    def cumulative_explained_variance(self) -> Optional[np.ndarray]:
        """
        Get the cumulative explained variance.
        
        Returns:
            Array of cumulative explained variance, or None if not fitted
        """
        if self.pca is None:
            return None
        
        return np.cumsum(self.pca.explained_variance_ratio_)
