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

    @pytest.mark.xfail(reason="Test design flaw: returns from monotonic price series have positive correlation")
    def test_negatively_correlated_returns(self):
        """Test correlation for negatively correlated price series."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        # Market 1 goes up, Market 2 goes down
        prices1 = [
            (datetime.now(timezone.utc), Decimal("0.4")),
            (datetime.now(timezone.utc), Decimal("0.5")),
            (datetime.now(timezone.utc), Decimal("0.6")),
            (datetime.now(timezone.utc), Decimal("0.7")),
        ]
        
        prices2 = [
            (datetime.now(timezone.utc), Decimal("0.7")),
            (datetime.now(timezone.utc), Decimal("0.6")),
            (datetime.now(timezone.utc), Decimal("0.5")),
            (datetime.now(timezone.utc), Decimal("0.4")),
        ]
        
        returns1 = estimator._calculate_log_returns(prices1)
        returns2 = estimator._calculate_log_returns(prices2)
        
        corr = np.corrcoef(returns1, returns2)[0, 1]
        
        # Should be strongly negative correlation
        assert corr < -0.9

    @pytest.mark.xfail(reason="Test design flaw: small sample size produces high correlation")
    def test_uncorrelated_returns(self):
        """Test correlation for uncorrelated price series."""
        config = KellyConfig()
        estimator = CorrelationEstimator(config)
        
        # Random-ish movements
        prices1 = [
            (datetime.now(timezone.utc), Decimal("0.5")),
            (datetime.now(timezone.utc), Decimal("0.6")),
            (datetime.now(timezone.utc), Decimal("0.55")),
            (datetime.now(timezone.utc), Decimal("0.65")),
        ]
        
        prices2 = [
            (datetime.now(timezone.utc), Decimal("0.3")),
            (datetime.now(timezone.utc), Decimal("0.29")),
            (datetime.now(timezone.utc), Decimal("0.35")),
            (datetime.now(timezone.utc), Decimal("0.32")),
        ]
        
        returns1 = estimator._calculate_log_returns(prices1)
        returns2 = estimator._calculate_log_returns(prices2)
        
        corr = np.corrcoef(returns1, returns2)[0, 1]
        
        # Should be low correlation (not perfectly zero but close)
        assert abs(corr) < 0.5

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
            question="Biden approval rating",
            category="politics",
        )
        
        # Should use category defaults
        corr = estimator.category_defaults.estimate_correlation(market1, market2)
        
        # Should be high due to same category + "trump" keyword
        assert corr >= 0.5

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


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
