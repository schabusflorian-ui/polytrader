"""
Core domain models for polytrader.

These models represent the fundamental entities in the trading system:
price bars, orders, positions, trades, signals, and account state.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from polytrader.core.exceptions import ValidationError
from polytrader.core.types import (
    OrderSide,
    OrderStatus,
    OrderType,
    PositionDirection,
    SignalDirection,
    Symbol,
    Timeframe,
)


class OHLCVBar(BaseModel):
    """Open-High-Low-Close-Volume price bar.

    Represents a single candlestick/bar of market data.
    All prices and volumes are in base currency units.
    """

    symbol: Symbol = Field(..., description="Trading symbol")
    timestamp: datetime = Field(..., description="Bar start time (UTC)")
    timeframe: Timeframe = Field(..., description="Bar timeframe")
    open: Decimal = Field(..., gt=0, description="Opening price")
    high: Decimal = Field(..., gt=0, description="Highest price")
    low: Decimal = Field(..., gt=0, description="Lowest price")
    close: Decimal = Field(..., gt=0, description="Closing price")
    volume: Decimal = Field(..., ge=0, description="Trading volume")

    @model_validator(mode="after")
    def validate_ohlc_range(self) -> "OHLCVBar":
        """Validate OHLC price relationships.

        Ensures:
        - high >= max(open, close, low)
        - low <= min(open, close, high)
        """
        prices = [self.open, self.high, self.low, self.close]
        max_price = max(prices)
        min_price = min(prices)

        if self.high < max_price:
            raise ValidationError(
                f"high ({self.high}) must be >= max(open, low, close) ({max_price})"
            )

        if self.low > min_price:
            raise ValidationError(
                f"low ({self.low}) must be <= min(open, high, close) ({min_price})"
            )

        return self

    class Config:
        """Pydantic configuration."""

        frozen = True  # Immutable model
        json_encoders = {
            Decimal: str,
            datetime: lambda v: v.isoformat(),
        }


class Order(BaseModel):
    """Trading order.

    Represents an order to buy or sell a quantity of a symbol.
    Orders progress through a lifecycle of statuses.
    """

    id: Optional[str] = Field(None, description="Order ID (assigned by system or broker)")
    symbol: Symbol = Field(..., description="Trading symbol")
    side: OrderSide = Field(..., description="Buy or sell")
    order_type: OrderType = Field(..., description="Order type (market, limit, etc.)")
    quantity: Decimal = Field(..., gt=0, description="Order quantity")
    price: Optional[Decimal] = Field(None, gt=0, description="Limit price (required for limit orders)")
    status: OrderStatus = Field(default=OrderStatus.PENDING, description="Current order status")
    created_at: datetime = Field(default_factory=lambda: datetime.utcnow(), description="Order creation time (UTC)")
    filled_quantity: Decimal = Field(default=Decimal("0"), ge=0, description="Quantity filled so far")
    filled_price: Optional[Decimal] = Field(None, gt=0, description="Average fill price")
    broker_order_id: Optional[str] = Field(None, description="Order ID from broker")
    error_message: Optional[str] = Field(None, description="Error message if order failed")

    @model_validator(mode="after")
    def validate_order(self) -> "Order":
        """Validate order constraints.

        Ensures:
        - Limit orders have a price
        - Filled quantity doesn't exceed order quantity
        """
        # Validate price for limit orders
        if self.order_type in (OrderType.LIMIT, OrderType.STOP_LIMIT) and self.price is None:
            raise ValidationError(f"price is required for {self.order_type} orders")

        # Validate filled quantity
        if self.filled_quantity > self.quantity:
            raise ValidationError(
                f"filled_quantity ({self.filled_quantity}) cannot exceed quantity ({self.quantity})"
            )

        return self

    def remaining_quantity(self) -> Decimal:
        """Calculate remaining quantity to fill.

        Returns:
            Remaining quantity (quantity - filled_quantity).
        """
        return self.quantity - self.filled_quantity

    def is_filled(self) -> bool:
        """Check if order is fully filled.

        Returns:
            True if order is fully filled.
        """
        return self.filled_quantity >= self.quantity

    class Config:
        """Pydantic configuration."""

        frozen = False  # Orders need to be mutable to update status
        json_encoders = {
            Decimal: str,
            datetime: lambda v: v.isoformat(),
        }


class Position(BaseModel):
    """Trading position.

    Represents a current position (long or short) in a symbol.
    Positions are updated as orders are filled.
    """

    symbol: Symbol = Field(..., description="Trading symbol")
    quantity: Decimal = Field(default=Decimal("0"), description="Position quantity (positive=long, negative=short)")
    entry_price: Optional[Decimal] = Field(None, gt=0, description="Average entry price")
    current_price: Optional[Decimal] = Field(None, gt=0, description="Current market price")
    updated_at: datetime = Field(default_factory=lambda: datetime.utcnow(), description="Last update time (UTC)")

    def direction(self) -> PositionDirection:
        """Get position direction.

        Returns:
            LONG, SHORT, or FLAT based on quantity.
        """
        return PositionDirection.from_quantity(float(self.quantity))

    def is_flat(self) -> bool:
        """Check if position is flat (no position).

        Returns:
            True if quantity is zero.
        """
        return self.quantity == Decimal("0")

    def unrealized_pnl(self) -> Optional[Decimal]:
        """Calculate unrealized profit/loss.

        Returns:
            Unrealized P&L if entry_price and current_price are available, None otherwise.
        """
        if self.entry_price is None or self.current_price is None or self.is_flat():
            return None

        # P&L = (current_price - entry_price) * quantity
        # For shorts (negative quantity), this correctly gives profit when price goes down
        return (self.current_price - self.entry_price) * self.quantity

    class Config:
        """Pydantic configuration."""

        frozen = False  # Positions need to be mutable to update
        json_encoders = {
            Decimal: str,
            datetime: lambda v: v.isoformat(),
        }


class Trade(BaseModel):
    """Trade execution/fill.

    Represents a single fill/execution of an order.
    Multiple trades can result from a single order (partial fills).
    """

    id: Optional[str] = Field(None, description="Trade ID (assigned by system or broker)")
    order_id: str = Field(..., description="Associated order ID")
    symbol: Symbol = Field(..., description="Trading symbol")
    side: OrderSide = Field(..., description="Buy or sell")
    quantity: Decimal = Field(..., gt=0, description="Filled quantity")
    price: Decimal = Field(..., gt=0, description="Fill price")
    fee: Decimal = Field(default=Decimal("0"), ge=0, description="Trading fee")
    timestamp: datetime = Field(default_factory=lambda: datetime.utcnow(), description="Fill time (UTC)")
    broker_trade_id: Optional[str] = Field(None, description="Trade ID from broker")

    def gross_value(self) -> Decimal:
        """Calculate gross trade value (before fees).

        Returns:
            quantity * price.
        """
        return self.quantity * self.price

    def net_value(self) -> Decimal:
        """Calculate net trade value (after fees).

        Returns:
            gross_value - fee.
        """
        return self.gross_value() - self.fee

    class Config:
        """Pydantic configuration."""

        frozen = True  # Trades are immutable once created
        json_encoders = {
            Decimal: str,
            datetime: lambda v: v.isoformat(),
        }


class Signal(BaseModel):
    """Trading signal.

    Represents a signal generated by a strategy or indicator.
    Signals indicate direction and strength of trading opportunity.
    """

    symbol: Symbol = Field(..., description="Trading symbol")
    direction: SignalDirection = Field(..., description="Signal direction (LONG, SHORT, NEUTRAL)")
    strength: float = Field(..., ge=0.0, le=1.0, description="Signal strength [0.0, 1.0]")
    timestamp: datetime = Field(default_factory=lambda: datetime.utcnow(), description="Signal generation time (UTC)")
    source: Optional[str] = Field(None, description="Signal source/strategy name")
    metadata: dict[str, str] = Field(default_factory=dict, description="Additional signal metadata")

    def is_actionable(self) -> bool:
        """Check if signal is actionable (not neutral).

        Returns:
            True if direction is LONG or SHORT.
        """
        return self.direction != SignalDirection.NEUTRAL

    class Config:
        """Pydantic configuration."""

        frozen = True  # Signals are immutable
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }


class Account(BaseModel):
    """Trading account.

    Represents account state including equity, cash, and positions.
    """

    account_id: str = Field(..., description="Account identifier")
    equity: Decimal = Field(..., ge=0, description="Total account equity")
    cash: Decimal = Field(..., ge=0, description="Available cash")
    margin_used: Decimal = Field(default=Decimal("0"), ge=0, description="Margin used for positions")
    margin_available: Decimal = Field(default=Decimal("0"), ge=0, description="Available margin")
    unrealized_pnl: Decimal = Field(default=Decimal("0"), description="Unrealized profit/loss")
    realized_pnl: Decimal = Field(default=Decimal("0"), description="Realized profit/loss")
    updated_at: datetime = Field(default_factory=lambda: datetime.utcnow(), description="Last update time (UTC)")

    def buying_power(self) -> Decimal:
        """Calculate buying power (cash + margin_available).

        Returns:
            Total available for new positions.
        """
        return self.cash + self.margin_available

    class Config:
        """Pydantic configuration."""

        frozen = False  # Account state needs to be mutable
        json_encoders = {
            Decimal: str,
            datetime: lambda v: v.isoformat(),
        }
