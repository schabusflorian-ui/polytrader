"""
Prompt-specific tests for Agent 08 (Time Decay & Convergence Modeling).

- test_sports_convergence_timing: Sports markets recommend entry 1-4 hours before event.
- test_political_convergence_slow: Political markets have slower convergence rates.
- test_skip_weak_signals_near_expiry: Weak signal + little time remaining yields SKIP.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.signals.polymarket.entry_timing_optimizer import EntryTimingOptimizer
from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal
from polytrader.signals.polymarket.time_decay_analyzer import TimeDecayAnalyzer
from polytrader.core.types import SignalDirection


def _market(category: str, hours_to_close: float | None) -> Market:
    end = (datetime.now(timezone.utc) + timedelta(hours=hours_to_close)) if hours_to_close is not None else None
    return Market(
        id="test-market",
        slug="test",
        question="Test?",
        description="Test",
        category=category,
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        end_date=end,
        liquidity=Decimal("15000"),
        volume_total=Decimal("50000"),
    )


def _signal(strength: float, confidence: float) -> AggregatedSignal:
    return AggregatedSignal(
        market_id="test-market",
        outcome_id="o1",
        direction=SignalDirection.LONG,
        strength=strength,
        confidence=confidence,
        contributing_strategies=[],
        strategy_weights={},
    )


class TestSportsConvergenceTiming:
    """Sports markets should recommend entry 1-4 hours before event."""

    def test_sports_convergence_timing(self):
        """Sports: entry window is 1-4 hours before event; in that window we get ENTER."""
        analyzer = TimeDecayAnalyzer()
        # Sports category_windows: (earliest=4h, latest=1h) -> entry 1-4 hours before
        earliest, latest = analyzer._get_entry_window("sports")
        assert earliest == timedelta(hours=4)
        assert latest == timedelta(hours=1)

        optimizer = EntryTimingOptimizer()
        # 2 hours to close = inside 1-4h window for sports
        market = _market("sports", hours_to_close=2.0)
        signal = _signal(strength=0.7, confidence=0.7)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "ENTER"

    def test_sports_before_window_waits(self):
        """Sports with 8 hours to close = before window -> WAIT."""
        optimizer = EntryTimingOptimizer()
        market = _market("sports", hours_to_close=8.0)
        signal = _signal(strength=0.6, confidence=0.6)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "WAIT"


class TestPoliticalConvergenceSlow:
    """Political markets have slower convergence rates."""

    def test_political_convergence_slow(self):
        """Political convergence model has smaller convergence_rate and larger half_life."""
        analyzer = TimeDecayAnalyzer()
        sports_market = _market("sports", 24.0)
        politics_market = _market("politics", 24.0)

        sports_model = analyzer.calculate_convergence_rate(sports_market)
        politics_model = analyzer.calculate_convergence_rate(politics_market)

        assert politics_model.convergence_rate <= sports_model.convergence_rate
        assert politics_model.half_life >= sports_model.half_life


class TestSkipWeakSignalsNearExpiry:
    """Weak signal + little time remaining -> SKIP."""

    def test_skip_weak_signals_near_expiry(self):
        """Should skip when signal is weak and time to expiry is short."""
        optimizer = EntryTimingOptimizer()
        market = _market("sports", hours_to_close=0.5)  # 30 min to close
        signal = _signal(strength=0.35, confidence=0.35)
        decision = optimizer.should_enter_now(
            signal=signal,
            market=market,
            current_positions={},
            account_equity=Decimal("10000"),
        )
        assert decision.action == "SKIP"


class TestTradePlannerEntryTimingIntegration:
    """Verify TradePlanner integrates with EntryTimingOptimizer."""

    def test_trade_planner_accepts_entry_timing_optimizer(self):
        """TradePlanner should accept optional entry_timing_optimizer and store it."""
        from polytrader.signals.polymarket.trade_planner import TradePlanner

        optimizer = EntryTimingOptimizer()
        planner = TradePlanner(entry_timing_optimizer=optimizer)
        assert planner.entry_timing_optimizer is optimizer

    def test_trade_planner_without_optimizer_has_none(self):
        """TradePlanner without optimizer should have entry_timing_optimizer None."""
        from polytrader.signals.polymarket.trade_planner import TradePlanner

        planner = TradePlanner()
        assert planner.entry_timing_optimizer is None

    def test_timing_decision_actions_are_strings(self):
        """TimingDecision action must be ENTER, WAIT, or SKIP for trade planner branch."""
        from polytrader.signals.polymarket.time_decay_analyzer import TimingDecision

        for action in ("ENTER", "WAIT", "SKIP"):
            d = TimingDecision(action=action, confidence=0.8, reason="test", recommended_time=None)
            assert d.action == action
            assert d.action in ("ENTER", "WAIT", "SKIP")
