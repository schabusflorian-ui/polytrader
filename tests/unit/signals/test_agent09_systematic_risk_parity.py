"""
Unit tests for Agent 09 Systematic Risk Parity Strategy.
"""

import pytest
from datetime import datetime
from decimal import Decimal
from unittest.mock import Mock

import pandas as pd

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.strategies.systematic_risk_parity_strategy import (
    SystematicRiskParityStrategy,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext


@pytest.fixture
def sample_outcome():
    """Create a sample outcome (Outcome model uses 'name' not 'title')."""
    return Outcome(
        id="outcome_yes_1",
        market_id="mkt_1",
        name="Yes",
        price=Decimal("0.55"),
    )


@pytest.fixture
def sample_market(sample_outcome):
    """Create a sample market."""
    return Market(
        id="mkt_1",
        slug="test-market",
        question="Test?",
        description="Test",
        category="testing",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
    )


@pytest.fixture
def context():
    """Minimal strategy context."""
    return StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=Mock(),
        available_capital=Decimal("10000"),
    )


@pytest.fixture
def strategy():
    """Strategy with small lookback for tests (multi-horizon compatible)."""
    return SystematicRiskParityStrategy(
        lookback_bars=5,
        lookback_short=5,
        lookback_medium=5,
        min_bars=5,
        min_abs_return_for_signal=0.005,
        require_medium_alignment=False,
        use_trailing_stop=False,
    )


