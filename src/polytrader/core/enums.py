"""Enumerations for PolyTrader domain models."""

from enum import Enum


class OrderSide(str, Enum):
    """Side of an order (buy or sell)."""

    BUY = "buy"
    SELL = "sell"

    @property
    def opposite(self) -> "OrderSide":
        """Return the opposite side."""
        return OrderSide.SELL if self == OrderSide.BUY else OrderSide.BUY


class OrderType(str, Enum):
    """Type of order."""

    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(str, Enum):
    """Status of an order."""

    PENDING = "pending"
    OPEN = "open"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"

    @property
    def is_terminal(self) -> bool:
        """Return True if this is a terminal status."""
        return self in (
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
            OrderStatus.EXPIRED,
        )

    @property
    def is_active(self) -> bool:
        """Return True if order is still active."""
        return self in (OrderStatus.PENDING, OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED)


class MarketStatus(str, Enum):
    """Status of a prediction market."""

    OPEN = "open"
    CLOSED = "closed"
    RESOLVED = "resolved"
    DISPUTED = "disputed"


class MarketOutcome(str, Enum):
    """Outcome of a resolved market."""

    YES = "yes"
    NO = "no"
    INVALID = "invalid"


class PositionSide(str, Enum):
    """Side of a position."""

    LONG = "long"
    SHORT = "short"
    FLAT = "flat"
