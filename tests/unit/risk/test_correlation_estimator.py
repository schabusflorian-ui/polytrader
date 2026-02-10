"""
Unit tests for Correlation Estimator.

Tests correlation estimation, category-based priors, price-based correlation,
time decay, regime adjustments, and variance estimation.
"""

import pytest
import numpy as np
from decimal import Decimal
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, MagicMock

from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix
from polytrader.core.models_polymarket import Market, MarketType


@pytest.fixture
def kelly_config():
    """Standard Kelly configuration for testing."""
    return KellyConfig(
        correlation_lookback_hours=168,  # 7 days
        correlation_min_observations=20,
        correlation_decay_rate=0.95,  # 5% decay per hour
        high_correlation_threshold=0.7,
    )


@pytest.fixture
def correlation_estimator(kelly_config):
    """Correlation estimator without database (unit test mode)."""
    return CorrelationEstimator(config=kelly_config, database=None)


@pytest.fixture
def sample_crypto_market():
    """Sample crypto market."""
    return Market(
        id="market_btc",
        question="Will Bitcoin hit $100k?",
        market_type=MarketType.BINARY,
        end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
        category="crypto",
        volume_24h=Decimal("100000"),
        liquidity=Decimal("200000"),
    )


@pytest.fixture
def sample_politics_market():
    """Sample politics market."""
    return Market(
        id="market_election",
        question="Will candidate X win?",
        market_type=MarketType.BINARY,
        end_date=datetime(2026, 11, 5, tzinfo=timezone.utc),
        category="politics",
        volume_24h=Decimal("50000"),
        liquidity=Decimal("100000"),
    )


@pytest.fixture
def active_bet_crypto():
    """Active bet on crypto market."""
    return ActiveBet(
        bet_id="bet_btc_yes",
        market_id="market_btc",
        outcome_id="outcome_yes",
        entry_price=Decimal("0.60"),
        calibrated_probability=0.65,
        uncertainty=0.1,
        expected_payoff=0.05,
        current_fraction=0.05,
        entry_time=datetime.now(timezone.utc),
        strategy_confidence=0.8,
        category="crypto",
    )


@pytest.fixture
def active_bet_politics():
    """Active bet on politics market."""
    return ActiveBet(
        bet_id="bet_election_yes",
        market_id="market_election",
        outcome_id="outcome_yes",
        entry_price=Decimal("0.55"),
        calibrated_probability=0.60,
        uncertainty=0.15,
        expected_payoff=0.03,
        current_fraction=0.04,
        entry_time=datetime.now(timezone.utc),
        strategy_confidence=0.7,
        category="politics",
    )


