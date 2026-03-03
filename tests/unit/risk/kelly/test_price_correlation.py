"""
Unit tests for price-based correlation calculation.

Tests the CorrelationEstimator's ability to compute correlations from
actual OHLCV price data.
"""

import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
import numpy as np

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator


class TestPriceCorrelation:
    """Test price-based correlation calculation."""

    def test_calculate_log_returns(self):
        """Test log returns calculation from price series."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        # Perfect doubling sequence: 1, 2, 4, 8
        prices = [
            (datetime.now(timezone.utc), Decimal("1.0")),
            (datetime.now(timezone.utc), Decimal("2.0")),
            (datetime.now(timezone.utc), Decimal("4.0")),
            (datetime.now(timezone.utc), Decimal("8.0")),
        ]
        
        returns = estimator._calculate_log_returns(prices)
        
        # log(2/1) = log(2) ≈ 0.693
        assert len(returns) == 3
        assert abs(returns[0] - math.log(2)) < 0.001
        assert abs(returns[1] - math.log(2)) < 0.001
        assert abs(returns[2] - math.log(2)) < 0.001

    def test_perfectly_correlated_returns(self):
        """Test correlation calculation for perfectly correlated price series."""
        # Two markets with identical price movements
        config = KellyConfig()
        config.correlation_min_observations = 3
        estimator = CorrelationEstimator(config)
        
        # Both markets: 0.5 -> 0.6 -> 0.7 -> 0.8
        prices1 = [
            (datetime.now(timezone.utc), Decimal("0.5")),
            (datetime.now(timezone.utc), Decimal("0.6")),
            (datetime.now(timezone.utc), Decimal("0.7")),
            (datetime.now(timezone.utc), Decimal("0.8")),
        ]
        
        prices2 = [
            (datetime.now(timezone.utc), Decimal("0.5")),
            (datetime.now(timezone.utc), Decimal("0.6")),
            (datetime.now(timezone.utc), Decimal("0.7")),
            (datetime.now(timezone.utc), Decimal("0.8")),
        ]
        
        returns1 = estimator._calculate_log_returns(prices1)
        returns2 = estimator._calculate_log_returns(prices2)
        
        # Calculate correlation
        corr = np.corrcoef(returns1, returns2)[0, 1]
        
        # Should be perfect correlation
        assert abs(corr - 1.0) < 0.001

    def test_negatively_correlated_returns(self):
        """Test correlation for negatively correlated price series."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)

        # Alternating series: when market 1 goes up, market 2 goes down
        prices1 = [
            (datetime.now(timezone.utc), Decimal("0.50")),
            (datetime.now(timezone.utc), Decimal("0.55")),
            (datetime.now(timezone.utc), Decimal("0.48")),
            (datetime.now(timezone.utc), Decimal("0.56")),
            (datetime.now(timezone.utc), Decimal("0.47")),
            (datetime.now(timezone.utc), Decimal("0.58")),
        ]

        prices2 = [
            (datetime.now(timezone.utc), Decimal("0.50")),
            (datetime.now(timezone.utc), Decimal("0.44")),
            (datetime.now(timezone.utc), Decimal("0.52")),
            (datetime.now(timezone.utc), Decimal("0.43")),
            (datetime.now(timezone.utc), Decimal("0.54")),
            (datetime.now(timezone.utc), Decimal("0.42")),
        ]

        returns1 = estimator._calculate_log_returns(prices1)
        returns2 = estimator._calculate_log_returns(prices2)

        corr = np.corrcoef(returns1, returns2)[0, 1]

        # Should be strongly negative correlation
        assert corr < -0.8

    def test_uncorrelated_returns_large_sample(self):
        """Test correlation for uncorrelated price series with larger sample."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)

        # Generate longer random-walk series to reduce sample noise
        np.random.seed(42)
        n = 50
        base_time = datetime.now(timezone.utc)
        prices1 = [(base_time + timedelta(hours=i), Decimal(str(round(0.5 + np.random.randn() * 0.01, 4)))) for i in range(n)]
        prices2 = [(base_time + timedelta(hours=i), Decimal(str(round(0.5 + np.random.randn() * 0.01, 4)))) for i in range(n)]

        returns1 = estimator._calculate_log_returns(prices1)
        returns2 = estimator._calculate_log_returns(prices2)

        corr = np.corrcoef(returns1, returns2)[0, 1]

        # Should be low correlation for independent series
        assert abs(corr) < 0.4

    def test_insufficient_data_returns_none(self):
        """Test that insufficient price data returns None."""
        config = KellyConfig()
        config.correlation_min_observations = 20
        estimator = CorrelationEstimator(config)
        
        market1 = Market(
            id="market1",
            question="Test 1",
            category="politics",
        )
        market2 = Market(
            id="market2",
            question="Test 2",
            category="politics",
        )
        
        # Without database, should return None
        corr = estimator.compute_price_correlation(
            "market1", "market2", market1, market2
        )
        
        assert corr is None

    def test_category_defaults_fallback(self):
        """Test that category defaults are used when price data unavailable."""
        config = KellyConfig()
        config.use_price_based_correlation = False  # Disable price-based
        estimator = CorrelationEstimator(config)

        market1 = Market(
            id="market1",
            question="Trump wins 2024",
            category="politics",
        )
        market2 = Market(
            id="market2",
            question="Trump approval rating",
            category="politics",
        )

        # Should use keyword override (both have "trump")
        corr = estimator.category_defaults.estimate_correlation(market1, market2)

        # Should be high due to keyword match (0.8 for trump-trump)
        assert corr >= 0.7

    def test_keyword_matching_increases_correlation(self):
        """Test that keyword matching gives higher correlation than category alone."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        # Both have "trump" keyword
        market1 = Market(
            id="market1",
            question="Trump wins 2024",
            category="politics",
        )
        market2 = Market(
            id="market2",
            question="Trump approval rating above 50%",
            category="politics",
        )
        
        corr = estimator.category_defaults.estimate_correlation(market1, market2)
        
        # Should be very high due to keyword match
        assert corr >= 0.7
        
        # Compare to generic politics markets
        market3 = Market(
            id="market3",
            question="Senate control",
            category="politics",
        )
        market4 = Market(
            id="market4",
            question="House majority",
            category="politics",
        )
        
        corr_generic = estimator.category_defaults.estimate_correlation(market3, market4)
        
        # Keyword match should be higher than category alone
        assert corr > corr_generic


