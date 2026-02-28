"""
Unit tests for portfolio optimizer.
"""

from datetime import datetime, timezone
from decimal import Decimal

import numpy as np
import pytest

from polytrader.core.exceptions import OptimizationError
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix
from polytrader.risk.polymarket.kelly.portfolio_optimizer import PortfolioKellyOptimizer


class TestPortfolioKellyOptimizer:
    """Test portfolio Kelly optimizer."""

    def test_optimize_empty(self):
        """Test optimization with no bets."""
        config = KellyConfig()
        optimizer = PortfolioKellyOptimizer(config)
        
        # For empty bets, we can't create a CorrelationMatrix with empty array
        # The optimizer handles empty bets directly
        result = optimizer.optimize([], CorrelationMatrix(bet_ids=[], matrix=np.array([[]]).reshape(0, 0), last_updated=datetime.now(timezone.utc)), np.array([]))
        
        assert len(result) == 0

    def test_optimize_single_bet(self):
        """Test optimization with single bet."""
        config = KellyConfig()
        optimizer = PortfolioKellyOptimizer(config)
        
        bet = ActiveBet(
            bet_id="bet1",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.6"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )
        
        bet_ids = ["bet1"]
        matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=np.array([[1.0]]),
            last_updated=datetime.now(timezone.utc),
        )
        
        variances = np.array([0.1])
        
        result = optimizer.optimize([bet], matrix, variances)
        
        assert len(result) == 1
        assert result[0] >= 0

    def test_optimize_multiple_bets(self):
        """Test optimization with multiple bets."""
        config = KellyConfig(
            max_bet_fraction=0.1,
            max_total_exposure=0.3,
        )
        optimizer = PortfolioKellyOptimizer(config)
        
        bets = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                entry_price=Decimal("0.6"),
                calibrated_probability=0.65 + i * 0.01,  # Increasing edge
                uncertainty=0.1,
                expected_payoff=0.5,
                current_fraction=0.0,
                entry_time=datetime.now(timezone.utc),
            )
            for i in range(3)
        ]
        
        bet_ids = [bet.bet_id for bet in bets]
        matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=np.eye(3),  # Uncorrelated
            last_updated=datetime.now(timezone.utc),
        )
        
        variances = np.array([0.1, 0.1, 0.1])
        
        result = optimizer.optimize(bets, matrix, variances)
        
        assert len(result) == 3
        assert all(f >= 0 for f in result)
        assert np.sum(result) <= config.max_total_exposure

    def test_optimize_validation_error(self):
        """Test optimization with validation errors."""
        config = KellyConfig()
        optimizer = PortfolioKellyOptimizer(config)
        
        bet = ActiveBet(
            bet_id="bet1",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.6"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )
        
        bet_ids = ["bet1"]
        matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=np.array([[1.0]]),
            last_updated=datetime.now(timezone.utc),
        )
        
        # Wrong variance length
        variances = np.array([0.1, 0.2])  # Should be length 1
        
        with pytest.raises(OptimizationError, match="Variance vector length"):
            optimizer.optimize([bet], matrix, variances)

    def test_calculate_expected_return(self):
        """Test expected return calculation."""
        config = KellyConfig()
        optimizer = PortfolioKellyOptimizer(config)
        
        bet = ActiveBet(
            bet_id="bet1",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.6"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )
        
        expected_return = optimizer._calculate_expected_return(bet)
        
        # Should be positive for positive edge
        assert expected_return > 0

    def test_calculate_expected_return_no_edge(self):
        """Test expected return with no edge."""
        config = KellyConfig()
        optimizer = PortfolioKellyOptimizer(config)
        
        bet = ActiveBet(
            bet_id="bet1",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.7"),
            calibrated_probability=0.6,  # Lower than entry = no edge
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )
        
        expected_return = optimizer._calculate_expected_return(bet)
        
        # Should be negative or zero
        assert expected_return <= 0

    def test_optimize_simplified_fallback(self):
        """Test simplified optimization fallback."""
        config = KellyConfig()
        optimizer = PortfolioKellyOptimizer(config)
        
        bets = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                entry_price=Decimal("0.6"),
                calibrated_probability=0.65 + i * 0.01,
                uncertainty=0.1,
                expected_payoff=0.5,
                current_fraction=0.0,
                entry_time=datetime.now(timezone.utc),
            )
            for i in range(2)
        ]
        
        bet_ids = [bet.bet_id for bet in bets]
        matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=np.eye(2),
            last_updated=datetime.now(timezone.utc),
        )
        
        variances = np.array([0.1, 0.1])
        
        # This will use simplified method if scipy fails
        result = optimizer._optimize_simplified(bets, np.array([0.1, 0.1]))
        
        assert len(result) == 2
        assert all(f >= 0 for f in result)