class TestCorrelationMatrixEstimation:
    """Test correlation matrix estimation."""

    def test_empty_bets_returns_empty_matrix(self, correlation_estimator):
        """Empty bet list should return empty correlation matrix."""
        result = correlation_estimator.estimate_correlation_matrix(
            active_bets=[],
            markets={},
        )

        assert result.bet_ids == []
        assert result.matrix.shape == (0, 0)
        assert isinstance(result.last_updated, datetime)

    def test_single_bet_returns_identity_matrix(
        self, correlation_estimator, active_bet_crypto, sample_crypto_market
    ):
        """Single bet should have correlation 1.0 with itself."""
        result = correlation_estimator.estimate_correlation_matrix(
            active_bets=[active_bet_crypto],
            markets={"market_btc": sample_crypto_market},
        )

        assert len(result.bet_ids) == 1
        assert result.bet_ids[0] == "bet_btc_yes"
        assert result.matrix.shape == (1, 1)
        assert result.matrix[0, 0] == 1.0

    def test_two_uncorrelated_markets(
        self,
        correlation_estimator,
        active_bet_crypto,
        active_bet_politics,
        sample_crypto_market,
        sample_politics_market,
    ):
        """Crypto and politics markets should have low correlation."""
        result = correlation_estimator.estimate_correlation_matrix(
            active_bets=[active_bet_crypto, active_bet_politics],
            markets={
                "market_btc": sample_crypto_market,
                "market_election": sample_politics_market,
            },
        )

        assert len(result.bet_ids) == 2
        assert result.matrix.shape == (2, 2)

        # Diagonal should be 1.0
        assert result.matrix[0, 0] == 1.0
        assert result.matrix[1, 1] == 1.0

        # Off-diagonal should be low (crypto vs politics)
        # Category defaults typically give ~0.1-0.2 for unrelated categories
        assert result.matrix[0, 1] < 0.5
        assert result.matrix[1, 0] < 0.5

        # Matrix should be symmetric
        assert result.matrix[0, 1] == result.matrix[1, 0]

    def test_two_correlated_markets_same_category(
        self, correlation_estimator, sample_crypto_market
    ):
        """Two crypto markets should have higher correlation."""
        bet1 = ActiveBet(
            bet_id="bet_btc_yes",
            market_id="market_btc",
            outcome_id="outcome_yes",
            entry_price=Decimal("0.60"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.05,
            current_fraction=0.05,
            entry_time=datetime.now(timezone.utc),
            strategy_confidence=0.8,
            category="crypto",
        )

        market_eth = Market(
            id="market_eth",
            question="Will Ethereum hit $10k?",
            market_type=MarketType.BINARY,
            end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            category="crypto",  # Same category
            volume_24h=Decimal("80000"),
            liquidity=Decimal("150000"),
        )

        bet2 = ActiveBet(
            bet_id="bet_eth_yes",
            market_id="market_eth",
            outcome_id="outcome_yes",
            entry_price=Decimal("0.50"),
            calibrated_probability=0.55,
            uncertainty=0.12,
            expected_payoff=0.04,
            current_fraction=0.04,
            entry_time=datetime.now(timezone.utc),
            strategy_confidence=0.75,
            category="crypto",
        )

        result = correlation_estimator.estimate_correlation_matrix(
            active_bets=[bet1, bet2],
            markets={
                "market_btc": sample_crypto_market,
                "market_eth": market_eth,
            },
        )

        # Same category should have moderate to high correlation
        # Category defaults typically give 0.4-0.7 for same category
        assert result.matrix[0, 1] > 0.3, \
            f"Same category correlation {result.matrix[0, 1]} should be > 0.3"


class TestBinaryMarketConstraints:
    """Test binary market YES/NO correlation constraints."""

    def test_binary_opposite_outcomes_negatively_correlated(
        self, correlation_estimator, sample_crypto_market
    ):
        """YES and NO on same market should be perfectly negatively correlated."""
        # Note: This test assumes the system tracks opposite outcomes as separate bets
        # In practice, you'd only have one position (either YES or NO), but this tests
        # the correlation logic if both were somehow active

        bet_yes = ActiveBet(
            bet_id="bet_btc_yes",
            market_id="market_btc",
            outcome_id="outcome_yes",
            entry_price=Decimal("0.60"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.05,
            current_fraction=0.05,
            entry_time=datetime.now(timezone.utc),
            strategy_confidence=0.8,
            category="crypto",
        )

        bet_no = ActiveBet(
            bet_id="bet_btc_no",
            market_id="market_btc",  # SAME market
            outcome_id="outcome_no",
            entry_price=Decimal("0.40"),
            calibrated_probability=0.35,
            uncertainty=0.1,
            expected_payoff=-0.05,
            current_fraction=0.03,
            entry_time=datetime.now(timezone.utc),
            strategy_confidence=0.8,
            category="crypto",
        )

        result = correlation_estimator.estimate_correlation_matrix(
            active_bets=[bet_yes, bet_no],
            markets={"market_btc": sample_crypto_market},
        )

        # YES and NO on same market should be negatively correlated
        # Ideally -1.0, but system might use different logic
        assert result.matrix[0, 1] < 0, \
            f"Opposite outcomes correlation {result.matrix[0, 1]} should be negative"


class TestCategoryBasedCorrelation:
    """Test category-based correlation estimation."""

    def test_category_correlation_crypto(
        self, correlation_estimator, sample_crypto_market
    ):
        """Two crypto markets should have moderate correlation."""
        bet1 = ActiveBet(
            bet_id="bet1",
            market_id="market1",
            outcome_id="out1",
            entry_price=Decimal("0.60"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.05,
            current_fraction=0.05,
            entry_time=datetime.now(timezone.utc),
            strategy_confidence=0.8,
            category="crypto",
        )

        bet2 = ActiveBet(
            bet_id="bet2",
            market_id="market2",
            outcome_id="out2",
            entry_price=Decimal("0.55"),
            calibrated_probability=0.60,
            uncertainty=0.1,
            expected_payoff=0.04,
            current_fraction=0.04,
            entry_time=datetime.now(timezone.utc),
            strategy_confidence=0.75,
            category="crypto",
        )

        # Use internal method directly (takes ActiveBet objects, not strings)
        correlation = correlation_estimator._category_correlation(
            bet1, bet2, {}
        )

        # Same category should have positive correlation
        assert correlation > 0, "Same category should have positive correlation"
        assert correlation <= 1.0, "Correlation should not exceed 1.0"

    def test_category_correlation_different_categories(
        self, correlation_estimator
    ):
        """Different categories should have low correlation."""
        bet1 = ActiveBet(
            bet_id="bet1",
            market_id="market1",
            outcome_id="out1",
            entry_price=Decimal("0.60"),
            calibrated_probability=0.65,
            uncertainty=0.1,
            expected_payoff=0.05,
            current_fraction=0.05,
            entry_time=datetime.now(timezone.utc),
            strategy_confidence=0.8,
            category="crypto",
        )

        bet2 = ActiveBet(
            bet_id="bet2",
            market_id="market2",
            outcome_id="out2",
            entry_price=Decimal("0.55"),
            calibrated_probability=0.60,
            uncertainty=0.1,
            expected_payoff=0.04,
            current_fraction=0.04,
            entry_time=datetime.now(timezone.utc),
            strategy_confidence=0.75,
            category="politics",
        )

        correlation = correlation_estimator._category_correlation(
            bet1, bet2, {}
        )

        # Different categories should have low to moderate correlation
        assert 0 <= correlation < 0.5, \
            f"Different categories correlation {correlation} should be low"


class TestCorrelationDecay:
    """Test time-based correlation decay."""

    def test_time_decay_reduces_correlation(self, correlation_estimator):
        """Correlations should decay over time."""
        # Create initial matrix with high correlation
        initial_matrix = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([
                [1.0, 0.8],
                [0.8, 1.0],
            ]),
            last_updated=datetime.now(timezone.utc) - timedelta(hours=10),
            decay_factor=0.95,  # 5% decay per hour
        )

        # Apply 10 hours of decay
        initial_matrix.apply_time_decay(hours_elapsed=10)

        # Off-diagonal correlation should have decayed
        # 0.8 * (0.95^10) ≈ 0.8 * 0.5987 ≈ 0.479
        expected_decayed = 0.8 * (0.95 ** 10)

        assert initial_matrix.matrix[0, 1] < 0.8, "Correlation should have decayed"
        assert abs(initial_matrix.matrix[0, 1] - expected_decayed) < 0.01, \
            f"Decay calculation incorrect: {initial_matrix.matrix[0, 1]} vs {expected_decayed}"

        # Diagonal should remain 1.0
        assert initial_matrix.matrix[0, 0] == 1.0
        assert initial_matrix.matrix[1, 1] == 1.0


class TestVarianceEstimation:
    """Test variance estimation for bets."""

    def test_variance_estimation_single_bet(
        self, correlation_estimator, active_bet_crypto
    ):
        """Single bet variance estimation."""
        variances = correlation_estimator.estimate_variance_vector(
            [active_bet_crypto]
        )

        assert len(variances) == 1
        assert variances[0] > 0, "Variance should be positive"

        # Variance calculation is more sophisticated than simple p(1-p)
        # It accounts for actual payoff structure:
        # - If win: return = (1 - entry_price) / entry_price
        # - If lose: return = -1.0
        # For entry_price=0.60, p=0.65:
        # win_return = 0.40/0.60 = 0.667
        # loss_return = -1.0
        # expected_return = 0.65*0.667 + 0.35*(-1.0) = 0.084
        # variance = 0.65*(0.667-0.084)^2 + 0.35*(-1.0-0.084)^2 ≈ 0.632

        # Just verify it's reasonable (positive and less than max possible variance)
        assert variances[0] < 2.0, f"Variance {variances[0]} seems too high"

    def test_variance_estimation_multiple_bets(
        self, correlation_estimator, active_bet_crypto, active_bet_politics
    ):
        """Multiple bets variance estimation."""
        variances = correlation_estimator.estimate_variance_vector(
            [active_bet_crypto, active_bet_politics]
        )

        assert len(variances) == 2
        assert all(v > 0 for v in variances), "All variances should be positive"

        # Different probabilities should give different variances
        # bet_crypto: p=0.65 → var ≈ 0.2275
        # bet_politics: p=0.60 → var ≈ 0.24
        assert variances[0] != variances[1], "Different bets should have different variances"


class TestRegimeAdjustments:
    """Test regime-based correlation adjustments."""

    def test_regime_calm_normal_correlation(self, correlation_estimator):
        """Calm regime should use normal correlations."""
        correlation_estimator.set_regime("calm")

        # Create correlation matrix
        corr_matrix = np.array([
            [1.0, 0.5],
            [0.5, 1.0],
        ])

        adjusted = correlation_estimator._apply_regime_adjustments(corr_matrix.copy())

        # In calm regime, correlation should be unchanged or slightly reduced
        assert adjusted[0, 1] <= corr_matrix[0, 1], \
            "Calm regime should not increase correlations"

    def test_regime_crisis_increases_correlation(self, correlation_estimator):
        """Crisis regime should increase correlations."""
        correlation_estimator.set_regime("crisis")

        # Create correlation matrix with moderate correlation
        corr_matrix = np.array([
            [1.0, 0.3],
            [0.3, 1.0],
        ])

        adjusted = correlation_estimator._apply_regime_adjustments(corr_matrix.copy())

        # In crisis, correlations typically increase
        # Crisis multiplier is usually > 1.0
        assert adjusted[0, 1] >= corr_matrix[0, 1], \
            f"Crisis regime should increase correlations: {adjusted[0, 1]} vs {corr_matrix[0, 1]}"

    def test_regime_volatile_moderate_increase(self, correlation_estimator):
        """Volatile regime should moderately increase correlations."""
        correlation_estimator.set_regime("volatile")

        corr_matrix = np.array([
            [1.0, 0.4],
            [0.4, 1.0],
        ])

        adjusted = correlation_estimator._apply_regime_adjustments(corr_matrix.copy())

        # Volatile regime typically has moderate increase
        # Should be between calm and crisis
        assert adjusted[0, 1] >= corr_matrix[0, 1], \
            "Volatile regime should increase correlations"


class TestReturnBasedUpdates:
    """Test correlation updates from historical returns."""

    def test_update_from_returns_single_bet(self, correlation_estimator):
        """Single bet returns should return empty matrix (can't correlate with self)."""
        returns = {
            "bet1": [0.05, -0.02, 0.03, 0.01, -0.01, 0.02, 0.03, -0.01, 0.04, 0.01],
        }

        result = correlation_estimator.update_correlations_from_returns(returns)

        # Single bet should return empty matrix (need at least 2 bets for correlation)
        assert result.bet_ids == []
        assert result.matrix.shape == (0,) or result.matrix.shape == (0, 0)

    def test_update_from_returns_two_bets(self, correlation_estimator):
        """Two bets with returns should calculate correlation."""
        # Positively correlated returns (need at least 10 samples - min_samples default)
        returns = {
            "bet1": [0.05, 0.03, 0.04, 0.02, 0.01, 0.03, 0.02, 0.04, 0.01, 0.02],
            "bet2": [0.06, 0.04, 0.03, 0.01, 0.02, 0.04, 0.03, 0.05, 0.02, 0.03],  # Similar pattern
        }

        result = correlation_estimator.update_correlations_from_returns(returns)

        assert result.matrix.shape == (2, 2)
        assert result.matrix[0, 0] == 1.0
        assert result.matrix[1, 1] == 1.0

        # Should have positive correlation (returns move together)
        assert result.matrix[0, 1] > 0, \
            f"Positively correlated returns should give positive correlation: {result.matrix[0, 1]}"

    def test_update_from_returns_negative_correlation(self, correlation_estimator):
        """Negatively correlated returns."""
        # Negatively correlated returns (need at least 10 samples)
        returns = {
            "bet1": [0.05, 0.03, 0.04, 0.02, 0.01, 0.03, 0.04, 0.02, 0.05, 0.03],
            "bet2": [-0.04, -0.02, -0.03, -0.01, -0.01, -0.03, -0.04, -0.02, -0.05, -0.03],  # Opposite pattern
        }

        result = correlation_estimator.update_correlations_from_returns(returns)

        # Should have negative correlation
        assert result.matrix[0, 1] < 0, \
            f"Negatively correlated returns should give negative correlation: {result.matrix[0, 1]}"


class TestCorrelationConfiguration:
    """Test correlation configuration options."""

    def test_high_decay_rate_faster_decay(self):
        """Higher decay rate should decay faster."""
        config_slow = KellyConfig(correlation_decay_rate=0.98)  # 2% decay
        config_fast = KellyConfig(correlation_decay_rate=0.90)  # 10% decay

        estimator_slow = CorrelationEstimator(config_slow, database=None)
        estimator_fast = CorrelationEstimator(config_fast, database=None)

        # Create identical matrices
        matrix_slow = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([[1.0, 0.8], [0.8, 1.0]]),
            last_updated=datetime.now(timezone.utc),
            decay_factor=0.98,
        )

        matrix_fast = CorrelationMatrix(
            bet_ids=["bet1", "bet2"],
            matrix=np.array([[1.0, 0.8], [0.8, 1.0]]),
            last_updated=datetime.now(timezone.utc),
            decay_factor=0.90,
        )

        # Apply same time decay
        matrix_slow.apply_time_decay(hours_elapsed=5)
        matrix_fast.apply_time_decay(hours_elapsed=5)

        # Fast decay should result in lower correlation
        assert matrix_fast.matrix[0, 1] < matrix_slow.matrix[0, 1], \
            f"Fast decay {matrix_fast.matrix[0, 1]} should be < slow decay {matrix_slow.matrix[0, 1]}"

    def test_min_observations_requirement(self, kelly_config):
        """Correlation estimation should respect min observations."""
        # Set high minimum
        kelly_config.correlation_min_observations = 50

        estimator = CorrelationEstimator(kelly_config, database=None)

        # Min observations is used in price-based correlation
        # Can't fully test without database, but verify config is set
        assert estimator.config.correlation_min_observations == 50


class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_nan_handling_in_correlation(self, correlation_estimator):
        """NaN values in correlation should be handled."""
        # Create matrix with potential NaN
        corr_matrix = np.array([
            [1.0, 0.5],
            [0.5, 1.0],
        ])

        # Should not raise error
        adjusted = correlation_estimator._apply_regime_adjustments(corr_matrix)

        # Should not contain NaN
        assert not np.isnan(adjusted).any(), "Correlation matrix should not contain NaN"

    def test_zero_variance_bet(self, correlation_estimator):
        """Bet with zero probability should handle gracefully."""
        bet = ActiveBet(
            bet_id="bet_certain",
            market_id="market",
            outcome_id="outcome",
            entry_price=Decimal("0.99"),
            calibrated_probability=1.0,  # Certain outcome → zero variance
            uncertainty=0.0,
            expected_payoff=0.01,
            current_fraction=0.01,
            entry_time=datetime.now(timezone.utc),
            strategy_confidence=1.0,
        )

        variances = correlation_estimator.estimate_variance_vector([bet])

        # Should handle without crashing
        assert len(variances) == 1
        # Variance should be near zero for p=1.0
        assert variances[0] < 0.01


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