class TestTimestampAlignment:
    """Test the new timestamp-aligned correlation computation."""

    def test_aligned_correlation_with_common_timestamps(self):
        """Aligned correlation should work when both series share timestamps."""
        config = KellyConfig()
        config.correlation_min_observations = 5
        estimator = CorrelationEstimator(config)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        # Both markets have prices at the same hourly timestamps
        # Market 1: goes up, Market 2: goes up => positive correlation
        prices1 = [(base + timedelta(hours=i), Decimal(str(0.5 + i * 0.01))) for i in range(30)]
        prices2 = [(base + timedelta(hours=i), Decimal(str(0.3 + i * 0.02))) for i in range(30)]

        result = estimator._compute_aligned_correlation(prices1, prices2)
        assert result is not None
        corr, n_obs, p_value = result
        assert corr > 0.5  # Strongly positive
        assert n_obs >= 5
        assert p_value < 0.01

    def test_aligned_correlation_with_mismatched_timestamps(self):
        """Markets with different bar timestamps should align by common hours."""
        config = KellyConfig()
        config.correlation_min_observations = 5
        estimator = CorrelationEstimator(config)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        # Market 1: bars at hours 0,1,2,3,...29
        prices1 = [(base + timedelta(hours=i), Decimal(str(0.5 + i * 0.01))) for i in range(30)]
        # Market 2: bars at hours 0,2,4,6,...28 (every other hour)
        prices2 = [(base + timedelta(hours=i * 2), Decimal(str(0.3 + i * 0.02))) for i in range(15)]

        result = estimator._compute_aligned_correlation(prices1, prices2)
        assert result is not None
        corr, n_obs, _ = result
        # Should still find correlation from common timestamps
        assert n_obs >= 5
        assert corr > 0  # Both trending up

    def test_aligned_correlation_insufficient_overlap(self):
        """Should return None when too few common timestamps."""
        config = KellyConfig()
        config.correlation_min_observations = 24
        estimator = CorrelationEstimator(config)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        # Market 1: hours 0-9 only
        prices1 = [(base + timedelta(hours=i), Decimal("0.5")) for i in range(10)]
        # Market 2: hours 100-109 (no overlap)
        prices2 = [(base + timedelta(hours=100 + i), Decimal("0.5")) for i in range(10)]

        result = estimator._compute_aligned_correlation(prices1, prices2)
        assert result is None

    def test_daily_fallback_when_hourly_insufficient(self):
        """Should fall back to daily alignment when hourly overlap is too small."""
        config = KellyConfig()
        config.correlation_min_observations = 10
        estimator = CorrelationEstimator(config)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        # Market 1: one bar per day at hour 0 for 30 days
        prices1 = [(base + timedelta(days=i), Decimal(str(0.5 + i * 0.005))) for i in range(30)]
        # Market 2: one bar per day at hour 12 for 30 days (different hour, same date)
        prices2 = [(base + timedelta(days=i, hours=12), Decimal(str(0.3 + i * 0.01))) for i in range(30)]

        # Hourly alignment would fail (no common hours), but daily should work
        result = estimator._compute_aligned_correlation(prices1, prices2)
        assert result is not None
        corr, n_obs, _ = result
        assert n_obs >= 10

    def test_pvalue_rejection(self):
        """Correlation with high p-value should be rejected."""
        config = KellyConfig()
        config.correlation_min_observations = 5
        estimator = CorrelationEstimator(config)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        # Generate truly independent random walks — should have high p-value
        np.random.seed(123)
        n = 10
        prices1 = [
            (base + timedelta(hours=i), Decimal(str(round(0.5 + np.cumsum(np.random.randn(1))[0] * 0.001, 6))))
            for i in range(n)
        ]
        prices2 = [
            (base + timedelta(hours=i), Decimal(str(round(0.5 + np.cumsum(np.random.randn(1))[0] * 0.001, 6))))
            for i in range(n)
        ]

        result = estimator._compute_aligned_correlation(prices1, prices2)
        # With only 10 points and independent data, p-value should be high
        # Result may be None (rejected) or have high p-value
        if result is not None:
            _, _, p_value = result
            assert p_value <= 0.01  # If it passed, p-value must be under threshold


