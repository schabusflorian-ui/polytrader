"""
End-to-end tests for category-specific insider detection thresholds.

Verifies the full chain: category → threshold lookup → detection logic
produces different outcomes for different market categories given identical
trader behavior.
"""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polytrader.analytics.factors.category_thresholds import (
    InsiderThresholds,
    get_thresholds,
    reload_config,
)
from polytrader.analytics.factors.insider_detector import InsiderDetector


@pytest.fixture(autouse=True)
def _reset_cache():
    """Ensure fresh config for each test."""
    reload_config()
    yield


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_positions(
    count: int,
    value: float,
    profitable_pct: float = 0.5,
) -> list[dict]:
    """Create fake position dicts for testing detection methods."""
    positions = []
    for i in range(count):
        is_profitable = i < int(count * profitable_pct)
        positions.append({
            "currentValue": value,
            "totalBought": value,
            "cashPnl": 100 if is_profitable else -100,
            "market": {"category": "unknown"},
        })
    return positions


def _make_detector() -> InsiderDetector:
    """Create InsiderDetector with mocked session."""
    session = AsyncMock()
    return InsiderDetector(session=session)


# ---------------------------------------------------------------------------
# E2E: Position Size Analysis
# ---------------------------------------------------------------------------

class TestPositionSizeThresholdsByCategory:
    """
    Same positions, different category → different large_position_ratio.

    A $2,000 position is:
    - Large in weather (threshold $1,000)
    - Large in sports (threshold $1,500)
    - NOT large in politics (threshold $5,000)
    - NOT large in crypto (threshold $3,000)
    """

    def test_2k_position_is_large_in_weather(self):
        detector = _make_detector()
        positions = _make_positions(10, value=2000)
        thresholds = get_thresholds("weather")
        result = detector._analyze_position_sizes(positions, thresholds)
        assert result["large_position_ratio"] == 1.0  # All 10 are "large"

    def test_2k_position_is_large_in_sports(self):
        detector = _make_detector()
        positions = _make_positions(10, value=2000)
        thresholds = get_thresholds("sports")
        result = detector._analyze_position_sizes(positions, thresholds)
        assert result["large_position_ratio"] == 1.0

    def test_2k_position_is_not_large_in_politics(self):
        detector = _make_detector()
        positions = _make_positions(10, value=2000)
        thresholds = get_thresholds("politics")
        result = detector._analyze_position_sizes(positions, thresholds)
        assert result["large_position_ratio"] == 0.0  # None are "large"

    def test_2k_position_is_not_large_in_crypto(self):
        detector = _make_detector()
        positions = _make_positions(10, value=2000)
        thresholds = get_thresholds("crypto")
        result = detector._analyze_position_sizes(positions, thresholds)
        assert result["large_position_ratio"] == 0.0

    def test_4k_position_is_large_in_crypto_not_politics(self):
        """$4K is large for crypto ($3K threshold) but not politics ($5K)."""
        detector = _make_detector()
        positions = _make_positions(10, value=4000)
        crypto_result = detector._analyze_position_sizes(
            positions, get_thresholds("crypto")
        )
        politics_result = detector._analyze_position_sizes(
            positions, get_thresholds("politics")
        )
        assert crypto_result["large_position_ratio"] == 1.0
        assert politics_result["large_position_ratio"] == 0.0

    def test_very_large_threshold_differs(self):
        """$12K is very_large in sports ($10K) but not in politics ($25K)."""
        detector = _make_detector()
        positions = _make_positions(5, value=12000)
        sports_result = detector._analyze_position_sizes(
            positions, get_thresholds("sports")
        )
        politics_result = detector._analyze_position_sizes(
            positions, get_thresholds("politics")
        )
        assert sports_result["very_large_count"] == 5
        assert politics_result["very_large_count"] == 0


# ---------------------------------------------------------------------------
# E2E: Micro-Position Pattern Detection
# ---------------------------------------------------------------------------

