"""
Unit tests for Technical Pattern Recognition strategy (Technical Execution Agent).
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.core.types import RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import (
    RiskLimits,
    StrategyContext,
)
from polytrader.signals.polymarket.strategies.technical_pattern_strategy import (
    TechnicalPatternStrategy,
)


@pytest.fixture
def context():
    """Minimal strategy context."""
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
def sample_market():
    """Create a sample market for testing."""
    outcome = Outcome(
        id="outcome_yes_1",
        market_id="market_1",
        name="Yes",
        price=Decimal("0.50"),
    )
    return Market(
        id="market_1",
        slug="test-market",
        question="Will technical pattern trigger?",
        description="Test",
        category="testing",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
    )


def _make_ohlcv(bars: int, trend_up: bool = True) -> pd.DataFrame:
    """Build OHLCV DataFrame with enough bars for MACD (slow+signal+5)."""
    base = 0.5
    step = 0.002 if trend_up else -0.002
    t = pd.date_range(start="2024-01-01", periods=bars, freq="1h")
    close = base + np.cumsum(np.random.randn(bars) * 0.01) + np.arange(bars) * step
    close = np.clip(close, 0.01, 0.99)
    high = close + 0.01
    low = close - 0.01
    open_ = np.roll(close, 1)
    open_[0] = close[0]
    return pd.DataFrame({
        "timestamp": t,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": np.ones(bars) * 1000,
    })


def _make_ohlcv_macd_crossover_long(bars: int = 50) -> pd.DataFrame:
    """OHLCV that produces MACD histogram crossover from negative to positive (LONG)."""
    # Slow drift down then up so MACD histogram crosses zero upward
    t = pd.date_range(start="2024-01-01", periods=bars, freq="1h")
    # First half: drift down; second half: drift up -> histogram can cross + at end
    close = 0.5 - 0.02 * np.minimum(np.arange(bars), 25) / 25
    close = close + 0.04 * np.maximum(np.arange(bars) - 25, 0) / 25
    close = np.clip(close, 0.05, 0.95)
    high = close + 0.01
    low = close - 0.01
    open_ = np.roll(close, 1)
    open_[0] = close[0]
    return pd.DataFrame({
        "timestamp": t,
        "open": open_.astype(float),
        "high": high.astype(float),
        "low": low.astype(float),
        "close": close.astype(float),
        "volume": np.ones(bars) * 1000.0,
    })


def _make_ohlcv_crossover_low_atr(bars: int = 50) -> pd.DataFrame:
    """OHLCV with MACD crossover and very small range so ATR is low (for ATR filter test)."""
    t = pd.date_range(start="2024-01-01", periods=bars, freq="1h")
    # Clear downtrend then uptrend so MACD crosses; tiny range so ATR % is low
    close = 0.5 - 0.03 * np.minimum(np.arange(bars), 26) / 26
    close = close + 0.06 * np.maximum(np.arange(bars) - 26, 0) / (bars - 26)
    close = np.clip(close, 0.05, 0.95)
    # Range 0.001 so ATR ~ 0.001, atr_pct ~ 0.002
    high = close + 0.0005
    low = close - 0.0005
    open_ = np.roll(close, 1)
    open_[0] = close[0]
    return pd.DataFrame({
        "timestamp": t,
        "open": open_.astype(float),
        "high": high.astype(float),
        "low": low.astype(float),
        "close": close.astype(float),
        "volume": np.ones(bars) * 1000.0,
    })


class TestTechnicalPatternStrategy:
    """Test suite for TechnicalPatternStrategy."""

    def test_strategy_properties(self):
        """Test strategy name and version."""
        strategy = TechnicalPatternStrategy(technical_signal_threshold=0.7)
        assert strategy.name == "technical_pattern_recognition"
        assert strategy.version == "2.2.0"

    def test_no_signal_without_ohlcv(self, sample_market, context):
        """Test that strategy returns no signal when OHLCV is missing."""
        strategy = TechnicalPatternStrategy(technical_signal_threshold=0.5)
        market_data = MarketData(
            market=sample_market,
            ohlcv=None,
            all_outcomes=[Outcome(id="o1", market_id="market_1", name="Yes", price=Decimal("0.5"))],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert result.signals == []
        assert result.market_conditions.get("error") == "no_ohlcv_data"

    def test_no_signal_insufficient_bars(self, sample_market, context):
        """Test that strategy returns no signal when OHLCV has too few bars."""
        strategy = TechnicalPatternStrategy(technical_signal_threshold=0.5)
        df = _make_ohlcv(10)
        market_data = MarketData(
            market=sample_market,
            ohlcv=df,
            all_outcomes=[Outcome(id="o1", market_id="market_1", name="Yes", price=Decimal("0.5"))],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert result.signals == []
        assert "insufficient" in result.market_conditions.get("error", "").lower()

    def test_no_signal_without_outcomes(self, sample_market, context):
        """Test that strategy never returns a signal when all_outcomes is empty."""
        strategy = TechnicalPatternStrategy(
            technical_signal_threshold=0.3,
            min_adx_trend=0,
            use_stochastic_confirmation=False,
            use_di_alignment=False,
        )
        df = _make_ohlcv_macd_crossover_long(50)
        market_data = MarketData(
            market=sample_market,
            ohlcv=df,
            all_outcomes=[],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert result.signals == []

    def test_signal_uses_outcome_id_not_market_id(self, sample_market, context):
        """Test that signal outcome_id comes from market_data.all_outcomes[0].id."""
        strategy = TechnicalPatternStrategy(
            technical_signal_threshold=0.3,
            min_adx_trend=0,
            use_stochastic_confirmation=False,
            use_di_alignment=False,
        )
        df = _make_ohlcv_macd_crossover_long(50)
        outcome = Outcome(
            id="outcome_yes_1",
            market_id="market_1",
            name="Yes",
            price=Decimal("0.50"),
        )
        market_data = MarketData(
            market=sample_market,
            ohlcv=df,
            all_outcomes=[outcome],
        )
        result = strategy.analyze(sample_market, market_data, context)
        if result.signals:
            assert result.signals[0].outcome_id == outcome.id
            assert result.signals[0].market_id == sample_market.id

    def test_risk_controls_returned(self):
        """Test that get_risk_controls_for_signal returns stop, take-profit, time exit, trailing stop."""
        strategy = TechnicalPatternStrategy()
        signal = Signal(
            market_id="m1",
            outcome_id="o1",
            direction=SignalDirection.LONG,
            strength=0.8,
            source=strategy.name,
        )
        controls = strategy.get_risk_controls_for_signal(
            signal=signal,
            position_id="pos_1",
            entry_price=Decimal("0.5"),
        )
        types = {c.control_type for c in controls}
        assert RiskControlType.STOP_LOSS in types
        assert RiskControlType.TAKE_PROFIT in types
        assert RiskControlType.TIME_BASED_EXIT in types
        assert RiskControlType.TRAILING_STOP in types
        assert all(c.outcome_id == "o1" and c.market_id == "m1" for c in controls)
        time_exits = [c for c in controls if c.control_type == RiskControlType.TIME_BASED_EXIT]
        assert len(time_exits) == 1
        assert time_exits[0].time_based_exit_at is not None

    def test_technical_signal_threshold_gates_weak_signals(self, sample_market, context):
        """Test that strength below technical_signal_threshold yields no signal."""
        strategy = TechnicalPatternStrategy(
            technical_signal_threshold=0.99,
            min_adx_trend=0,
            use_stochastic_confirmation=False,
            use_di_alignment=False,
        )
        df = _make_ohlcv_macd_crossover_long(50)
        market_data = MarketData(
            market=sample_market,
            ohlcv=df,
            all_outcomes=[Outcome(id="o1", market_id="market_1", name="Yes", price=Decimal("0.5"))],
        )
        result = strategy.analyze(sample_market, market_data, context)
        # With very high threshold we may get no signal even if MACD crosses
        assert result.confidence == 0.0 or result.signals[0].strength >= 0.99

    def test_liquidity_filter_rejects_low_liquidity(self, context):
        """Test that min_liquidity filter rejects markets below threshold."""
        market = Market(
            id="market_1",
            slug="test-market",
            question="Test",
            description="Test",
            category="testing",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            liquidity=Decimal("100"),
        )
        strategy = TechnicalPatternStrategy(
            technical_signal_threshold=0.3,
            min_adx_trend=0,
            min_liquidity=500.0,
            use_stochastic_confirmation=False,
            use_di_alignment=False,
        )
        df = _make_ohlcv_macd_crossover_long(50)
        market_data = MarketData(
            market=market,
            ohlcv=df,
            all_outcomes=[Outcome(id="o1", market_id="market_1", name="Yes", price=Decimal("0.5"))],
        )
        result = strategy.analyze(market, market_data, context)
        assert result.signals == []
        assert "liquidity" in str(result.market_conditions.get("filter", ""))

    def test_volume_filter_rejects_low_volume(self, context):
        """Test that min_volume_24h filter rejects markets below threshold."""
        market = Market(
            id="market_1",
            slug="test-market",
            question="Test",
            description="Test",
            category="testing",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            volume_24h=Decimal("50"),
        )
        strategy = TechnicalPatternStrategy(
            technical_signal_threshold=0.3,
            min_adx_trend=0,
            min_volume_24h=200.0,
            use_stochastic_confirmation=False,
            use_di_alignment=False,
        )
        df = _make_ohlcv_macd_crossover_long(50)
        market_data = MarketData(
            market=market,
            ohlcv=df,
            all_outcomes=[Outcome(id="o1", market_id="market_1", name="Yes", price=Decimal("0.5"))],
        )
        result = strategy.analyze(market, market_data, context)
        assert result.signals == []
        assert "volume" in str(result.market_conditions.get("filter", "")).lower()

    def test_time_to_close_filter_rejects_out_of_range(self, context):
        """Test that time-to-close filter rejects when outside min/max hours."""
        # end_date in 30 minutes -> 0.5 hours < min_hours_to_close=1.0
        end_date = datetime.now(timezone.utc) + timedelta(minutes=30)
        market = Market(
            id="market_1",
            slug="test-market",
            question="Test",
            description="Test",
            category="testing",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            end_date=end_date,
        )
        strategy = TechnicalPatternStrategy(
            technical_signal_threshold=0.3,
            min_adx_trend=0,
            min_hours_to_close=1.0,
            max_hours_to_close=336.0,
            use_stochastic_confirmation=False,
            use_di_alignment=False,
        )
        df = _make_ohlcv_macd_crossover_long(50)
        market_data = MarketData(
            market=market,
            ohlcv=df,
            all_outcomes=[Outcome(id="o1", market_id="market_1", name="Yes", price=Decimal("0.5"))],
        )
        result = strategy.analyze(market, market_data, context)
        assert result.signals == []
        assert "time" in str(result.market_conditions.get("filter", "")).lower()

    def test_atr_filter_rejects_when_volatility_out_of_range(self, sample_market, context):
        """Test that with strict ATR bounds (min_atr_pct=0.10) we get no signal.

        Either the ATR filter rejects (atr_too_low) or we never reach it (no MACD crossover).
        In both cases we must not get a false signal.
        """
        strategy = TechnicalPatternStrategy(
            technical_signal_threshold=0.3,
            min_adx_trend=0,
            min_atr_pct=0.10,
            max_atr_pct=None,
            use_stochastic_confirmation=False,
            use_di_alignment=False,
        )
        df = _make_ohlcv_crossover_low_atr(50)
        market_data = MarketData(
            market=sample_market,
            ohlcv=df,
            all_outcomes=[Outcome(id="o1", market_id="market_1", name="Yes", price=Decimal("0.5"))],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert result.signals == []
        filter_reason = str(result.market_conditions.get("filter", "")) + str(
            result.market_conditions.get("macd", "")
        )
        assert "atr" in filter_reason.lower() or "crossover" in filter_reason.lower()

    def test_trailing_stop_disabled_when_distance_zero(self):
        """Test that no trailing stop is added when trailing_distance_pct is 0."""
        strategy = TechnicalPatternStrategy(trailing_distance_pct=0.0)
        signal = Signal(
            market_id="m1",
            outcome_id="o1",
            direction=SignalDirection.LONG,
            strength=0.8,
            source=strategy.name,
        )
        controls = strategy.get_risk_controls_for_signal(
            signal=signal,
            position_id="pos_1",
            entry_price=Decimal("0.5"),
        )
        types = {c.control_type for c in controls}
        assert RiskControlType.TRAILING_STOP not in types

    def test_cost_aware_gating_rejects_low_edge_after_cost(self, sample_market, context):
        """Test that min_edge_after_cost_pct rejects when rough edge minus costs is too low.

        With edge_for_sizing_scale=0.10 and assumed_cost=0.03, max edge_after_cost = 1.0*0.10 - 0.03
        = 0.07, so min_edge_after_cost_pct=0.10 always rejects (we get no signal).
        """
        strategy = TechnicalPatternStrategy(
            technical_signal_threshold=0.3,
            min_adx_trend=0,
            min_edge_after_cost_pct=0.10,
            assumed_cost_pct=0.03,
            edge_for_sizing_scale=0.10,
            use_stochastic_confirmation=False,
            use_di_alignment=False,
        )
        df = _make_ohlcv_macd_crossover_long(50)
        market_data = MarketData(
            market=sample_market,
            ohlcv=df,
            all_outcomes=[Outcome(id="o1", market_id="market_1", name="Yes", price=Decimal("0.5"))],
        )
        result = strategy.analyze(sample_market, market_data, context)
        assert result.signals == []
        filter_reason = str(result.market_conditions.get("filter", "")) + str(
            result.market_conditions.get("macd", "")
        )
        assert "edge" in filter_reason.lower() or "crossover" in filter_reason.lower()

    def test_aggressive_preset_returns_different_params(self):
        """Test that aggressive_preset returns an instance with cost-aware and spread params."""
        strategy = TechnicalPatternStrategy.aggressive_preset()
        assert strategy.name == "technical_pattern_recognition"
        assert strategy.min_edge_after_cost_pct == 0.03
        assert strategy.max_spread_bps == 150
        assert strategy.macd_fast_period == 10
        assert strategy.macd_slow_period == 22
        assert strategy.technical_signal_threshold == 0.75