class TestCorrelationCaching:
    """Test correlation caching and time decay."""

    def test_correlation_cached(self):
        """Test that correlations are cached."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        from polytrader.risk.polymarket.kelly.models import ActiveBet
        
        bet1 = ActiveBet(
            bet_id="bet1",
            market_id="market1",
            outcome_id="yes",
            entry_price=Decimal("0.5"),
            calibrated_probability=0.5,
            uncertainty=0.1,
            expected_payoff=0.0,
            current_fraction=0.0,
            entry_time=datetime.now(timezone.utc),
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
            entry_time=datetime.now(timezone.utc),
        )
        
        market1 = Market(id="market1", question="Test 1", category="politics")
        market2 = Market(id="market2", question="Test 2", category="politics")
        
        markets = {"market1": market1, "market2": market2}
        
        # First call
        corr1 = estimator._estimate_pairwise_correlation(bet1, bet2, markets)
        
        # Second call should use cache
        corr2 = estimator._estimate_pairwise_correlation(bet1, bet2, markets)
        
        assert corr1 == pytest.approx(corr2)
        
        # Check cache exists
        cache_key = tuple(sorted(["bet1", "bet2"]))
        assert cache_key in estimator._correlation_cache

    def test_cache_clear(self):
        """Test cache clearing."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        # Add some cache entries
        estimator._correlation_cache[("bet1", "bet2")] = (0.5, datetime.now(timezone.utc))
        estimator._correlation_cache[("bet3", "bet4")] = (0.7, datetime.now(timezone.utc))
        
        assert len(estimator._correlation_cache) == 2
        
        # Clear cache
        estimator.clear_cache()
        
        assert len(estimator._correlation_cache) == 0


