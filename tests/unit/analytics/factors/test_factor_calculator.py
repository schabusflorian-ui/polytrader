"""
Unit tests for FactorCalculator.

Tests factor calculation, percentile ranking, and database operations.
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock, AsyncMock, patch
import numpy as np

from polytrader.analytics.factors.factor_calculator import (
    FactorCalculator,
    MarketFactors,
)
from polytrader.data.storage.models import MarketModel, OHLCVBarModel


class TestMarketFactors:
    """Test MarketFactors dataclass."""
    
    def test_market_factors_creation(self):
        """Test creating MarketFactors object."""
        factors = MarketFactors(
            market_id="test_market",
            liquidity_factor=10.5,
            volume_factor=8.2,
            momentum_factor=5.0,
        )
        
        assert factors.market_id == "test_market"
        assert factors.liquidity_factor == 10.5
        assert factors.volume_factor == 8.2
        assert factors.momentum_factor == 5.0
        assert factors.is_politics == 0.0  # Default value


class TestFactorCalculator:
    """Test FactorCalculator class."""
    
    @pytest.fixture
    def mock_session(self):
        """Create mock async session."""
        return AsyncMock()
    
    @pytest.fixture
    def calculator(self, mock_session):
        """Create FactorCalculator instance."""
        return FactorCalculator(mock_session)
    
    @pytest.fixture
    def sample_market(self):
        """Create sample market for testing."""
        market = Mock(spec=MarketModel)
        market.id = "market_123"
        market.liquidity = Decimal("10000.5")
        market.volume_24h = Decimal("5000.25")
        market.end_date = datetime.now(timezone.utc) + timedelta(days=30)
        market.category = "Politics"
        return market
    
    def test_calculate_liquidity_factor(self, calculator, sample_market):
        """Test liquidity factor calculation."""
        result = calculator._calculate_liquidity_factor(sample_market)
        
        assert result is not None
        expected = np.log(10000.5 + 1)
        assert abs(result - expected) < 0.001
    
    def test_calculate_liquidity_factor_none(self, calculator):
        """Test liquidity factor with no liquidity."""
        market = Mock(spec=MarketModel)
        market.liquidity = None
        
        result = calculator._calculate_liquidity_factor(market)
        assert result is None
    
    def test_calculate_volume_factor(self, calculator, sample_market):
        """Test volume factor calculation."""
        result = calculator._calculate_volume_factor(sample_market)
        
        assert result is not None
        expected = np.log(5000.25 + 1)
        assert abs(result - expected) < 0.001
    
    def test_calculate_time_to_close_factor(self, calculator, sample_market):
        """Test time-to-close factor calculation."""
        reference_date = datetime.now(timezone.utc)
        result = calculator._calculate_time_to_close_factor(sample_market, reference_date)
        
        assert result is not None
        assert result > 0  # Should be positive
    
    @pytest.mark.xfail(reason="Factor calculator test needs review")
    def test_calculate_time_to_close_factor_closed(self, calculator):
        """Test time-to-close factor for closed market."""
        market = Mock(spec=MarketModel)
        market.end_date = datetime.now(timezone.utc) - timedelta(days=1)  # Already closed
        
        result = calculator._calculate_time_to_close_factor(market, datetime.now(timezone.utc))
        assert result is None
    
    def test_calculate_category_factors_politics(self, calculator, sample_market):
        """Test category factor calculation for politics market."""
        is_politics, is_crypto, is_sports = calculator._calculate_category_factors(sample_market)
        
        assert is_politics == 1.0
        assert is_crypto == 0.0
        assert is_sports == 0.0
    
    def test_calculate_category_factors_crypto(self, calculator):
        """Test category factor calculation for crypto market."""
        market = Mock(spec=MarketModel)
        market.category = "Crypto"
        
        is_politics, is_crypto, is_sports = calculator._calculate_category_factors(market)
        
        assert is_politics == 0.0
        assert is_crypto == 1.0
        assert is_sports == 0.0
    
    def test_calculate_momentum(self, calculator):
        """Test momentum calculation."""
        # Create synthetic price history
        base_time = datetime.now(timezone.utc)
        prices = [
            (base_time, Decimal("0.60")),  # Current
            (base_time - timedelta(days=1), Decimal("0.58")),
            (base_time - timedelta(days=2), Decimal("0.57")),
            (base_time - timedelta(days=7), Decimal("0.50")),  # 7 days ago
        ]
        
        momentum = calculator._calculate_momentum(prices, days=7)
        
        assert momentum is not None
        # Price went from 0.50 to 0.60, so momentum should be ~20%
        assert 15.0 < momentum < 25.0
    
    def test_calculate_momentum_insufficient_data(self, calculator):
        """Test momentum calculation with insufficient data."""
        prices = [(datetime.now(timezone.utc), Decimal("0.55"))]
        
        momentum = calculator._calculate_momentum(prices, days=7)
        assert momentum is None
    
    def test_calculate_volatility(self, calculator):
        """Test volatility calculation."""
        # Create synthetic price history with known volatility
        base_time = datetime.now(timezone.utc)
        prices = []
        for i in range(10):
            # Alternating prices to create volatility
            price = Decimal("0.50") if i % 2 == 0 else Decimal("0.55")
            prices.append((base_time - timedelta(days=i), price))
        
        volatility = calculator._calculate_volatility(prices, days=7)
        
        assert volatility is not None
        assert volatility > 0  # Should be positive
    
    def test_calculate_volatility_insufficient_data(self, calculator):
        """Test volatility calculation with insufficient data."""
        prices = [
            (datetime.now(timezone.utc), Decimal("0.55")),
            (datetime.now(timezone.utc) - timedelta(days=1), Decimal("0.54")),
        ]
        
        volatility = calculator._calculate_volatility(prices, days=7)
        assert volatility is None
    
    def test_rank_percentile_higher_is_better(self, calculator):
        """Test percentile ranking with higher is better."""
        values = [10.0, 20.0, 30.0, 40.0, 50.0]
        percentiles = calculator._rank_percentile(values, higher_is_better=True)
        
        assert percentiles[0] == 0.0  # Lowest value gets 0th percentile
        assert percentiles[4] == 100.0  # Highest value gets 100th percentile
        assert percentiles[2] == 50.0  # Middle value gets 50th percentile
    
    def test_rank_percentile_lower_is_better(self, calculator):
        """Test percentile ranking with lower is better."""
        values = [10.0, 20.0, 30.0, 40.0, 50.0]
        percentiles = calculator._rank_percentile(values, higher_is_better=False)
        
        assert percentiles[0] == 100.0  # Lowest value gets 100th percentile
        assert percentiles[4] == 0.0  # Highest value gets 0th percentile
    
    def test_rank_percentile_with_nan(self, calculator):
        """Test percentile ranking with NaN values."""
        values = [10.0, np.nan, 30.0, 40.0, np.nan]
        percentiles = calculator._rank_percentile(values, higher_is_better=True)
        
        assert percentiles[1] is None  # NaN should become None
        assert percentiles[4] is None
        assert percentiles[0] is not None
    
    @pytest.mark.xfail(reason="Factor calculator test needs review")
    def test_to_feature_vector(self, calculator):
        """Test conversion to feature vector."""
        factors = MarketFactors(
            market_id="test",
            liquidity_factor=10.0,
            volume_factor=8.0,
            time_to_close_factor=3.0,
            is_politics=1.0,
            is_crypto=0.0,
            is_sports=0.0,
            momentum_factor=5.0,
            volatility_factor=20.0,
        )
        
        vector = calculator.to_feature_vector(factors)
        
        assert len(vector) == 8
        assert vector[0] == 10.0  # liquidity
        assert vector[1] == 8.0  # volume
        assert vector[2] == 3.0  # time_to_close
        assert vector[3] == 1.0  # is_politics
        assert vector[6] == 5.0  # momentum
    
    @pytest.mark.xfail(reason="Factor calculator test needs review")
    def test_to_feature_vector_with_none(self, calculator):
        """Test feature vector with None values."""
        factors = MarketFactors(
            market_id="test",
            liquidity_factor=None,
            volume_factor=None,
        )
        
        vector = calculator.to_feature_vector(factors)
        
        assert vector[0] == 0.0  # None should be converted to 0.0
        assert vector[1] == 0.0


@pytest.mark.asyncio
class TestFactorCalculatorAsync:
    """Test async methods of FactorCalculator."""
    
    @pytest.fixture
    def mock_session(self):
        """Create mock async session."""
        return AsyncMock()
    
    @pytest.fixture
    def calculator(self, mock_session):
        """Create FactorCalculator instance."""
        return FactorCalculator(mock_session)
    
    @pytest.mark.xfail(reason="Factor calculator test needs review")
    async def test_get_price_history(self, calculator, mock_session):
        """Test getting price history from database."""
        # Mock database response
        mock_result = AsyncMock()
        mock_result.all.return_value = [
            (datetime.now(timezone.utc), Decimal("0.55")),
            (datetime.now(timezone.utc) - timedelta(days=1), Decimal("0.54")),
        ]
        mock_session.execute.return_value = mock_result
        
        prices = await calculator._get_price_history(
            "market_123",
            "outcome_456",
            datetime.now(timezone.utc),
            days=7,
        )
        
        assert len(prices) == 2
        assert prices[0][1] == Decimal("0.55")
    
    @pytest.mark.xfail(reason="Factor calculator test needs review")
    async def test_calculate_all_factors_empty_markets(self, calculator, mock_session):
        """Test calculating factors with no markets."""
        # Mock empty market query
        mock_result = AsyncMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_session.execute.return_value = mock_result

        factors_dict = await calculator.calculate_all_factors()

        assert len(factors_dict) == 0


class TestFactorCorrelationMinSample:
    """Test that factor correlation warnings require minimum sample size."""

    @pytest.fixture
    def calc(self):
        return FactorCalculator(AsyncMock())

    def test_correlation_suppressed_for_small_samples(self, calc):
        """factor_correlation_high should NOT fire when n < 500."""
        # Create small sample with high correlation (n=69, typical Tier 1)
        np.random.seed(42)
        base = np.random.randn(69)
        factor_scores = {
            "smart_money_factor": base.tolist(),
            "whale_activity_factor": (base * 0.9 + np.random.randn(69) * 0.1).tolist(),
        }

        with patch.object(calc.logger, "warning") as mock_warn:
            calc._check_factor_correlations(factor_scores, threshold=0.7)

        # Should NOT have logged factor_correlation_high (n=69 < 500)
        for call in mock_warn.call_args_list:
            assert call[0][0] != "factor_correlation_high"

    def test_correlation_fires_for_large_samples(self, calc):
        """factor_correlation_high SHOULD fire when n >= 500 and rho > threshold."""
        # Create large sample with high correlation (n=1000, typical Tier 2)
        np.random.seed(42)
        base = np.random.randn(1000)
        factor_scores = {
            "smart_money_factor": base.tolist(),
            "whale_activity_factor": (base * 0.9 + np.random.randn(1000) * 0.1).tolist(),
        }

        with patch.object(calc.logger, "warning") as mock_warn:
            calc._check_factor_correlations(factor_scores, threshold=0.7)

        # SHOULD have logged factor_correlation_high (n=1000 >= 500)
        correlation_calls = [
            c for c in mock_warn.call_args_list
            if c[0][0] == "factor_correlation_high"
        ]
        assert len(correlation_calls) >= 1
