"""Core domain models for PolyTrader."""

from datetime import datetime, UTC
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator, model_validator

from .enums import (
    MarketOutcome,
    MarketStatus,
    OrderSide,
    OrderStatus,
    OrderType,
    PositionSide,
)


class Market(BaseModel):
    """A prediction market."""

    id: str = Field(..., description="Unique market identifier")
    exchange: str = Field(..., description="Exchange this market is on")
    question: str = Field(..., description="Market question")
    description: str = Field(default="", description="Market description")
    status: MarketStatus = Field(default=MarketStatus.OPEN)
    outcome: MarketOutcome | None = Field(default=None, description="Resolved outcome")
    end_date: datetime | None = Field(default=None, description="Market end date")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = {"frozen": True}


class OrderBook(BaseModel):
    """Order book snapshot for a market."""

    market_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    bids: list[tuple[Decimal, Decimal]] = Field(
        default_factory=list, description="List of (price, size) tuples"
    )
    asks: list[tuple[Decimal, Decimal]] = Field(
        default_factory=list, description="List of (price, size) tuples"
    )

    @property
    def best_bid(self) -> Decimal | None:
        """Return best bid price."""
        return self.bids[0][0] if self.bids else None

    @property
    def best_ask(self) -> Decimal | None:
        """Return best ask price."""
        return self.asks[0][0] if self.asks else None

    @property
    def spread(self) -> Decimal | None:
        """Return bid-ask spread."""
        if self.best_bid is not None and self.best_ask is not None:
            return self.best_ask - self.best_bid
        return None

    @property
    def mid_price(self) -> Decimal | None:
        """Return mid price."""
        if self.best_bid is not None and self.best_ask is not None:
            return (self.best_bid + self.best_ask) / 2
        return None

    model_config = {"frozen": True}


class Quote(BaseModel):
    """A market quote with price information."""

    market_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    bid: Decimal | None = Field(default=None, description="Best bid price")
    ask: Decimal | None = Field(default=None, description="Best ask price")
    last: Decimal | None = Field(default=None, description="Last trade price")
    volume_24h: Decimal = Field(default=Decimal("0"), description="24h volume")

    @property
    def mid_price(self) -> Decimal | None:
        """Return mid price between bid and ask."""
        if self.bid is not None and self.ask is not None:
            return (self.bid + self.ask) / 2
        return self.last

    model_config = {"frozen": True}


class Order(BaseModel):
    """A trading order."""

    id: UUID = Field(default_factory=uuid4, description="Order ID")
    client_order_id: str | None = Field(default=None, description="Client-assigned order ID")
    market_id: str = Field(..., description="Market identifier")
    exchange: str = Field(..., description="Exchange name")
    side: OrderSide = Field(..., description="Order side")
    order_type: OrderType = Field(..., description="Order type")
    size: Decimal = Field(..., gt=0, description="Order size")
    price: Decimal | None = Field(default=None, description="Limit price (None for market)")
    status: OrderStatus = Field(default=OrderStatus.PENDING)
    filled_size: Decimal = Field(default=Decimal("0"), description="Filled size")
    average_fill_price: Decimal | None = Field(default=None, description="Average fill price")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    exchange_order_id: str | None = Field(default=None, description="Exchange-assigned order ID")

    @field_validator("price")
    @classmethod
    def price_required_for_limit(cls, v: Decimal | None, info: Any) -> Decimal | None:
        """Validate price is set for limit orders."""
        return v

    @model_validator(mode="after")
    def validate_limit_price(self) -> "Order":
        """Validate that limit orders have a price."""
        if self.order_type == OrderType.LIMIT and self.price is None:
            raise ValueError("Limit orders must have a price")
        return self

    @property
    def remaining_size(self) -> Decimal:
        """Return remaining unfilled size."""
        return self.size - self.filled_size

    @property
    def is_filled(self) -> bool:
        """Return True if order is completely filled."""
        return self.filled_size >= self.size

    def with_fill(self, fill_size: Decimal, fill_price: Decimal) -> "Order":
        """Return a new order with updated fill information."""
        new_filled = self.filled_size + fill_size
        if self.average_fill_price is None:
            new_avg_price = fill_price
        else:
            total_value = (self.average_fill_price * self.filled_size) + (fill_price * fill_size)
            new_avg_price = total_value / new_filled

        new_status = self.status
        if new_filled >= self.size:
            new_status = OrderStatus.FILLED
        elif new_filled > 0:
            new_status = OrderStatus.PARTIALLY_FILLED

        return self.model_copy(
            update={
                "filled_size": new_filled,
                "average_fill_price": new_avg_price,
                "status": new_status,
                "updated_at": datetime.now(UTC),
            }
        )

    def with_status(self, status: OrderStatus) -> "Order":
        """Return a new order with updated status."""
        return self.model_copy(
            update={"status": status, "updated_at": datetime.now(UTC)}
        )