class TestBatchCorrelationFromPrices:
    """Test estimate_correlation_matrix_from_prices (batch path for monitor)."""

    def test_empty_bet_ids_returns_empty_matrix(self):
        """Empty input should return 0x0 matrix."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        result = estimator.estimate_correlation_matrix_from_prices(
            bet_ids=[], prices_by_market={}, markets={},
        )
        assert result.bet_ids == []
        assert result.matrix.shape == (0, 0)

    def test_single_market_returns_identity(self):
        """Single market should return 1x1 identity matrix."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        prices = [(base + timedelta(hours=i), Decimal(str(0.5 + i * 0.01))) for i in range(30)]

        result = estimator.estimate_correlation_matrix_from_prices(
            bet_ids=["m1"],
            prices_by_market={"m1": prices},
            markets={},
        )
        assert result.matrix.shape == (1, 1)
        assert result.matrix[0, 0] == 1.0

    def test_two_correlated_markets(self):
        """Two markets trending in the same direction should show positive correlation."""
        config = KellyConfig()
        config.correlation_min_observations = 5
        estimator = CorrelationEstimator(config)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        # Both markets trend up at different rates
        prices_m1 = [(base + timedelta(hours=i), Decimal(str(0.5 + i * 0.01))) for i in range(30)]
        prices_m2 = [(base + timedelta(hours=i), Decimal(str(0.3 + i * 0.02))) for i in range(30)]

        result = estimator.estimate_correlation_matrix_from_prices(
            bet_ids=["m1", "m2"],
            prices_by_market={"m1": prices_m1, "m2": prices_m2},
            markets={},
        )

        assert result.matrix.shape == (2, 2)
        assert result.matrix[0, 0] == 1.0
        assert result.matrix[1, 1] == 1.0
        assert result.matrix[0, 1] > 0.5, f"Expected positive correlation, got {result.matrix[0, 1]}"
        assert result.matrix[0, 1] == result.matrix[1, 0], "Matrix should be symmetric"

    def test_missing_price_data_falls_back_to_category(self):
        """Markets without price data should fall back to category defaults."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)

        market1 = Market(id="m1", question="Trump wins 2024", category="politics")
        market2 = Market(id="m2", question="Trump approval rating", category="politics")

        result = estimator.estimate_correlation_matrix_from_prices(
            bet_ids=["m1", "m2"],
            prices_by_market={},  # No price data at all
            markets={"m1": market1, "m2": market2},
        )

        # Should use category/keyword defaults (both "trump" → high corr)
        assert result.matrix[0, 1] > 0.0, "Should have non-zero correlation from category defaults"

    def test_does_not_touch_database(self):
        """Batch method should not query the database."""
        from unittest.mock import Mock

        config = KellyConfig()
        mock_db = Mock()
        estimator = CorrelationEstimator(config, database=mock_db)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        prices = [(base + timedelta(hours=i), Decimal(str(0.5 + i * 0.01))) for i in range(30)]

        estimator.estimate_correlation_matrix_from_prices(
            bet_ids=["m1", "m2"],
            prices_by_market={"m1": prices, "m2": prices},
            markets={},
        )

        # DB should not have been called
        mock_db.session.assert_not_called()

    def test_three_markets_mixed_correlation(self):
        """Three markets: M1/M2 share a common noise driver, M3 shares its inverse."""
        config = KellyConfig()
        config.correlation_min_observations = 5
        estimator = CorrelationEstimator(config)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        n = 50
        np.random.seed(42)

        # Common noise driver
        common_noise = np.random.randn(n) * 0.02

        # M1 and M2 move with the common factor (positive correlation)
        m1_prices = np.cumprod(1 + common_noise + np.random.randn(n) * 0.005) * 0.5
        m2_prices = np.cumprod(1 + common_noise * 0.8 + np.random.randn(n) * 0.005) * 0.3
        # M3 moves AGAINST the common factor (negative correlation)
        m3_prices = np.cumprod(1 - common_noise + np.random.randn(n) * 0.005) * 0.8

        prices_m1 = [(base + timedelta(hours=i), Decimal(str(round(float(m1_prices[i]), 6)))) for i in range(n)]
        prices_m2 = [(base + timedelta(hours=i), Decimal(str(round(float(m2_prices[i]), 6)))) for i in range(n)]
        prices_m3 = [(base + timedelta(hours=i), Decimal(str(round(float(m3_prices[i]), 6)))) for i in range(n)]

        result = estimator.estimate_correlation_matrix_from_prices(
            bet_ids=["m1", "m2", "m3"],
            prices_by_market={"m1": prices_m1, "m2": prices_m2, "m3": prices_m3},
            markets={},
        )

        assert result.matrix.shape == (3, 3)
        for i in range(3):
            assert result.matrix[i, i] == 1.0
        # M1-M2: shared factor → positive correlation
        assert result.matrix[0, 1] > 0.3, f"Expected positive M1-M2 correlation, got {result.matrix[0, 1]}"
        # M1-M3: opposite factor → negative correlation
        assert result.matrix[0, 2] < -0.3, f"Expected negative M1-M3 correlation, got {result.matrix[0, 2]}"

    def test_matrix_symmetry(self):
        """Result matrix should be symmetric."""
        config = KellyConfig()
        config.correlation_min_observations = 5
        estimator = CorrelationEstimator(config)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        prices = {
            f"m{k}": [(base + timedelta(hours=i), Decimal(str(0.5 + i * 0.01 * (k + 1))))
                       for i in range(30)]
            for k in range(4)
        }

        result = estimator.estimate_correlation_matrix_from_prices(
            bet_ids=list(prices.keys()),
            prices_by_market=prices,
            markets={},
        )

        n = result.matrix.shape[0]
        for i in range(n):
            for j in range(n):
                assert result.matrix[i, j] == pytest.approx(result.matrix[j, i]), \
                    f"Matrix not symmetric at [{i},{j}]"

    def test_bet_ids_preserved_in_result(self):
        """Result should have the same bet_ids as input."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)

        ids = ["market_abc", "market_def", "market_ghi"]
        result = estimator.estimate_correlation_matrix_from_prices(
            bet_ids=ids,
            prices_by_market={},
            markets={},
        )

        assert result.bet_ids == ids