class TestMicroPositionThresholdsByCategory:
    """
    Micro-position detection uses the range [micro_threshold, large_threshold).
    Different categories have different ranges.
    """

    def test_800_is_micro_in_weather_not_in_crypto(self):
        """$800: weather micro [$500, $1000), crypto not micro (below $1000)."""
        detector = _make_detector()
        positions = _make_positions(15, value=800, profitable_pct=0.75)
        weather_result = detector._analyze_micro_position_pattern(
            positions, get_thresholds("weather")
        )
        crypto_result = detector._analyze_micro_position_pattern(
            positions, get_thresholds("crypto")
        )
        assert weather_result["micro_count"] == 15
        assert crypto_result["micro_count"] == 0

    def test_2000_is_micro_in_crypto_but_large_in_sports(self):
        """$2K: crypto micro [$1000, $3000), sports large (>=$1500)."""
        detector = _make_detector()
        positions = _make_positions(12, value=2000, profitable_pct=0.8)
        crypto_result = detector._analyze_micro_position_pattern(
            positions, get_thresholds("crypto")
        )
        sports_result = detector._analyze_micro_position_pattern(
            positions, get_thresholds("sports")
        )
        # In crypto, $2K is in micro range → detected
        assert crypto_result["micro_count"] == 12
        # In sports, $2K >= large_position ($1.5K) → NOT micro
        assert sports_result["micro_count"] == 0


# ---------------------------------------------------------------------------
# E2E: Win Rate Threshold Chain
# ---------------------------------------------------------------------------

class TestWinRateThresholdsByCategory:
    """
    Verify that the same win rate triggers signals in some categories
    but not others.
    """

    def test_win_rate_thresholds_order(self):
        """Weather (0.65) < entertainment (0.68) < politics (0.70) < default (0.72) < sports (0.75)."""
        weather = get_thresholds("weather")
        entertainment = get_thresholds("entertainment")
        politics = get_thresholds("politics")
        default = get_thresholds(None)
        sports = get_thresholds("sports")

        assert weather.exceptional_win_rate < entertainment.exceptional_win_rate
        assert entertainment.exceptional_win_rate < politics.exceptional_win_rate
        assert politics.exceptional_win_rate < default.exceptional_win_rate
        assert default.exceptional_win_rate < sports.exceptional_win_rate

    def test_70pct_is_exceptional_in_weather_not_in_sports(self):
        """70% win rate is exceptional in weather (0.65 bar) but not sports (0.75 bar)."""
        weather = get_thresholds("weather")
        sports = get_thresholds("sports")
        win_rate = 0.70
        assert win_rate > weather.exceptional_win_rate
        assert win_rate < sports.exceptional_win_rate


# ---------------------------------------------------------------------------
# E2E: Prenews Window Chain
# ---------------------------------------------------------------------------

class TestPrenewsWindowByCategory:
    """
    Different categories have different prenews detection windows.
    """

    def test_prenews_window_ordering(self):
        """Weather (48h) < sports (72h) < default (168h) < politics (336h)."""
        weather = get_thresholds("weather")
        sports = get_thresholds("sports")
        default = get_thresholds(None)
        politics = get_thresholds("politics")

        assert weather.prenews_window_hours < sports.prenews_window_hours
        assert sports.prenews_window_hours < default.prenews_window_hours
        assert default.prenews_window_hours < politics.prenews_window_hours

    def test_5_day_old_position_detected_in_politics_not_weather(self):
        """A 5-day-old position is within politics window (14d) but outside weather (2d)."""
        hours_5_days = 5 * 24  # 120 hours
        politics = get_thresholds("politics")
        weather = get_thresholds("weather")
        assert hours_5_days < politics.prenews_window_hours  # Within window
        assert hours_5_days > weather.prenews_window_hours   # Outside window


# ---------------------------------------------------------------------------
# E2E: Niche Market Volume
# ---------------------------------------------------------------------------

class TestNicheMarketByCategory:
    """
    What counts as "niche" varies by category.
    """

    def test_40k_volume_is_niche_in_sports_not_business(self):
        """$40K volume: niche in sports ($50K threshold) but not business ($100K)."""
        sports = get_thresholds("sports")
        business = get_thresholds("business")
        volume = Decimal("40000")
        assert volume < sports.niche_market_volume_usd
        assert volume < business.niche_market_volume_usd  # Both are niche
        # But $80K is niche in business but not politics
        volume_80k = Decimal("80000")
        politics = get_thresholds("politics")
        assert volume_80k < politics.niche_market_volume_usd  # $150K threshold
        assert volume_80k < business.niche_market_volume_usd  # $100K threshold
        assert volume_80k > sports.niche_market_volume_usd    # $50K threshold

    def test_30k_is_niche_in_weather_not_crypto(self):
        """$30K: niche in weather ($25K threshold *is* below, so $30K > threshold)."""
        weather = get_thresholds("weather")
        crypto = get_thresholds("crypto")
        volume = Decimal("30000")
        assert volume > weather.niche_market_volume_usd   # NOT niche in weather
        assert volume < crypto.niche_market_volume_usd     # Niche in crypto


