"""
Type aliases and enumerations for the polytrader domain.

This module defines the core types used throughout the system for
trading operations, orders, positions, and signals.
"""

from __future__ import annotations

from enum import Enum, IntEnum
# StrEnum is only available in Python 3.11+, provide backward compatibility
try:
    from enum import StrEnum
except ImportError:
    # Python 3.9/3.10 compatibility
    class StrEnum(str, Enum):
        """String Enum for Python < 3.11"""
        pass
from typing import Literal

# Type aliases for common trading concepts
Symbol = str  # Trading symbol (e.g., "BTCUSD", "AAPL") - legacy, use MarketID + OutcomeID for Polymarket
MarketID = str  # Polymarket market ID
OutcomeID = str  # Polymarket outcome ID
Timestamp = str  # ISO 8601 timestamp string (UTC)
Decimal = str  # Decimal values as strings to avoid floating point issues


class OrderSide(IntEnum):
    """Order side: buy or sell."""

    BUY = 1
    SELL = -1

    def __str__(self) -> str:
        """Return human-readable string representation."""
        return "BUY" if self == OrderSide.BUY else "SELL"


class OrderType(Enum):
    """Order type: market, limit, stop, etc."""

    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"
    STOP_LIMIT = "STOP_LIMIT"

    def __str__(self) -> str:
        """Return string representation."""
        return self.value


class OrderStatus(Enum):
    """Order status in the lifecycle."""

    PENDING = "PENDING"  # Created but not yet submitted
    SUBMITTED = "SUBMITTED"  # Sent to broker, awaiting acknowledgment
    ACKNOWLEDGED = "ACKNOWLEDGED"  # Broker confirmed receipt
    PARTIALLY_FILLED = "PARTIALLY_FILLED"  # Some quantity filled
    FILLED = "FILLED"  # Fully executed
    CANCELLED = "CANCELLED"  # Cancelled before fill
    REJECTED = "REJECTED"  # Broker rejected the order
    EXPIRED = "EXPIRED"  # Order expired (time-based)

    def __str__(self) -> str:
        """Return string representation."""
        return self.value

    def is_terminal(self) -> bool:
        """Check if this status is terminal (no further transitions possible)."""
        return self in (
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
            OrderStatus.EXPIRED,
        )

    def is_active(self) -> bool:
        """Check if order is still active (can be filled or cancelled)."""
        return self in (
            OrderStatus.SUBMITTED,
            OrderStatus.ACKNOWLEDGED,
            OrderStatus.PARTIALLY_FILLED,
        )


class PositionDirection(Enum):
    """Position direction: long, short, or flat."""

    LONG = "LONG"
    SHORT = "SHORT"
    FLAT = "FLAT"

    def __str__(self) -> str:
        """Return string representation."""
        return self.value

    @classmethod
    def from_quantity(cls, quantity: float) -> PositionDirection:
        """Determine direction from quantity.

        Args:
            quantity: Position quantity (positive = long, negative = short, zero = flat).

        Returns:
            Position direction.
        """
        if quantity > 0:
            return PositionDirection.LONG
        elif quantity < 0:
            return PositionDirection.SHORT
        else:
            return PositionDirection.FLAT


class Timeframe(Enum):
    """Candlestick/bar timeframe."""

    TICK = "TICK"
    SECOND_1 = "1s"
    SECOND_5 = "5s"
    SECOND_15 = "15s"
    SECOND_30 = "30s"
    MINUTE_1 = "1m"
    MINUTE_5 = "5m"
    MINUTE_15 = "15m"
    MINUTE_30 = "30m"
    HOUR_1 = "1h"
    HOUR_4 = "4h"
    HOUR_12 = "12h"
    DAY_1 = "1d"
    WEEK_1 = "1w"
    MONTH_1 = "1M"

    def __str__(self) -> str:
        """Return string representation."""
        return self.value


class SignalDirection(IntEnum):
    """Trading signal direction."""

    LONG = 1  # Buy signal
    SHORT = -1  # Sell signal
    NEUTRAL = 0  # No signal

    def __str__(self) -> str:
        """Return human-readable string representation."""
        if self == SignalDirection.LONG:
            return "LONG"
        elif self == SignalDirection.SHORT:
            return "SHORT"
        else:
            return "NEUTRAL"


# Type aliases for signal strength (0.0 to 1.0)
SignalStrength = float  # Range: [0.0, 1.0], where 1.0 is maximum confidence

# Type alias for price (use Decimal in practice, but type hint as float for now)
Price = float

# Type alias for quantity
Quantity = float


class RiskControlType(StrEnum):
    """Risk control types for automated position management."""

    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"
    TRAILING_STOP = "trailing_stop"
    TIME_BASED_EXIT = "time_based_exit"
    PORTFOLIO_STOP = "portfolio_stop"


class RiskControlStatus(StrEnum):
    """Risk control status in lifecycle."""

    ACTIVE = "active"
    TRIGGERED = "triggered"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