class TestRegimeAdjustments:
    """Regression tests for regime adjustment formula (D1 fix)."""

    def test_crisis_shifts_positive_correlation_toward_one(self):
        """Positive correlation should increase in crisis."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        estimator.set_regime("crisis")

        matrix = np.array([[1.0, 0.3], [0.3, 1.0]])
        adjusted = estimator._apply_regime_adjustments(matrix.copy())

        # 0.3 + 0.5 * (1.0 - 0.3) = 0.65
        assert adjusted[0, 1] == pytest.approx(0.65, abs=0.01)
        assert adjusted[1, 0] == pytest.approx(0.65, abs=0.01)

    def test_crisis_shifts_negative_correlation_toward_plus_one(self):
        """Negative correlations should move toward +1.0 in crisis, NOT toward -1.0.

        This is the key regression test: the old formula used np.sign() which
        pushed -0.3 toward -1.0 (wrong). Empirically, crisis correlations
        converge toward +1.0 as all assets sell off together.
        """
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        estimator.set_regime("crisis")

        matrix = np.array([[1.0, -0.3], [-0.3, 1.0]])
        adjusted = estimator._apply_regime_adjustments(matrix.copy())

        # -0.3 + 0.5 * (1.0 - (-0.3)) = -0.3 + 0.65 = 0.35
        assert adjusted[0, 1] > 0.0, (
            f"Crisis should flip negative correlation positive, got {adjusted[0, 1]}"
        )
        assert adjusted[0, 1] == pytest.approx(0.35, abs=0.01)

    def test_volatile_shifts_correlation_toward_one(self):
        """Volatile regime should shift 20% toward +1.0."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        estimator.set_regime("volatile")

        matrix = np.array([[1.0, 0.4], [0.4, 1.0]])
        adjusted = estimator._apply_regime_adjustments(matrix.copy())

        # 0.4 + 0.2 * (1.0 - 0.4) = 0.52
        assert adjusted[0, 1] == pytest.approx(0.52, abs=0.01)

    def test_calm_no_adjustment(self):
        """Calm regime should not change correlations."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        estimator.set_regime("calm")

        matrix = np.array([[1.0, 0.3], [0.3, 1.0]])
        adjusted = estimator._apply_regime_adjustments(matrix.copy())

        assert np.allclose(adjusted, matrix)

    def test_diagonal_unchanged(self):
        """Diagonal should always remain 1.0."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        estimator.set_regime("crisis")

        matrix = np.array([[1.0, 0.5, -0.2], [0.5, 1.0, 0.1], [-0.2, 0.1, 1.0]])
        adjusted = estimator._apply_regime_adjustments(matrix.copy())

        for i in range(3):
            assert adjusted[i, i] == 1.0


