"""
Unit tests for PCAFactorDiscovery.

Tests PCA fitting, factor interpretation, and transformations.
"""

import pytest
import numpy as np
from unittest.mock import Mock

from polytrader.analytics.factors.pca_discovery import PCAFactorDiscovery
from polytrader.analytics.factors.factor_calculator import MarketFactors


class TestPCAFactorDiscovery:
    """Test PCAFactorDiscovery class."""
    
    @pytest.fixture
    def pca_discovery(self):
        """Create PCAFactorDiscovery instance."""
        return PCAFactorDiscovery(n_components=3)
    
    @pytest.fixture
    def sample_returns(self):
        """Create sample market returns for testing."""
        np.random.seed(42)
        n_periods = 100
        n_markets = 10
        
        # Generate correlated returns
        factor1 = np.random.randn(n_periods)
        factor2 = np.random.randn(n_periods)
        
        returns = {}
        for i in range(n_markets):
            # Each market is a combination of the two factors plus noise
            beta1 = np.random.uniform(0.5, 1.5)
            beta2 = np.random.uniform(-0.5, 0.5)
            noise = np.random.randn(n_periods) * 0.1
            
            market_returns = beta1 * factor1 + beta2 * factor2 + noise
            returns[f"market_{i}"] = market_returns
        
        return returns
    
    @pytest.fixture
    def sample_factors(self):
        """Create sample market factors for testing."""
        factors = {}
        for i in range(10):
            factors[f"market_{i}"] = MarketFactors(
                market_id=f"market_{i}",
                liquidity_factor=float(10 + i),
                volume_factor=float(5 + i * 0.5),
                momentum_factor=float(i - 5),
                volatility_factor=float(20 + i * 2),
                is_politics=1.0 if i < 5 else 0.0,
                is_crypto=0.0,
                is_sports=0.0,
            )
        return factors
    
    def test_initialization(self, pca_discovery):
        """Test PCA initialization."""
        assert pca_discovery.n_components == 3
        assert pca_discovery.pca is None
        assert pca_discovery.scaler is None
    
    def test_fit(self, pca_discovery, sample_returns, sample_factors):
        """Test fitting PCA model."""
        pca_discovery.fit(sample_returns, sample_factors)
        
        assert pca_discovery.pca is not None
        assert pca_discovery.scaler is not None
        assert len(pca_discovery.market_ids) == 10
        
        # Check explained variance
        explained_var = pca_discovery.pca.explained_variance_ratio_
        assert len(explained_var) == 3
        assert all(0 < v < 1 for v in explained_var)
        assert sum(explained_var) < 1.0  # Should explain less than 100%
    
    def test_fit_insufficient_markets(self, pca_discovery):
        """Test fitting with insufficient markets."""
        returns = {
            "market_1": np.random.randn(100),
            "market_2": np.random.randn(100),
        }
        factors = {
            "market_1": MarketFactors(market_id="market_1"),
            "market_2": MarketFactors(market_id="market_2"),
        }
        
        with pytest.raises(ValueError, match="Need at least"):
            pca_discovery.fit(returns, factors)
    
    def test_fit_insufficient_periods(self, pca_discovery, sample_factors):
        """Test fitting with insufficient time periods."""
        returns = {
            f"market_{i}": np.random.randn(20)  # Only 20 periods
            for i in range(10)
        }
        
        with pytest.raises(ValueError, match="at least 30 time periods"):
            pca_discovery.fit(returns, sample_factors)
    
    def test_get_factor_loadings(self, pca_discovery, sample_returns, sample_factors):
        """Test getting factor loadings for a market."""
        pca_discovery.fit(sample_returns, sample_factors)
        
        loadings = pca_discovery.get_factor_loadings("market_0", sample_returns)
        
        assert loadings is not None
        assert len(loadings) == 3  # n_components
        assert all(isinstance(x, (int, float, np.floating)) for x in loadings)
    
    def test_get_factor_loadings_not_fitted(self, pca_discovery):
        """Test getting loadings before fitting."""
        with pytest.raises(ValueError, match="not fitted yet"):
            pca_discovery.get_factor_loadings("market_0", {})
    
    def test_get_factor_loadings_unknown_market(self, pca_discovery, sample_returns, sample_factors):
        """Test getting loadings for unknown market."""
        pca_discovery.fit(sample_returns, sample_factors)
        
        loadings = pca_discovery.get_factor_loadings("unknown_market", sample_returns)
        assert loadings is None
    
    def test_interpret_factors(self, pca_discovery, sample_returns, sample_factors):
        """Test factor interpretation."""
        pca_discovery.fit(sample_returns, sample_factors)
        
        interpretations = pca_discovery.interpret_factors(sample_factors)
        
        assert len(interpretations) == 3  # n_components
        assert "Factor_1" in interpretations
        assert "Factor_2" in interpretations
        assert "Factor_3" in interpretations
        
        # Check structure of interpretations
        for factor_name, interp in interpretations.items():
            assert "explained_variance" in interp
            assert "strongest_correlation" in interp
            assert "all_correlations" in interp
            
            # Check strongest correlation
            strongest = interp["strongest_correlation"]
            assert "characteristic" in strongest
            assert "correlation" in strongest
            assert isinstance(strongest["correlation"], float)
    
    def test_transform(self, pca_discovery, sample_returns, sample_factors):
        """Test transforming returns into factor space."""
        pca_discovery.fit(sample_returns, sample_factors)
        
        factor_scores = pca_discovery.transform(sample_returns)
        
        assert factor_scores.shape[1] == 3  # n_components
        assert factor_scores.shape[0] <= 100  # Should be <= n_periods
    
    def test_transform_not_fitted(self, pca_discovery, sample_returns):
        """Test transforming before fitting."""
        with pytest.raises(ValueError, match="not fitted yet"):
            pca_discovery.transform(sample_returns)
    
    def test_get_factor_returns(self, pca_discovery, sample_returns, sample_factors):
        """Test getting factor returns (mimicking portfolios)."""
        pca_discovery.fit(sample_returns, sample_factors)
        
        factor_returns = pca_discovery.get_factor_returns(sample_returns)
        
        assert len(factor_returns) == 3  # n_components
        assert "PC1" in factor_returns
        assert "PC2" in factor_returns
        assert "PC3" in factor_returns
        
        # Check that each factor return is a time series
        for pc_name, returns in factor_returns.items():
            assert isinstance(returns, np.ndarray)
            assert len(returns) > 0
    
    def test_explained_variance_ratio(self, pca_discovery, sample_returns, sample_factors):
        """Test getting explained variance ratio."""
        # Before fitting
        assert pca_discovery.explained_variance_ratio() is None
        
        # After fitting
        pca_discovery.fit(sample_returns, sample_factors)
        var_ratio = pca_discovery.explained_variance_ratio()
        
        assert var_ratio is not None
        assert len(var_ratio) == 3
        assert all(0 < v < 1 for v in var_ratio)
    
    def test_cumulative_explained_variance(self, pca_discovery, sample_returns, sample_factors):
        """Test getting cumulative explained variance."""
        # Before fitting
        assert pca_discovery.cumulative_explained_variance() is None
        
        # After fitting
        pca_discovery.fit(sample_returns, sample_factors)
        cum_var = pca_discovery.cumulative_explained_variance()
        
        assert cum_var is not None
        assert len(cum_var) == 3
        # Cumulative variance should be monotonically increasing
        assert cum_var[0] < cum_var[1] < cum_var[2]
        assert cum_var[-1] < 1.0  # Should be less than 100%


