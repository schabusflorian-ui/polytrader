"""Tests for FeatureExtractor reference_time support.

Verifies that:
1. reference_time is used instead of wall-clock time for time features
2. Naive datetimes are auto-normalized to UTC
3. Negative time_to_close_hours doesn't crash the confidence calculation
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from polytrader.ml.features import FeatureExtractor, MarketFeatures


def _make_market(
    end_date: datetime | None = None,
    created_at: datetime | None = None,
) -> MagicMock:
    """Create a minimal Market mock for feature extraction."""
    market = MagicMock()
    market.id = "test-market"
    market.end_date = end_date
    market.created_at = created_at
    market.start_date = None
    market.category = None
    market.liquidity = Decimal("50000")
    market.volume_total = Decimal("100000")
    market.outcome_count = 2
    market.status = "active"
    return market


class TestFeatureExtractorReferenceTime:
    """Tests for reference_time parameter in FeatureExtractor."""

    def test_reference_time_used_for_time_to_close(self):
        """time_to_close_hours should use reference_time, not wall-clock."""
        end_date = datetime(2024, 11, 15, tzinfo=timezone.utc)
        ref_time = datetime(2024, 11, 10, tzinfo=timezone.utc)  # 5 days before close

        market = _make_market(end_date=end_date, created_at=datetime(2024, 10, 1, tzinfo=timezone.utc))
        extractor = FeatureExtractor()

        features = extractor.extract(
            market=market,
            current_price=0.5,
            reference_time=ref_time,
        )

        # Should be ~120 hours (5 days), not negative (since end_date is in the past)
        assert features.time_to_close_hours is not None
        assert features.time_to_close_hours == pytest.approx(120.0, abs=1.0)

    def test_without_reference_time_uses_now(self):
        """Without reference_time, time_to_close uses wall-clock (negative for past markets)."""
        end_date = datetime(2024, 6, 1, tzinfo=timezone.utc)  # Far in the past

        market = _make_market(end_date=end_date, created_at=datetime(2024, 5, 1, tzinfo=timezone.utc))
        extractor = FeatureExtractor()

        features = extractor.extract(
            market=market,
            current_price=0.5,
        )

        # Should be negative since end_date is in the past
        assert features.time_to_close_hours is not None
        assert features.time_to_close_hours < 0

    def test_naive_reference_time_auto_normalized(self):
        """Naive reference_time should be auto-normalized to UTC without error."""
        # end_date is aware, reference_time is naive — this was the bug
        end_date = datetime(2024, 11, 15, tzinfo=timezone.utc)
        ref_time = datetime(2024, 11, 10)  # Naive — no tzinfo

        market = _make_market(end_date=end_date, created_at=datetime(2024, 10, 1))
        extractor = FeatureExtractor()

        # Should NOT raise "can't subtract offset-naive and offset-aware datetimes"
        features = extractor.extract(
            market=market,
            current_price=0.5,
            reference_time=ref_time,
        )

        assert features.time_to_close_hours is not None
        assert features.time_to_close_hours == pytest.approx(120.0, abs=1.0)

    def test_time_since_created_uses_reference_time(self):
        """time_since_created_hours should also use reference_time."""
        created_at = datetime(2024, 10, 1, tzinfo=timezone.utc)
        ref_time = datetime(2024, 11, 1, tzinfo=timezone.utc)  # 31 days after created

        market = _make_market(
            end_date=datetime(2024, 12, 1, tzinfo=timezone.utc),
            created_at=created_at,
        )
        extractor = FeatureExtractor()

        features = extractor.extract(
            market=market,
            current_price=0.5,
            reference_time=ref_time,
        )

        assert features.time_since_created_hours is not None
        assert features.time_since_created_hours == pytest.approx(31 * 24, abs=1.0)


class TestConfidenceNegativeTimeGuard:
    """Tests for the confidence penalty guard against negative time_to_close."""

    def test_negative_time_to_close_skips_penalty(self):
        """Negative time_to_close_hours should NOT apply time penalty."""
        from polytrader.signals.polymarket.strategies.momentum_value_strategy import (
            MomentumValueStrategy,
        )

        strategy = MomentumValueStrategy()

        features = MarketFeatures(current_price=0.5)
        features.momentum_strength = 0.1
        features.momentum_consistency = 0.7
        features.time_to_close_hours = -500  # Resolved market, stale now

        confidence = strategy._calculate_confidence(features)

        # Base 0.5 + momentum boost + consistency boost = ~0.58-0.68
        # Without guard, this would get * 0.5 (< 6h branch catches negatives)
        assert confidence >= 0.55, f"Confidence {confidence} too low — negative time penalty applied"

    def test_positive_small_time_applies_penalty(self):
        """Positive small time_to_close should still apply penalties."""
        from polytrader.signals.polymarket.strategies.momentum_value_strategy import (
            MomentumValueStrategy,
        )

        strategy = MomentumValueStrategy()

        features = MarketFeatures(current_price=0.5)
        features.momentum_strength = 0.1
        features.momentum_consistency = 0.7
        features.time_to_close_hours = 3  # Only 3 hours left

        confidence = strategy._calculate_confidence(features)

        # Should be penalized (× 0.5) since < 6h
        assert confidence < 0.45, f"Confidence {confidence} too high — time penalty not applied"

    def test_large_time_to_close_no_penalty(self):
        """Markets with >48h to close should have no time penalty."""
        from polytrader.signals.polymarket.strategies.momentum_value_strategy import (
            MomentumValueStrategy,
        )

        strategy = MomentumValueStrategy()

        features = MarketFeatures(current_price=0.5)
        features.momentum_strength = 0.1
        features.momentum_consistency = 0.7
        features.time_to_close_hours = 200  # Plenty of time

        confidence_no_penalty = strategy._calculate_confidence(features)

        features.time_to_close_hours = None  # No time info
        confidence_none = strategy._calculate_confidence(features)

        # Should be identical — no penalty applied in either case
        assert confidence_no_penalty == pytest.approx(confidence_none, abs=0.001)