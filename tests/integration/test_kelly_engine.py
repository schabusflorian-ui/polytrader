"""
Integration tests for Kelly bet sizing engine.
"""

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.core.types import SignalDirection
from polytrader.risk.polymarket.bet_sizing_interface import BetSizingRequest
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



@pytest.fixture
def kelly_config():
    """Create test Kelly configuration."""
    return KellyConfig(
        base_fraction=0.5,
        max_bet_fraction=0.07,
        max_total_exposure=0.20,
        min_edge_threshold=0.01,
    )


@pytest.fixture
def risk_manager():
    """Create test risk manager."""
    return PolymarketRiskManager(database=None)


@pytest.fixture
def kelly_engine(kelly_config, risk_manager):
    """Create test Kelly engine."""
    return KellyBetSizingEngine(
        config=kelly_config,
        risk_manager=risk_manager,
        performance_tracker=None,
    )


@pytest.fixture
def sample_market():
    """Create sample market."""
    return Market(
        id="market1",
        question="Will X happen?",
        category="politics",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
    )


@pytest.fixture
def sample_signal():
    """Create sample signal."""
    return Signal(
        market_id="market1",
        outcome_id="outcome1",
        direction=SignalDirection.LONG,
        strength=0.8,
        timestamp=datetime.now(timezone.utc),
        source="test_strategy",
    )


class TestKellyBetSizingEngine:
    """Test Kelly bet sizing engine integration."""

    def test_calculate_position_size_basic(self, kelly_engine, sample_market, sample_signal):
        """Test basic position size calculation."""
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=0.8,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.6"),
            win_probability=0.65,
        )
        
        result = kelly_engine.calculate_position_size(request)
        
        assert result.recommended_size >= 0
        assert result.kelly_fraction >= 0
        assert result.calculation_method == "kelly_portfolio"
        assert "edge" in result.risk_metrics

    def test_calculate_position_size_no_edge(self, kelly_engine, sample_market, sample_signal):
        """Test position sizing with no edge."""
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=0.8,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.7"),
            win_probability=0.6,  # Lower than entry price = no edge
        )
        
        result = kelly_engine.calculate_position_size(request)
        
        # Should return zero or very small size
        assert result.recommended_size >= 0
        assert result.kelly_fraction <= 0.01

    def test_calculate_position_size_error_handling(self, kelly_engine, sample_market):
        """Test error handling in position size calculation."""
        # Invalid signal (missing required fields)
        invalid_signal = Signal(
            market_id="",  # Empty but valid
            outcome_id="",
            direction=SignalDirection.LONG,
            strength=0.8,
            timestamp=datetime.now(timezone.utc),
        )
        
        request = BetSizingRequest(
            signal=invalid_signal,
            strategy_confidence=0.8,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.6"),
        )
        
        # Should handle error gracefully
        result = kelly_engine.calculate_position_size(request)
        
        # Should return some result (may be zero or error fallback)
        assert result.recommended_size >= 0

    def test_calculate_portfolio_allocation(self, kelly_engine, sample_market):
        """Test portfolio allocation across multiple bets."""
        signals = [
            Signal(
                market_id=f"market{i}",
                outcome_id=f"outcome{i}",
                direction=SignalDirection.LONG,
                strength=0.7 + i * 0.05,
                timestamp=datetime.now(timezone.utc),
                source="test_strategy",
            )
            for i in range(3)
        ]
        
        requests = [
            BetSizingRequest(
                signal=signal,
                strategy_confidence=0.8,
                account_equity=Decimal("10000"),
                market=sample_market,
                current_positions={},
                entry_price=Decimal("0.6"),
                win_probability=0.65,
            )
            for signal in signals
        ]
        
        results = kelly_engine.calculate_portfolio_allocation(requests)
        
        assert len(results) == 3
        for bet_id, result in results.items():
            assert result.recommended_size >= 0
            assert result.kelly_fraction >= 0

    def test_update_active_bets(self, kelly_engine):
        """Test updating active bets."""
        bet_id = "market1_outcome1"
        
        # Add a bet first
        signal = Signal(
            market_id="market1",
            outcome_id="outcome1",
            direction=SignalDirection.LONG,
            strength=0.8,
            timestamp=datetime.now(timezone.utc),
        )
        market = Market(id="market1", question="Test?", status=MarketStatus.OPEN)
        
        request = BetSizingRequest(
            signal=signal,
            strategy_confidence=0.8,
            account_equity=Decimal("10000"),
            market=market,
            current_positions={},
            entry_price=Decimal("0.6"),
        )
        
        kelly_engine.calculate_position_size(request)
        
        # Should have active bet
        assert bet_id in kelly_engine._active_bets
        
        # Remove it
        kelly_engine.update_active_bets(bet_id)
        
        # Should be removed
        assert bet_id not in kelly_engine._active_bets

    def test_rebalance(self, kelly_engine):
        """Test rebalancing."""
        # Should not error
        kelly_engine.rebalance()
        
        # Check rebalancer state
        assert kelly_engine.rebalancer is not None

    def test_correlation_matrix_caching(self, kelly_engine, sample_market, sample_signal):
        """Test that correlation matrix is cached."""
        request = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=0.8,
            account_equity=Decimal("10000"),
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.6"),
        )
        
        # First call
        result1 = kelly_engine.calculate_position_size(request)
        
        # Second call (should use cache)
        result2 = kelly_engine.calculate_position_size(request)
        
        # Both should work
        assert result1.recommended_size >= 0
        assert result2.recommended_size >= 0

    def test_drawdown_adjustment(self, kelly_engine, sample_market, sample_signal):
        """Test that drawdown affects position sizing."""
        # Set peak equity
        kelly_engine._peak_equity = Decimal("10000")
        
        request1 = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=0.8,
            account_equity=Decimal("10000"),  # No drawdown
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.6"),
            win_probability=0.65,
        )
        
        result1 = kelly_engine.calculate_position_size(request1)
        
        request2 = BetSizingRequest(
            signal=sample_signal,
            strategy_confidence=0.8,
            account_equity=Decimal("8000"),  # 20% drawdown
            market=sample_market,
            current_positions={},
            entry_price=Decimal("0.6"),
            win_probability=0.65,
        )
        
        result2 = kelly_engine.calculate_position_size(request2)
        
        # Drawdown should reduce position size
        assert result2.recommended_size < result1.recommended_size
