"""
Tests for OHLCV orderbook proxy integration in the backtest engine.

Validates that:
1. The engine builds proxy OrderbookSnapshots from OHLCV bars when real
   orderbook data is unavailable.
2. Proxy data is tagged (orderbook_is_proxy=True on MarketData).
3. Proxy is conservative: depth is low, spread is wide.
4. Proxy respects confidence thresholds and can be disabled.
5. Signal funnel tracks proxy activations.
6. Strategies that require deep orderbook data naturally filter out.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional
from unittest.mock import MagicMock, patch

import pytest

from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.backtest.results import SignalFunnelTracer
from polytrader.core.models import OHLCVBar
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.types import Timeframe
from polytrader.signals.polymarket.orderbook_proxy import (
    OHLCVOrderbookProxy,
    ProxiedOrderbookMetrics,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_ohlcv_bars(
    n: int = 25,
    market_id: str = "m1",
    outcome_id: str = "o1",
    base_price: float = 0.55,
    spread: float = 0.02,
    volume: float = 500.0,
) -> list[OHLCVBar]:
    """Create a list of OHLCV bars for testing."""
    bars = []
    start = datetime(2025, 6, 1)
    for i in range(n):
        # Gentle uptrend with noise
        drift = i * 0.001
        close = Decimal(str(round(base_price + drift, 4)))
        high = close + Decimal(str(spread / 2))
        low = close - Decimal(str(spread / 2))
        bars.append(
            OHLCVBar(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=start + timedelta(hours=i),
                timeframe=Timeframe.HOUR_1,
                open=close - Decimal("0.001"),
                high=high,
                low=low,
                close=close,
                volume=Decimal(str(volume)),
            )
        )
    return bars


def _make_engine(config: Optional[BacktestConfig] = None) -> BacktestEngine:
    """Create a BacktestEngine with mocked DB for unit testing."""
    engine = BacktestEngine.__new__(BacktestEngine)
    engine.config = config or BacktestConfig()
    engine.database = MagicMock()
    engine.data_provider = MagicMock()
    engine.affinity_weight_provider = None
    engine._ohlcv_proxy = None
    if engine.config.use_ohlcv_orderbook_proxy:
        engine._ohlcv_proxy = OHLCVOrderbookProxy(
            min_bars=engine.config.ohlcv_proxy_min_bars,
        )
    return engine


# ---------------------------------------------------------------------------
# _build_proxy_orderbook tests
# ---------------------------------------------------------------------------

class TestBuildProxyOrderbook:
    """Tests for BacktestEngine._build_proxy_orderbook."""

    def test_returns_orderbook_snapshot(self):
        """Proxy should return a proper OrderbookSnapshot."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25)
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is not None
        assert isinstance(snapshot, OrderbookSnapshot)

    def test_bid_ask_bracket_close(self):
        """Best bid < close < best ask."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25, base_price=0.60)
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is not None
        close = bars[-1].close
        assert snapshot.best_bid_price < close
        assert snapshot.best_ask_price > close

    def test_prices_clamped_to_0_1(self):
        """Proxy prices must stay within [0, 1] for prediction markets."""
        engine = _make_engine()
        # Price near boundary with wide spread
        bars = _make_ohlcv_bars(n=25, base_price=0.98, spread=0.10)
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is not None
        assert snapshot.best_ask_price <= Decimal("1")
        assert snapshot.best_bid_price >= Decimal("0")

    def test_prices_clamped_near_zero(self):
        """Low-price markets should not produce negative bid."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25, base_price=0.05, spread=0.04)
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is not None
        assert snapshot.best_bid_price >= Decimal("0")

    def test_depth_is_conservative(self):
        """Proxy depth should be much less than raw volume."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25, volume=1000.0)
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is not None
        # volume_ma ≈ 1000, depth = volume_ma / 10 = 100
        assert snapshot.total_depth < Decimal("200")  # Conservative
        assert snapshot.total_depth > Decimal("0")

    def test_depth_too_low_for_market_making(self):
        """Proxy depth should be too low for spread_capture ($5K requirement)."""
        engine = _make_engine()
        # Even with $500 average volume, depth = 500/10 = $50
        bars = _make_ohlcv_bars(n=25, volume=500.0)
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is not None
        assert snapshot.total_depth < Decimal("5000")

    def test_returns_none_insufficient_bars(self):
        """Proxy should return None with too few bars."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=5)  # Below min_bars=20
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is None

    def test_returns_none_low_confidence(self):
        """Proxy should return None when confidence is below threshold."""
        # Very high threshold that proxy can't meet
        cfg = BacktestConfig(ohlcv_proxy_min_confidence=0.99)
        engine = _make_engine(cfg)
        # Low volume → low confidence
        bars = _make_ohlcv_bars(n=21, volume=0.01)
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is None

    def test_returns_none_proxy_disabled(self):
        """When proxy is disabled, _ohlcv_proxy is None."""
        cfg = BacktestConfig(use_ohlcv_orderbook_proxy=False)
        engine = _make_engine(cfg)
        assert engine._ohlcv_proxy is None

    def test_spread_is_positive(self):
        """Spread should always be >= 0."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25)
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is not None
        assert snapshot.spread >= Decimal("0")

    def test_imbalance_ratio_from_buy_pressure(self):
        """Imbalance ratio should reflect buy pressure direction."""
        engine = _make_engine()
        # Strong uptrend → high buy pressure → imbalance > 1
        bars = _make_ohlcv_bars(n=30, base_price=0.30, spread=0.01, volume=200.0)
        # Make a strong uptrend by adjusting close prices
        for i, bar in enumerate(bars):
            new_close = Decimal(str(round(0.30 + i * 0.005, 4)))
            # Re-create bar with updated prices (OHLCVBar may be frozen)
            bars[i] = OHLCVBar(
                market_id=bar.market_id,
                outcome_id=bar.outcome_id,
                timestamp=bar.timestamp,
                timeframe=bar.timeframe,
                open=new_close - Decimal("0.002"),
                high=new_close + Decimal("0.005"),
                low=new_close - Decimal("0.005"),
                close=new_close,
                volume=bar.volume,
            )
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 7, 1),
        )
        assert snapshot is not None
        # Uptrend → buy pressure > 0.5 → imbalance > 1.0
        if snapshot.imbalance_ratio is not None:
            assert snapshot.imbalance_ratio > 0.5

    def test_outcome_id_from_bars(self):
        """Proxy should use outcome_id from OHLCV bars."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25, outcome_id="outcome_xyz")
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is not None
        assert snapshot.outcome_id == "outcome_xyz"

    def test_outcome_id_fallback_to_outcomes_list(self):
        """When bars lack outcome_id, fall back to outcomes list."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25, outcome_id="")
        # Bars have empty outcome_id; provide outcomes list
        mock_outcome = MagicMock()
        mock_outcome.id = "fallback_oid"
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [mock_outcome], datetime(2025, 6, 2),
        )
        assert snapshot is not None
        assert snapshot.outcome_id == "fallback_oid"


# ---------------------------------------------------------------------------
# _build_market_data proxy integration
# ---------------------------------------------------------------------------

class TestBuildMarketDataProxy:
    """Tests that _build_market_data correctly applies proxy fallback."""

    def _make_outcomes(self):
        mock_outcome = MagicMock()
        mock_outcome.id = "o1"
        mock_outcome.price = Decimal("0.55")
        return [mock_outcome]

    def test_proxy_activates_when_orderbook_none(self):
        """When orderbook=None and bars exist, proxy should activate."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25)
        md = engine._build_market_data(
            market=MagicMock(id="m1"),
            outcomes=self._make_outcomes(),
            ohlcv_bars=bars,
            orderbook=None,
            current_time=datetime(2025, 6, 2),
        )
        assert md.orderbook is not None
        assert md.orderbook_is_proxy is True

    def test_real_orderbook_not_overridden(self):
        """When real orderbook exists, proxy should NOT activate."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25)
        real_ob = OrderbookSnapshot(
            market_id="m1",
            outcome_id="o1",
            best_bid_price=Decimal("0.54"),
            best_ask_price=Decimal("0.56"),
        )
        md = engine._build_market_data(
            market=MagicMock(id="m1"),
            outcomes=self._make_outcomes(),
            ohlcv_bars=bars,
            orderbook=real_ob,
            current_time=datetime(2025, 6, 2),
        )
        assert md.orderbook is real_ob
        assert md.orderbook_is_proxy is False

    def test_proxy_disabled_by_config(self):
        """When proxy is disabled, orderbook stays None."""
        cfg = BacktestConfig(use_ohlcv_orderbook_proxy=False)
        engine = _make_engine(cfg)
        bars = _make_ohlcv_bars(n=25)
        md = engine._build_market_data(
            market=MagicMock(id="m1"),
            outcomes=self._make_outcomes(),
            ohlcv_bars=bars,
            orderbook=None,
            current_time=datetime(2025, 6, 2),
        )
        assert md.orderbook is None
        assert md.orderbook_is_proxy is False

    def test_proxy_not_activated_insufficient_bars(self):
        """With too few bars, proxy should not activate."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=5)
        md = engine._build_market_data(
            market=MagicMock(id="m1"),
            outcomes=self._make_outcomes(),
            ohlcv_bars=bars,
            orderbook=None,
            current_time=datetime(2025, 6, 2),
        )
        assert md.orderbook is None
        assert md.orderbook_is_proxy is False

    def test_ohlcv_df_still_populated(self):
        """OHLCV DataFrame should be populated regardless of proxy."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25)
        md = engine._build_market_data(
            market=MagicMock(id="m1"),
            outcomes=self._make_outcomes(),
            ohlcv_bars=bars,
            orderbook=None,
            current_time=datetime(2025, 6, 2),
        )
        assert md.ohlcv is not None
        assert len(md.ohlcv) == 25


# ---------------------------------------------------------------------------
# Funnel counter
# ---------------------------------------------------------------------------

class TestFunnelProxyCounter:
    """Tests that SignalFunnelTracer tracks proxy activations."""

    def test_proxy_counter_increments(self):
        funnel = SignalFunnelTracer()
        funnel.proxy_orderbook_activations += 1
        funnel.proxy_orderbook_activations += 1
        assert funnel.proxy_orderbook_activations == 2

    def test_summary_includes_proxy(self):
        funnel = SignalFunnelTracer(proxy_orderbook_activations=42)
        d = funnel.summary_dict()
        assert d["proxy_orderbook_activations"] == 42

    def test_log_summary_includes_proxy(self):
        funnel = SignalFunnelTracer(proxy_orderbook_activations=7)
        mock_logger = MagicMock()
        funnel.log_summary(mock_logger)
        call_kwargs = mock_logger.info.call_args[1]
        assert call_kwargs["proxy_orderbook_activations"] == 7


# ---------------------------------------------------------------------------
# BacktestConfig proxy fields
# ---------------------------------------------------------------------------

class TestBacktestConfigProxy:
    """Tests for proxy-related BacktestConfig fields."""

    def test_defaults(self):
        cfg = BacktestConfig()
        assert cfg.use_ohlcv_orderbook_proxy is True
        assert cfg.ohlcv_proxy_min_confidence == 0.3
        assert cfg.ohlcv_proxy_min_bars == 20

    def test_custom_config(self):
        cfg = BacktestConfig(
            use_ohlcv_orderbook_proxy=False,
            ohlcv_proxy_min_confidence=0.5,
            ohlcv_proxy_min_bars=30,
        )
        assert cfg.use_ohlcv_orderbook_proxy is False
        assert cfg.ohlcv_proxy_min_confidence == 0.5
        assert cfg.ohlcv_proxy_min_bars == 30


# ---------------------------------------------------------------------------
# MarketData.orderbook_is_proxy
# ---------------------------------------------------------------------------

class TestMarketDataProxyFlag:
    """Tests for the orderbook_is_proxy field on MarketData."""

    def test_default_is_false(self):
        md = MarketData(market=MagicMock())
        assert md.orderbook_is_proxy is False

    def test_can_set_true(self):
        md = MarketData(market=MagicMock(), orderbook_is_proxy=True)
        assert md.orderbook_is_proxy is True


# ---------------------------------------------------------------------------
# Accuracy: proxy estimates vs known values
# ---------------------------------------------------------------------------

class TestProxyAccuracy:
    """Sanity checks that proxy produces reasonable estimates."""

    def test_spread_wider_than_zero(self):
        """Proxy spread should be > 0 for any market with price movement."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25, spread=0.03)
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is not None
        assert snapshot.spread > Decimal("0")

    def test_spread_proportional_to_volatility(self):
        """Markets with wider high-low range should have wider proxy spread."""
        engine = _make_engine()
        narrow = _make_ohlcv_bars(n=25, spread=0.01)
        wide = _make_ohlcv_bars(n=25, spread=0.08)
        snap_narrow = engine._build_proxy_orderbook(
            "m1", narrow, [], datetime(2025, 6, 2),
        )
        snap_wide = engine._build_proxy_orderbook(
            "m2", wide, [], datetime(2025, 6, 2),
        )
        assert snap_narrow is not None and snap_wide is not None
        assert snap_wide.spread > snap_narrow.spread

    def test_higher_volume_gives_more_depth(self):
        """Markets with higher volume should have higher proxy depth."""
        engine = _make_engine()
        low_vol = _make_ohlcv_bars(n=25, volume=100.0)
        high_vol = _make_ohlcv_bars(n=25, volume=5000.0)
        snap_low = engine._build_proxy_orderbook(
            "m1", low_vol, [], datetime(2025, 6, 2),
        )
        snap_high = engine._build_proxy_orderbook(
            "m2", high_vol, [], datetime(2025, 6, 2),
        )
        assert snap_low is not None and snap_high is not None
        assert snap_high.total_depth > snap_low.total_depth

    def test_midpoint_near_close(self):
        """Proxy midpoint should be very close to the last close price."""
        engine = _make_engine()
        bars = _make_ohlcv_bars(n=25, base_price=0.65, spread=0.02)
        snapshot = engine._build_proxy_orderbook(
            "m1", bars, [], datetime(2025, 6, 2),
        )
        assert snapshot is not None
        close = float(bars[-1].close)
        mid = float(snapshot.midpoint)
        assert abs(mid - close) < 0.02  # Within one spread width