class TestPCAWithRealStructure:
    """Test PCA with known factor structure."""
    
    def test_pca_recovers_known_factors(self):
        """Test that PCA can recover known factor structure."""
        np.random.seed(42)
        n_periods = 200
        n_markets = 50
        
        # Create two underlying factors
        factor1 = np.random.randn(n_periods)
        factor2 = np.random.randn(n_periods)
        
        # Create market returns as linear combinations
        returns = {}
        factors = {}
        
        for i in range(n_markets):
            # First half of markets load on factor1
            if i < 25:
                beta1, beta2 = 1.0, 0.1
            # Second half load on factor2
            else:
                beta1, beta2 = 0.1, 1.0
            
            noise = np.random.randn(n_periods) * 0.1
            market_returns = beta1 * factor1 + beta2 * factor2 + noise
            returns[f"market_{i}"] = market_returns
            
            factors[f"market_{i}"] = MarketFactors(
                market_id=f"market_{i}",
                liquidity_factor=float(i),
                volume_factor=float(i) if i < 25 else 0.0,
            )
        
        # Fit PCA with 2 components
        pca = PCAFactorDiscovery(n_components=2)
        pca.fit(returns, factors)
        
        # Check that first two components explain most variance
        explained_var = pca.explained_variance_ratio()
        assert explained_var[0] + explained_var[1] > 0.7  # Should explain > 70%
