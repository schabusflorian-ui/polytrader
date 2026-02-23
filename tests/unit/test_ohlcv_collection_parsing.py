"""
Unit tests for OHLCV/realtime price message parsing.

Validates parse_price_message used by RealtimeIngestionService and OHLCV
collection so Railway subscription and save_bars key resolution stay correct.
"""

import pytest

from polytrader.core.price_message_parsing import parse_orderbook_message, parse_price_message


def test_parse_price_message_top_level():
    """Top-level price and ids."""
    data = {
        "market": "0xM1",
        "asset_id": "12345",
        "price": 0.65,
    }
    market_id, outcome_id, price = parse_price_message(data)
    assert market_id == "0xM1"
    assert outcome_id == "12345"
    assert price == 0.65


def test_parse_price_message_alternative_field_names():
    """asset, token_id, condition_id used when asset_id/market missing."""
    data = {
        "condition_id": "0xC1",
        "token_id": "tok_abc",
        "price": 0.42,
    }
    market_id, outcome_id, price = parse_price_message(data)
    assert market_id == "0xC1"
    assert outcome_id == "tok_abc"
    assert price == 0.42


def test_parse_price_message_price_changes_array():
    """Price and ids from price_changes[0] when top-level price missing."""
    data = {
        "market": "0xM2",
        "price_changes": [
            {"asset_id": "out_1", "price": 0.71, "market": "0xM2"},
        ],
    }
    market_id, outcome_id, price = parse_price_message(data)
    assert market_id == "0xM2"
    assert outcome_id == "out_1"
    assert price == 0.71


def test_parse_price_message_price_changes_fills_market_and_outcome():
    """price_changes[0] fills missing market_id and outcome_id."""
    data = {
        "price_changes": [
            {"asset_id": "clob_xyz", "price": 0.33, "market": "0xM3"},
        ],
    }
    market_id, outcome_id, price = parse_price_message(data)
    assert market_id == "0xM3"
    assert outcome_id == "clob_xyz"
    assert price == 0.33


def test_parse_price_message_price_changes_market_fallback_to_data():
    """price_changes[0].market missing falls back to data['market']."""
    data = {
        "market": "0xM4",
        "price_changes": [
            {"asset_id": "tid", "price": 0.5},
        ],
    }
    market_id, outcome_id, price = parse_price_message(data)
    assert market_id == "0xM4"
    assert outcome_id == "tid"
    assert price == 0.5


def test_parse_price_message_empty():
    """Empty dict returns all None."""
    market_id, outcome_id, price = parse_price_message({})
    assert market_id is None
    assert outcome_id is None
    assert price is None


def test_parse_price_message_no_price():
    """Has market and outcome but no price returns price None."""
    data = {"market": "0xM", "asset_id": "oid"}
    market_id, outcome_id, price = parse_price_message(data)
    assert market_id == "0xM"
    assert outcome_id == "oid"
    assert price is None


def test_parse_price_message_empty_price_changes():
    """Empty price_changes does not set price."""
    data = {"market": "0xM", "asset_id": "oid", "price_changes": []}
    market_id, outcome_id, price = parse_price_message(data)
    assert market_id == "0xM"
    assert outcome_id == "oid"
    assert price is None


def test_parse_price_message_asset_precedence():
    """asset is checked before asset_id (first match wins in or_ chain)."""
    data = {"market": "0xM", "asset": "a", "asset_id": "b", "price": 0.1}
    _, outcome_id, _ = parse_price_message(data)
    assert outcome_id == "a"


# ---------------------------------------------------------------------------
# parse_orderbook_message (same outcome_id fallbacks as price for subscription ID match)
# ---------------------------------------------------------------------------


def test_parse_orderbook_message_asset_and_market():
    """Orderbook with market and asset (legacy)."""
    data = {"market": "0xM1", "asset": "clob_123"}
    market_id, outcome_id = parse_orderbook_message(data)
    assert market_id == "0xM1"
    assert outcome_id == "clob_123"


def test_parse_orderbook_message_asset_id_and_condition_id():
    """Orderbook with asset_id/token_id and condition_id (Polymarket variants)."""
    data = {"condition_id": "0xC1", "asset_id": "45678"}
    market_id, outcome_id = parse_orderbook_message(data)
    assert market_id == "0xC1"
    assert outcome_id == "45678"


def test_parse_orderbook_message_token_id():
    """token_id used when asset/asset_id missing (CLOB token_id)."""
    data = {"market": "0xM2", "token_id": "tok_xyz"}
    market_id, outcome_id = parse_orderbook_message(data)
    assert market_id == "0xM2"
    assert outcome_id == "tok_xyz"


def test_parse_orderbook_message_empty():
    """Empty dict returns None, None."""
    market_id, outcome_id = parse_orderbook_message({})
    assert market_id is None
    assert outcome_id is None
