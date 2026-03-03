"""
Entry timing optimizer for Agent 08 (Time Decay).

Optimizes when to enter and exit positions for maximum capital efficiency
using convergence patterns from TimeDecayAnalyzer.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional, Protocol, Union

from polytrader.core.logging import get_logger
from polytrader.core.models import Position
from polytrader.core.models_polymarket import Market
from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal
from polytrader.signals.polymarket.time_decay_analyzer import (
    TimeDecayAnalyzer,
    TimingDecision,
)

logger = get_logger(__name__)


class SignalLike(Protocol):
    """Protocol for signal-like objects (AggregatedSignal or similar)."""

    strength: float
    confidence: float


def _signal_strength(signal: Union[AggregatedSignal, SignalLike]) -> float:
    """Extract signal strength from signal-like object."""
    return getattr(signal, "strength", 0.0)


def _signal_confidence(signal: Union[AggregatedSignal, SignalLike]) -> float:
    """Extract confidence from signal-like object."""
    return getattr(signal, "confidence", 0.0)


def _recent_volatility(market_data: Optional[Any]) -> Optional[float]:
    """Compute recent price volatility from OHLCV when available.

    Returns std of returns over last 5-10 bars, or None if no usable data.
    Used to raise ENTER bar when vol is high and time to expiry is short.
    """
    if market_data is None:
        return None
    closes: list[float] = []
    ohlcv_bars = getattr(market_data, "ohlcv_bars", None)
    if ohlcv_bars and len(ohlcv_bars) >= 3:
        for b in ohlcv_bars:
            c = getattr(b, "close", None)
            if c is not None:
                try:
                    closes.append(float(c))
                except (TypeError, ValueError):
                    pass
    if not closes and hasattr(market_data, "ohlcv") and market_data.ohlcv is not None:
        try:
            import pandas as pd
            df = market_data.ohlcv
            if isinstance(df, pd.DataFrame) and "close" in df.columns and len(df) >= 3:
                closes = df["close"].astype(float).tolist()
        except (ImportError, ValueError, TypeError, AttributeError):
            pass
    if len(closes) < 3:
        return None
    # Returns and std
    returns = []
    for i in range(1, len(closes)):
        if closes[i - 1] and closes[i - 1] != 0:
            returns.append((closes[i] - closes[i - 1]) / closes[i - 1])
    if len(returns) < 2:
        return None
    n = min(10, len(returns))
    recent = returns[-n:]
    mean_ret = sum(recent) / len(recent)
    variance = sum((r - mean_ret) ** 2 for r in recent) / len(recent)
    return variance ** 0.5


# Default thresholds (configurable via constructor or config)
STRONG_SIGNAL_EARLY_ENTER_THRESHOLD = 0.65  # Lowered from 0.85: WAIT=DROP so lower the bar
WEAK_SIGNAL_THRESHOLD = 0.3  # Lowered from 0.5 for paper trading
NEAR_EXPIRY_HOURS = 2.0
ACCELERATION_MIN_SIGNAL = 0.4
STRONG_WAIT_THRESHOLD = 0.55  # Lowered from 0.7: until re-queue exists, WAIT kills signals
IN_WINDOW_MIN_SIGNAL = 0.3  # Lowered from 0.5 for paper trading: collect P&L data on weak signals
# OHLCV: when recent vol is high and time short, add this to in_window_min for ENTER
HIGH_VOL_NEAR_EXPIRY_SIGNAL_BUMP = 0.1


class EntryTimingOptimizer:
    """Optimize when to enter positions for maximum efficiency."""

    def __init__(
        self,
        analyzer: Optional[TimeDecayAnalyzer] = None,
        strong_signal_early_enter_threshold: Optional[float] = None,
        weak_signal_threshold: Optional[float] = None,
        near_expiry_hours: Optional[float] = None,
        acceleration_min_signal: Optional[float] = None,
        strong_wait_threshold: Optional[float] = None,
        in_window_min_signal: Optional[float] = None,
        high_vol_signal_bump: Optional[float] = None,
    ):
        """Initialize entry timing optimizer.

        Args:
            analyzer: TimeDecayAnalyzer instance (creates new if None).
            strong_signal_early_enter_threshold: If signal_score >= this, ENTER even
                before optimal window.
            weak_signal_threshold: Below this + near expiry -> SKIP.
            near_expiry_hours: Hours to close below which "near expiry" rules apply.
            acceleration_min_signal: In acceleration phase, ENTER if signal >= this.
            strong_wait_threshold: Before window, signal >= this -> WAIT (not early ENTER).
            in_window_min_signal: In optimal window, ENTER if signal >= this.
            high_vol_signal_bump: When OHLCV vol is high and time short, add to in_window_min.
        """
        self.analyzer = analyzer or TimeDecayAnalyzer()
        self.strong_signal_early_enter_threshold = (
            strong_signal_early_enter_threshold
            if strong_signal_early_enter_threshold is not None
            else STRONG_SIGNAL_EARLY_ENTER_THRESHOLD
        )
        self.weak_signal_threshold = (
            weak_signal_threshold if weak_signal_threshold is not None else WEAK_SIGNAL_THRESHOLD
        )
        self.near_expiry_hours = (
            near_expiry_hours if near_expiry_hours is not None else NEAR_EXPIRY_HOURS
        )
        self.acceleration_min_signal = (
            acceleration_min_signal
            if acceleration_min_signal is not None
            else ACCELERATION_MIN_SIGNAL
        )
        self.strong_wait_threshold = (
            strong_wait_threshold
            if strong_wait_threshold is not None
            else STRONG_WAIT_THRESHOLD
        )
        self.in_window_min_signal = (
            in_window_min_signal
            if in_window_min_signal is not None
            else IN_WINDOW_MIN_SIGNAL
        )
        self.high_vol_signal_bump = (
            high_vol_signal_bump
            if high_vol_signal_bump is not None
            else HIGH_VOL_NEAR_EXPIRY_SIGNAL_BUMP
        )

    def should_enter_now(
        self,
        signal: Union[AggregatedSignal, SignalLike],
        market: Market,
        current_positions: dict[str, Position],
        account_equity: Union[Decimal, float],
        market_data: Optional[Any] = None,
        as_of_time: Optional[datetime] = None,
    ) -> TimingDecision:
        """Decide whether to enter now, wait, or skip.

        Args:
            signal: Aggregated or signal-like object with strength and confidence.
            market: Market to trade.
            current_positions: Current positions by market_id.
            account_equity: Current account equity.
            market_data: Optional market data for convergence analysis.
            as_of_time: Evaluate as of this time (for backtests); default utcnow().

        Returns:
            TimingDecision with action ENTER, WAIT, or SKIP.
        """
        now = as_of_time or datetime.now(timezone.utc)
        strength = _signal_strength(signal)
        confidence = _signal_confidence(signal)
        signal_score = (strength + confidence) / 2.0 if (strength or confidence) else 0.0

        convergence = self.analyzer.calculate_convergence_rate(
            market, market_data, as_of_time=now
        )
        optimal = self.analyzer.estimate_optimal_entry_time(
            market=market,
            signal_strength=signal_score,
            market_data=market_data,
            as_of_time=now,
        )

        if not market.end_date:
            return TimingDecision(
                action="ENTER",
                confidence=float(optimal.confidence),
                reason="no_end_date_enter_if_signal",
                recommended_time=None,
            )

        time_to_close = market.end_date - now
        time_to_close_hours = time_to_close.total_seconds() / 3600

        # OHLCV-aware: high vol + short time -> raise bar for ENTER later
        effective_in_window_min = self.in_window_min_signal
        recent_vol = _recent_volatility(market_data)
        if recent_vol is not None and time_to_close_hours < self.near_expiry_hours * 1.5:
            if recent_vol > 0.15:  # High recent volatility
                effective_in_window_min = self.in_window_min_signal + self.high_vol_signal_bump

        # Weak signal + little time left -> SKIP
        if signal_score < self.weak_signal_threshold and time_to_close_hours < self.near_expiry_hours:
            return TimingDecision(
                action="SKIP",
                confidence=0.8,
                reason="weak_signal_near_expiry",
                recommended_time=None,
            )

        # Already in acceleration phase: enter now if signal is decent, else skip
        if self.analyzer.detect_acceleration_phase(market, as_of_time=now):
            if signal_score >= self.acceleration_min_signal:
                return TimingDecision(
                    action="ENTER",
                    confidence=float(optimal.confidence),
                    reason="in_acceleration_phase_strong_signal",
                    recommended_time=None,
                )
            return TimingDecision(
                action="SKIP",
                confidence=0.7,
                reason="in_acceleration_phase_weak_signal",
                recommended_time=None,
            )

        # Before optimal window: WAIT with recommended_time = start of window
        category = (market.category or "default").lower()
        earliest_entry, _latest_entry = self.analyzer._get_entry_window(category)
        window_start = market.end_date - earliest_entry if market.end_date else now + timedelta(hours=1)

        if time_to_close > earliest_entry:
            # We are before the optimal window (too early)
            # Own-money enhancement: very strong signal → ENTER now to not miss the move
            if signal_score >= self.strong_signal_early_enter_threshold:
                return TimingDecision(
                    action="ENTER",
                    confidence=float(optimal.confidence),
                    reason="strong_signal_early_entry",
                    recommended_time=None,
                )
            if signal_score >= self.strong_wait_threshold:
                # Strong but not exceptional: wait to avoid tying capital too long
                return TimingDecision(
                    action="WAIT",
                    confidence=0.75,
                    reason="before_optimal_window_strong_signal",
                    recommended_time=window_start,
                )
            return TimingDecision(
                action="WAIT",
                confidence=0.8,
                reason="before_optimal_window",
                recommended_time=window_start,
            )

        # In optimal window or past it (little time left): ENTER if signal sufficient
        if signal_score >= effective_in_window_min:
            return TimingDecision(
                action="ENTER",
                confidence=float(optimal.confidence),
                reason="in_optimal_window",
                recommended_time=None,
            )

        return TimingDecision(
            action="SKIP",
            confidence=0.6,
            reason="signal_insufficient_in_window",
            recommended_time=None,
        )

    def calculate_position_horizon(self, market: Market) -> timedelta:
        """Expected hold time for a position in this market.

        Used for capital planning and portfolio construction.

        Args:
            market: Market to evaluate.

        Returns:
            Expected hold time (e.g. until recommended exit).
        """
        convergence = self.analyzer.calculate_convergence_rate(market)
        if market.end_date:
            recommended_exit = market.end_date - convergence.acceleration_threshold
            now = datetime.now(timezone.utc)
            horizon = recommended_exit - now
            return max(horizon, timedelta(0))
        return convergence.half_life

    def recommend_exit_time_for_market(self, market: Market) -> Optional[datetime]:
        """Recommended exit time for a position in this market (no position needed).

        Used when planning orders to attach recommend_exit_time to order metadata
        so execution can create a time-based risk control.

        Args:
            market: Market to evaluate.

        Returns:
            Recommended exit time (before acceleration phase), or None if no end_date.
        """
        if not market.end_date:
            return None
        convergence = self.analyzer.calculate_convergence_rate(market)
        return market.end_date - convergence.acceleration_threshold

    def recommend_exit_time(
        self,
        position: Position,
        market: Market,
    ) -> Optional[datetime]:
        """When to exit this position.

        Args:
            position: Current position.
            market: Market for the position.

        Returns:
            Recommended exit time, or None if no end_date.
        """
        return self.recommend_exit_time_for_market(market)
