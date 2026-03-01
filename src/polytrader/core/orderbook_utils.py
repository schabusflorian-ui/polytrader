"""
Orderbook utilities for binary market price convention handling.

Polymarket's CLOB uses one order book per binary market, priced in "Yes probability"
terms. For No outcomes, the raw CLOB prices must be complemented (1 - price) and
bid/ask swapped to reflect the No-perspective pricing.
"""

from __future__ import annotations

from decimal import Decimal

from polytrader.core.models_polymarket import OrderbookSnapshot

ONE = Decimal("1")


def is_binary_no_outcome(outcome_name: str, market_type: str) -> bool:
    """Check if an outcome is a binary No that needs orderbook complement.

    Args:
        outcome_name: The outcome name (e.g., "Yes", "No").
        market_type: The market type (e.g., "binary", "scalar", "multi").

    Returns:
        True if this is a binary No outcome needing complement.
    """
    return (
        market_type == "binary"
        and outcome_name.strip().upper() in ("NO", "N")
    )


def complement_orderbook(snapshot: OrderbookSnapshot) -> OrderbookSnapshot:
    """Return a new snapshot with complemented prices for a binary No outcome.

    Transforms Yes-convention CLOB prices to No-convention:
    - Bid price becomes 1 - old ask price (buying No = selling Yes at ask)
    - Ask price becomes 1 - old bid price (selling No = buying Yes at bid)
    - Bid/ask sizes swap (counterparty's ask becomes your bid)
    - Midpoint complements (1 - midpoint)
    - Spread is preserved
    - Full depth lists complement prices and swap

    Uses model_copy() since OrderbookSnapshot is frozen.

    Args:
        snapshot: Orderbook snapshot with Yes-convention prices.

    Returns:
        New snapshot with No-convention prices.
    """
    update: dict = {}

    # Complement and swap best bid/ask prices
    old_bid_price = snapshot.best_bid_price
    old_ask_price = snapshot.best_ask_price
    old_bid_size = snapshot.best_bid_size
    old_ask_size = snapshot.best_ask_size

    if old_ask_price is not None:
        update["best_bid_price"] = ONE - old_ask_price
    else:
        update["best_bid_price"] = None

    if old_bid_price is not None:
        update["best_ask_price"] = ONE - old_bid_price
    else:
        update["best_ask_price"] = None

    # Swap sizes (no complement needed)
    update["best_bid_size"] = old_ask_size
    update["best_ask_size"] = old_bid_size

    # Complement midpoint
    if snapshot.midpoint is not None:
        update["midpoint"] = ONE - snapshot.midpoint

    # Spread is preserved (|ask - bid| is symmetric under complement)
    # update["spread"] — no change needed

    # Complement and swap full depth lists
    if snapshot.bids is not None or snapshot.asks is not None:
        # Old asks become new bids (complement prices)
        if snapshot.asks is not None:
            update["bids"] = [
                {"price": str(ONE - Decimal(str(level["price"]))), "size": level["size"]}
                for level in snapshot.asks
            ]
        else:
            update["bids"] = None

        # Old bids become new asks (complement prices)
        if snapshot.bids is not None:
            update["asks"] = [
                {"price": str(ONE - Decimal(str(level["price"]))), "size": level["size"]}
                for level in snapshot.bids
            ]
        else:
            update["asks"] = None

    # Swap depth metrics
    if snapshot.bid_depth is not None or snapshot.ask_depth is not None:
        update["bid_depth"] = snapshot.ask_depth
        update["ask_depth"] = snapshot.bid_depth
        if snapshot.ask_depth is not None and snapshot.bid_depth is not None:
            update["total_depth"] = snapshot.total_depth  # Sum unchanged
        if snapshot.imbalance_ratio is not None and snapshot.imbalance_ratio != 0:
            update["imbalance_ratio"] = 1.0 / snapshot.imbalance_ratio

    return snapshot.model_copy(update=update)
