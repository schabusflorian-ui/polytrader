"""
Unit tests for GammaClient._flatten_events_to_markets.

Verifies that event-level tags are correctly extracted and injected as
category into child market dicts during the event→market flattening step.
"""

import pytest

from polytrader.data.polymarket.gamma_client import GammaClient


@pytest.fixture
def gamma_client():
    """GammaClient instance (no real HTTP)."""
    return GammaClient()


class TestFlattenEventsToMarkets:
    """Tests for the event flattening helper."""

    def test_injects_category_from_tags(self, gamma_client):
        """Event tags are mapped to category and injected into child markets."""
        events = [
            {
                "id": "event_1",
                "tags": [{"label": "Crypto", "slug": "crypto"}],
                "markets": [
                    {"id": "100", "slug": "btc-market", "question": "BTC?"},
                    {"id": "101", "slug": "eth-market", "question": "ETH?"},
                ],
            }
        ]
        markets = gamma_client._flatten_events_to_markets(events)
        assert len(markets) == 2
        assert markets[0]["category"] == "crypto"
        assert markets[1]["category"] == "crypto"

    def test_does_not_override_existing_category(self, gamma_client):
        """If market already has category, event tags don't override it."""
        events = [
            {
                "tags": [{"label": "Crypto", "slug": "crypto"}],
                "markets": [
                    {"id": "100", "category": "business", "question": "Q?"},
                ],
            }
        ]
        markets = gamma_client._flatten_events_to_markets(events)
        assert markets[0]["category"] == "business"

    def test_no_tags_no_category(self, gamma_client):
        """Events without tags produce markets with no category."""
        events = [
            {
                "markets": [{"id": "100", "question": "Q?"}],
            }
        ]
        markets = gamma_client._flatten_events_to_markets(events)
        assert markets[0].get("category") is None

    def test_event_without_markets_treated_as_market(self, gamma_client):
        """Event without nested markets array is treated as a market itself."""
        events = [
            {
                "id": "200",
                "slug": "solo-market",
                "question": "Solo?",
                "tags": [{"label": "Politics", "slug": "politics"}],
            }
        ]
        markets = gamma_client._flatten_events_to_markets(events)
        assert len(markets) == 1
        assert markets[0]["id"] == "200"
        assert markets[0]["category"] == "politics"

    def test_empty_markets_array_treated_as_event(self, gamma_client):
        """Event with empty markets array is treated as a market itself."""
        events = [
            {
                "id": "300",
                "question": "Empty?",
                "markets": [],
                "tags": [{"label": "Sports", "slug": "sports"}],
            }
        ]
        markets = gamma_client._flatten_events_to_markets(events)
        assert len(markets) == 1
        assert markets[0]["category"] == "sports"

    def test_multiple_events_flattened(self, gamma_client):
        """Multiple events with different categories produce correct markets."""
        events = [
            {
                "tags": [{"label": "Crypto", "slug": "crypto"}],
                "markets": [
                    {"id": "1", "question": "BTC?"},
                    {"id": "2", "question": "ETH?"},
                ],
            },
            {
                "tags": [{"label": "Politics", "slug": "politics"}],
                "markets": [
                    {"id": "3", "question": "Election?"},
                ],
            },
        ]
        markets = gamma_client._flatten_events_to_markets(events)
        assert len(markets) == 3
        assert markets[0]["category"] == "crypto"
        assert markets[1]["category"] == "crypto"
        assert markets[2]["category"] == "politics"

    def test_empty_events_list(self, gamma_client):
        """Empty events list returns empty markets list."""
        assert gamma_client._flatten_events_to_markets([]) == []

    def test_unrecognized_tags_no_category(self, gamma_client):
        """Events with only unrecognized tags don't inject category."""
        events = [
            {
                "tags": [{"label": "Custom", "slug": "custom-thing"}],
                "markets": [{"id": "100", "question": "Q?"}],
            }
        ]
        markets = gamma_client._flatten_events_to_markets(events)
        assert markets[0].get("category") is None

    def test_preserves_all_market_fields(self, gamma_client):
        """Flattening preserves all original market dict fields."""
        events = [
            {
                "tags": [{"label": "Crypto", "slug": "crypto"}],
                "markets": [
                    {
                        "id": "100",
                        "slug": "test-market",
                        "question": "Test?",
                        "volume": "12345.67",
                        "active": True,
                        "outcomes": "[\"Yes\", \"No\"]",
                    }
                ],
            }
        ]
        markets = gamma_client._flatten_events_to_markets(events)
        m = markets[0]
        assert m["id"] == "100"
        assert m["slug"] == "test-market"
        assert m["question"] == "Test?"
        assert m["volume"] == "12345.67"
        assert m["active"] is True
        assert m["category"] == "crypto"
