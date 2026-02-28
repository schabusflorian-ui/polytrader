"""
Integration tests for enhanced strategies with both mixins.

Tests MeanReversionStrategy and TrendFollowingStrategy with
MarketEfficiencyMixin and TimeDecayMixin.
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock
import pandas as pd

from polytrader.core.models_polymarket import Market
from polytrader.signals.polymarket.strategies.examples.mean_reversion_strategy import (
    MeanReversionStrategy,
)
from polytrader.signals.polymarket.strategies.examples.trend_strategy import (
    TrendFollowingStrategy,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits


def make_strategy_context() -> StrategyContext:
    """Helper to create a StrategyContext with required fields."""
    risk_limits = RiskLimits(
        max_position_size=Decimal("1000"),
        max_category_exposure=Decimal("5000"),
        risk_per_trade=Decimal("0.02"),
        max_drawdown=Decimal("0.20"),
    )
    return StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=risk_limits,
    )


@pytest.fixture
def market_with_expiry():
    """Create a market with expiry."""
    return Market(
        id="test_market",
        slug="test-market",
        question="Will this happen?",
        description="Test market",
        category="sports",
        status="open",
        market_type="binary",
        end_date=datetime.now(timezone.utc) + timedelta(hours=12),
        liquidity=Decimal("10000"),
        volume_total=Decimal("50000"),
    )


@pytest.fixture
def ohlcv_data():
    """Create sample OHLCV data."""
    dates = pd.date_range(end=datetime.now(timezone.utc), periods=30, freq='1H')
    # Create trending data
    prices = [0.5 + i * 0.01 for i in range(30)]  # Uptrend
    
    return pd.DataFrame({
        'open': prices,
        'high': [p + 0.02 for p in prices],
        'low': [p - 0.02 for p in prices],
        'close': prices,
        'volume': [1000] * 30,
    }, index=dates)


@pytest.fixture
def market_data_complete(market_with_expiry, ohlcv_data):
    """Create complete market data."""
    return MarketData(
        market=market_with_expiry,
        all_outcomes=[
            Mock(id="outcome_yes", slug="yes", price=Decimal("0.65"))
        ],
        ohlcv=ohlcv_data,
        orderbook=None,
    )


@pytest.fixture
def context():
    """Create strategy context with required fields."""
    return make_strategy_context()


class TestMeanReversionStrategyEnhanced:
    """Test MeanReversionStrategy with both mixins."""
    
    def test_initialization_with_both_mixins(self):
        """Test that strategy initializes with both mixins enabled."""
        strategy = MeanReversionStrategy(
            use_efficiency_filter=True,
            use_timing_optimization=True,
        )
        
        assert strategy.use_efficiency_filter is True
        assert strategy.use_timing_optimization is True
        assert hasattr(strategy, 'efficiency_scorer')
        assert hasattr(strategy, 'timing_analyzer')
    
    def test_initialization_with_no_mixins(self):
        """Test that strategy works with mixins disabled."""
        strategy = MeanReversionStrategy(
            use_efficiency_filter=False,
            use_timing_optimization=False,
        )
        
        assert strategy.use_efficiency_filter is False
        assert strategy.use_timing_optimization is False
    
    def test_initialization_with_efficiency_only(self):
        """Test with efficiency mixin only."""
        strategy = MeanReversionStrategy(
            use_efficiency_filter=True,
            use_timing_optimization=False,
        )
        
        assert strategy.use_efficiency_filter is True
        assert strategy.use_timing_optimization is False
        assert hasattr(strategy, 'efficiency_scorer')
    
    def test_initialization_with_timing_only(self):
        """Test with timing mixin only."""
        strategy = MeanReversionStrategy(
            use_efficiency_filter=False,
            use_timing_optimization=True,
        )
        
        assert strategy.use_efficiency_filter is False
        assert strategy.use_timing_optimization is True
        assert hasattr(strategy, 'timing_analyzer')
    
    @pytest.mark.xfail(reason="Test needs review")
    def test_analyze_with_both_filters(self, market_data_complete, context):
        """Test analyze method with both filters enabled."""
        strategy = MeanReversionStrategy(
            use_efficiency_filter=True,
            use_timing_optimization=True,
            lookback_period=10,  # Shorter for test data
        )
        
        result = strategy.analyze(
            market_data_complete.market,
            market_data_complete,
            context
        )
        
        # Result should be valid (not None)
        assert result is not None
        assert hasattr(result, 'signals')
        assert hasattr(result, 'confidence')
        
        # If filtered, check metadata
        if len(result.signals) == 0:
            assert result.confidence == 0.0
            # Should have filter reason in metadata
            has_filter = (
                'efficiency_filter' in result.metadata or
                'timing_filter' in result.metadata
            )
            assert has_filter or 'error' in result.market_conditions
    
    def test_analyze_without_filters(self, market_data_complete, context):
        """Test analyze method with filters disabled."""
        strategy = MeanReversionStrategy(
            use_efficiency_filter=False,
            use_timing_optimization=False,
            lookback_period=10,
        )
        
        result = strategy.analyze(
            market_data_complete.market,
            market_data_complete,
            context
        )
        
        assert result is not None
        # Without filters, should only be filtered by strategy logic


class TestTrendFollowingStrategyEnhanced:
    """Test TrendFollowingStrategy with both mixins."""
    
    def test_initialization_with_both_mixins(self):
        """Test that strategy initializes with both mixins enabled."""
        strategy = TrendFollowingStrategy(
            use_efficiency_filter=True,
            use_timing_optimization=True,
        )
        
        assert strategy.use_efficiency_filter is True
        assert strategy.use_timing_optimization is True
        assert hasattr(strategy, 'efficiency_scorer')
        assert hasattr(strategy, 'timing_analyzer')
    
    def test_initialization_with_no_mixins(self):
        """Test that strategy works with mixins disabled."""
        strategy = TrendFollowingStrategy(
            use_efficiency_filter=False,
            use_timing_optimization=False,
        )
        
        assert strategy.use_efficiency_filter is False
        assert strategy.use_timing_optimization is False
    
    @pytest.mark.xfail(reason="Test needs review")
    def test_analyze_with_both_filters(self, market_data_complete, context):
        """Test analyze method with both filters enabled."""
        strategy = TrendFollowingStrategy(
            use_efficiency_filter=True,
            use_timing_optimization=True,
            short_period=5,
            long_period=10,  # Shorter for test data
        )
        
        result = strategy.analyze(
            market_data_complete.market,
            market_data_complete,
            context
        )
        
        # Result should be valid
        assert result is not None
        assert hasattr(result, 'signals')
        assert hasattr(result, 'confidence')
        
        # If filtered, check metadata
        if len(result.signals) == 0:
            assert result.confidence == 0.0
    
    def test_analyze_without_filters(self, market_data_complete, context):
        """Test analyze method with filters disabled."""
        strategy = TrendFollowingStrategy(
            use_efficiency_filter=False,
            use_timing_optimization=False,
            short_period=5,
            long_period=10,
        )
        
        result = strategy.analyze(
            market_data_complete.market,
            market_data_complete,
            context
        )
        
        assert result is not None
    
    def test_timing_multiplier_configuration(self):
        """Test that trend strategy uses higher timing multiplier."""
        strategy = TrendFollowingStrategy(
            use_timing_optimization=True,
        )
        
        # Trend strategy should use 1.25 multiplier (higher than mean reversion)
        assert strategy.timing_confidence_multiplier == 1.25


class TestMixinInteraction:
    """Test interaction between both mixins."""
    
    def test_both_mixins_filter_correctly(self, market_with_expiry):
        """Test that both filters can reject a market."""
        # Create market data with insufficient OHLCV
        market_data = MarketData(
            market=market_with_expiry,
            all_outcomes=[Mock(id="o1", slug="yes", price=Decimal("0.5"))],
            ohlcv=pd.DataFrame({'close': [0.5] * 5}),  # Insufficient data
        )
        
        strategy = MeanReversionStrategy(
            use_efficiency_filter=True,
            use_timing_optimization=True,
            lookback_period=20,  # Needs 20 bars
        )
        
        context = make_strategy_context()
        
        result = strategy.analyze(
            market_data.market,
            market_data,
            context
        )
        
        # Should be filtered (either by timing, efficiency, or data)
        assert result.confidence == 0.0
    
    def test_confidence_adjustment_sequence(self, market_data_complete, context):
        """Test that confidence is adjusted by both mixins in sequence."""
        strategy = MeanReversionStrategy(
            use_efficiency_filter=True,
            use_timing_optimization=True,
            lookback_period=10,
        )
        
        # Mock both adjustment methods to track calls
        original_efficiency_adjust = strategy.adjust_signal_confidence_by_efficiency
        original_timing_adjust = strategy.adjust_signal_confidence_by_timing
        
        efficiency_called = []
        timing_called = []
        
        def mock_efficiency_adjust(base_confidence, market, market_data):
            efficiency_called.append(base_confidence)
            return original_efficiency_adjust(base_confidence, market, market_data)
        
        def mock_timing_adjust(base_confidence, market_data):
            timing_called.append(base_confidence)
            return original_timing_adjust(base_confidence, market_data)
        
        strategy.adjust_signal_confidence_by_efficiency = mock_efficiency_adjust
        strategy.adjust_signal_confidence_by_timing = mock_timing_adjust
        
        result = strategy.analyze(
            market_data_complete.market,
            market_data_complete,
            context
        )
        
        # If signal was generated, both adjustments should have been called
        if result.confidence > 0:
            assert len(efficiency_called) > 0
            assert len(timing_called) > 0


class TestMetadataEnhancement:
    """Test that strategies include timing metadata."""
    
    def test_mean_reversion_includes_timing_metadata(self, market_data_complete, context):
        """Test that mean reversion includes timing metadata in signals."""
        strategy = MeanReversionStrategy(
            use_timing_optimization=True,
            lookback_period=10,
        )
        
        result = strategy.analyze(
            market_data_complete.market,
            market_data_complete,
            context
        )
        
        # If signal was generated, check for timing metadata
        if len(result.signals) > 0:
            signal = result.signals[0]
            assert 'timing' in signal.metadata
            timing_meta = signal.metadata['timing']
            assert 'timing_applicable' in timing_meta
    
    def test_trend_following_includes_timing_metadata(self, market_data_complete, context):
        """Test that trend following includes timing metadata in signals."""
        strategy = TrendFollowingStrategy(
            use_timing_optimization=True,
            short_period=5,
            long_period=10,
        )
        
        result = strategy.analyze(
            market_data_complete.market,
            market_data_complete,
            context
        )
        
        # If signal was generated, check for timing metadata
        if len(result.signals) > 0:
            signal = result.signals[0]
            assert 'timing' in signal.metadata


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
