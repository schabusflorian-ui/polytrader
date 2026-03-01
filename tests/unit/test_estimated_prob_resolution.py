"""
Tests for _resolve_estimated_prob() in IntegratedStrategyEvaluator.

Validates the 4-tier cascade that resolves estimated probability without
ever falling back to strategy confidence (which is semantically wrong).

Tiers:
    1. estimated_prob from strategy_result.metadata
    2. fair_value from strategy_result.metadata
    3. estimated_prob or fair_value from signal metadata
    4. BaseStrategy.estimate_fair_value() computed fallback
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
) -> StrategyResult:
    return StrategyResult(
        strategy_name="test_strategy",
        signals=signals or [],
        confidence=confidence,
        market_conditions={},
        metadata=metadata or {},
        timestamp=datetime.now(timezone.utc),
    )


# ---- Tier 1: estimated_prob from strategy_result.metadata ----


class TestTier1EstimatedProbMetadata:
    def test_uses_estimated_prob_from_metadata(self):
        result = _make_result(metadata={"estimated_prob": "0.65"})
        signal = _make_signal()
        prob, source = _resolve_estimated_prob(result, signal, entry_price=0.50)
        assert prob == 0.65
        assert source == "metadata_estimated_prob"

    def test_estimated_prob_as_float_in_metadata(self):
        result = _make_result(metadata={"estimated_prob": 0.72})
        signal = _make_signal()
        prob, source = _resolve_estimated_prob(result, signal, entry_price=0.50)
        assert prob == 0.72
        assert source == "metadata_estimated_prob"

    def test_estimated_prob_1_rejected(self):
        """estimated_prob=1.0 exactly should fall through to next tier."""
        result = _make_result(metadata={"estimated_prob": "1.0", "fair_value": "0.55"})
        signal = _make_signal()
        prob, source = _resolve_estimated_prob(result, signal, entry_price=0.50)
        assert prob == 0.55
        assert source == "metadata_fair_value"

    def test_estimated_prob_0_rejected(self):
        """estimated_prob=0.0 exactly should fall through to next tier."""
        result = _make_result(metadata={"estimated_prob": "0.0", "fair_value": "0.45"})
        signal = _make_signal()
        prob, source = _resolve_estimated_prob(result, signal, entry_price=0.50)
        assert prob == 0.45
        assert source == "metadata_fair_value"


# ---- Tier 2: fair_value from strategy_result.metadata ----


class TestTier2FairValueMetadata:
    def test_uses_fair_value_when_no_estimated_prob(self):
        result = _make_result(metadata={"fair_value": "0.62"})
        signal = _make_signal()
        prob, source = _resolve_estimated_prob(result, signal, entry_price=0.50)
        assert prob == 0.62
        assert source == "metadata_fair_value"

    def test_estimated_prob_takes_priority_over_fair_value(self):
        result = _make_result(
            metadata={"estimated_prob": "0.65", "fair_value": "0.70"}
        )
        signal = _make_signal()
        prob, source = _resolve_estimated_prob(result, signal, entry_price=0.50)
        assert prob == 0.65
        assert source == "metadata_estimated_prob"


# ---- Tier 3: from signal metadata ----


class TestTier3SignalMetadata:
    def test_fair_value_from_matching_signal(self):
        """Whale-following pattern: fair_value in Signal.metadata, not StrategyResult."""
        sig = _make_signal(metadata={"fair_value": "0.62"})
        result = _make_result(signals=[sig], metadata={"market_id": "m1"})
        query = _make_signal()
        prob, source = _resolve_estimated_prob(result, query, entry_price=0.50)
        assert prob == 0.62
        assert source == "signal_fair_value"

    def test_estimated_prob_from_matching_signal(self):
        sig = _make_signal(metadata={"estimated_prob": "0.68"})
        result = _make_result(signals=[sig], metadata={})
        query = _make_signal()
        prob, source = _resolve_estimated_prob(result, query, entry_price=0.50)
        assert prob == 0.68
        assert source == "signal_estimated_prob"

    def test_prefers_outcome_matching_signal(self):
        """When multiple signals exist, prefer the one matching outcome_id."""
        sig_wrong = _make_signal(outcome_id="o_other", metadata={"fair_value": "0.40"})
        sig_match = _make_signal(outcome_id="o1", metadata={"fair_value": "0.62"})
        result = _make_result(signals=[sig_wrong, sig_match], metadata={})
        query = _make_signal(outcome_id="o1")
        prob, source = _resolve_estimated_prob(result, query, entry_price=0.50)
        assert prob == 0.62
        assert source == "signal_fair_value"

    def test_falls_back_to_any_signal(self):
        """When no outcome match, use any signal that has fair_value."""
        sig = _make_signal(outcome_id="o_other", metadata={"fair_value": "0.58"})
        result = _make_result(signals=[sig], metadata={})
        query = _make_signal(outcome_id="o_nonexistent")
        prob, source = _resolve_estimated_prob(result, query, entry_price=0.50)
        assert prob == 0.58
        assert source == "signal_fair_value_any"


# ---- Tier 4: computed from BaseStrategy.estimate_fair_value() ----


class TestTier4ComputedFairValue:
    def test_computed_for_long(self):
        """When no metadata values, compute conservative fair value."""
        result = _make_result(
            signals=[_make_signal(metadata={})],
            confidence=1.0,
            metadata={},
        )
        query = _make_signal(strength=0.8)
        prob, source = _resolve_estimated_prob(result, query, entry_price=0.60)
        assert source == "computed_fair_value"
        # estimate_fair_value(0.60, LONG, 0.8):
        # headroom = 0.40, displacement = 0.8 * min(0.15, 0.4*0.3) = 0.8 * 0.12 = 0.096
        # fv = 0.60 + 0.096 = 0.696
        assert abs(prob - 0.696) < 0.001

    def test_computed_for_short(self):
        result = _make_result(
            signals=[_make_signal(direction=SignalDirection.SHORT, metadata={})],
            confidence=1.0,
            metadata={},
        )
        query = _make_signal(direction=SignalDirection.SHORT, strength=0.8)
        prob, source = _resolve_estimated_prob(result, query, entry_price=0.60)
        assert source == "computed_fair_value"
        # estimate_fair_value(0.60, SHORT, 0.8):
        # headroom = 0.60, displacement = 0.8 * min(0.15, 0.6*0.3) = 0.8 * 0.15 = 0.12
        # fv = 0.60 - 0.12 = 0.48
        assert abs(prob - 0.48) < 0.001

    def test_computed_is_conservative(self):
        """Computed fair value should never produce extreme edges."""
        result = _make_result(metadata={})
        query = _make_signal(strength=1.0)
        prob, source = _resolve_estimated_prob(result, query, entry_price=0.50)
        # Max displacement = 1.0 * min(0.15, 0.5*0.3) = 0.15
        # fv = 0.50 + 0.15 = 0.65
        assert prob <= 0.65
        assert prob > 0.50


# ---- Confidence is never used ----


class TestConfidenceNeverUsed:
    def test_high_confidence_not_used_as_prob(self):
        """confidence=1.0 must NOT become estimated_prob=1.0."""
        result = _make_result(
            signals=[_make_signal(metadata={})],
            confidence=1.0,
            metadata={},
        )
        query = _make_signal(strength=0.8)
        prob, source = _resolve_estimated_prob(result, query, entry_price=0.50)
        assert prob != 1.0
        assert prob < 0.70  # Conservative estimate, not certainty

    def test_no_confidence_source_tier(self):
        """No tier should be named 'confidence' or similar."""
        result = _make_result(
            signals=[_make_signal(metadata={})],
            confidence=0.95,
            metadata={},
        )
        query = _make_signal()
        _, source = _resolve_estimated_prob(result, query, entry_price=0.50)
        assert "confidence" not in source.lower()


# ---- Edge cases ----


class TestEdgeCases:
    def test_empty_metadata_and_no_signals(self):
        result = _make_result(signals=[], metadata={})
        query = _make_signal(strength=0.5)
        prob, source = _resolve_estimated_prob(result, query, entry_price=0.50)
        assert 0.0 < prob < 1.0
        assert source == "computed_fair_value"

    def test_invalid_estimated_prob_string(self):
        """Non-numeric string falls through gracefully."""
        result = _make_result(metadata={"estimated_prob": "not_a_number", "fair_value": "0.55"})
        signal = _make_signal()
        prob, source = _resolve_estimated_prob(result, signal, entry_price=0.50)
        assert prob == 0.55
        assert source == "metadata_fair_value"

    def test_boolean_true_in_metadata_rejected(self):
        """Boolean True (which float() converts to 1.0) should be rejected."""
        result = _make_result(metadata={"estimated_prob": True, "fair_value": "0.55"})
        signal = _make_signal()
        prob, source = _resolve_estimated_prob(result, signal, entry_price=0.50)
        # float(True) = 1.0, which is not in (0.0, 1.0), so falls through
        assert prob == 0.55
        assert source == "metadata_fair_value"

    def test_very_low_entry_price(self):
        """Entry price near 0 should still produce valid result."""
        result = _make_result(metadata={})
        query = _make_signal(strength=0.5)
        prob, source = _resolve_estimated_prob(result, query, entry_price=0.02)
        assert 0.0 < prob < 1.0

    def test_very_high_entry_price(self):
        """Entry price near 1 should still produce valid result."""
        result = _make_result(metadata={})
        query = _make_signal(strength=0.5)
        prob, source = _resolve_estimated_prob(result, query, entry_price=0.98)
        assert 0.0 < prob < 1.0
