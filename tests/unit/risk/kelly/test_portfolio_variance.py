"""
Unit tests for portfolio variance calculator.

Tests portfolio variance calculation, threshold enforcement, and scaling.
"""

from datetime import datetime
from decimal import Decimal

import pytest
import numpy as np

from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix
from polytrader.risk.polymarket.kelly.portfolio_variance import PortfolioVarianceCalculator


class TestPortfolioVariance:
    """Test portfolio variance calculation."""

    def test_single_position_variance(self):
        """Test variance calculation for single position."""
        config = KellyConfig()
        calculator = PortfolioVarianceCalculator(config)
        
        bet = ActiveBet(
            bet_id="bet1",
            market_id="market1",
            outcome_id="yes",
            entry_price=Decimal("0.5"),
            calibrated_probability=0.5,
            uncertainty=0.1,
            expected_payoff=0.0,
            current_fraction=0.0,
            current_fraction=0.1,  # 10% of bankroll  # $100 position
            entry_time=datetime.utcnow(),
        )
        
        # Identity correlation matrix (1 position)
        corr_matrix = CorrelationMatrix(
            bet_ids=["bet1"],
            matrix=np.array([[1.0]]),
            last_updated=datetime.utcnow(),
        )
        
        # Variance = 0.3 (30% volatility)
        variances = np.array([0.3])
        
        variance = calculator.calculate_portfolio_variance(
            positions=[bet],
            correlations=corr_matrix,
            variances=variances,
        )
        
        # Portfolio variance = w^2 * σ^2
        # w = 100/1000 = 0.1
        # variance = 0.1^2 * 0.3 = 0.003
        expected = 0.1 ** 2 * 0.3
        assert abs(variance - expected) < 0.0001

    def test_uncorrelated_portfolio_variance(self):
        """Test variance for uncorrelated positions (diversification benefit)."""
        config = KellyConfig()
        calculator = PortfolioVarianceCalculator(config)
        
        # Two equal-sized positions
        bet1 = ActiveBet(
            bet_id="bet1",
            market_id="market1",
            outcome_id="yes",
            entry_price=Decimal("0.5"),
            calibrated_probability=0.5,
            uncertainty=0.1,
            expected_payoff=0.0,
            current_fraction=0.0,
            current_fraction=0.1,  # 10% of bankroll
            entry_time=datetime.utcnow(),
        )
        
        bet2 = ActiveBet(
            bet_id="bet2",
            market_id="market2",
            outcome_id="yes",
            entry_price=Decimal("0.5"),
            calibrated_probability=0.5,
            uncertainty=0.1,
            expected_payoff=0.0,
            current_fraction=0.0,
            current_fraction=0.1,  # 10% of bankroll
            entry_time=datetime.utcnow(),
        )
        
        # Uncorrelated (correlation = 0)
        corr_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.0],
                [0.0, 1.0],
            ]),
            last_updated=datetime.utcnow(),
        )
        
        # Equal variances
        variances = np.array([0.3, 0.3])
        
        variance = calculator.calculate_portfolio_variance(
            positions=[bet1, bet2],
            correlations=corr_matrix,
            variances=variances,
        )
        
        # Portfolio variance (uncorrelated) = Σ w_i^2 * σ_i^2
        # = 0.1^2 * 0.3 + 0.1^2 * 0.3 = 0.006
        expected = 2 * 0.1 ** 2 * 0.3
        assert abs(variance - expected) < 0.0001

    def test_perfectly_correlated_portfolio_variance(self):
        """Test variance for perfectly correlated positions (no diversification)."""
        config = KellyConfig()
        calculator = PortfolioVarianceCalculator(config)
        
        bet1 = ActiveBet(
            bet_id="bet1",
            market_id="market1",
            outcome_id="yes",
            entry_price=Decimal("0.5"),
            calibrated_probability=0.5,
            uncertainty=0.1,
            expected_payoff=0.0,
            current_fraction=0.0,
            current_fraction=0.1,  # 10% of bankroll
            entry_time=datetime.utcnow(),
        )
        
        bet2 = ActiveBet(
            bet_id="bet2",
            market_id="market2",
            outcome_id="yes",
            entry_price=Decimal("0.5"),
            calibrated_probability=0.5,
            uncertainty=0.1,
            expected_payoff=0.0,
            current_fraction=0.0,
            current_fraction=0.1,  # 10% of bankroll
            entry_time=datetime.utcnow(),
        )
        
        # Perfectly correlated
        corr_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 1.0],
                [1.0, 1.0],
            ]),
            last_updated=datetime.utcnow(),
        )
        
        variances = np.array([0.3, 0.3])
        
        variance = calculator.calculate_portfolio_variance(
            positions=[bet1, bet2],
            correlations=corr_matrix,
            variances=variances,
        )
        
        # Portfolio variance (perfect correlation) = (Σ w_i * σ_i)^2
        # = (0.1 * sqrt(0.3) + 0.1 * sqrt(0.3))^2
        # = (0.2 * sqrt(0.3))^2 = 0.04 * 0.3 = 0.012
        expected = (2 * 0.1 * np.sqrt(0.3)) ** 2
        assert abs(variance - expected) < 0.0001


