"""
Unit tests for Kelly data models.
"""

from datetime import datetime, timezone
from decimal import Decimal

import numpy as np
import pytest

from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix


class TestActiveBet:
    """Test ActiveBet model."""

    def test_create_active_bet(self):
        """Test creating an active bet."""
        bet = ActiveBet(
            bet_id="market1_outcome1",
            market_id="market1",
            outcome_id="outcome1",
            entry_price=Decimal("0.6"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.05,
            entry_time=datetime.now(timezone.utc),
            strategy_confidence=0.8,
        )
        
        assert bet.bet_id == "market1_outcome1"
        assert bet.calibrated_probability == 0.65
        assert bet.uncertainty == 0.1

    def test_calculate_edge(self):
        """Test edge calculation."""
        bet = ActiveBet(
            bet_id="test",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.6"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )
        
        edge = bet.calculate_edge()
        assert edge == pytest.approx(0.05)  # 0.65 - 0.6

    def test_calculate_edge_negative(self):
        """Test edge calculation with no edge."""
        bet = ActiveBet(
            bet_id="test",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.7"),
            calibrated_probability=0.6,  # Lower than entry price
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )
        
        edge = bet.calculate_edge()
        assert edge == pytest.approx(-0.1)  # 0.6 - 0.7

    def test_calculate_kelly_fraction(self):
        """Test Kelly fraction calculation."""
        bet = ActiveBet(
            bet_id="test",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.6"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )
        
        kelly = bet.calculate_kelly_fraction()
        # For binary bets: f* = (p - price) / price = 0.05 / 0.6 ≈ 0.083
        assert kelly > 0
        assert kelly <= 1.0

    def test_calculate_kelly_fraction_no_edge(self):
        """Test Kelly fraction with no edge."""
        bet = ActiveBet(
            bet_id="test",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.7"),
            calibrated_probability=0.6,  # No edge
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )
        
        kelly = bet.calculate_kelly_fraction()
        assert kelly == 0.0  # No edge, no bet


class TestCorrelationMatrix:
    """Test CorrelationMatrix model."""

    def test_create_correlation_matrix(self):
        """Test creating a correlation matrix."""
        bet_ids = ["bet1", "bet2", "bet3"]
        matrix = np.array([
            [1.0, 0.3, 0.1],
            [0.3, 1.0, 0.2],
            [0.1, 0.2, 1.0],
        ])
        
        corr_matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=matrix,
            last_updated=datetime.now(timezone.utc),
        )
        
        assert len(corr_matrix.bet_ids) == 3
        assert corr_matrix.matrix.shape == (3, 3)

    def test_correlation_matrix_validation(self):
        """Test correlation matrix validation."""
        bet_ids = ["bet1", "bet2"]
        
        # Valid matrix
        matrix = np.array([
            [1.0, 0.5],
            [0.5, 1.0],
        ])
        corr_matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=matrix,
            last_updated=datetime.now(timezone.utc),
        )
        assert corr_matrix is not None
        
        # Invalid: wrong shape
        with pytest.raises(ValueError, match="Matrix shape"):
            matrix = np.array([[1.0, 0.5]])
            CorrelationMatrix(
                bet_ids=bet_ids,
                matrix=matrix,
                last_updated=datetime.now(timezone.utc),
            )
        
        # Invalid: not symmetric
        with pytest.raises(ValueError, match="must be symmetric"):
            matrix = np.array([
                [1.0, 0.5],
                [0.3, 1.0],  # Not symmetric
            ])
            CorrelationMatrix(
                bet_ids=bet_ids,
                matrix=matrix,
                last_updated=datetime.now(timezone.utc),
            )

    def test_get_correlation(self):
        """Test getting correlation between bets."""
        bet_ids = ["bet1", "bet2", "bet3"]
        matrix = np.array([
            [1.0, 0.5, 0.2],
            [0.5, 1.0, 0.3],
            [0.2, 0.3, 1.0],
        ])
        
        corr_matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=matrix,
            last_updated=datetime.now(timezone.utc),
        )
        
        assert corr_matrix.get_correlation("bet1", "bet2") == 0.5
        assert corr_matrix.get_correlation("bet2", "bet1") == 0.5  # Symmetric
        assert corr_matrix.get_correlation("bet1", "bet3") == 0.2

    def test_get_correlation_not_found(self):
        """Test getting correlation for non-existent bets."""
        bet_ids = ["bet1", "bet2"]
        matrix = np.eye(2)
        
        corr_matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=matrix,
            last_updated=datetime.now(timezone.utc),
        )
        
        # Should return 0.0 for non-existent bets
        assert corr_matrix.get_correlation("bet1", "bet3") == 0.0

    def test_apply_time_decay(self):
        """Test time-based correlation decay."""
        bet_ids = ["bet1", "bet2"]
        matrix = np.array([
            [1.0, 0.5],
            [0.5, 1.0],
        ])
        
        corr_matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=matrix,
            last_updated=datetime.now(timezone.utc),
            decay_factor=0.95,
        )
        
        # Apply 1 hour decay
        corr_matrix.apply_time_decay(1.0)
        
        # Correlation should decay: 0.5 * 0.95^1 ≈ 0.475
        assert corr_matrix.get_correlation("bet1", "bet2") == pytest.approx(0.475, abs=0.01)
        # Diagonal should stay at 1.0
        assert corr_matrix.get_correlation("bet1", "bet1") == 1.0

    def test_to_covariance(self):
        """Test converting to covariance matrix."""
        bet_ids = ["bet1", "bet2"]
        matrix = np.array([
            [1.0, 0.5],
            [0.5, 1.0],
        ])
        
        corr_matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=matrix,
            last_updated=datetime.now(timezone.utc),
        )
        
        variances = np.array([0.1, 0.2])
        cov_matrix = corr_matrix.to_covariance(variances)
        
        assert cov_matrix.shape == (2, 2)
        # Diagonal should be variances
        assert cov_matrix[0, 0] == pytest.approx(0.1)
        assert cov_matrix[1, 1] == pytest.approx(0.2)
