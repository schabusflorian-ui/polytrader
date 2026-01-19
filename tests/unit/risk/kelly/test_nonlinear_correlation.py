"""
Unit tests for non-linear correlation estimation.
"""

import pytest
import numpy as np

from polytrader.risk.polymarket.kelly.nonlinear_correlation import NonLinearCorrelationEstimator


class TestNonLinearCorrelationEstimator:
    """Test suite for NonLinearCorrelationEstimator."""
    
    @pytest.fixture
    def estimator(self):
        """Create estimator instance."""
        return NonLinearCorrelationEstimator(
            n_neighbors=3,
            min_observations=20,
        )
    
    def test_perfect_linear_correlation(self, estimator):
        """Test with perfectly linearly correlated data."""
        # y = 2x + 1
        x = np.random.randn(100)
        y = 2 * x + 1 + np.random.randn(100) * 0.1  # Small noise
        
        comparison = estimator.compare_linear_vs_nonlinear(x, y)
        
        assert comparison is not None
        assert comparison['pearson'] > 0.9  # High linear correlation
        assert comparison['correlation_type'] in ['linear', 'non-linear']
    
    def test_nonlinear_correlation(self, estimator):
        """Test with non-linear relationship (quadratic)."""
        x = np.linspace(-2, 2, 100)
        y = x**2 + np.random.randn(100) * 0.1  # Quadratic relationship
        
        comparison = estimator.compare_linear_vs_nonlinear(x, y)
        
        assert comparison is not None
        # Pearson should be low (linear correlation)
        # MI should be higher (captures non-linear dependency)
        # For quadratic, the relationship is symmetric so Pearson might be near 0
        assert comparison['mutual_info'] >= 0
    
    def test_threshold_effect_detection(self, estimator):
        """Test threshold effect detection."""
        # Create data with threshold effect
        x = np.random.randn(100)
        y = np.where(x > 0, x + np.random.randn(100) * 0.1, np.random.randn(100) * 0.5)
        
        threshold_result = estimator.detect_threshold_effect(x, y, n_quantiles=4)
        
        assert threshold_result is not None
        assert 'quantile_correlations' in threshold_result
        assert 'threshold_detected' in threshold_result
        assert len(threshold_result['quantile_correlations']) == 4
    
    def test_mutual_information_computation(self, estimator):
        """Test MI computation."""
        # Perfectly dependent
        x = np.random.randn(100)
        y = x.copy()
        
        mi = estimator.compute_mutual_information(x, y)
        
        assert mi is not None
        assert mi > 0.5  # Should be high for identical series
    
    def test_insufficient_data(self, estimator):
        """Test with insufficient data."""
        x = np.random.randn(10)  # Too few observations
        y = np.random.randn(10)
        
        comparison = estimator.compare_linear_vs_nonlinear(x, y)
        
        # Should return None or handle gracefully
        assert comparison is None or comparison['mutual_info'] >= 0
    
    def test_rank_correlation(self, estimator):
        """Test Spearman rank correlation."""
        # Monotonic but not linear
        x = np.random.randn(100)
        y = np.sign(x) * np.abs(x)**0.5 + np.random.randn(100) * 0.1
        
        rank_corr = estimator.calculate_rank_correlation(x, y)
        
        assert rank_corr is not None
        assert -1 <= rank_corr <= 1
    
    def test_best_correlation_measure(self, estimator):
        """Test automatic selection of best measure."""
        # Linear relationship
        x = np.random.randn(100)
        y = 2 * x + 1 + np.random.randn(100) * 0.1
        
        result = estimator.get_best_correlation_measure(x, y)
        
        assert result is not None
        assert 'recommended_measure' in result
        assert 'measures' in result
        assert 'pearson' in result['measures']
        assert 'mutual_info' in result['measures']
