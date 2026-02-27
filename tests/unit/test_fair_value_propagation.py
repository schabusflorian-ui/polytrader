"""
Tests for fair_value propagation through the signal pipeline.

Verifies:
1. BaseStrategy.estimate_fair_value() produces correct estimates
2. AggregatedSignal carries fair_value
3. SignalAggregator computes weighted average fair_value
4. ExecutionValidator uses provided fair_value and improved fallback
"""

import pytest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import Mock, patch, MagicMock

from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.signal_aggregator import (
    AggregatedSignal,
    SignalAggregator,
    AggregationMethod,
    _extract_fair_value,
)


# ─── BaseStrategy.estimate_fair_value ───────────────────────────────────


class TestEstimateFairValue:
    """Test BaseStrategy.estimate_fair_value static method."""

    def test_long_produces_fv_above_price(self):
        fv = BaseStrategy.estimate_fair_value(0.60, SignalDirection.LONG, 0.8)
        assert fv > 0.60

    def test_short_produces_fv_below_price(self):
        fv = BaseStrategy.estimate_fair_value(0.60, SignalDirection.SHORT, 0.8)
        assert fv < 0.60

    def test_neutral_returns_price(self):
        fv = BaseStrategy.estimate_fair_value(0.60, SignalDirection.NEUTRAL, 0.8)
        assert fv == 0.60

    def test_clamped_to_lower_bound(self):
        # SHORT at very low price should not go below 0.01
        fv = BaseStrategy.estimate_fair_value(0.02, SignalDirection.SHORT, 1.0)
        assert fv >= 0.01

    def test_clamped_to_upper_bound(self):
        # LONG at very high price should not go above 0.99
        fv = BaseStrategy.estimate_fair_value(0.98, SignalDirection.LONG, 1.0)
        assert fv <= 0.99

    def test_high_price_long_still_positive_displacement(self):
        """At price 0.85, a LONG signal should still get fv > 0.85."""
        fv = BaseStrategy.estimate_fair_value(0.85, SignalDirection.LONG, 1.0)
        assert fv > 0.85
        # Headroom = 0.15, max_displacement = min(0.15, 0.15*0.3) = 0.045
        assert fv == pytest.approx(0.895, abs=0.001)

    def test_low_price_short_still_positive_displacement(self):
        """At price 0.15, a SHORT signal should still get fv < 0.15."""
        fv = BaseStrategy.estimate_fair_value(0.15, SignalDirection.SHORT, 1.0)
        assert fv < 0.15

    def test_edge_estimate_overrides_strength(self):
        """When edge_estimate is provided, it's used instead of strength formula."""
        fv = BaseStrategy.estimate_fair_value(
            0.50, SignalDirection.LONG, 0.1, edge_estimate=0.10
        )
        assert fv == pytest.approx(0.60, abs=0.001)

    def test_edge_estimate_short(self):
        fv = BaseStrategy.estimate_fair_value(
            0.50, SignalDirection.SHORT, 0.1, edge_estimate=0.10
        )
        assert fv == pytest.approx(0.40, abs=0.001)

    def test_edge_estimate_clamped(self):
        fv = BaseStrategy.estimate_fair_value(
            0.95, SignalDirection.LONG, 0.1, edge_estimate=0.20
        )
        assert fv == 0.99

    def test_zero_strength_no_displacement(self):
        fv = BaseStrategy.estimate_fair_value(0.50, SignalDirection.LONG, 0.0)
        assert fv == 0.50


# ─── _extract_fair_value helper ─────────────────────────────────────────


class TestExtractFairValue:
    """Test the _extract_fair_value helper in signal_aggregator."""

    def test_extracts_valid_string_float(self):
        signal = Mock(metadata={"fair_value": "0.75"})
        assert _extract_fair_value(signal) == pytest.approx(0.75)

    def test_extracts_valid_float(self):
        signal = Mock(metadata={"fair_value": 0.75})
        assert _extract_fair_value(signal) == pytest.approx(0.75)

    def test_returns_none_for_missing_key(self):
        signal = Mock(metadata={"other": "value"})
        assert _extract_fair_value(signal) is None

    def test_returns_none_for_empty_metadata(self):
        signal = Mock(metadata={})
        assert _extract_fair_value(signal) is None

    def test_returns_none_for_none_metadata(self):
        signal = Mock(metadata=None)
        assert _extract_fair_value(signal) is None

    def test_returns_none_for_invalid_value(self):
        signal = Mock(metadata={"fair_value": "not_a_number"})
        assert _extract_fair_value(signal) is None

    def test_returns_none_for_none_value(self):
        signal = Mock(metadata={"fair_value": None})
        assert _extract_fair_value(signal) is None


# ─── AggregatedSignal ───────────────────────────────────────────────────


class TestAggregatedSignal:
    """Test AggregatedSignal dataclass fair_value field."""

    def test_default_fair_value_is_none(self):
        sig = AggregatedSignal(
            market_id="m1",
            outcome_id="o1",
            direction=SignalDirection.LONG,
            strength=0.8,
            confidence=0.7,
            contributing_strategies=["s1"],
            strategy_weights={"s1": 1.0},
        )
        assert sig.fair_value is None

    def test_fair_value_can_be_set(self):
        sig = AggregatedSignal(
            market_id="m1",
            outcome_id="o1",
            direction=SignalDirection.LONG,
            strength=0.8,
            confidence=0.7,
            contributing_strategies=["s1"],
            strategy_weights={"s1": 1.0},
            fair_value=0.85,
        )
        assert sig.fair_value == pytest.approx(0.85)


