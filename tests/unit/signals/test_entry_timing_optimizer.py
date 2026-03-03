"""
Unit tests for EntryTimingOptimizer (Agent 08).

Tests should_enter_now (ENTER/WAIT/SKIP), calculate_position_horizon, recommend_exit_time.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock

import pytest

from polytrader.core.models import Position
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.signals.polymarket.entry_timing_optimizer import EntryTimingOptimizer
from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal
from polytrader.core.types import SignalDirection


def _market(
    market_id: str = "m1",
    category: str = "sports",
    end_date: datetime | None = None,
) -> Market:
    return Market(
        id=market_id,
        slug=f"slug-{market_id}",
        question="Test?",
        description="Test",
        category=category,
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        end_date=end_date or (datetime.now(timezone.utc) + timedelta(hours=24)),
        liquidity=Decimal("20000"),
        volume_total=Decimal("50000"),
    )


def _aggregated_signal(strength: float = 0.7, confidence: float = 0.7) -> AggregatedSignal:
    return AggregatedSignal(
        market_id="m1",
        outcome_id="o1",
        direction=SignalDirection.LONG,
        strength=strength,
        confidence=confidence,
        contributing_strategies=[],
        strategy_weights={},
    )


class TestEntryTimingOptimizerShouldEnterNow:
    """Tests for should_enter_now ENTER/WAIT/SKIP."""

    def test_enter_when_strong_signal_in_optimal_window(self):
        """Strong signal + time to close in optimal window (e.g. 2h for sports) -> ENTER."""
        optimizer = EntryTimingOptimizer()
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=2))
        signal = _aggregated_signal(strength=0.8, confidence=0.8)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "ENTER"
        assert decision.confidence > 0

    def test_skip_weak_signal_near_expiry(self):
        """Weak signal + little time left -> SKIP."""
        optimizer = EntryTimingOptimizer()
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(minutes=30))
        signal = _aggregated_signal(strength=0.3, confidence=0.3)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "SKIP"
        assert "weak" in decision.reason.lower() or "expiry" in decision.reason.lower() or "insufficient" in decision.reason.lower()

    def test_enter_before_optimal_window_decent_signal(self):
        """Before optimal window but signal >= in_window_min -> ENTER (WAIT=DROP, no re-queue)."""
        optimizer = EntryTimingOptimizer()
        # Sports: earliest 4h, latest 1h. So 12h to close = before window
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=12))
        signal = _aggregated_signal(strength=0.6, confidence=0.6)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "ENTER"
        assert "early_entry" in decision.reason

    def test_skip_before_optimal_window_weak_signal(self):
        """Before optimal window and signal < in_window_min -> SKIP."""
        optimizer = EntryTimingOptimizer()
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=12))
        signal = _aggregated_signal(strength=0.2, confidence=0.2)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "SKIP"

    def test_strong_signal_early_entry_before_window(self):
        """Very strong signal before optimal window -> ENTER."""
        optimizer = EntryTimingOptimizer()
        # Sports: 12h to close = before optimal window (4h–1h)
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=12))
        signal = _aggregated_signal(strength=0.9, confidence=0.9)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "ENTER"
        assert "early_entry" in decision.reason

    def test_custom_in_window_min_controls_early_entry(self):
        """Custom in_window_min_signal controls early entry threshold too."""
        # High bar: signal 0.5 < in_window_min 0.6 → SKIP
        optimizer = EntryTimingOptimizer(in_window_min_signal=0.6)
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=12))
        signal = _aggregated_signal(strength=0.5, confidence=0.5)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "SKIP"
        # Lower bar: signal 0.5 >= in_window_min 0.3 → ENTER
        optimizer2 = EntryTimingOptimizer(in_window_min_signal=0.3)
        decision2 = optimizer2.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision2.action == "ENTER"

    def test_configurable_thresholds_weak_signal_near_expiry(self):
        """Custom weak_signal_threshold and near_expiry_hours are respected."""
        optimizer = EntryTimingOptimizer(
            weak_signal_threshold=0.6,
            near_expiry_hours=1.0,
        )
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(minutes=30))
        signal = _aggregated_signal(strength=0.55, confidence=0.55)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "SKIP"
        assert "weak" in decision.reason.lower() or "expiry" in decision.reason.lower()

    def test_configurable_in_window_min_signal(self):
        """Custom in_window_min_signal raises bar for ENTER in optimal window."""
        optimizer = EntryTimingOptimizer(in_window_min_signal=0.7)
        # Sports: optimal window 4h–1h before expiry; acceleration < 2h. Use 3h so in window but not acceleration.
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=3))
        signal = _aggregated_signal(strength=0.6, confidence=0.6)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "SKIP"
        assert "insufficient" in decision.reason.lower()

    def test_ohlcv_high_vol_raises_bar_for_enter(self):
        """When market_data has high recent volatility and time short, ENTER bar is raised."""
        optimizer = EntryTimingOptimizer()
        # Sports: in window but not acceleration. 2.5h to close: in (1h,4h) and > 2h acceleration.
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=2, minutes=30))
        # Signal score = (0.35 + 0.35) / 2 = 0.35, below high-vol bar (0.30 + 0.10 = 0.40)
        signal = _aggregated_signal(strength=0.35, confidence=0.35)
        high_vol_bars = [
            Mock(close=Decimal("0.3")),
            Mock(close=Decimal("0.7")),
            Mock(close=Decimal("0.2")),
            Mock(close=Decimal("0.8")),
            Mock(close=Decimal("0.4")),
        ]
        market_data = Mock(ohlcv_bars=high_vol_bars)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
            market_data=market_data,
        )
        assert decision.action == "SKIP"
        assert "insufficient" in decision.reason.lower()

    def test_no_end_date_returns_enter(self):
        """Market without end_date -> ENTER (no timing gate)."""
        optimizer = EntryTimingOptimizer()
        market = Market(
            id="m1",
            slug="slug-m1",
            question="Test?",
            description="Test",
            category="sports",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            end_date=None,
            liquidity=Decimal("20000"),
            volume_total=Decimal("50000"),
        )
        signal = _aggregated_signal(strength=0.7, confidence=0.7)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "ENTER"


class TestEntryTimingOptimizerPositionHorizon:
    """Tests for calculate_position_horizon."""

    def test_horizon_with_end_date(self):
        """Horizon is positive when market has end_date."""
        optimizer = EntryTimingOptimizer()
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=6))
        horizon = optimizer.calculate_position_horizon(market)
        assert horizon >= timedelta(0)
        assert isinstance(horizon, timedelta)

    def test_horizon_without_end_date(self):
        """Horizon falls back to half_life when no end_date."""
        optimizer = EntryTimingOptimizer()
        market = _market(end_date=None)
        horizon = optimizer.calculate_position_horizon(market)
        assert horizon >= timedelta(0)


class TestEntryTimingOptimizerRecommendExitTime:
    """Tests for recommend_exit_time."""

    def test_recommend_exit_time_with_end_date(self):
        """Returns exit time before acceleration when market has end_date."""
        optimizer = EntryTimingOptimizer()
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=5))
        position = Position(
            market_id=market.id,
            outcome_id="o1",
            quantity=Decimal("100"),
            entry_price=Decimal("0.5"),
        )
        exit_time = optimizer.recommend_exit_time(position, market)
        assert exit_time is not None
        assert exit_time < market.end_date

    def test_recommend_exit_time_without_end_date(self):
        """Returns None when market has no end_date."""
        optimizer = EntryTimingOptimizer()
        market = Market(
            id="m1",
            slug="slug-m1",
            question="Test?",
            description="Test",
            category="sports",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            end_date=None,
            liquidity=Decimal("20000"),
            volume_total=Decimal("50000"),
        )
        position = Position(
            market_id=market.id,
            outcome_id="o1",
            quantity=Decimal("100"),
            entry_price=Decimal("0.5"),
        )
        exit_time = optimizer.recommend_exit_time(position, market)
        assert exit_time is None


class TestEntryTimingOptimizerEdgeCases:
    """Edge cases and boundary conditions."""

    def test_signal_like_protocol_accepts_any_strength_confidence(self):
        """Should work with any object that has .strength and .confidence."""
        optimizer = EntryTimingOptimizer()
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=2))
        class FakeSignal:
            strength = 0.8
            confidence = 0.8
        decision = optimizer.should_enter_now(
            signal=FakeSignal(),
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action in ("ENTER", "WAIT", "SKIP")
        assert decision.confidence >= 0
        assert decision.reason

    def test_crypto_category_in_window_enter(self):
        """Crypto: 2h–15min window; 1h to close should ENTER with strong signal."""
        optimizer = EntryTimingOptimizer()
        market = Market(
            id="c1",
            slug="crypto-1",
            question="BTC above 100k?",
            description="",
            category="crypto",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            end_date=datetime.now(timezone.utc) + timedelta(hours=1),
            liquidity=Decimal("50000"),
            volume_total=Decimal("100000"),
        )
        signal = _aggregated_signal(strength=0.75, confidence=0.75)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "ENTER"

    def test_politics_category_far_out_enters_decent_signal(self):
        """Politics: 10 days to close, decent signal -> ENTER (WAIT=DROP, no re-queue)."""
        optimizer = EntryTimingOptimizer()
        market = Market(
            id="p1",
            slug="politics-1",
            question="Election outcome?",
            description="",
            category="politics",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            end_date=datetime.now(timezone.utc) + timedelta(days=10),
            liquidity=Decimal("20000"),
            volume_total=Decimal("50000"),
        )
        signal = _aggregated_signal(strength=0.6, confidence=0.6)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "ENTER"

    def test_boundary_signal_strength_0_5_in_window(self):
        """Exactly 0.5 signal in window -> ENTER."""
        optimizer = EntryTimingOptimizer()
        market = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=2))
        signal = _aggregated_signal(strength=0.5, confidence=0.5)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "ENTER"

    def test_horizon_decreases_as_expiry_approaches(self):
        """Position horizon should be shorter when end_date is closer."""
        optimizer = EntryTimingOptimizer()
        market_far = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=48))
        market_near = _market(end_date=datetime.now(timezone.utc) + timedelta(hours=2))
        horizon_far = optimizer.calculate_position_horizon(market_far)
        horizon_near = optimizer.calculate_position_horizon(market_near)
        assert horizon_near < horizon_far