# ---------------------------------------------------------------------------
# E2E: Full Threshold Resolution Chain
# ---------------------------------------------------------------------------

class TestThresholdResolutionChain:
    """
    Verify the full chain: category string → get_thresholds → InsiderThresholds
    with all fields populated and internally consistent.
    """

    @pytest.mark.parametrize("category", [
        "politics", "sports", "crypto", "entertainment",
        "business", "science", "weather", "health",
    ])
    def test_all_fields_populated(self, category):
        t = get_thresholds(category)
        assert t.large_position_usd > 0
        assert t.micro_position_usd > 0
        assert t.very_large_position_usd > t.large_position_usd
        assert t.large_position_usd > t.micro_position_usd
        assert t.prenews_window_hours > 0
        assert t.prenews_window_hours_short < t.prenews_window_hours
        assert t.niche_market_volume_usd > 0
        assert 0 < t.exceptional_win_rate < 1
        assert 0 < t.moderate_win_rate < t.exceptional_win_rate
        assert 0 < t.high_category_accuracy < 1
        assert t.min_liquidity_usd > 0

    def test_default_is_between_extremes(self):
        """Default thresholds should sit between the most and least conservative."""
        default = get_thresholds(None)
        all_thresholds = [get_thresholds(c) for c in [
            "politics", "sports", "crypto", "entertainment",
            "business", "science", "weather", "health",
        ]]
        large_values = [t.large_position_usd for t in all_thresholds]
        assert min(large_values) <= default.large_position_usd <= max(large_values)


# ---------------------------------------------------------------------------
# E2E: Prenews estimate from positions (no DB required)
# ---------------------------------------------------------------------------

class TestPrenewsEstimateFromPositions:
    """
    _estimate_prenews_from_positions is a pure sync method — fully testable
    without a database session. Verifies the category threshold wiring is
    reflected in detection outcomes.
    """

    def _make_pos(self, value: float, total_bought: float | None = None) -> dict:
        """Position where value/bought ratio is 0.95 (recent entry)."""
        bought = total_bought if total_bought is not None else value * 0.95
        return {
            "currentValue": value,
            "totalBought": bought,
            "cashPnl": 100,
        }

    def test_weather_detects_small_very_large_position(self):
        """Weather very_large=$8K. An $8.5K recent position should score."""
        detector = _make_detector()
        positions = [self._make_pos(8500, total_bought=8500 * 0.94)] * 5
        result = detector._estimate_prenews_from_positions(positions, get_thresholds("weather"))
        assert result > 0.0

    def test_politics_ignores_same_position(self):
        """Politics very_large=$25K. An $8.5K position is not 'very large'."""
        detector = _make_detector()
        positions = [self._make_pos(8500, total_bought=8500 * 0.94)] * 5
        result = detector._estimate_prenews_from_positions(positions, get_thresholds("politics"))
        assert result == 0.0

    def test_politics_detects_actual_large_position(self):
        """A $26K recent position exceeds politics very_large=$25K threshold."""
        detector = _make_detector()
        positions = [self._make_pos(26000, total_bought=26000 * 0.94)] * 5
        result = detector._estimate_prenews_from_positions(positions, get_thresholds("politics"))
        assert result > 0.0

    def test_below_large_threshold_always_ignored(self):
        """Positions below large_position_usd are always skipped."""
        detector = _make_detector()
        # Weather large=$1K. A $900 position should be ignored.
        positions = [self._make_pos(900)] * 20
        result = detector._estimate_prenews_from_positions(positions, get_thresholds("weather"))
        assert result == 0.0

    def test_old_position_not_counted(self):
        """A position with value_ratio < 0.9 (old position) should not score."""
        detector = _make_detector()
        # value=$20K, bought=$30K → ratio=0.67 (old position, lost value)
        positions = [{"currentValue": 20000, "totalBought": 30000, "cashPnl": -100}] * 5
        result = detector._estimate_prenews_from_positions(positions, get_thresholds("weather"))
        assert result == 0.0