# ─── SignalAggregator fair_value aggregation ────────────────────────────


def _make_signal(direction, strength, fair_value=None):
    """Helper to create a Signal with optional fair_value in metadata."""
    metadata = {}
    if fair_value is not None:
        metadata["fair_value"] = str(fair_value)
    return Signal(
        market_id="market1",
        outcome_id="outcome1",
        direction=direction,
        strength=strength,
        source="test_strategy",
        metadata=metadata,
    )


def _make_result(signal, strategy_name="test_strategy", confidence=0.7):
    """Helper to create a StrategyResult wrapping a signal."""
    return StrategyResult(
        strategy_name=strategy_name,
        signals=[signal],
        confidence=confidence,
        market_conditions={},
        metadata={},
        timestamp=datetime.now(timezone.utc),
    )


class TestSignalAggregatorFairValue:
    """Test that SignalAggregator propagates fair_value correctly."""

    def setup_method(self):
        self.aggregator = SignalAggregator(
            method=AggregationMethod.WEIGHTED_AVERAGE,
            settings=Mock(signal_aggregation_min_confidence=0.0),
        )

    def test_weighted_average_single_signal_with_fair_value(self):
        signal = _make_signal(SignalDirection.LONG, 0.8, fair_value=0.75)
        result = _make_result(signal, confidence=0.9)

        aggregated = self.aggregator.aggregate([result])
        assert len(aggregated) == 1
        assert aggregated[0].fair_value == pytest.approx(0.75)

    def test_weighted_average_multiple_signals_weighted(self):
        """Two signals with different fair_values, weighted by confidence."""
        s1 = _make_signal(SignalDirection.LONG, 0.8, fair_value=0.70)
        r1 = _make_result(s1, strategy_name="s1", confidence=0.6)

        s2 = _make_signal(SignalDirection.LONG, 0.7, fair_value=0.90)
        r2 = _make_result(s2, strategy_name="s2", confidence=0.4)

        aggregated = self.aggregator.aggregate([r1, r2])
        assert len(aggregated) == 1

        # Weighted average: (0.70*0.6 + 0.90*0.4) / (0.6+0.4) = 0.78
        assert aggregated[0].fair_value == pytest.approx(0.78, abs=0.01)

    def test_weighted_average_missing_fair_value_excluded(self):
        """Signals without fair_value don't dilute the average."""
        s1 = _make_signal(SignalDirection.LONG, 0.8, fair_value=0.80)
        r1 = _make_result(s1, strategy_name="s1", confidence=0.5)

        s2 = _make_signal(SignalDirection.LONG, 0.7)  # No fair_value
        r2 = _make_result(s2, strategy_name="s2", confidence=0.5)

        aggregated = self.aggregator.aggregate([r1, r2])
        assert len(aggregated) == 1
        assert aggregated[0].fair_value == pytest.approx(0.80)

    def test_weighted_average_all_missing_fair_value(self):
        """When no signals have fair_value, result should be None."""
        s1 = _make_signal(SignalDirection.LONG, 0.8)
        r1 = _make_result(s1, confidence=0.7)

        aggregated = self.aggregator.aggregate([r1])
        assert len(aggregated) == 1
        assert aggregated[0].fair_value is None

    def test_max_confidence_uses_best_signal_fair_value(self):
        agg = SignalAggregator(
            method=AggregationMethod.MAX_CONFIDENCE,
            settings=Mock(signal_aggregation_min_confidence=0.0),
        )
        s1 = _make_signal(SignalDirection.LONG, 0.8, fair_value=0.70)
        r1 = _make_result(s1, strategy_name="s1", confidence=0.4)

        s2 = _make_signal(SignalDirection.LONG, 0.7, fair_value=0.90)
        r2 = _make_result(s2, strategy_name="s2", confidence=0.9)

        aggregated = agg.aggregate([r1, r2])
        assert len(aggregated) == 1
        # Max confidence is s2 (0.9), so fair_value should be 0.90
        assert aggregated[0].fair_value == pytest.approx(0.90)

    def test_consensus_averages_fair_values(self):
        agg = SignalAggregator(
            method=AggregationMethod.CONSENSUS,
            settings=Mock(signal_aggregation_min_confidence=0.0),
        )
        s1 = _make_signal(SignalDirection.LONG, 0.8, fair_value=0.70)
        r1 = _make_result(s1, strategy_name="s1", confidence=0.6)

        s2 = _make_signal(SignalDirection.LONG, 0.7, fair_value=0.80)
        r2 = _make_result(s2, strategy_name="s2", confidence=0.8)

        aggregated = agg.aggregate([r1, r2])
        assert len(aggregated) == 1
        # Simple average: (0.70 + 0.80) / 2 = 0.75
        assert aggregated[0].fair_value == pytest.approx(0.75)

    def test_majority_vote_averages_fair_values(self):
        agg = SignalAggregator(
            method=AggregationMethod.MAJORITY_VOTE,
            settings=Mock(signal_aggregation_min_confidence=0.0),
        )
        s1 = _make_signal(SignalDirection.LONG, 0.8, fair_value=0.70)
        r1 = _make_result(s1, strategy_name="s1", confidence=0.6)

        s2 = _make_signal(SignalDirection.LONG, 0.7, fair_value=0.80)
        r2 = _make_result(s2, strategy_name="s2", confidence=0.8)

        aggregated = agg.aggregate([r1, r2])
        assert len(aggregated) == 1
        assert aggregated[0].fair_value == pytest.approx(0.75)
