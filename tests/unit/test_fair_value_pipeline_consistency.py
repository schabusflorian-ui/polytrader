"""
Tests for fair_value pipeline consistency.

Verifies that the two independent fair_value paths in the trade pipeline
produce consistent results:

1. Signal Aggregator path: signal.metadata["fair_value"] → AggregatedSignal.fair_value
   → ExecutionValidator.validate(fair_value=...)
2. Evaluator cascade path: _resolve_estimated_prob() → estimated_prob → edge calculation

When no explicit fair_value is provided, both paths fall back to
BaseStrategy.estimate_fair_value() and must agree.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import pytest

from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.integrated_strategy_evaluator import (
    _resolve_estimated_prob,
)
from polytrader.signals.polymarket.signal_aggregator import (
    AggregatedSignal,
    SignalAggregator,
    _extract_fair_value,
)
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult


def _make_signal(
    direction: SignalDirection = SignalDirection.LONG,
    strength: float = 0.7,
    market_id: str = "m1",
    outcome_id: str = "o1",
    metadata: Optional[dict] = None,
) -> Signal:
    return Signal(
        market_id=market_id,
        outcome_id=outcome_id,
        direction=direction,
        strength=strength,
        source="test",
        metadata=metadata or {},
    )


def _make_result(
    signals: Optional[list[Signal]] = None,
    confidence: float = 1.0,
    metadata: Optional[dict] = None,
    strategy_name: str = "test_strategy",
) -> StrategyResult:
    return StrategyResult(
        strategy_name=strategy_name,
        signals=signals or [],
        confidence=confidence,
        market_conditions={},
        metadata=metadata or {},
        timestamp=datetime.now(timezone.utc),
    )


# ---- Fair value propagation through aggregation ----


class TestFairValuePropagation:
    """Verify fair_value from signal metadata reaches AggregatedSignal."""

    def test_fair_value_extracted_from_signal_metadata(self):
        sig = _make_signal(metadata={"fair_value": "0.65"})
        fv = _extract_fair_value(sig)
        assert fv == 0.65

    def test_fair_value_none_when_absent(self):
        sig = _make_signal(metadata={})
        fv = _extract_fair_value(sig)
        assert fv is None

    def test_fair_value_none_for_invalid(self):
        sig = _make_signal(metadata={"fair_value": "not_a_number"})
        fv = _extract_fair_value(sig)
        assert fv is None

    def test_aggregation_preserves_fair_value(self):
        """When a single strategy provides fair_value, it reaches the aggregated signal."""
        aggregator = SignalAggregator()
        sig = _make_signal(metadata={"fair_value": "0.62"})
        result = _make_result(signals=[sig], confidence=0.8)

        aggregated = aggregator.aggregate(results=[result], min_confidence=0.0)
        assert len(aggregated) == 1
        assert aggregated[0].fair_value is not None
        assert abs(aggregated[0].fair_value - 0.62) < 0.001

    def test_aggregation_weighted_average_of_fair_values(self):
        """Multiple strategies' fair_values are confidence-weighted."""
        aggregator = SignalAggregator()
        sig1 = _make_signal(metadata={"fair_value": "0.60"})
        sig2 = _make_signal(metadata={"fair_value": "0.70"})
        result1 = _make_result(signals=[sig1], confidence=0.8, strategy_name="s1")
        result2 = _make_result(signals=[sig2], confidence=0.2, strategy_name="s2")

        aggregated = aggregator.aggregate(
            results=[result1, result2], min_confidence=0.0,
        )
        assert len(aggregated) == 1
        # Weighted: (0.60 * 0.8 + 0.70 * 0.2) / (0.8 + 0.2) = 0.62
        assert aggregated[0].fair_value is not None
        assert abs(aggregated[0].fair_value - 0.62) < 0.01

    def test_aggregation_fair_value_none_when_no_signals_have_it(self):
        """When no signals have fair_value, aggregated fair_value is None."""
        aggregator = SignalAggregator()
        sig = _make_signal(metadata={})
        result = _make_result(signals=[sig], confidence=0.8)

        aggregated = aggregator.aggregate(results=[result], min_confidence=0.0)
        assert len(aggregated) == 1
        assert aggregated[0].fair_value is None


