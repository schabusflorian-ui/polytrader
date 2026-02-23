"""
Unit tests for GammaClient.parse_market ID preference (slug/ID reconciliation).

Ensures we prefer 'id' (from /markets) over event_id (from /events) so the same
slug consistently yields the same PK when the API returns both.
"""

import pytest

from polytrader.data.polymarket.gamma_client import GammaClient


@pytest.fixture
def gamma_client():
    """GammaClient instance (no real HTTP)."""
    return GammaClient()


def test_parse_market_prefers_id_over_event_id(gamma_client):
    """When both id and event_id are present, parse_market uses id (from /markets)."""
    data = {
        "id": "222",
        "event_id": "111",
        "slug": "same-market-slug",
        "question": "Test?",
        "status": "open",
    }
    market = gamma_client.parse_market(data)
    assert market.id == "222"
    assert market.slug == "same-market-slug"


def test_parse_market_prefers_id_over_market_id(gamma_client):
    """When both id and market_id are present, parse_market uses id."""
    data = {
        "id": "333",
        "market_id": "444",
        "slug": "another-slug",
        "question": "Test?",
        "status": "open",
    }
    market = gamma_client.parse_market(data)
    assert market.id == "333"


def test_parse_market_uses_event_id_when_id_absent(gamma_client):
    """When only event_id is present (e.g. /events payload), use event_id."""
    data = {
        "event_id": "111",
        "slug": "events-only",
        "question": "Test?",
        "status": "open",
    }
    market = gamma_client.parse_market(data)
    assert market.id == "111"


def test_parse_market_uses_market_id_when_id_absent(gamma_client):
    """When only market_id is present, use market_id."""
    data = {
        "market_id": "555",
        "slug": "market-id-only",
        "question": "Test?",
        "status": "open",
    }
    market = gamma_client.parse_market(data)
    assert market.id == "555"


def test_parse_market_missing_id_raises(gamma_client):
    """When no id, event_id, or market_id, ValueError is raised."""
    data = {
        "slug": "no-id",
        "question": "Test?",
        "status": "open",
    }
    with pytest.raises(ValueError, match="missing ID"):
        gamma_client.parse_market(data)
