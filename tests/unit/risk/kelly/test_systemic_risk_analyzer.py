"""
Unit tests for systemic risk analysis.
"""

import pytest
import numpy as np
import networkx as nx

from polytrader.risk.polymarket.kelly.systemic_risk_analyzer import SystemicRiskAnalyzer


class TestSystemicRiskAnalyzer:
    """Test suite for SystemicRiskAnalyzer."""
    
    @pytest.fixture
    def analyzer(self):
        """Create analyzer instance."""
        return SystemicRiskAnalyzer(
            correlation_threshold=0.5,
            importance_threshold=0.15,
            contagion_threshold=0.5,
        )
    
    @pytest.fixture
    def sample_network_data(self):
        """Create sample network data."""
        markets = ['market_a', 'market_b', 'market_c', 'market_d', 'market_e']
        
        # Correlation matrix
        corr_matrix = np.array([
            [1.0, 0.8, 0.6, 0.3, 0.2],
            [0.8, 1.0, 0.7, 0.4, 0.1],
            [0.6, 0.7, 1.0, 0.5, 0.3],
            [0.3, 0.4, 0.5, 1.0, 0.6],
            [0.2, 0.1, 0.3, 0.6, 1.0],
        ])
        
        return markets, corr_matrix
    
    def test_build_correlation_network(self, analyzer, sample_network_data):
        """Test network construction."""
        markets, corr_matrix = sample_network_data
        
        network = analyzer.build_correlation_network(markets, corr_matrix)
        
        assert isinstance(network, nx.Graph)
        assert len(network.nodes()) == len(markets)
        assert len(network.edges()) > 0
        
        # Check edge weights
        for u, v, data in network.edges(data=True):
            assert 'weight' in data
            assert 0 <= data['weight'] <= 1
    
    def test_calculate_systemic_importance(self, analyzer, sample_network_data):
        """Test systemic importance calculation."""
        markets, corr_matrix = sample_network_data
        network = analyzer.build_correlation_network(markets, corr_matrix)
        
        importance = analyzer.calculate_systemic_importance(network)
        
        assert len(importance) == len(markets)
        # Scores should sum to approximately 1
        assert abs(sum(importance.values()) - 1.0) < 0.01
        # All scores should be positive
        assert all(score > 0 for score in importance.values())
    
    def test_detect_contagion_risk(self, analyzer, sample_network_data):
        """Test contagion risk detection."""
        markets, corr_matrix = sample_network_data
        network = analyzer.build_correlation_network(markets, corr_matrix)
        
        # Test contagion from first market
        contagion = analyzer.detect_contagion_risk(network, markets[0])
        
        assert 'direct_contagion' in contagion
        assert 'indirect_contagion' in contagion
        assert 'contagion_score' in contagion
        assert 0 <= contagion['contagion_score'] <= 1
    
    def test_identify_vulnerability_clusters(self, analyzer, sample_network_data):
        """Test cluster identification."""
        markets, corr_matrix = sample_network_data
        network = analyzer.build_correlation_network(markets, corr_matrix)
        
        clusters = analyzer.identify_vulnerability_clusters(network)
        
        assert isinstance(clusters, list)
        if clusters:
            assert 'markets' in clusters[0]
            assert 'size' in clusters[0]
            assert 'density' in clusters[0]
            assert 'avg_correlation' in clusters[0]
    
    def test_calculate_network_fragility(self, analyzer, sample_network_data):
        """Test network fragility calculation."""
        markets, corr_matrix = sample_network_data
        network = analyzer.build_correlation_network(markets, corr_matrix)
        
        fragility = analyzer.calculate_network_fragility(network)
        
        assert 'density' in fragility
        assert 'clustering_coefficient' in fragility
        assert 'fragility_score' in fragility
        assert 0 <= fragility['fragility_score'] <= 1
    
    def test_identify_critical_markets(self, analyzer, sample_network_data):
        """Test critical market identification."""
        markets, corr_matrix = sample_network_data
        network = analyzer.build_correlation_network(markets, corr_matrix)
        
        critical = analyzer.identify_critical_markets(network, top_n=3)
        
        assert len(critical) <= 3
        if critical:
            assert 'market_id' in critical[0]
            assert 'critical_score' in critical[0]
            # Scores should be in descending order
            scores = [m['critical_score'] for m in critical]
            assert scores == sorted(scores, reverse=True)
    
    def test_simulate_contagion_cascade(self, analyzer, sample_network_data):
        """Test contagion cascade simulation."""
        markets, corr_matrix = sample_network_data
        network = analyzer.build_correlation_network(markets, corr_matrix)
        
        # Simulate cascade from first market
        cascade = analyzer.simulate_contagion_cascade(
            network,
            failed_markets=[markets[0]],
            contagion_probability=0.7,
        )
        
        assert 'failed_markets_final' in cascade
        assert 'cascade_size' in cascade
        assert 'cascade_iterations' in cascade
        assert markets[0] in cascade['failed_markets_final']
        assert 0 <= cascade['cascade_size'] <= 1
    
    def test_empty_network(self, analyzer):
        """Test with empty network."""
        network = nx.Graph()
        
        importance = analyzer.calculate_systemic_importance(network)
        assert importance == {}
        
        fragility = analyzer.calculate_network_fragility(network)
        assert fragility['fragility_score'] == 0.0
    
    def test_centrality_measures(self, analyzer, sample_network_data):
        """Test centrality measure calculation."""
        markets, corr_matrix = sample_network_data
        network = analyzer.build_correlation_network(markets, corr_matrix)
        
        centrality = analyzer.calculate_centrality_measures(network)
        
        assert len(centrality) == len(markets)
        for market_id, measures in centrality.items():
            assert 'degree' in measures
            assert 'betweenness' in measures
            assert 'closeness' in measures
            assert 'eigenvector' in measures