class TestVarianceThresholds:
    """Test variance threshold calculation and enforcement."""

    def test_variance_threshold_calculation(self):
        """Test maximum variance threshold calculation."""
        config = KellyConfig()
        config.base_fraction = 0.25  # 25% Kelly
        calculator = PortfolioVarianceCalculator(config)
        
        threshold = calculator.calculate_max_variance_threshold()
        
        # Should be (0.25)^2 = 0.0625
        assert abs(threshold - 0.0625) < 0.0001

    def test_variance_within_limit(self):
        """Test variance check when within limits."""
        config = KellyConfig()
        config.max_portfolio_variance = 0.1
        calculator = PortfolioVarianceCalculator(config)
        
        within_limit, scale_factor = calculator.check_variance_constraint(
            portfolio_variance=0.05,
            max_variance=0.1,
        )
        
        assert within_limit is True
        assert scale_factor == 1.0

    def test_variance_exceeds_limit(self):
        """Test variance check when exceeding limits."""
        config = KellyConfig()
        calculator = PortfolioVarianceCalculator(config)
        
        # Variance is 2x the max
        within_limit, scale_factor = calculator.check_variance_constraint(
            portfolio_variance=0.2,
            max_variance=0.1,
        )
        
        assert within_limit is False
        # Scale factor should be sqrt(0.1 / 0.2) = sqrt(0.5) ≈ 0.707
        expected_scale = np.sqrt(0.1 / 0.2)
        assert abs(scale_factor - expected_scale) < 0.001

    def test_scale_factor_reduces_variance(self):
        """Test that applying scale factor brings variance to threshold."""
        config = KellyConfig()
        calculator = PortfolioVarianceCalculator(config)
        
        # High variance portfolio
        current_variance = 0.16
        max_variance = 0.0625
        
        _, scale_factor = calculator.check_variance_constraint(
            current_variance, max_variance
        )
        
        # Scaled variance should equal max variance
        scaled_variance = current_variance * (scale_factor ** 2)
        assert abs(scaled_variance - max_variance) < 0.0001


class TestHighCorrelationDetection:
    """Test detection of highly correlated positions."""

    def test_count_high_correlation_pairs(self):
        """Test counting highly correlated position pairs."""
        config = KellyConfig()
        config.high_correlation_threshold = 0.7
        calculator = PortfolioVarianceCalculator(config)
        
        # Create 4 positions with some high correlations
        positions = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"market{i}",
                outcome_id="yes",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.5,
                uncertainty=0.1,
                expected_payoff=0.0,
                current_fraction=0.0,
                current_fraction=0.1,  # 10% of bankroll
                entry_time=datetime.utcnow(),
            )
            for i in range(4)
        ]
        
        # Correlation matrix: bet0 and bet1 highly correlated (0.8)
        # bet2 and bet3 highly correlated (0.75)
        # Others are low correlation (0.2)
        corr_matrix = CorrelationMatrix(
            bet_ids=["bet0", "bet1", "bet2", "bet3"],
            matrix=np.array([
                [1.0, 0.8, 0.2, 0.2],
                [0.8, 1.0, 0.2, 0.2],
                [0.2, 0.2, 1.0, 0.75],
                [0.2, 0.2, 0.75, 1.0],
            ]),
            last_updated=datetime.utcnow(),
        )
        
        result = calculator.count_highly_correlated_positions(
            positions=positions,
            correlations=corr_matrix,
        )
        
        # Should find 2 pairs above threshold
        assert result['total_pairs'] == 2
        # All 4 positions are involved in at least one high correlation pair
        assert result['positions_involved'] == 4

    def test_no_high_correlations(self):
        """Test when no high correlations exist."""
        config = KellyConfig()
        config.high_correlation_threshold = 0.7
        calculator = PortfolioVarianceCalculator(config)
        
        positions = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"market{i}",
                outcome_id="yes",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.5,
                uncertainty=0.1,
                expected_payoff=0.0,
                current_fraction=0.0,
                current_fraction=0.1,  # 10% of bankroll
                entry_time=datetime.utcnow(),
            )
            for i in range(3)
        ]
        
        # All low correlations
        corr_matrix = CorrelationMatrix(
            bet_ids=["bet0", "bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.3, 0.2],
                [0.3, 1.0, 0.4],
                [0.2, 0.4, 1.0],
            ]),
            last_updated=datetime.utcnow(),
        )
        
        result = calculator.count_highly_correlated_positions(
            positions=positions,
            correlations=corr_matrix,
        )
        
        assert result['total_pairs'] == 0
        assert result['positions_involved'] == 0


