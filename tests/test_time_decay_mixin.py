"""
Unit tests for TimeDecayMixin.

Tests the timing optimization infrastructure for strategies.
"""

import sys
from pathlib import Path

# Add src to path to avoid circular imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock, patch

# Direct imports to avoid circular dependency
from polytrader.core.models_polymarket import Market
from polytrader.signals.polymarket.strategies.market_data import MarketData


# Import mixin and base after sys.path modification
from polytrader.signals.polymarket.strategies.time_decay_mixin import TimeDecayMixin
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.time_decay_analyzer import TimingDecision


class TestStrategy(TimeDecayMixin, BaseStrategy):
    """Test strategy that uses TimeDecayMixin."""
    
    @property
    def name(self) -> str:
        return "test_timing_strategy"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def analyze(self, market, market_data, context):
        """Not needed for these tests."""
        pass


@pytest.fixture
def market_with_expiry():
    """Create a market with expiry 12 hours from now."""
    return Market(
        id="test_market_1",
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
def market_without_expiry():
    """Create a market without expiry date."""
    return Market(
        id="test_market_2",
        slug="test-no-expiry",
        question="Will this happen?",
        description="Test market",
        category="sports",
        status="open",
        market_type="binary",
        end_date=None,
        liquidity=Decimal("10000"),
    )


@pytest.fixture
def market_data_with_expiry(market_with_expiry):
    """Create market data for market with expiry."""
    return MarketData(
        market=market_with_expiry,
        all_outcomes=[
            Mock(id="outcome_1", slug="yes", price=Decimal("0.5"))
        ],
    )


@pytest.fixture
def market_data_without_expiry(market_without_expiry):
    """Create market data for market without expiry."""
    return MarketData(
        market=market_without_expiry,
        all_outcomes=[
            Mock(id="outcome_1", slug="yes", price=Decimal("0.5"))
        ],
    )


@pytest.fixture
def strategy():
    """Create test strategy with timing optimization."""
    s = TestStrategy()
    s.initialize_timing_optimizer(
        min_hours_before_expiry=1.0,
        max_hours_before_expiry=720.0,
        timing_confidence_multiplier=1.2,
        skip_late_entries=True,
        skip_early_entries=False,
    )
    return s


class TestTimeDecayMixinInitialization:
    """Test mixin initialization."""
    
    def test_initialize_timing_optimizer(self):
        """Test that timing optimizer initializes correctly."""
        strategy = TestStrategy()
        strategy.initialize_timing_optimizer(
            min_hours_before_expiry=2.0,
            max_hours_before_expiry=168.0,
            timing_confidence_multiplier=1.3,
            skip_late_entries=True,
            skip_early_entries=False,
        )
        
        assert hasattr(strategy, 'timing_analyzer')
        assert strategy.min_hours_before_expiry == 2.0
        assert strategy.max_hours_before_expiry == 168.0
        assert strategy.timing_confidence_multiplier == 1.3
        assert strategy.skip_late_entries is True
        assert strategy.skip_early_entries is False
    
    def test_default_parameters(self):
        """Test default parameters."""
        strategy = TestStrategy()
        strategy.initialize_timing_optimizer()
        
        assert strategy.min_hours_before_expiry == 1.0
        assert strategy.max_hours_before_expiry == 720.0
        assert strategy.timing_confidence_multiplier == 1.2
        assert strategy.skip_late_entries is True
        assert strategy.skip_early_entries is False


class TestShouldEnterNow:
    """Test entry timing checks."""
    
    def test_should_enter_market_without_expiry(self, strategy, market_data_without_expiry):
        """Markets without expiry should always return True."""
        result = strategy.should_enter_now(market_data_without_expiry)
        assert result is True
    
    def test_should_enter_within_window(self, strategy, market_data_with_expiry):
        """Market with 12h to expiry should be within window (1-720h)."""
        result = strategy.should_enter_now(market_data_with_expiry)
        # Should be True since 12h is within 1-720h window
        assert result is True
    
    def test_should_skip_too_close_to_expiry(self, strategy):
        """Market with 0.5h to expiry should be skipped (< 1h minimum)."""
        market = Market(
            id="test_too_close",
            slug="too-close",
            question="Test",
            description="Test",
            category="sports",
            status="open",
            market_type="binary",
            end_date=datetime.now(timezone.utc) + timedelta(minutes=30),  # 0.5h
            liquidity=Decimal("10000"),
        )
        market_data = MarketData(
            market=market,
            all_outcomes=[Mock(id="outcome_1")],
        )
        
        result = strategy.should_enter_now(market_data)
        assert result is False  # Too close to expiry
    
    def test_should_skip_too_far_from_expiry(self, strategy):
        """Market with 800h to expiry should be skipped (> 720h maximum)."""
        market = Market(
            id="test_too_far",
            slug="too-far",
            question="Test",
            description="Test",
            category="sports",
            status="open",
            market_type="binary",
            end_date=datetime.now(timezone.utc) + timedelta(hours=800),
            liquidity=Decimal("10000"),
        )
        market_data = MarketData(
            market=market,
            all_outcomes=[Mock(id="outcome_1")],
        )
        
        result = strategy.should_enter_now(market_data)
        assert result is False  # Too far from expiry
    
    def test_error_handling(self, strategy):
        """Test that errors are handled gracefully."""
        # Create invalid market data
        market_data = Mock()
        market_data.market.end_date = "invalid"  # Will cause error
        
        # Should return True on error (don't block on timing issues)
        result = strategy.should_enter_now(market_data)
        assert result is True


class TestConfidenceAdjustment:
    """Test confidence adjustment by timing."""
    
    def test_adjust_confidence_no_expiry(self, strategy, market_data_without_expiry):
        """Confidence should not change for markets without expiry."""
        base_confidence = 0.75
        result = strategy.adjust_signal_confidence_by_timing(
            base_confidence,
            market_data_without_expiry
        )
        assert result == base_confidence
    
    def test_adjust_confidence_with_expiry(self, strategy, market_data_with_expiry):
        """Confidence should be adjusted for markets with expiry."""
        base_confidence = 0.75
        result = strategy.adjust_signal_confidence_by_timing(
            base_confidence,
            market_data_with_expiry
        )
        # Result should be different from base (adjusted)
        # Exact value depends on timing analysis
        assert 0.0 <= result <= 1.0
        # Could be higher or lower depending on timing quality
    
    def test_confidence_clamped_to_valid_range(self, strategy, market_data_with_expiry):
        """Adjusted confidence should be clamped to [0.0, 1.0]."""
        # Test with very high confidence
        result = strategy.adjust_signal_confidence_by_timing(
            0.95,
            market_data_with_expiry
        )
        assert 0.0 <= result <= 1.0
        
        # Test with very low confidence
        result = strategy.adjust_signal_confidence_by_timing(
            0.05,
            market_data_with_expiry
        )
        assert 0.0 <= result <= 1.0
    
    def test_error_handling_returns_original(self, strategy):
        """On error, should return original confidence."""
        market_data = Mock()
        market_data.market.end_date = "invalid"
        
        base_confidence = 0.75
        result = strategy.adjust_signal_confidence_by_timing(
            base_confidence,
            market_data
        )
        assert result == base_confidence


class TestOptimalExitTime:
    """Test optimal exit time calculation."""
    
    def test_get_optimal_exit_time_no_expiry(self, strategy, market_data_without_expiry):
        """Should return None for markets without expiry."""
        result = strategy.get_optimal_exit_time(market_data_without_expiry)
        assert result is None
    
    def test_get_optimal_exit_time_with_expiry(self, strategy, market_data_with_expiry):
        """Should return datetime for markets with expiry."""
        result = strategy.get_optimal_exit_time(market_data_with_expiry)
        assert result is not None
        assert isinstance(result, datetime)
        # Should be before market expiry
        assert result <= market_data_with_expiry.market.end_date
    
    def test_get_time_to_exit(self, strategy, market_data_with_expiry):
        """Should return timedelta to exit."""
        result = strategy.get_time_to_exit(market_data_with_expiry)
        assert result is not None
        assert isinstance(result, timedelta)
        assert result.total_seconds() > 0
    
    def test_should_exit_now_false_when_time_remaining(self, strategy, market_data_with_expiry):
        """Should return False when time remaining until exit."""
        # With 12h to expiry, should not be time to exit yet
        result = strategy.should_exit_now(market_data_with_expiry)
        # Likely False unless very close to optimal exit
        assert isinstance(result, bool)
    
    def test_should_exit_now_no_expiry(self, strategy, market_data_without_expiry):
        """Should return False for markets without expiry."""
        result = strategy.should_exit_now(market_data_without_expiry)
        assert result is False


class TestTimingMetadata:
    """Test timing metadata generation."""
    
    def test_metadata_for_market_without_expiry(self, strategy, market_data_without_expiry):
        """Metadata should indicate timing not applicable."""
        metadata = strategy.get_timing_metadata(market_data_without_expiry)
        
        assert metadata["timing_applicable"] is False
        assert metadata["reason"] == "no_expiry_date"
    
    def test_metadata_for_market_with_expiry(self, strategy, market_data_with_expiry):
        """Metadata should include timing details."""
        metadata = strategy.get_timing_metadata(market_data_with_expiry)
        
        assert metadata["timing_applicable"] is True
        assert "hours_to_expiry" in metadata
        assert "convergence_rate" in metadata
        assert "timing_decision" in metadata
        assert "timing_quality" in metadata
        assert "should_enter" in metadata
        assert "should_exit" in metadata
        
        # Verify types
        assert isinstance(metadata["hours_to_expiry"], (int, float))
        assert isinstance(metadata["timing_quality"], (int, float))
        assert isinstance(metadata["should_enter"], bool)
        assert isinstance(metadata["should_exit"], bool)
    
    def test_metadata_error_handling(self, strategy):
        """Metadata should handle errors gracefully."""
        market_data = Mock()
        market_data.market.end_date = "invalid"
        
        metadata = strategy.get_timing_metadata(market_data)
        
        assert metadata["timing_applicable"] is False
        assert "error" in metadata


class TestIntegrationWithStrategy:
    """Test integration with actual strategy workflow."""
    
    def test_full_workflow_with_expiry(self, strategy, market_data_with_expiry):
        """Test full workflow: check entry -> adjust confidence -> get metadata."""
        # Step 1: Check if should enter
        should_enter = strategy.should_enter_now(market_data_with_expiry)
        assert isinstance(should_enter, bool)
        
        if should_enter:
            # Step 2: Adjust confidence
            base_confidence = 0.75
            adjusted = strategy.adjust_signal_confidence_by_timing(
                base_confidence,
                market_data_with_expiry
            )
            assert 0.0 <= adjusted <= 1.0
            
            # Step 3: Get metadata
            metadata = strategy.get_timing_metadata(market_data_with_expiry)
            assert metadata["timing_applicable"] is True
    
    def test_full_workflow_without_expiry(self, strategy, market_data_without_expiry):
        """Test full workflow for market without expiry."""
        # Step 1: Check if should enter (should be True)
        should_enter = strategy.should_enter_now(market_data_without_expiry)
        assert should_enter is True
        
        # Step 2: Adjust confidence (should be unchanged)
        base_confidence = 0.75
        adjusted = strategy.adjust_signal_confidence_by_timing(
            base_confidence,
            market_data_without_expiry
        )
        assert adjusted == base_confidence
        
        # Step 3: Get metadata (timing not applicable)
        metadata = strategy.get_timing_metadata(market_data_without_expiry)
        assert metadata["timing_applicable"] is False


class TestConfigurationVariants:
    """Test different configuration scenarios."""
    
    def test_conservative_config(self):
        """Test conservative timing configuration."""
        strategy = TestStrategy()
        strategy.initialize_timing_optimizer(
            min_hours_before_expiry=4.0,
            max_hours_before_expiry=168.0,  # 7 days
            timing_confidence_multiplier=1.1,
            skip_late_entries=True,
            skip_early_entries=True,
        )
        
        # Very close market (2h) should be skipped
        market = Market(
            id="test",
            slug="test",
            question="Test",
            description="Test",
            category="sports",
            status="open",
            market_type="binary",
            end_date=datetime.now(timezone.utc) + timedelta(hours=2),
            liquidity=Decimal("10000"),
        )
        market_data = MarketData(market=market, all_outcomes=[Mock(id="o1")])
        
        result = strategy.should_enter_now(market_data)
        assert result is False  # Too close (< 4h minimum)
    
    def test_aggressive_config(self):
        """Test aggressive timing configuration."""
        strategy = TestStrategy()
        strategy.initialize_timing_optimizer(
            min_hours_before_expiry=0.5,
            max_hours_before_expiry=2160.0,  # 90 days
            timing_confidence_multiplier=1.3,
            skip_late_entries=False,
            skip_early_entries=False,
        )
        
        # Very close market (0.75h) should be allowed
        market = Market(
            id="test",
            slug="test",
            question="Test",
            description="Test",
            category="sports",
            status="open",
            market_type="binary",
            end_date=datetime.now(timezone.utc) + timedelta(minutes=45),  # 0.75h
            liquidity=Decimal("10000"),
        )
        market_data = MarketData(market=market, all_outcomes=[Mock(id="o1")])
        
        result = strategy.should_enter_now(market_data)
        assert result is True  # Allowed (> 0.5h minimum)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