# ---- Consistency between evaluator cascade and validator fallback ----


class TestCascadeValidatorConsistency:
    """Verify evaluator cascade Tier 4 and execution validator fallback agree."""

    @pytest.mark.parametrize(
        "price,direction,strength",
        [
            (0.50, SignalDirection.LONG, 0.8),
            (0.50, SignalDirection.SHORT, 0.8),
            (0.30, SignalDirection.LONG, 0.5),
            (0.70, SignalDirection.SHORT, 0.5),
            (0.10, SignalDirection.LONG, 1.0),
            (0.90, SignalDirection.SHORT, 1.0),
            (0.50, SignalDirection.LONG, 0.1),
            (0.02, SignalDirection.LONG, 0.5),
            (0.98, SignalDirection.SHORT, 0.5),
        ],
    )
    def test_tier4_matches_estimate_fair_value(self, price, direction, strength):
        """Tier 4 of _resolve_estimated_prob uses BaseStrategy.estimate_fair_value,
        and so does the execution validator fallback. They must agree."""
        # Tier 4 path: _resolve_estimated_prob with empty metadata
        signal = _make_signal(direction=direction, strength=strength)
        result = _make_result(signals=[], metadata={})
        prob, source = _resolve_estimated_prob(result, signal, entry_price=price)

        # Direct BaseStrategy.estimate_fair_value (same as execution validator fallback)
        expected_fv = BaseStrategy.estimate_fair_value(
            price=price, direction=direction, strength=strength,
        )

        assert source == "computed_fair_value"
        assert abs(prob - expected_fv) < 0.0001, (
            f"Cascade ({prob}) != estimate_fair_value ({expected_fv}) "
            f"for price={price}, dir={direction}, strength={strength}"
        )

    def test_explicit_fair_value_takes_priority_over_computed(self):
        """When strategy provides fair_value, both paths use it (no fallback)."""
        sig = _make_signal(metadata={"fair_value": "0.65"})
        result = _make_result(
            signals=[sig], confidence=0.9, metadata={"fair_value": "0.65"},
        )

        # Evaluator cascade: should use Tier 2 (metadata fair_value)
        prob, source = _resolve_estimated_prob(result, sig, entry_price=0.50)
        assert prob == 0.65
        assert source == "metadata_fair_value"

        # Aggregator: should propagate fair_value
        fv = _extract_fair_value(sig)
        assert fv == 0.65

        # Both agree: 0.65


# ---- Edge cases ----


class TestEdgeCases:
    def test_estimated_prob_metadata_overrides_signal_fair_value(self):
        """estimated_prob in result metadata (Tier 1) takes priority over
        fair_value in signal metadata (Tier 3)."""
        sig = _make_signal(metadata={"fair_value": "0.60"})
        result = _make_result(
            signals=[sig], metadata={"estimated_prob": "0.70"},
        )

        prob, source = _resolve_estimated_prob(result, sig, entry_price=0.50)
        assert prob == 0.70
        assert source == "metadata_estimated_prob"

    def test_computed_fair_value_direction_consistency(self):
        """LONG pushes fair_value above price, SHORT pushes below."""
        long_sig = _make_signal(direction=SignalDirection.LONG, strength=0.5)
        short_sig = _make_signal(direction=SignalDirection.SHORT, strength=0.5)
        result = _make_result(metadata={})

        long_prob, _ = _resolve_estimated_prob(result, long_sig, entry_price=0.50)
        short_prob, _ = _resolve_estimated_prob(result, short_sig, entry_price=0.50)

        assert long_prob > 0.50, f"LONG fair_value {long_prob} should be > 0.50"
        assert short_prob < 0.50, f"SHORT fair_value {short_prob} should be < 0.50"