class TestMarginalVarianceImpact:
    """Test marginal variance impact calculation."""

    def test_adding_uncorrelated_position(self):
        """Test variance impact of adding uncorrelated position."""
        config = KellyConfig()
        calculator = PortfolioVarianceCalculator(config)
        
        # Existing position
        existing = [
            ActiveBet(
                bet_id="bet1",
                market_id="market1",
                outcome_id="yes",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.5,
                uncertainty=0.1,
                expected_payoff=0.0,
                current_fraction=0.0,
                current_fraction=0.1,  # 10% of bankroll
                entry_time=datetime.utcnow(),
            )
        ]
        
        # New uncorrelated position
        new_bet = ActiveBet(
            bet_id="bet2",
            market_id="market2",
            outcome_id="yes",
            entry_price=Decimal("0.5"),
            calibrated_probability=0.5,
            uncertainty=0.1,
            expected_payoff=0.0,
            current_fraction=0.0,
            current_fraction=0.1,  # 10% of bankroll
            entry_time=datetime.utcnow(),
        )
        
        # Uncorrelated
        corr_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.0],
                [0.0, 1.0],
            ]),
            last_updated=datetime.utcnow(),
        )
        
        variances = np.array([0.3, 0.3])
        
        impact = calculator.calculate_marginal_variance_impact(
            existing_positions=existing,
            new_bet=new_bet,
            correlations=corr_matrix,
            variances=variances,
        )
        
        # Marginal impact should be positive but small (diversification benefit)
        assert impact > 0
        # Should add approximately w^2 * σ^2 = 0.1^2 * 0.3 = 0.003
        assert abs(impact - 0.003) < 0.001

    def test_adding_correlated_position_higher_impact(self):
        """Test that correlated positions have higher marginal impact."""
        config = KellyConfig()
        calculator = PortfolioVarianceCalculator(config)
        
        existing = [
            ActiveBet(
                bet_id="bet1",
                market_id="market1",
                outcome_id="yes",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.5,
                uncertainty=0.1,
                expected_payoff=0.0,
                current_fraction=0.0,
                current_fraction=0.1,  # 10% of bankroll
                entry_time=datetime.utcnow(),
            )
        ]
        
        new_bet = ActiveBet(
            bet_id="bet2",
            market_id="market2",
            outcome_id="yes",
            entry_price=Decimal("0.5"),
            calibrated_probability=0.5,
            uncertainty=0.1,
            expected_payoff=0.0,
            current_fraction=0.0,
            current_fraction=0.1,  # 10% of bankroll
            entry_time=datetime.utcnow(),
        )
        
        # Highly correlated (0.8)
        corr_matrix_high = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.8],
                [0.8, 1.0],
            ]),
            last_updated=datetime.utcnow(),
        )
        
        # Uncorrelated (0.0)
        corr_matrix_low = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.0],
                [0.0, 1.0],
            ]),
            last_updated=datetime.utcnow(),
        )
        
        variances = np.array([0.3, 0.3])
        
        impact_high = calculator.calculate_marginal_variance_impact(
            existing, new_bet, corr_matrix_high, variances, 1000.0
        )
        
        impact_low = calculator.calculate_marginal_variance_impact(
            existing, new_bet, corr_matrix_low, variances, 1000.0
        )
        
        # High correlation should have larger marginal impact
        assert impact_high > impact_low


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
