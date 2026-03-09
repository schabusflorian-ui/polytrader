"""
Unit tests for map_tags_to_category and the tag→category mapping.

Verifies that Polymarket event tags are correctly mapped to our internal
category system (crypto, politics, sports, entertainment, business, science, weather, health).
"""

import pytest

from polytrader.data.polymarket.gamma_client import map_tags_to_category


class TestMapTagsToCategory:
    """Tests for the pure tag→category mapping function."""

    def test_single_crypto_tag(self):
        tags = [{"label": "Crypto", "slug": "crypto"}]
        assert map_tags_to_category(tags) == "crypto"

    def test_single_politics_tag(self):
        tags = [{"label": "Politics", "slug": "politics"}]
        assert map_tags_to_category(tags) == "politics"

    def test_single_sports_tag(self):
        tags = [{"label": "Sports", "slug": "sports"}]
        assert map_tags_to_category(tags) == "sports"

    def test_single_business_tag(self):
        tags = [{"label": "Business", "slug": "business"}]
        assert map_tags_to_category(tags) == "business"

    def test_single_science_tag(self):
        tags = [{"label": "Science", "slug": "science"}]
        assert map_tags_to_category(tags) == "science"

    def test_nfts_maps_to_crypto(self):
        tags = [{"label": "NFTs", "slug": "nfts"}]
        assert map_tags_to_category(tags) == "crypto"

    def test_elections_maps_to_politics(self):
        tags = [{"label": "Elections", "slug": "elections"}]
        assert map_tags_to_category(tags) == "politics"

    def test_trump_maps_to_politics(self):
        tags = [{"label": "Trump", "slug": "trump"}]
        assert map_tags_to_category(tags) == "politics"

    def test_pop_culture_maps_to_entertainment(self):
        tags = [{"label": "Pop Culture", "slug": "pop-culture"}]
        assert map_tags_to_category(tags) == "entertainment"

    def test_film_tv_maps_to_entertainment(self):
        tags = [{"label": "Film & TV", "slug": "film-and-tv"}]
        assert map_tags_to_category(tags) == "entertainment"

    def test_climate_weather_maps_to_weather(self):
        tags = [{"label": "Climate & Weather", "slug": "climate-and-weather"}]
        assert map_tags_to_category(tags) == "weather"

    def test_weather_slug_maps_to_weather(self):
        tags = [{"label": "Weather", "slug": "weather"}]
        assert map_tags_to_category(tags) == "weather"

    def test_ai_maps_to_science(self):
        tags = [{"label": "AI", "slug": "ai"}]
        assert map_tags_to_category(tags) == "science"

    def test_coronavirus_maps_to_health(self):
        tags = [{"label": "Coronavirus", "slug": "coronavirus"}]
        assert map_tags_to_category(tags) == "health"

    def test_finance_maps_to_business(self):
        tags = [{"label": "Finance", "slug": "finance"}]
        assert map_tags_to_category(tags) == "business"

    def test_economy_maps_to_business(self):
        tags = [{"label": "Economy", "slug": "economy"}]
        assert map_tags_to_category(tags) == "business"

    def test_basketball_maps_to_sports(self):
        tags = [{"label": "Basketball", "slug": "basketball"}]
        assert map_tags_to_category(tags) == "sports"

    def test_multiple_tags_first_match_wins(self):
        """First recognized tag in the list determines the category."""
        tags = [
            {"label": "Finance", "slug": "finance"},
            {"label": "Crypto", "slug": "crypto"},
            {"label": "Business", "slug": "business"},
        ]
        # "finance" → business is the first match
        assert map_tags_to_category(tags) == "business"

    def test_multiple_tags_unrecognized_first_skipped(self):
        """Unrecognized tags are skipped, first recognized tag wins."""
        tags = [
            {"label": "2025 Predictions", "slug": "2025-predictions"},
            {"label": "MicroStrategy", "slug": "microstrategy"},
            {"label": "Crypto", "slug": "crypto"},
        ]
        assert map_tags_to_category(tags) == "crypto"

    def test_empty_tags_returns_none(self):
        assert map_tags_to_category([]) is None

    def test_none_tags_returns_none(self):
        assert map_tags_to_category(None) is None

    def test_unknown_tags_returns_none(self):
        tags = [{"label": "Custom Thing", "slug": "custom-thing"}]
        assert map_tags_to_category(tags) is None

    def test_case_insensitive_slug(self):
        tags = [{"label": "Crypto", "slug": "CRYPTO"}]
        assert map_tags_to_category(tags) == "crypto"

    def test_missing_slug_key(self):
        """Tags without slug key are skipped."""
        tags = [{"label": "Crypto"}, {"label": "Sports", "slug": "sports"}]
        assert map_tags_to_category(tags) == "sports"

    def test_real_world_microstrategy_event(self):
        """Real event tags from Polymarket MicroStrategy event."""
        tags = [
            {"id": "120", "label": "Finance", "slug": "finance"},
            {"id": "100328", "label": "Economy", "slug": "economy"},
            {"id": "107", "label": "Business", "slug": "business"},
            {"id": "101588", "label": "2025 Predictions", "slug": "2025-predictions"},
            {"id": "21", "label": "Crypto", "slug": "crypto"},
            {"id": "101473", "label": "MicroStrategy", "slug": "microstrategy"},
            {"id": "604", "label": "Stocks", "slug": "stocks"},
        ]
        # "finance" → business is the first recognized match
        assert map_tags_to_category(tags) == "business"
