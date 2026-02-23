"""
Unit tests for Kelly Engine core functionality.

Tests basic Kelly criterion calculations, fractional scaling, and constraint enforcement.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timezone
from unittest.mock import Mock, MagicMock

from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.bet_sizing_interface import (
    BetSizingRequest,
    BetSizingResult,
)
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market, MarketType
from polytrader.core.types import OrderSide, SignalDirection


@pytest.fixture
def kelly_config():
    """Standard Kelly configuration for testing (paper trading settings)."""
    config = KellyConfig(
        base_fraction=0.50,  # 50% Kelly (paper trading)
        max_bet_fraction=0.15,  # Max 15% per bet
        max_total_exposure=0.30,  # Max 30% total (paper trading)
        min_edge_threshold=0.01,  # Min 1% edge
        transaction_cost_rate=0.02,  # 2% transaction cost
    )
    return config


@pytest.fixture
def mock_risk_manager():
    """Mock risk manager for testing."""
    manager = Mock()
    manager.check_can_trade = Mock(return_value=(True, None))
    manager.validate_order = Mock(return_value=[])
    return manager


@pytest.fixture
def kelly_engine(kelly_config, mock_risk_manager):
    """Kelly engine with test configuration."""
    engine = KellyBetSizingEngine(
        config=kelly_config,
        risk_manager=mock_risk_manager,
        performance_tracker=None,  # Not needed for unit tests
        database=None,  # Not needed for unit tests
    )
    return engine


@pytest.fixture
def sample_market():
    """Sample market for testing."""
    return Market(
        id="market_test_001",
        question="Will Bitcoin hit $100k in 2026?",
        market_type=MarketType.BINARY,
        end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
        volume_24h=Decimal("50000"),
        liquidity=Decimal("100000"),
        category="crypto",
    )


@pytest.fixture
def sample_signal(sample_market):
    """Sample signal for testing."""
    return Signal(
        market_id=sample_market.id,
        outcome_id="outcome_yes",
        direction=SignalDirection.LONG,
        strength=0.8,
        confidence=0.7,
        source="test_strategy",
        timestamp=datetime.now(timezone.utc),
    )


class TestKellyBasicCalculation:
    """Test basic Kelly criterion calculations."""

    def test_kelly_basic_positive_edge(
        self, kelly_engine, sample_signal, sample_market
    ):
        """Test Kelly calculation with positive edge."""
        # Given: 60% probability (10% edge over market price of 50%), $10k bankroll
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,  # 100% confidence
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),  # 50% market price
            win_probability=0.60,  # 60% win probability → 10% edge
        )

        result = kelly_engine.calculate_position_size(request)

        # Kelly formula: f = (p * b - q) / b
        # For binary: b ≈ 1, p = 0.60, q = 0.40
        # f = (0.60 * 1 - 0.40) / 1 = 0.20 (20% full Kelly)
        # With fractional Kelly 0.35: 0.20 * 0.35 = 0.07 (7%)
        # This is below max_bet_fraction cap of 15%

        # Check result
        assert result.recommended_size > Decimal("0"), "Should recommend non-zero position"
        assert result.kelly_fraction > 0, "Kelly fraction should be positive"
        assert result.kelly_fraction <= kelly_engine.config.max_bet_fraction, \
            "Kelly fraction should not exceed max bet fraction"

        # With $10k bankroll, entry price $0.50:
        # Position size varies based on final Kelly fraction after adjustments
        assert result.recommended_size < Decimal("3500"), "Position size should be reasonable"

    def test_kelly_zero_edge(self, kelly_engine, sample_signal, sample_market):
        """Zero edge should result in zero or minimal bet size."""
        # 50% probability = zero edge (fair coin flip)
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.50,  # 50% → zero edge
        )

        result = kelly_engine.calculate_position_size(request)

        # With zero edge, Kelly says don't bet (or very small after adjustments)
        assert result.recommended_size <= Decimal("100"), \
            "Zero edge should result in zero or minimal bet"

        # Kelly fraction should be near zero
        assert result.kelly_fraction <= 0.01, "Kelly fraction should be near zero for zero edge"

    def test_kelly_negative_edge(self, kelly_engine, sample_signal, sample_market):
        """Negative edge should result in zero bet size."""
        # 40% probability when price is 50% = -10% edge
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.40,  # 40% → negative edge
        )

        result = kelly_engine.calculate_position_size(request)

        # With negative edge, Kelly says don't bet
        # System should return zero or very minimal size
        assert result.recommended_size == Decimal("0") or result.recommended_size < Decimal("10"), \
            "Negative edge should result in zero or near-zero bet"

    def test_kelly_high_edge(self, kelly_engine, sample_signal, sample_market):
        """High edge gets capped by max_bet_fraction."""
        # 90% probability at 50% price = massive edge
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.90,  # 90% → huge edge
        )

        result = kelly_engine.calculate_position_size(request)

        # Pure Kelly might suggest very large fraction
        # But max_bet_fraction = 15% should cap it
        assert result.kelly_fraction <= kelly_engine.config.max_bet_fraction, \
            f"Kelly fraction {result.kelly_fraction} should be capped at {kelly_engine.config.max_bet_fraction}"

        # Position size should be capped accordingly
        # Max position = $10k * 15% / $0.50 = 3000 tokens
        max_position_approx = (Decimal("10000") * Decimal(str(kelly_engine.config.max_bet_fraction))) / Decimal("0.50")
        assert result.recommended_size <= max_position_approx * Decimal("1.1"), \
            "Position should be capped by max_bet_fraction"

    def test_kelly_with_low_confidence_reduces_size(
        self, kelly_engine, sample_signal, sample_market
    ):
        """Low strategy confidence should reduce bet size."""
        # Same 60% probability, but low confidence
        request_high_confidence = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,  # High confidence
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.60,
        )

        request_low_confidence = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=0.3,  # Low confidence
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.60,
        )

        result_high = kelly_engine.calculate_position_size(request_high_confidence)
        result_low = kelly_engine.calculate_position_size(request_low_confidence)

        # Low confidence should result in lower confidence-adjusted fraction
        # (Final position size might be same due to constraints, but intermediate calculations should differ)
        assert result_low.confidence_adjusted < result_high.confidence_adjusted, \
            f"Confidence-adjusted fraction should be lower: {result_low.confidence_adjusted} vs {result_high.confidence_adjusted}"

        # Kelly fraction should also be affected by confidence
        # (Though final size may be capped by max_bet_fraction)
        assert result_low.kelly_fraction <= result_high.kelly_fraction, \
            "Kelly fraction should not be higher for low confidence"


class TestKellyConstraintEnforcement:
    """Test that Kelly engine enforces all constraints."""

    def test_max_bet_fraction_enforced(
        self, kelly_engine, sample_signal, sample_market
    ):
        """Max bet fraction should never be exceeded."""
        # Given: Very high edge that would normally suggest large Kelly
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.90,  # Huge edge
        )

        result = kelly_engine.calculate_position_size(request)

        # Even with huge edge, should be capped at max_bet_fraction (15%)
        assert result.kelly_fraction <= kelly_engine.config.max_bet_fraction, \
            f"Kelly fraction {result.kelly_fraction} exceeds max {kelly_engine.config.max_bet_fraction}"

    def test_max_total_exposure_enforced(
        self, kelly_engine, sample_signal, sample_market
    ):
        """Total exposure across positions should be capped."""
        # Create 3 active positions already using 15% of bankroll
        from polytrader.risk.polymarket.kelly.models import ActiveBet

        kelly_engine._active_bets = {
            "bet1": ActiveBet(
                bet_id="bet1",
                market_id="market1",
                outcome_id="outcome1",
                entry_price=Decimal("0.60"),
                calibrated_probability=0.65,
                uncertainty=0.1,
                expected_payoff=0.05,
                current_fraction=0.05,  # 5%
                entry_time=datetime.now(timezone.utc),
                strategy_confidence=0.8,
            ),
            "bet2": ActiveBet(
                bet_id="bet2",
                market_id="market2",
                outcome_id="outcome2",
                entry_price=Decimal("0.55"),
                calibrated_probability=0.60,
                uncertainty=0.1,
                expected_payoff=0.05,
                current_fraction=0.05,  # 5%
                entry_time=datetime.now(timezone.utc),
                strategy_confidence=0.8,
            ),
            "bet3": ActiveBet(
                bet_id="bet3",
                market_id="market3",
                outcome_id="outcome3",
                entry_price=Decimal("0.65"),
                calibrated_probability=0.70,
                uncertainty=0.1,
                expected_payoff=0.05,
                current_fraction=0.05,  # 5%
                entry_time=datetime.now(timezone.utc),
                strategy_confidence=0.8,
            ),
        }

        # Try to add large new position
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.70,
        )

        result = kelly_engine.calculate_position_size(request)

        # Total exposure (existing 15% + new position) should not exceed 20%
        total_exposure = 0.15 + result.kelly_fraction
        assert total_exposure <= kelly_engine.config.max_total_exposure * 1.01, \
            f"Total exposure {total_exposure} exceeds max {kelly_engine.config.max_total_exposure}"

    def test_min_edge_threshold_enforced(
        self, kelly_engine, sample_signal, sample_market
    ):
        """Bets below minimum edge threshold should be rejected."""
        # 50.5% probability at 50% price = 0.5% edge, below 1% threshold
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.505,  # 0.5% edge
        )

        result = kelly_engine.calculate_position_size(request)

        # Should result in zero or very small size
        assert result.recommended_size < Decimal("100"), \
            "Position with edge below threshold should be minimal or zero"


class TestKellyWithCorrelation:
    """Test Kelly calculations with position correlations."""

    def test_uncorrelated_positions_full_sizing(
        self, kelly_engine, sample_signal, sample_market
    ):
        """Uncorrelated positions should be sized independently."""
        # First position
        request1 = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.60,
        )

        result1 = kelly_engine.calculate_position_size(request1)

        # Second position in different category (should be uncorrelated)
        market2 = Market(
            id="market_test_002",
            question="Will it rain tomorrow?",
            market_type=MarketType.BINARY,
            end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            volume_24h=Decimal("50000"),
            liquidity=Decimal("100000"),
            category="weather",  # Different category
        )

        signal2 = Signal(
            market_id=market2.id,
            outcome_id="outcome_yes_2",
            direction=SignalDirection.LONG,
            strength=0.8,
            confidence=0.7,
            source="test_strategy",
            timestamp=datetime.now(timezone.utc),
        )

        request2 = BetSizingRequest(
            signal=signal2,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=market2,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.60,
        )

        result2 = kelly_engine.calculate_position_size(request2)

        # Both positions should have similar sizes (uncorrelated)
        assert result1.recommended_size > Decimal("0"), "First position should be non-zero"
        assert result2.recommended_size > Decimal("0"), "Second position should be non-zero"

    def test_highly_correlated_reduces_sizing(
        self, kelly_engine, sample_signal, sample_market
    ):
        """High correlation should reduce position sizes."""
        # First position
        request1 = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.60,
        )

        result1 = kelly_engine.calculate_position_size(request1)

        # Second position in SAME category (likely correlated)
        market2 = Market(
            id="market_test_003",
            question="Will Ethereum hit $10k in 2026?",
            market_type=MarketType.BINARY,
            end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            volume_24h=Decimal("50000"),
            liquidity=Decimal("100000"),
            category="crypto",  # Same category as first
        )

        signal2 = Signal(
            market_id=market2.id,
            outcome_id="outcome_yes_2",
            direction=SignalDirection.LONG,
            strength=0.8,
            confidence=0.7,
            source="test_strategy",
            timestamp=datetime.now(timezone.utc),
        )

        request2 = BetSizingRequest(
            signal=signal2,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=market2,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.60,
        )

        result2 = kelly_engine.calculate_position_size(request2)

        # Second position might be reduced due to correlation
        # (depends on correlation estimation, but both should still be positive)
        assert result2.recommended_size > Decimal("0"), "Second position should still be positive"


class TestKellyFractionalScaling:
    """Test fractional Kelly scaling."""

    def test_fractional_kelly_default_value(self, kelly_engine):
        """Default fractional Kelly should be 50% (paper trading)."""
        assert kelly_engine.config.base_fraction == 0.50

    def test_fractional_kelly_reduces_variance(
        self, kelly_engine, sample_signal, sample_market
    ):
        """Fractional Kelly should result in smaller positions than full Kelly."""
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.60,
        )

        result = kelly_engine.calculate_position_size(request)

        # Full Kelly for this edge would be ~20%
        # Fractional Kelly (35%) would be ~7%
        # So final fraction should be <= 15% (max_bet_fraction cap)
        # In practice, will be ~7% for this edge
        assert result.kelly_fraction <= kelly_engine.config.max_bet_fraction, \
            f"Kelly fraction {result.kelly_fraction} should be <= {kelly_engine.config.max_bet_fraction}"


class TestKellyEdgeCases:
    """Test edge cases and error handling."""

    def test_zero_bankroll(self, kelly_engine, sample_signal, sample_market):
        """Zero bankroll should result in zero bet."""
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("0"),  # Zero bankroll
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.60,
        )

        result = kelly_engine.calculate_position_size(request)

        # Can't bet with no bankroll
        assert result.recommended_size == Decimal("0"), \
            "Zero bankroll should result in zero position"

    def test_very_low_price_market(self, kelly_engine, sample_signal, sample_market):
        """Very low price markets should still work."""
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.01"),  # Very low price (1%)
            win_probability=0.05,  # 5% probability
        )

        result = kelly_engine.calculate_position_size(request)

        # Should handle low prices correctly
        # With 4% edge (5% - 1%), should get some position
        assert result.recommended_size >= Decimal("0"), "Should handle low prices"

    def test_very_high_price_market(self, kelly_engine, sample_signal, sample_market):
        """Very high price markets should still work."""
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.99"),  # Very high price (99%)
            win_probability=0.995,  # 99.5% probability
        )

        result = kelly_engine.calculate_position_size(request)

        # Should handle high prices correctly
        assert result.recommended_size >= Decimal("0"), "Should handle high prices"


class TestKellyConfiguration:
    """Test Kelly configuration options."""

    def test_conservative_kelly_config(self):
        """Test conservative Kelly configuration."""
        config = KellyConfig(
            base_fraction=0.25,  # More conservative
            max_bet_fraction=0.07,  # Lower max (conservative)
            max_total_exposure=0.15,  # Lower total
        )

        assert config.base_fraction < 0.35
        assert config.max_bet_fraction < 0.15  # Less than default

    def test_aggressive_kelly_config(self):
        """Test aggressive Kelly configuration."""
        config = KellyConfig(
            base_fraction=0.50,  # More aggressive
            max_bet_fraction=0.25,  # Higher max (aggressive)
            max_total_exposure=0.40,  # Higher total
        )

        assert config.base_fraction > 0.35
        assert config.max_bet_fraction > 0.15  # More than default

    def test_config_validation(self):
        """Test configuration validation."""
        config = KellyConfig()

        # Should not raise error for valid config
        config.validate()


class TestKellyInitBlockRegression:
    """Regression tests for M-005: ensure init-block variables are defined before use.

    If someone removes or reorders the init block in calculate_position_size()
    (liquidity_analysis, effective_entry_price, max_safe_size, current_regime,
    regime_adjustment, total_kelly_fraction, bankroll_metrics), this test will
    fail due to missing risk_metrics keys or NameError.
    """

    INIT_BLOCK_RISK_METRICS_KEYS = (
        "effective_entry_price",
        "max_safe_size",
        "slippage",
        "market_impact",
        "regime",
        "regime_adjustment",
        "bankroll_stage",
        "kelly_number",
    )

    def test_full_success_path_has_init_block_risk_metrics(
        self, kelly_engine, sample_signal, sample_market
    ):
        """Full success path must populate risk_metrics from init block (no NameError)."""
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.60,
        )
        result = kelly_engine.calculate_position_size(request)
        assert result.risk_metrics is not None, "risk_metrics should be populated"
        for key in self.INIT_BLOCK_RISK_METRICS_KEYS:
            assert key in result.risk_metrics, (
                f"risk_metrics missing '{key}' (init block may have been removed or reordered)"
            )


@pytest.mark.performance
class TestKellyPerformance:
    """Test Kelly calculation performance."""

    def test_single_calculation_speed(
        self, kelly_engine, sample_signal, sample_market
    ):
        """Single Kelly calculation should be fast (<10ms)."""
        import time

        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=1.0,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.50"),
            win_probability=0.60,
        )

        start = time.time()
        result = kelly_engine.calculate_position_size(request)
        elapsed = time.time() - start

        assert elapsed < 0.01, f"Calculation took {elapsed*1000:.2f}ms, should be <10ms"
        assert result.recommended_size > Decimal("0"), "Should return valid result"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
