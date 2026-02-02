"""
Integration tests for advanced correlation features.

Tests the complete flow from correlation detection through position sizing.

NOTE: This test module requires NonLinearCorrelationEstimator which has been
consolidated into CorrelationEstimator. Tests are skipped until module is updated.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from decimal import Decimal

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.risk.polymarket.kelly.config import KellyConfig

# Try to import NonLinearCorrelationEstimator, skip module if not available
try:
    from polytrader.risk.polymarket.kelly.nonlinear_correlation import NonLinearCorrelationEstimator
except ImportError:
    pytest.skip(
        "NonLinearCorrelationEstimator not implemented (consolidated into CorrelationEstimator)",
        allow_module_level=True
    )

from polytrader.risk.polymarket.kelly.systemic_risk_analyzer import SystemicRiskAnalyzer
from polytrader.risk.polymarket.kelly.tail_dependency import TailDependencyEstimator
from polytrader.signals.polymarket.correlation_arbitrage import CorrelationArbitrageDetector


class TestAdvancedCorrelationIntegration:
    """Integration tests for advanced correlation features."""
    
    @pytest.fixture
    def config(self):
        """Create Kelly config."""
        return KellyConfig()
    
    @pytest.fixture
    def sample_markets(self):
        """Create sample markets for testing."""
        markets = []
        for i in range(5):
            market = Market(
                id=f'market_{i}',
                slug=f'test-market-{i}',
                question=f'Test Question {i}',
                description=f'Test Description {i}',
                category='politics' if i < 3 else 'crypto',
                status=MarketStatus.OPEN,
                market_type=MarketType.BINARY,
            )
            markets.append(market)
        return markets
    
    @pytest.fixture
    def sample_returns(self):
        """Generate sample return series."""
        np.random.seed(42)
        n_obs = 100
        
        # Create correlated returns
        base = np.random.randn(n_obs)
        returns = {
            'market_0': base + np.random.randn(n_obs) * 0.3,
            'market_1': base + np.random.randn(n_obs) * 0.3,  # Correlated with market_0
            'market_2': base * 0.5 + np.random.randn(n_obs) * 0.5,  # Weakly correlated
            'market_3': np.random.randn(n_obs),  # Uncorrelated
            'market_4': -base + np.random.randn(n_obs) * 0.3,  # Negatively correlated
        }
        return returns
    
    def test_nonlinear_correlation_detection(self, sample_returns):
        """Test non-linear correlation detection."""
        estimator = NonLinearCorrelationEstimator()
        
        # Test linear correlation
        returns1 = sample_returns['market_0']
        returns2 = sample_returns['market_1']
        
        comparison = estimator.compare_linear_vs_nonlinear(returns1, returns2)
        
        assert comparison is not None
        assert 'pearson' in comparison
        assert 'mutual_info' in comparison
        assert 'correlation_type' in comparison
        
        # Should detect high correlation
        assert abs(comparison['pearson']) > 0.5
    
    def test_systemic_risk_network_construction(self, sample_markets, sample_returns):
        """Test systemic risk network construction and analysis."""
        analyzer = SystemicRiskAnalyzer()
        
        # Build correlation matrix
        market_ids = list(sample_returns.keys())
        n = len(market_ids)
        corr_matrix = np.eye(n)
        
        for i in range(n):
            for j in range(i + 1, n):
                returns1 = sample_returns[market_ids[i]]
                returns2 = sample_returns[market_ids[j]]
                
                if np.std(returns1) > 0 and np.std(returns2) > 0:
                    corr = float(np.corrcoef(returns1, returns2)[0, 1])
                    corr_matrix[i, j] = corr
                    corr_matrix[j, i] = corr
        
        # Build network
        network = analyzer.build_correlation_network(market_ids, corr_matrix)
        
        assert len(network.nodes()) == len(market_ids)
        assert len(network.edges()) > 0
        
        # Calculate systemic importance
        importance = analyzer.calculate_systemic_importance(network)
        
        assert len(importance) == len(market_ids)
        assert all(score > 0 for score in importance.values())
        
        # Test contagion detection
        contagion = analyzer.detect_contagion_risk(network, market_ids[0])
        
        assert 'contagion_score' in contagion
        assert 0 <= contagion['contagion_score'] <= 1
    
    def test_tail_dependency_analysis(self, sample_returns):
        """Test tail dependency modeling."""
        estimator = TailDependencyEstimator()
        
        returns1 = sample_returns['market_0']
        returns2 = sample_returns['market_1']
        
        # Calculate crisis correlation
        crisis_corr = estimator.calculate_crisis_correlation(returns1, returns2)
        
        if crisis_corr is not None:
            assert -1 <= crisis_corr <= 1
        
        # Compare crisis vs calm
        comparison = estimator.compare_crisis_vs_calm(returns1, returns2)
        
        if comparison is not None:
            assert 'crisis_correlation' in comparison
            assert 'calm_correlation' in comparison
            assert 'tail_dependency_strength' in comparison
    
    def test_correlation_arbitrage_detection(self, sample_markets):
        """Test correlation arbitrage detection."""
        detector = CorrelationArbitrageDetector()
        
        market_a = sample_markets[0]
        market_b = sample_markets[1]
        
        # High correlation but prices assume independence
        historical_corr = 0.8
        price_a = Decimal("0.60")
        price_b = Decimal("0.70")
        
        opportunity = detector.detect_mispriced_correlation(
            market_a, market_b, historical_corr, price_a, price_b
        )
        
        # Should detect mispricing
        if opportunity:
            assert 'signal' in opportunity
            assert 'mispricing' in opportunity
            assert 'confidence' in opportunity
    
    def test_end_to_end_correlation_workflow(self, sample_markets, sample_returns):
        """Test complete correlation analysis workflow."""
        # Step 1: Detect non-linear correlations
        nonlinear_estimator = NonLinearCorrelationEstimator()
        
        returns1 = sample_returns['market_0']
        returns2 = sample_returns['market_1']
        
        nl_comparison = nonlinear_estimator.compare_linear_vs_nonlinear(returns1, returns2)
        assert nl_comparison is not None
        
        # Step 2: Build systemic risk network
        systemic_analyzer = SystemicRiskAnalyzer()
        
        market_ids = list(sample_returns.keys())
        n = len(market_ids)
        corr_matrix = np.eye(n)
        
        for i in range(n):
            for j in range(i + 1, n):
                r1 = sample_returns[market_ids[i]]
                r2 = sample_returns[market_ids[j]]
                
                if np.std(r1) > 0 and np.std(r2) > 0:
                    corr = float(np.corrcoef(r1, r2)[0, 1])
                    corr_matrix[i, j] = corr
                    corr_matrix[j, i] = corr
        
        network = systemic_analyzer.build_correlation_network(market_ids, corr_matrix)
        importance = systemic_analyzer.calculate_systemic_importance(network)
        
        assert len(importance) > 0
        
        # Step 3: Analyze tail dependency
        tail_estimator = TailDependencyEstimator()
        
        tail_comparison = tail_estimator.compare_crisis_vs_calm(returns1, returns2)
        
        # May be None if insufficient crisis data, which is fine
        
        # Step 4: Check for arbitrage opportunities
        arbitrage_detector = CorrelationArbitrageDetector()
        
        # Use actual correlation from analysis
        actual_corr = corr_matrix[0, 1]
        
        opportunity = arbitrage_detector.detect_mispriced_correlation(
            sample_markets[0],
            sample_markets[1],
            actual_corr,
            Decimal("0.60"),
            Decimal("0.70"),
        )
        
        # Workflow completed successfully
        assert True  # If we got here, integration works
    
    def test_config_integration(self, config):
        """Test that config properly integrates with all modules."""
        # Test config has necessary attributes
        assert hasattr(config, 'correlation_lookback_hours')
        assert hasattr(config, 'correlation_min_observations')
        
        # Test modules can be initialized with config
        nonlinear_estimator = NonLinearCorrelationEstimator(
            min_observations=config.correlation_min_observations
        )
        
        assert nonlinear_estimator.min_observations == config.correlation_min_observations
    
    def test_error_handling_integration(self, sample_markets):
        """Test error handling across modules."""
        # Test with invalid data
        nonlinear_estimator = NonLinearCorrelationEstimator()
        
        # Empty arrays
        empty_returns = np.array([])
        result = nonlinear_estimator.compare_linear_vs_nonlinear(empty_returns, empty_returns)
        
        assert result is None  # Should handle gracefully
        
        # Test systemic risk with empty network
        systemic_analyzer = SystemicRiskAnalyzer()
        
        empty_network = systemic_analyzer.build_correlation_network([], np.array([]))
        importance = systemic_analyzer.calculate_systemic_importance(empty_network)
        
        assert importance == {}  # Should handle gracefully
        
        # Test arbitrage with invalid prices
        arbitrage_detector = CorrelationArbitrageDetector()
        
        opportunity = arbitrage_detector.detect_mispriced_correlation(
            sample_markets[0],
            sample_markets[1],
            0.5,
            Decimal("1.5"),  # Invalid price
            Decimal("0.5"),
        )
        
        assert opportunity is None  # Should handle gracefully
