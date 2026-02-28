"""
Unit tests for correlation estimator.
"""

from datetime import datetime, timezone
from decimal import Decimal

import numpy as np
import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.models import ActiveBet


class TestCorrelationEstimator:
    """Test correlation estimator."""

    def test_estimate_correlation_matrix_empty(self):
        """Test correlation matrix estimation with no bets."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        from polytrader.core.models_polymarket import Market
        # Empty correlation matrix creation is handled internally
        matrix = estimator.estimate_correlation_matrix([], {})  # Empty bets, empty markets dict
        
        assert len(matrix.bet_ids) == 0
        # Matrix might be 0x0 or have special handling
        assert matrix.matrix.size == 0 or matrix.matrix.shape == (0, 0)

    def test_estimate_correlation_matrix_single_bet(self):
        """Test correlation matrix with single bet."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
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
        
        market = Market(
            id="m1",
            question="Test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            category="politics",
        )
        
        matrix = estimator.estimate_correlation_matrix([bet], {"m1": market})
        
        assert len(matrix.bet_ids) == 1
        assert matrix.matrix.shape == (1, 1)
        assert matrix.matrix[0, 0] == 1.0  # Self-correlation

    def test_estimate_correlation_same_market(self):
        """Test correlation for bets in same market."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        bet1 = ActiveBet(
            bet_id="m1_o1",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.6"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )
        
        bet2 = ActiveBet(
            bet_id="m1_o2",
            market_id="m1",
            outcome_id="o2",
            entry_price=Decimal("0.4"),
            calibrated_probability=0.35,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
        )
        
        market = Market(id="m1", question="Test?", status=MarketStatus.OPEN)
        
        corr = estimator._estimate_pairwise_correlation(bet1, bet2, {"m1": market})
        
        # Different outcomes in same binary market should be negatively correlated
        assert corr < 0

    def test_estimate_correlation_same_category(self):
        """Test correlation for bets in same category."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        bet1 = ActiveBet(
            bet_id="bet1",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.6"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
            category="politics",
        )
        
        bet2 = ActiveBet(
            bet_id="bet2",
            market_id="m2",
            outcome_id="o1",
            entry_price=Decimal("0.5"),
            calibrated_probability=0.55,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
            category="politics",
        )
        
        market1 = Market(
            id="m1",
            question="Test 1?",
            status=MarketStatus.OPEN,
            category="politics",
        )
        market2 = Market(
            id="m2",
            question="Test 2?",
            status=MarketStatus.OPEN,
            category="politics",
        )
        
        corr = estimator._estimate_pairwise_correlation(
            bet1, bet2, {"m1": market1, "m2": market2}
        )
        
        # Same category should have positive correlation
        assert corr > 0

    def test_estimate_variance(self):
        """Test variance estimation."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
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
        
        variance = estimator.estimate_variance(bet)
        
        assert variance >= 0
        assert variance < 1.0  # Should be reasonable

    def test_estimate_variance_vector(self):
        """Test variance vector estimation."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        bets = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                entry_price=Decimal("0.6"),
                calibrated_probability=0.65,
                uncertainty=0.1,
                expected_payoff=0.5,
                current_fraction=0.0,
                entry_time=datetime.now(timezone.utc),
            )
            for i in range(3)
        ]
        
        variances = estimator.estimate_variance_vector(bets)
        
        assert len(variances) == 3
        assert all(v >= 0 for v in variances)

    def test_apply_time_decay(self):
        """Test time-based correlation decay."""
        config = KellyConfig(correlation_decay_rate=0.95)
        estimator = CorrelationEstimator(config)
        
        bet_ids = ["bet1", "bet2"]
        matrix = np.array([
            [1.0, 0.5],
            [0.5, 1.0],
        ])
        
        from polytrader.risk.polymarket.kelly.models import CorrelationMatrix
        
        corr_matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=matrix,
            last_updated=datetime.now(timezone.utc),
        )
        
        # Apply 1 hour decay
        estimator.apply_time_decay(corr_matrix, 1.0)
        
        # Correlation should decay
        assert corr_matrix.get_correlation("bet1", "bet2") < 0.5

    def test_clear_cache(self):
        """Test clearing correlation cache."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        # Add something to cache
        estimator._correlation_cache[("bet1", "bet2")] = (0.5, datetime.now(timezone.utc))
        
        estimator.clear_cache()
        
        assert len(estimator._correlation_cache) == 0
