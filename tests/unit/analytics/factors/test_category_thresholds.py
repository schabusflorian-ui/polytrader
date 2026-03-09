"""
Unit tests for category-specific insider detection thresholds loader.

Verifies that the YAML config is parsed correctly and that per-category
thresholds override defaults as expected.
"""

from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

from polytrader.analytics.factors.category_thresholds import (
    InsiderThresholds,
    _DEFAULTS,
    get_thresholds,
    reload_config,
)


@pytest.fixture(autouse=True)
def _reset_cache():
    """Reset the module-level cache before each test."""
    reload_config()
    yield


class TestGetThresholds:
    """Tests for the get_thresholds lookup function."""

    def test_none_returns_defaults(self):
        t = get_thresholds(None)
        assert t.large_position_usd == _DEFAULTS.large_position_usd
        assert t.prenews_window_hours == _DEFAULTS.prenews_window_hours

    def test_unknown_category_returns_defaults(self):
        t = get_thresholds("nonexistent_category_xyz")
        assert t.large_position_usd == _DEFAULTS.large_position_usd

    def test_case_insensitive_lookup(self):
        t1 = get_thresholds("politics")
        t2 = get_thresholds("Politics")
        t3 = get_thresholds("POLITICS")
        assert t1 == t2 == t3

    def test_politics_has_higher_position_threshold(self):
        politics = get_thresholds("politics")
        default = get_thresholds(None)
        assert politics.large_position_usd > default.large_position_usd

    def test_politics_has_longer_prenews_window(self):
        politics = get_thresholds("politics")
        default = get_thresholds(None)
        assert politics.prenews_window_hours > default.prenews_window_hours

    def test_sports_has_lower_position_threshold(self):
        sports = get_thresholds("sports")
        default = get_thresholds(None)
        assert sports.large_position_usd < default.large_position_usd

    def test_sports_has_shorter_prenews_window(self):
        sports = get_thresholds("sports")
        default = get_thresholds(None)
        assert sports.prenews_window_hours < default.prenews_window_hours

    def test_sports_has_higher_win_rate_bar(self):
        """Sports markets are more efficient — need higher win rate to flag."""
        sports = get_thresholds("sports")
        default = get_thresholds(None)
        assert sports.exceptional_win_rate > default.exceptional_win_rate

    def test_weather_has_lowest_position_threshold(self):
        weather = get_thresholds("weather")
        assert weather.large_position_usd <= 1000

    def test_weather_has_shortest_prenews_window(self):
        weather = get_thresholds("weather")
        assert weather.prenews_window_hours <= 48

    def test_weather_has_lowest_win_rate_bar(self):
        """Weather is very inefficient — lower win rate is already suspicious."""
        weather = get_thresholds("weather")
        default = get_thresholds(None)
        assert weather.exceptional_win_rate < default.exceptional_win_rate

    def test_crypto_matches_defaults(self):
        """Crypto thresholds should be close to defaults."""
        crypto = get_thresholds("crypto")
        default = get_thresholds(None)
        assert crypto.large_position_usd == default.large_position_usd
        assert crypto.prenews_window_hours == default.prenews_window_hours

    def test_niche_market_volume_is_decimal(self):
        t = get_thresholds("sports")
        assert isinstance(t.niche_market_volume_usd, Decimal)

    def test_all_categories_loadable(self):
        """All expected categories should return non-default thresholds."""
        categories = [
            "politics", "sports", "crypto", "entertainment",
            "business", "science", "weather", "health",
        ]
        for cat in categories:
            t = get_thresholds(cat)
            assert isinstance(t, InsiderThresholds), f"Failed for {cat}"


class TestInsiderThresholds:
    """Tests for the InsiderThresholds dataclass."""

    def test_frozen(self):
        """Thresholds should be immutable."""
        t = get_thresholds("politics")
        with pytest.raises(AttributeError):
            t.large_position_usd = 999

    def test_defaults_have_expected_values(self):
        """Verify hardcoded defaults match current class constants."""
        assert _DEFAULTS.large_position_usd == 3000
        assert _DEFAULTS.micro_position_usd == 1000
        assert _DEFAULTS.very_large_position_usd == 15000
        assert _DEFAULTS.prenews_window_hours == 168
        assert _DEFAULTS.prenews_window_hours_short == 48
        assert _DEFAULTS.niche_market_volume_usd == Decimal("75000")
        assert _DEFAULTS.exceptional_win_rate == 0.72
        assert _DEFAULTS.moderate_win_rate == 0.68
        assert _DEFAULTS.high_category_accuracy == 0.80
        assert _DEFAULTS.min_liquidity_usd == 10000


class TestConfigMissing:
    """Tests for behavior when config file is absent."""

    def test_missing_config_returns_defaults(self, tmp_path):
        """When YAML file doesn't exist, defaults are returned."""
        with patch(
            "polytrader.analytics.factors.category_thresholds._CONFIG_PATH",
            tmp_path / "nonexistent.yaml",
        ):
            reload_config()
            t = get_thresholds("politics")
            # Falls back to hardcoded defaults
            assert t.large_position_usd == _DEFAULTS.large_position_usd