class TestPSDValidation:
    """Tests for positive semi-definiteness enforcement (C4)."""

    def test_already_psd_matrix_unchanged(self):
        """Valid PSD matrix should pass through unchanged."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)

        matrix = np.array([[1.0, 0.5], [0.5, 1.0]])
        result = CorrelationEstimator._ensure_psd(matrix.copy())

        assert np.allclose(result, matrix, atol=1e-10)

    def test_non_psd_matrix_fixed(self):
        """Non-PSD matrix should be clamped to nearest PSD."""
        # Create a non-PSD matrix (has negative eigenvalue)
        matrix = np.array([
            [1.0, 0.9, 0.9],
            [0.9, 1.0, -0.5],
            [0.9, -0.5, 1.0],
        ])
        # Verify it's not PSD
        eigenvalues = np.linalg.eigvalsh(matrix)
        assert min(eigenvalues) < 0, "Test matrix should be non-PSD"

        result = CorrelationEstimator._ensure_psd(matrix)

        # Result should be PSD (Cholesky should succeed)
        np.linalg.cholesky(result)  # Would raise if not PSD

        # Diagonal should be 1.0
        for i in range(3):
            assert result[i, i] == pytest.approx(1.0, abs=1e-10)

        # Should be symmetric
        assert np.allclose(result, result.T, atol=1e-10)

    def test_psd_applied_after_regime_adjustment(self):
        """Regime adjustment + PSD should produce valid matrix."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        estimator.set_regime("crisis")

        # Build a matrix that becomes borderline after crisis shift
        matrix = np.array([
            [1.0, 0.3, -0.8],
            [0.3, 1.0, -0.6],
            [-0.8, -0.6, 1.0],
        ])
        adjusted = estimator._apply_regime_adjustments(matrix.copy())

        # Should be PSD (Cholesky succeeds)
        np.linalg.cholesky(adjusted)

        # Diagonal should be 1.0
        for i in range(3):
            assert adjusted[i, i] == pytest.approx(1.0, abs=1e-10)

    def test_empty_matrix_passes_through(self):
        """Empty matrix should pass through without error."""
        result = CorrelationEstimator._ensure_psd(np.array([]).reshape(0, 0))
        assert result.size == 0