class TestSystematicRiskParityStrategy:
    """Tests for SystematicRiskParityStrategy."""

    def test_strategy_properties(self, strategy):
        """Test name and version."""
        assert strategy.name == "systematic_risk_parity"
        assert strategy.version == "1.2.0"

    def test_no_signal_without_ohlcv(self, strategy, sample_market, sample_outcome, context):
        """Defensive: no OHLCV => empty result."""
        market_data = MarketData(market=sample_market, ohlcv=None, all_outcomes=[sample_outcome])
        result = strategy.analyze(sample_market, market_data, context)
        assert result.strategy_name == strategy.name
        assert result.signals == []
        assert result.confidence == 0.0
        assert "no_ohlcv_data" in result.market_conditions.get("error", "")

    def test_no_signal_with_empty_ohlcv(self, strategy, sample_market, sample_outcome, context):
        """Defensive: empty OHLCV => empty result."""
        market_data = MarketData(
            market=sample_market,
            ohlcv=pd.DataFrame(),
            all_outcomes=[sample_outcome],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert result.signals == []
        assert result.confidence == 0.0

    def test_no_signal_without_outcomes(self, strategy, sample_market, sample_outcome, context):
        """Defensive: no all_outcomes => empty result."""
        ohlcv = pd.DataFrame({"close": [0.5] * 10})
        market_data = MarketData(market=sample_market, ohlcv=ohlcv, all_outcomes=None)
        result = strategy.analyze(sample_market, market_data, context)
        assert result.signals == []
        assert "no_outcomes" in result.market_conditions.get("error", "")

    def test_no_signal_insufficient_bars(self, strategy, sample_market, sample_outcome, context):
        """Defensive: bars < min_bars => empty result."""
        ohlcv = pd.DataFrame({"close": [0.5, 0.51, 0.52]})  # 3 bars, min_bars=5
        market_data = MarketData(
            market=sample_market,
            ohlcv=ohlcv,
            all_outcomes=[sample_outcome],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert result.signals == []
        assert "insufficient_bars" in result.market_conditions.get("error", "")

    def test_signal_uses_outcome_id_from_all_outcomes(self, strategy, sample_market, context):
        """Signal must use market_data.all_outcomes[0].id, not market.id."""
        # Price up over lookback => LONG
        close = [0.40, 0.42, 0.44, 0.46, 0.48, 0.50]  # strong positive return
        ohlcv = pd.DataFrame({"close": close})
        outcome = Outcome(
            id="outcome_custom_id",
            market_id=sample_market.id,
            name="Yes",
            price=Decimal("0.50"),
        )
        market_data = MarketData(
            market=sample_market,
            ohlcv=ohlcv,
            all_outcomes=[outcome],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert len(result.signals) == 1
        assert result.signals[0].outcome_id == "outcome_custom_id"
        assert result.signals[0].market_id == sample_market.id

    def test_long_signal_positive_momentum(self, strategy, sample_market, sample_outcome, context):
        """Positive recent return => LONG signal."""
        close = [0.40, 0.42, 0.44, 0.46, 0.48, 0.50]
        ohlcv = pd.DataFrame({"close": close})
        market_data = MarketData(
            market=sample_market,
            ohlcv=ohlcv,
            all_outcomes=[sample_outcome],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert len(result.signals) == 1
        assert result.signals[0].direction == SignalDirection.LONG
        assert 0.0 <= result.signals[0].strength <= 1.0
        assert result.signals[0].source == strategy.name

    def test_short_signal_negative_momentum(self, strategy, sample_market, sample_outcome, context):
        """Negative recent return => SHORT signal."""
        close = [0.60, 0.58, 0.56, 0.54, 0.52, 0.50]
        ohlcv = pd.DataFrame({"close": close})
        market_data = MarketData(
            market=sample_market,
            ohlcv=ohlcv,
            all_outcomes=[sample_outcome],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert len(result.signals) == 1
        assert result.signals[0].direction == SignalDirection.SHORT

    def test_no_signal_momentum_below_threshold(self, strategy, sample_market, sample_outcome, context):
        """Small |return| => no signal (momentum below threshold)."""
        close = [0.50, 0.501, 0.502, 0.502, 0.5024, 0.5024]  # return ~0.48% < 0.5% threshold
        ohlcv = pd.DataFrame({"close": close})
        market_data = MarketData(
            market=sample_market,
            ohlcv=ohlcv,
            all_outcomes=[sample_outcome],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert result.signals == []
        assert "momentum_below_threshold" in result.market_conditions.get("reason", "")

    def test_result_has_all_required_fields(self, strategy, sample_market, sample_outcome, context):
        """StrategyResult must include strategy_name, signals, confidence, market_conditions, metadata, timestamp."""
        close = [0.40, 0.45, 0.50, 0.52, 0.54, 0.56]
        ohlcv = pd.DataFrame({"close": close})
        market_data = MarketData(
            market=sample_market,
            ohlcv=ohlcv,
            all_outcomes=[sample_outcome],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert hasattr(result, "strategy_name")
        assert result.strategy_name == strategy.name
        assert hasattr(result, "signals")
        assert hasattr(result, "confidence")
        assert hasattr(result, "market_conditions")
        assert hasattr(result, "metadata")
        assert hasattr(result, "timestamp")
        assert isinstance(result.timestamp, datetime)

    def test_risk_controls_portfolio_style(self, strategy, sample_market, sample_outcome):
        """Risk controls: stop-loss, take-profit, time-based exit (portfolio band)."""
        from polytrader.core.models import Signal

        signal = Signal(
            market_id=sample_market.id,
            outcome_id=sample_outcome.id,
            direction=SignalDirection.LONG,
            strength=0.7,
            source=strategy.name,
        )
        controls = strategy.get_risk_controls_for_signal(
            signal, "pos_1", Decimal("0.50")
        )
        control_types = [c.control_type.value for c in controls]
        assert "stop_loss" in control_types
        assert "take_profit" in control_types
        assert "time_based_exit" in control_types
        stop = next(c for c in controls if c.control_type.value == "stop_loss")
        assert float(stop.trigger_pnl_pct) <= -0.09
        assert float(stop.trigger_pnl_pct) >= -0.12
        take = next(c for c in controls if c.control_type.value == "take_profit")
        assert float(take.trigger_pnl_pct) >= 0.25
        assert float(take.trigger_pnl_pct) <= 0.45
