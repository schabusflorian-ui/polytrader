"""
Unit tests for centralized market guards in SignalEngine._should_skip_market().

Verifies that untradeable markets (resolved, near-resolved, zero liquidity,
stale OHLCV) are correctly filtered before strategy analysis.

Also verifies that guards are bypassed in backtest mode (reference_time set)
to prevent filtering historical markets using current DB state (G-047).
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pandas as pd
import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.strategies.market_data import MarketData


def _make_engine() -> SignalEngine:
    """Create a minimal SignalEngine for testing guards."""
    db = MagicMock()
    engine = SignalEngine.__new__(SignalEngine)
    engine.database = db
    return engine


def _make_market(
    status: MarketStatus = MarketStatus.OPEN,
    liquidity: Decimal = Decimal("10000"),
) -> Market:
    return Market(
        id="test_market",
        question="Test?",
        status=status,
        market_type=MarketType.BINARY,
        liquidity=liquidity,
    )


def _make_outcomes(prices: list[float], market_id: str = "test_market") -> list[Outcome]:
    return [
        Outcome(
            id=f"outcome_{i}",
            market_id=market_id,
            name=f"Option {i}",
            price=Decimal(str(p)),
        )
        for i, p in enumerate(prices)
    ]


def _make_ohlcv(hours_ago: float = 1.0, n_bars: int = 20) -> pd.DataFrame:
    """Create OHLCV DataFrame with latest bar at hours_ago from now."""
    now = datetime.utcnow()
    timestamps = [now - timedelta(hours=hours_ago + i) for i in range(n_bars)]
    timestamps.reverse()  # oldest first
    data = {
        "open": [0.5] * n_bars,
        "high": [0.55] * n_bars,
        "low": [0.45] * n_bars,
        "close": [0.5] * n_bars,
        "volume": [100.0] * n_bars,
    }
    df = pd.DataFrame(data, index=pd.DatetimeIndex(timestamps))
    df.index.name = "timestamp"
    return df


class TestShouldSkipMarket:
    """Tests for SignalEngine._should_skip_market()."""

    def test_tradeable_market_passes(self):
        engine = _make_engine()
        market = _make_market()
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.5, 0.5]),
            ohlcv=_make_ohlcv(hours_ago=1.0),
        )
        assert engine._should_skip_market(market, market_data) is None

    def test_resolved_market_skipped(self):
        engine = _make_engine()
        market = _make_market(status=MarketStatus.RESOLVED)
        market_data = MarketData(market=market)
        assert engine._should_skip_market(market, market_data) == "market_resolved"

    def test_all_outcomes_extreme_low_skipped(self):
        engine = _make_engine()
        market = _make_market()
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.01, 0.99]),
        )
        assert engine._should_skip_market(market, market_data) == "all_outcomes_extreme"

    def test_all_outcomes_extreme_high_skipped(self):
        engine = _make_engine()
        market = _make_market()
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.995, 0.005]),
        )
        assert engine._should_skip_market(market, market_data) == "all_outcomes_extreme"

    def test_one_tradeable_outcome_passes(self):
        """If at least one outcome is in tradeable range, don't skip."""
        engine = _make_engine()
        market = _make_market()
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.01, 0.50]),
            ohlcv=_make_ohlcv(hours_ago=1.0),
        )
        assert engine._should_skip_market(market, market_data) is None

    def test_zero_liquidity_open_market_skipped(self):
        engine = _make_engine()
        market = _make_market(liquidity=Decimal("0"))
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.5, 0.5]),
        )
        assert engine._should_skip_market(market, market_data) == "zero_liquidity_open_market"

    def test_zero_liquidity_resolved_market_caught_by_resolved_guard(self):
        """Resolved markets are caught by the resolved check first."""
        engine = _make_engine()
        market = _make_market(status=MarketStatus.RESOLVED, liquidity=Decimal("0"))
        market_data = MarketData(market=market)
        assert engine._should_skip_market(market, market_data) == "market_resolved"

    def test_stale_ohlcv_skipped(self):
        engine = _make_engine()
        market = _make_market()
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.5, 0.5]),
            ohlcv=_make_ohlcv(hours_ago=48.0),  # 48h old
        )
        assert engine._should_skip_market(market, market_data) == "ohlcv_stale"

    def test_fresh_ohlcv_passes(self):
        engine = _make_engine()
        market = _make_market()
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.5, 0.5]),
            ohlcv=_make_ohlcv(hours_ago=6.0),  # 6h old — fine
        )
        assert engine._should_skip_market(market, market_data) is None

    def test_no_ohlcv_passes(self):
        """Markets without OHLCV should not be rejected by freshness check."""
        engine = _make_engine()
        market = _make_market()
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.5, 0.5]),
            ohlcv=None,
        )
        assert engine._should_skip_market(market, market_data) is None

    def test_no_outcomes_passes(self):
        """Markets without outcome data should not be rejected by price check."""
        engine = _make_engine()
        market = _make_market()
        market_data = MarketData(
            market=market,
            all_outcomes=None,
            ohlcv=_make_ohlcv(hours_ago=1.0),
        )
        assert engine._should_skip_market(market, market_data) is None

    def test_boundary_price_0_02_passes(self):
        """Price exactly at 0.02 should NOT be considered extreme."""
        engine = _make_engine()
        market = _make_market()
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.02, 0.98]),
            ohlcv=_make_ohlcv(hours_ago=1.0),
        )
        assert engine._should_skip_market(market, market_data) is None

    def test_boundary_ohlcv_just_under_24h_passes(self):
        """OHLCV just under 24h old should pass."""
        engine = _make_engine()
        market = _make_market()
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.5, 0.5]),
            ohlcv=_make_ohlcv(hours_ago=23.5),
        )
        assert engine._should_skip_market(market, market_data) is None

    def test_nonzero_low_liquidity_passes(self):
        """Markets with low but non-zero liquidity pass the zero-liquidity guard."""
        engine = _make_engine()
        market = _make_market(liquidity=Decimal("1"))
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.5, 0.5]),
            ohlcv=_make_ohlcv(hours_ago=1.0),
        )
        assert engine._should_skip_market(market, market_data) is None