class Trade(BaseModel):
    """A completed trade (fill)."""

    id: UUID = Field(default_factory=uuid4, description="Trade ID")
    order_id: UUID = Field(..., description="Associated order ID")
    market_id: str = Field(..., description="Market identifier")
    exchange: str = Field(..., description="Exchange name")
    side: OrderSide = Field(..., description="Trade side")
    size: Decimal = Field(..., gt=0, description="Trade size")
    price: Decimal = Field(..., gt=0, description="Trade price")
    fee: Decimal = Field(default=Decimal("0"), description="Trade fee")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    exchange_trade_id: str | None = Field(default=None, description="Exchange trade ID")

    @property
    def value(self) -> Decimal:
        """Return trade value (size * price)."""
        return self.size * self.price

    @property
    def cost(self) -> Decimal:
        """Return total cost including fees."""
        return self.value + self.fee

    model_config = {"frozen": True}


class Position(BaseModel):
    """A position in a market."""

    market_id: str = Field(..., description="Market identifier")
    exchange: str = Field(..., description="Exchange name")
    size: Decimal = Field(default=Decimal("0"), description="Position size (negative for short)")
    average_entry_price: Decimal | None = Field(default=None, description="Average entry price")
    realized_pnl: Decimal = Field(default=Decimal("0"), description="Realized P&L")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def side(self) -> PositionSide:
        """Return position side."""
        if self.size > 0:
            return PositionSide.LONG
        elif self.size < 0:
            return PositionSide.SHORT
        return PositionSide.FLAT

    @property
    def is_flat(self) -> bool:
        """Return True if position is flat (no position)."""
        return self.size == 0

    @property
    def abs_size(self) -> Decimal:
        """Return absolute size."""
        return abs(self.size)

    def unrealized_pnl(self, current_price: Decimal) -> Decimal:
        """Calculate unrealized P&L at current price."""
        if self.is_flat or self.average_entry_price is None:
            return Decimal("0")
        return (current_price - self.average_entry_price) * self.size

    def with_trade(self, trade: Trade) -> "Position":
        """Return a new position updated with a trade."""
        trade_size = trade.size if trade.side == OrderSide.BUY else -trade.size
        new_size = self.size + trade_size

        # Calculate new average entry price and realized P&L
        new_avg_price = self.average_entry_price
        new_realized_pnl = self.realized_pnl

        if self.is_flat:
            # Opening new position
            new_avg_price = trade.price
        elif (self.size > 0 and trade_size > 0) or (self.size < 0 and trade_size < 0):
            # Adding to position
            if self.average_entry_price is not None:
                total_cost = (self.average_entry_price * abs(self.size)) + (
                    trade.price * trade.size
                )
                new_avg_price = total_cost / abs(new_size)
            else:
                new_avg_price = trade.price
        else:
            # Reducing or closing position
            if self.average_entry_price is not None:
                closed_size = min(abs(trade_size), abs(self.size))
                pnl_per_unit = trade.price - self.average_entry_price
                if self.size < 0:
                    pnl_per_unit = -pnl_per_unit
                new_realized_pnl += pnl_per_unit * closed_size

            # If flipping position, new avg price is trade price
            if (new_size > 0 and self.size < 0) or (new_size < 0 and self.size > 0):
                new_avg_price = trade.price
            elif new_size == 0:
                new_avg_price = None

        return self.model_copy(
            update={
                "size": new_size,
                "average_entry_price": new_avg_price,
                "realized_pnl": new_realized_pnl,
                "updated_at": datetime.now(UTC),
            }
        )


class Signal(BaseModel):
    """A trading signal from a strategy."""

    id: UUID = Field(default_factory=uuid4)
    strategy_id: str = Field(..., description="Strategy that generated this signal")
    market_id: str = Field(..., description="Target market")
    side: OrderSide = Field(..., description="Signal direction")
    strength: Decimal = Field(
        default=Decimal("1.0"),
        ge=Decimal("0"),
        le=Decimal("1"),
        description="Signal strength (0-1)",
    )
    target_size: Decimal | None = Field(default=None, description="Target position size")
    limit_price: Decimal | None = Field(default=None, description="Suggested limit price")
    reason: str = Field(default="", description="Signal reason/explanation")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = {"frozen": True}


class Balance(BaseModel):
    """Account balance."""

    currency: str = Field(default="USDC", description="Currency")
    total: Decimal = Field(..., description="Total balance")
    available: Decimal = Field(..., description="Available balance")
    reserved: Decimal = Field(default=Decimal("0"), description="Reserved/locked balance")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("available")
    @classmethod
    def available_not_greater_than_total(cls, v: Decimal, info: Any) -> Decimal:
        """Validate available is not greater than total."""
        return v

    @model_validator(mode="after")
    def validate_balance(self) -> "Balance":
        """Validate balance consistency."""
        if self.available > self.total:
            raise ValueError("Available balance cannot exceed total balance")
        if self.reserved < 0:
            raise ValueError("Reserved balance cannot be negative")
        return self

    model_config = {"frozen": True}