class TestGapRegularity:
    """Tests for sparse market gap regularity check (C2)."""

    def test_regular_hourly_data_accepted(self):
        """Regularly spaced hourly data should be accepted."""
        config = KellyConfig()
        config.correlation_min_observations = 5
        estimator = CorrelationEstimator(config)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        # Regular hourly data (both markets)
        prices1 = [(base + timedelta(hours=i), Decimal(str(0.5 + i * 0.01))) for i in range(30)]
        prices2 = [(base + timedelta(hours=i), Decimal(str(0.3 + i * 0.02))) for i in range(30)]

        result = estimator._correlate_by_key(
            prices1, prices2, min_observations=5,
            key_fn=lambda ts: ts.replace(minute=0, second=0, microsecond=0),
        )
        assert result is not None, "Regular hourly data should produce a correlation"

    def test_very_sparse_data_rejected(self):
        """Two illiquid markets with bursty trading should be rejected.

        Pattern: bursts of two consecutive hours separated by huge jumps.
        Gaps: [1,9, 1,29, 1,49, 1,59, 1] — median=1, but 4/9 gaps > 3x median
        (= 44% > 40% threshold).  Signature of illiquid markets that only trade
        around events, creating artificial correlation.
        """
        config = KellyConfig()
        config.correlation_min_observations = 5
        estimator = CorrelationEstimator(config)

        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        sparse_hours = [0, 1, 10, 11, 40, 41, 90, 91, 150, 151]
        prices1 = [(base + timedelta(hours=h), Decimal(str(0.5 + h * 0.001))) for h in sparse_hours]
        prices2 = [(base + timedelta(hours=h), Decimal(str(0.3 + h * 0.002))) for h in sparse_hours]

        result = estimator._correlate_by_key(
            prices1, prices2, min_observations=5,
            key_fn=lambda ts: ts.replace(minute=0, second=0, microsecond=0),
        )
        assert result is None, "Bursty/irregular data should be rejected"


class TestKeywordMatching:
    """Regression tests for keyword substring matching fix (D2)."""

    def test_eth_does_not_match_method(self):
        """'eth' keyword should NOT match the word 'method'."""
        from polytrader.risk.polymarket.kelly.category_defaults import CategoryCorrelationDefaults

        defaults = CategoryCorrelationDefaults()
        keywords = defaults._extract_keywords("What method will be used?")
        assert "eth" not in keywords

    def test_trump_does_not_match_trumpet(self):
        """'trump' keyword should NOT match the word 'trumpet'."""
        from polytrader.risk.polymarket.kelly.category_defaults import CategoryCorrelationDefaults

        defaults = CategoryCorrelationDefaults()
        keywords = defaults._extract_keywords("Will the trumpet sound?")
        assert "trump" not in keywords

    def test_exact_keyword_match_works(self):
        """Exact keyword matches should still work."""
        from polytrader.risk.polymarket.kelly.category_defaults import CategoryCorrelationDefaults

        defaults = CategoryCorrelationDefaults()
        keywords = defaults._extract_keywords("Will Trump win the election?")
        assert "trump" in keywords
        assert "election" in keywords

    def test_bitcoin_exact_match(self):
        """'bitcoin' keyword should match the word 'bitcoin' exactly."""
        from polytrader.risk.polymarket.kelly.category_defaults import CategoryCorrelationDefaults

        defaults = CategoryCorrelationDefaults()
        keywords = defaults._extract_keywords("Will Bitcoin reach 100k?")
        assert "bitcoin" in keywords

    def test_punctuation_stripped_before_matching(self):
        """Punctuation should be stripped so 'trump?' matches 'trump'."""
        from polytrader.risk.polymarket.kelly.category_defaults import CategoryCorrelationDefaults

        defaults = CategoryCorrelationDefaults()
        keywords = defaults._extract_keywords("Will Trump? win the election!")
        assert "trump" in keywords


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
