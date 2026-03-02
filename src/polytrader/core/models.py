"""
Core domain models for polytrader.

These models represent the fundamental entities in the trading system:
price bars, orders, positions, trades, signals, and account state.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator, ConfigDict

from polytrader.core.exceptions import ValidationError
from polytrader.core.types import (
    MarketID,
    MetadataValue,
    OutcomeID,
    OrderSide,
    OrderStatus,
    OrderType,
    PositionDirection,
    RiskControlStatus,
    RiskControlType,
    SignalDirection,
    Symbol,
    Timeframe,
)


class OHLCVBar(BaseModel):
    """Open-High-Low-Close-Volume price bar.

    Represents a single candlestick/bar of market data.
    All prices and volumes are in base currency units.

    Supports both traditional trading (symbol) and Polymarket (market_id + outcome_id).
    """

    # Traditional trading fields
    symbol: Optional[Symbol] = Field(None, description="Trading symbol (legacy)")
    # Polymarket fields
    market_id: Optional[MarketID] = Field(None, description="Polymarket market ID")
    outcome_id: Optional[OutcomeID] = Field(None, description="Polymarket outcome ID")

    timestamp: datetime = Field(..., description="Bar start time (UTC)")
    timeframe: Timeframe = Field(..., description="Bar timeframe")
    open: Decimal = Field(..., gt=0, description="Opening price")
    high: Decimal = Field(..., gt=0, description="Highest price")
    low: Decimal = Field(..., gt=0, description="Lowest price")
    close: Decimal = Field(..., gt=0, description="Closing price")
    volume: Decimal = Field(..., ge=0, description="Trading volume")

    @model_validator(mode="after")
    def validate_ohlc_range(self) -> "OHLCVBar":
        """Validate OHLC price relationships and identifier fields.

        Ensures:
        - high >= max(open, close, low)
        - low <= min(open, close, high)
        - Either symbol OR (market_id + outcome_id) is provided
        """
        # Validate price relationships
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

        # Validate identifier fields
        has_symbol = self.symbol is not None
        has_market_outcome = self.market_id is not None and self.outcome_id is not None

        if not (has_symbol or has_market_outcome):
            raise ValidationError(
                "Either symbol (for traditional trading) or market_id + outcome_id (for Polymarket) must be provided"
            )

        if has_symbol and has_market_outcome:
            raise ValidationError(
                "Cannot specify both symbol and market_id/outcome_id. Use one or the other."
            )

        return self

    model_config = ConfigDict(frozen=True)


class Order(BaseModel):
    """Trading order.

    Represents an order to buy or sell a quantity of a symbol (traditional) or outcome tokens (Polymarket).
    Orders progress through a lifecycle of statuses.

    Supports both traditional trading (symbol) and Polymarket (market_id + outcome_id).
    """

    id: Optional[str] = Field(None, description="Order ID (assigned by system or broker)")
    # Traditional trading fields
    symbol: Optional[Symbol] = Field(None, description="Trading symbol (legacy)")
    # Polymarket fields
    market_id: Optional[MarketID] = Field(None, description="Polymarket market ID")
    outcome_id: Optional[OutcomeID] = Field(None, description="Polymarket outcome ID")

    side: OrderSide = Field(..., description="Buy or sell")
    order_type: OrderType = Field(..., description="Order type (market, limit, etc.)")
    quantity: Decimal = Field(..., gt=0, description="Order quantity")
    price: Optional[Decimal] = Field(None, gt=0, description="Limit price (required for limit orders)")
    status: OrderStatus = Field(default=OrderStatus.PENDING, description="Current order status")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Order creation time (UTC)")
    filled_quantity: Decimal = Field(default=Decimal("0"), ge=0, description="Quantity filled so far")
    filled_price: Optional[Decimal] = Field(None, gt=0, description="Average fill price")
    broker_order_id: Optional[str] = Field(None, description="Order ID from broker")
    error_message: Optional[str] = Field(None, description="Error message if order failed")
    idempotency_key: Optional[str] = Field(None, description="Idempotency key for safe retries")
    strategy_id: Optional[str] = Field(None, description="Strategy/agent that created this order")
    metadata: dict = Field(default_factory=dict, description="Order metadata (e.g. recommend_exit_time for time-decay)")
    filled_at: Optional[datetime] = Field(None, description="Time of fill (execution telemetry)")

    @model_validator(mode="after")
    def validate_order(self) -> "Order":
        """Validate order constraints.

        Ensures:
        - Limit orders have a price
        - Filled quantity doesn't exceed order quantity
        - Either symbol OR (market_id + outcome_id) is provided
        """
        # Validate identifier fields
        has_symbol = self.symbol is not None
        has_market_outcome = self.market_id is not None and self.outcome_id is not None

        if not (has_symbol or has_market_outcome):
            raise ValidationError(
                "Either symbol (for traditional trading) or market_id + outcome_id (for Polymarket) must be provided"
            )

        if has_symbol and has_market_outcome:
            raise ValidationError(
                "Cannot specify both symbol and market_id/outcome_id. Use one or the other."
            )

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

    model_config = ConfigDict(frozen=False)


class Position(BaseModel):
    """Trading position.

    Represents a current position (long or short) in a symbol (traditional) or outcome tokens (Polymarket).
    Positions are updated as orders are filled.

    Supports both traditional trading (symbol) and Polymarket (market_id + outcome_id).
    """

    # Traditional trading fields
    symbol: Optional[Symbol] = Field(None, description="Trading symbol (legacy)")
    # Polymarket fields
    market_id: Optional[MarketID] = Field(None, description="Polymarket market ID")
    outcome_id: Optional[OutcomeID] = Field(None, description="Polymarket outcome ID")

    quantity: Decimal = Field(default=Decimal("0"), description="Position quantity (positive=long, negative=short)")
    outcome_token_quantity: Optional[Decimal] = Field(None, description="Outcome token quantity (Polymarket)")
    entry_price: Optional[Decimal] = Field(None, gt=0, description="Average entry price")
    current_price: Optional[Decimal] = Field(None, gt=0, description="Current market price")
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Last update time (UTC)")
    strategy_id: Optional[str] = Field(None, description="Strategy/agent that opened this position")

    def direction(self) -> PositionDirection:
        """Get position direction.

        Returns:
            LONG, SHORT, or FLAT based on quantity.
        """
        # Compare directly with Decimal zero to avoid float precision loss
        if self.quantity > Decimal("0"):
            return PositionDirection.LONG
        elif self.quantity < Decimal("0"):
            return PositionDirection.SHORT
        else:
            return PositionDirection.FLAT

    def is_flat(self) -> bool:
        """Check if position is flat (no position).

        Returns:
            True if quantity is zero.
        """
        return self.quantity == Decimal("0")

    @model_validator(mode="after")
    def validate_position(self) -> "Position":
        """Validate position identifier fields.

        Ensures:
        - Either symbol OR (market_id + outcome_id) is provided
        """
        has_symbol = self.symbol is not None
        has_market_outcome = self.market_id is not None and self.outcome_id is not None

        if not (has_symbol or has_market_outcome):
            raise ValidationError(
                "Either symbol (for traditional trading) or market_id + outcome_id (for Polymarket) must be provided"
            )

        if has_symbol and has_market_outcome:
            raise ValidationError(
                "Cannot specify both symbol and market_id/outcome_id. Use one or the other."
            )

        return self

    def unrealized_pnl(self) -> Optional[Decimal]:
        """Calculate unrealized profit/loss.

        For traditional trading: P&L = (current_price - entry_price) * quantity
        For Polymarket: P&L = (current_price - entry_price) * outcome_token_quantity
        Outcome tokens resolve to $1 (winning) or $0 (losing).

        Returns:
            Unrealized P&L if entry_price and current_price are available, None otherwise.
        """
        if self.entry_price is None or self.current_price is None or self.is_flat():
            return None

        # Use outcome_token_quantity for Polymarket, quantity for traditional
        qty = self.outcome_token_quantity if self.outcome_token_quantity is not None else self.quantity

        # P&L = (current_price - entry_price) * quantity
        # For shorts (negative quantity), this correctly gives profit when price goes down
        return (self.current_price - self.entry_price) * qty

    @property
    def market_value(self) -> Optional[Decimal]:
        """Calculate position market value (notional value at current price).

        For Polymarket positions:
        - Market value = outcome_token_quantity * current_price

        For traditional positions:
        - Market value = quantity * current_price

        Returns:
            Market value in USD if current_price is available, None otherwise.
        """
        if self.current_price is None:
            return None

        # Use outcome_token_quantity if available (Polymarket), else quantity
        qty = self.outcome_token_quantity if self.outcome_token_quantity is not None else self.quantity

        # Market value is notional: tokens * price
        # For Polymarket: outcome tokens * current probability (price)
        # Note: Use absolute value to get notional regardless of long/short
        return abs(qty) * self.current_price

    model_config = ConfigDict(frozen=False)


class Trade(BaseModel):
    """Trade execution/fill.

    Represents a single fill/execution of an order.
    Multiple trades can result from a single order (partial fills).

    Supports both traditional trading (symbol) and Polymarket (market_id + outcome_id).
    """

    id: Optional[str] = Field(None, description="Trade ID (assigned by system or broker)")
    order_id: str = Field(..., description="Associated order ID")
    # Traditional trading fields
    symbol: Optional[Symbol] = Field(None, description="Trading symbol (legacy)")
    # Polymarket fields
    market_id: Optional[MarketID] = Field(None, description="Polymarket market ID")
    outcome_id: Optional[OutcomeID] = Field(None, description="Polymarket outcome ID")

    side: OrderSide = Field(..., description="Buy or sell")
    quantity: Decimal = Field(..., gt=0, description="Filled quantity")
    price: Decimal = Field(..., gt=0, description="Fill price")
    fee: Decimal = Field(default=Decimal("0"), ge=0, description="Trading fee")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Fill time (UTC)")
    broker_trade_id: Optional[str] = Field(None, description="Trade ID from broker")
    strategy_id: Optional[str] = Field(None, description="Strategy/agent that executed this trade")
    # Execution telemetry (set by slippage tracker)
    expected_price: Optional[Decimal] = Field(None, description="Expected fill price before slippage")
    slippage_bps: Optional[float] = Field(None, description="Slippage in basis points")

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

    @model_validator(mode="after")
    def validate_trade(self) -> "Trade":
        """Validate trade identifier fields.

        Ensures:
        - Either symbol OR (market_id + outcome_id) is provided
        """
        has_symbol = self.symbol is not None
        has_market_outcome = self.market_id is not None and self.outcome_id is not None

        if not (has_symbol or has_market_outcome):
            raise ValidationError(
                "Either symbol (for traditional trading) or market_id + outcome_id (for Polymarket) must be provided"
            )

        if has_symbol and has_market_outcome:
            raise ValidationError(
                "Cannot specify both symbol and market_id/outcome_id. Use one or the other."
            )

        return self

    model_config = ConfigDict(frozen=True)


class Signal(BaseModel):
    """Trading signal.

    Represents a signal generated by a strategy or indicator.
    Signals indicate direction and strength of trading opportunity.

    Supports both traditional trading (symbol) and Polymarket (market_id + outcome_id).
    """

    # Traditional trading fields
    symbol: Optional[Symbol] = Field(None, description="Trading symbol (legacy)")
    # Polymarket fields
    market_id: Optional[MarketID] = Field(None, description="Polymarket market ID")
    outcome_id: Optional[OutcomeID] = Field(None, description="Polymarket outcome ID")
    outcome_direction: Optional[str] = Field(None, description="Which outcome to buy (Polymarket)")

    direction: SignalDirection = Field(..., description="Signal direction (LONG, SHORT, NEUTRAL)")
    strength: float = Field(..., ge=0.0, le=1.0, description="Signal strength [0.0, 1.0]")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Signal generation time (UTC)")
    source: Optional[str] = Field(None, description="Signal source/strategy name")
    metadata: dict[str, MetadataValue] = Field(default_factory=dict, description="Additional signal metadata (JSON-serializable values)")

    def is_actionable(self) -> bool:
        """Check if signal is actionable (not neutral).

        Returns:
            True if direction is LONG or SHORT.
        """
        return self.direction != SignalDirection.NEUTRAL

    @model_validator(mode="after")
    def validate_signal(self) -> "Signal":
        """Validate signal identifier fields.

        Ensures:
        - Either symbol OR (market_id + outcome_id) is provided
        """
        has_symbol = self.symbol is not None
        has_market_outcome = self.market_id is not None and self.outcome_id is not None

        if not (has_symbol or has_market_outcome):
            raise ValidationError(
                "Either symbol (for traditional trading) or market_id + outcome_id (for Polymarket) must be provided"
            )

        if has_symbol and has_market_outcome:
            raise ValidationError(
                "Cannot specify both symbol and market_id/outcome_id. Use one or the other."
            )

        return self

    model_config = ConfigDict(frozen=True)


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
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Last update time (UTC)")

    def buying_power(self) -> Decimal:
        """Calculate buying power (cash + margin_available).

        Returns:
            Total available for new positions.
        """
        return self.cash + self.margin_available

    model_config = ConfigDict(frozen=False)


class RiskControl(BaseModel):
    """Automated risk control for position management.

    Supports stop-loss, take-profit, trailing stops, and other automated exit rules.
    """

    control_id: str = Field(..., description="Unique control identifier")
    position_id: str = Field(..., description="Associated position ID")
    market_id: MarketID = Field(..., description="Market ID")
    outcome_id: OutcomeID = Field(..., description="Outcome ID")
    control_type: RiskControlType = Field(..., description="Type of risk control")
    
    # Trigger conditions
    trigger_price: Optional[Decimal] = Field(None, description="Price-based trigger")
    trigger_pnl_pct: Optional[float] = Field(None, description="P&L percentage trigger (+/- %)")
    trailing_distance: Optional[Decimal] = Field(None, description="Trailing stop distance")
    trailing_high_water_mark: Optional[Decimal] = Field(None, description="Highest price reached (for trailing stops)")
    time_based_exit_at: Optional[datetime] = Field(None, description="Time-based exit timestamp")
    
    # Status and lifecycle
    status: RiskControlStatus = Field(default=RiskControlStatus.ACTIVE, description="Control status")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Creation time")
    triggered_at: Optional[datetime] = Field(None, description="Time when control was triggered")
    trigger_reason: Optional[str] = Field(None, description="Reason for trigger")
    exit_order_id: Optional[str] = Field(None, description="Order ID of exit order")
    
    # Additional metadata
    metadata: dict = Field(default_factory=dict, description="Additional metadata")

    @field_validator("trigger_pnl_pct")
    @classmethod
    def validate_trigger_pnl(cls, v: Optional[float]) -> Optional[float]:
        """Validate P&L percentage is reasonable.

        Args:
            v: P&L percentage trigger.

        Returns:
            Validated value.

        Raises:
            ValidationError: If value is outside reasonable range.
        """
        if v is not None and (v < -1.0 or v > 10.0):
            raise ValidationError(
                "P&L trigger must be between -100% and +1000%",
                context={"trigger_pnl_pct": v},
            )
        return v

    def is_active(self) -> bool:
        """Check if control is currently active.

        Returns:
            True if control can trigger, False otherwise.
        """
        return self.status == RiskControlStatus.ACTIVE

    def should_trigger_price(self, current_price: Decimal, entry_price: Decimal) -> bool:
        """Check if price-based trigger condition is met.

        Args:
            current_price: Current market price.
            entry_price: Position entry price.

        Returns:
            True if should trigger, False otherwise.
        """
        if not self.is_active() or self.trigger_price is None:
            return False

        if self.control_type == RiskControlType.STOP_LOSS:
            # Stop loss triggers when price drops below trigger
            return current_price <= self.trigger_price
        elif self.control_type == RiskControlType.TAKE_PROFIT:
            # Take profit triggers when price rises above trigger
            return current_price >= self.trigger_price
        elif self.control_type == RiskControlType.TRAILING_STOP:
            # Update trailing high water mark
            if self.trailing_high_water_mark is None or current_price > self.trailing_high_water_mark:
                self.trailing_high_water_mark = current_price
                # Recalculate trailing stop price
                if self.trailing_distance:
                    self.trigger_price = self.trailing_high_water_mark - self.trailing_distance
            
            # Trailing stop triggers when price drops below trailing trigger
            return current_price <= self.trigger_price if self.trigger_price else False

        return False

    def should_trigger_pnl(self, current_pnl_pct: float) -> bool:
        """Check if P&L-based trigger condition is met.

        Args:
            current_pnl_pct: Current P&L as percentage (0.1 = 10%).

        Returns:
            True if should trigger, False otherwise.
        """
        if not self.is_active() or self.trigger_pnl_pct is None:
            return False

        if self.control_type == RiskControlType.STOP_LOSS:
            # Stop loss triggers when loss exceeds threshold (negative trigger)
            return current_pnl_pct <= self.trigger_pnl_pct
        elif self.control_type == RiskControlType.TAKE_PROFIT:
            # Take profit triggers when gain exceeds threshold (positive trigger)
            return current_pnl_pct >= self.trigger_pnl_pct

        return False

    def should_trigger_time(self, current_time: datetime) -> bool:
        """Check if time-based trigger condition is met.

        Args:
            current_time: Current timestamp.

        Returns:
            True if should trigger, False otherwise.
        """
        if not self.is_active() or self.time_based_exit_at is None:
            return False

        return current_time >= self.time_based_exit_at

    model_config = ConfigDict(frozen=False)