class TestShouldSkipMarketBacktestMode:
    """Tests for backtest bypass: all guards skipped when reference_time is set (G-047).

    In backtest mode, DB fields (status, liquidity, outcome.price) reflect CURRENT
    state, not historical. The backtest engine handles market lifecycle itself, so
    the centralized guards must be bypassed to avoid filtering all historical markets.
    """

    def test_resolved_market_passes_in_backtest(self):
        """Resolved markets should NOT be skipped in backtest mode."""
        engine = _make_engine()
        market = _make_market(status=MarketStatus.RESOLVED)
        market_data = MarketData(market=market)
        backtest_time = datetime(2024, 10, 15, tzinfo=timezone.utc)
        assert engine._should_skip_market(market, market_data, reference_time=backtest_time) is None

    def test_extreme_outcomes_pass_in_backtest(self):
        """Extreme outcome prices should NOT be skipped in backtest mode."""
        engine = _make_engine()
        market = _make_market()
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.01, 0.99]),
        )
        backtest_time = datetime(2024, 10, 15, tzinfo=timezone.utc)
        assert engine._should_skip_market(market, market_data, reference_time=backtest_time) is None

    def test_zero_liquidity_passes_in_backtest(self):
        """Zero liquidity markets should NOT be skipped in backtest mode."""
        engine = _make_engine()
        market = _make_market(liquidity=Decimal("0"))
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.5, 0.5]),
        )
        backtest_time = datetime(2024, 10, 15, tzinfo=timezone.utc)
        assert engine._should_skip_market(market, market_data, reference_time=backtest_time) is None

    def test_stale_ohlcv_passes_in_backtest(self):
        """Stale OHLCV (relative to wall-clock) should NOT be skipped in backtest mode."""
        engine = _make_engine()
        market = _make_market()
        # OHLCV from 2024 — >1 year stale vs wall-clock, but fine for backtest
        ohlcv = _make_ohlcv(hours_ago=48.0)
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.5, 0.5]),
            ohlcv=ohlcv,
        )
        backtest_time = datetime(2024, 10, 15, tzinfo=timezone.utc)
        assert engine._should_skip_market(market, market_data, reference_time=backtest_time) is None

    def test_all_guards_bypassed_simultaneously(self):
        """A market hitting ALL live guards should still pass in backtest mode."""
        engine = _make_engine()
        market = _make_market(status=MarketStatus.RESOLVED, liquidity=Decimal("0"))
        market_data = MarketData(
            market=market,
            all_outcomes=_make_outcomes([0.001, 0.999]),
            ohlcv=_make_ohlcv(hours_ago=720.0),  # 30 days stale
        )
        backtest_time = datetime(2024, 10, 15, tzinfo=timezone.utc)
        assert engine._should_skip_market(market, market_data, reference_time=backtest_time) is None

    def test_naive_reference_time_works(self):
        """Naive datetime (no tzinfo) as reference_time should also bypass guards."""
        engine = _make_engine()
        market = _make_market(status=MarketStatus.RESOLVED)
        market_data = MarketData(market=market)
        # Optimization pipeline uses naive datetimes
        backtest_time = datetime(2024, 10, 15)
        assert engine._should_skip_market(market, market_data, reference_time=backtest_time) is None

    def test_no_reference_time_applies_guards(self):
        """Without reference_time (live mode), guards should still apply."""
        engine = _make_engine()
        market = _make_market(status=MarketStatus.RESOLVED)
        market_data = MarketData(market=market)
        # Explicit None = live mode
        assert engine._should_skip_market(market, market_data, reference_time=None) == "market_resolved"
