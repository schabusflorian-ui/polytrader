"""
Parse Polymarket WebSocket price message payloads.

Used by realtime ingestion and OHLCV collection to normalize market_id,
outcome_id (token_id), and price from varying message formats.

RealtimeIngestionService._handle_price_update should call parse_price_message(data)
and use the returned (market_id, outcome_id, price) instead of inlining this logic.
"""

from __future__ import annotations

from typing import Any, Optional


def parse_price_message(data: dict[str, Any]) -> tuple[Optional[str], Optional[str], Optional[Any]]:
    """Extract market_id, outcome_id, and price from a price update payload.

    Polymarket WebSocket uses various field names; price can be at top level
    or inside a price_changes array (new format as of Sept 2025).

    Args:
        data: Raw price update dict from WebSocket.

    Returns:
        (market_id, outcome_id, price). Any may be None if not present.
    """
    market_id = data.get("market") or data.get("condition_id")
    outcome_id = data.get("asset") or data.get("asset_id") or data.get("token_id")
    price = data.get("price")

    if price is None:
        price_changes = data.get("price_changes", [])
        if price_changes:
            price_data = price_changes[0]
            price = price_data.get("price")
            if not outcome_id:
                outcome_id = price_data.get("asset_id")
            if not market_id:
                market_id = price_data.get("market") or data.get("market")

    return (market_id, outcome_id, price)


def parse_orderbook_message(data: dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
    """Extract market_id and outcome_id from an orderbook update payload.

    Uses the same outcome_id fallbacks as parse_price_message so subscription IDs
    match between register and record_message (e.g. CLOB token_id).

    Args:
        data: Raw orderbook update dict from WebSocket.

    Returns:
        (market_id, outcome_id). Either may be None if not present.
    """
    market_id = data.get("market") or data.get("condition_id")
    outcome_id = data.get("asset") or data.get("asset_id") or data.get("token_id")
    return (market_id, outcome_id)
