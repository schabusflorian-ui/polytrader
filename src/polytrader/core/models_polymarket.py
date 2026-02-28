"""
Polymarket-specific domain models.

These models represent prediction market entities: markets, outcomes, and orderbook data.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from polytrader.core.exceptions import ValidationError


class MarketStatus(str, Enum):
    """Market status enumeration."""

    OPEN = "open"
    CLOSED = "closed"
    RESOLVED = "resolved"

    def __str__(self) -> str:
        """Return string representation."""
        return self.value


class MarketType(str, Enum):
    """Market type enumeration."""

    BINARY = "binary"  # YES/NO markets
    SCALAR = "scalar"  # Numeric range markets
    MULTI = "multi"  # Multiple choice markets

    def __str__(self) -> str:
        """Return string representation."""
        return self.value


class Market(BaseModel):
    """Polymarket market/event.

    Represents a prediction market with a question and outcomes.
    Markets can be open, closed, or resolved.
    """

    id: str = Field(..., description="Polymarket market ID")
    slug: Optional[str] = Field(None, description="Market slug/URL identifier")
    question: str = Field(..., description="Market question/title")
    description: Optional[str] = Field(None, description="Market description")
    category: Optional[str] = Field(None, description="Market category")
    status: MarketStatus = Field(default=MarketStatus.OPEN, description="Market status")
    market_type: MarketType = Field(default=MarketType.BINARY, description="Market type")
    start_date: Optional[datetime] = Field(None, description="Market start date (UTC)")
    end_date: Optional[datetime] = Field(None, description="Market end/resolution date (UTC)")
    resolution_date: Optional[datetime] = Field(None, description="Actual resolution timestamp (UTC)")
    resolved_outcome_id: Optional[str] = Field(None, description="ID of winning outcome")
    volume_total: Decimal = Field(default=Decimal("0"), ge=0, description="Total volume")
    volume_24h: Decimal = Field(default=Decimal("0"), ge=0, description="24-hour volume")
    liquidity: Decimal = Field(default=Decimal("0"), ge=0, description="Market liquidity")
    condition_id: Optional[str] = Field(None, description="Ethereum condition ID for OHLCV matching")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Creation time (UTC)")
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Last update time (UTC)")
    outcomes: Optional[list["Outcome"]] = Field(None, description="Market outcomes (YES/NO or options)")

    @field_validator("id")
    @classmethod
    def validate_id_not_condition_id(cls, v: str) -> str:
        """Reject condition_id (0x...) as market id; use numeric Polymarket id only."""
        if not v or not str(v).strip():
            raise ValidationError("Market id cannot be empty")
        if str(v).strip().lower().startswith("0x"):
            raise ValidationError(
                "Market id cannot be a condition_id (0x...); use numeric Polymarket id"
            )
        return v

    def is_open(self) -> bool:
        """Check if market is currently open.

        Returns:
            True if market status is OPEN.
        """
        return self.status == MarketStatus.OPEN

    def is_resolved(self) -> bool:
        """Check if market is resolved.

        Returns:
            True if market status is RESOLVED.
        """
        return self.status == MarketStatus.RESOLVED

    def time_until_close(self) -> Optional[float]:
        """Calculate seconds until market closes.

        Returns:
            Seconds until end_date, or None if end_date is not set or market is resolved.
        """
        if self.end_date is None or self.is_resolved():
            return None

        delta = self.end_date - datetime.now(timezone.utc)
        return delta.total_seconds()

    model_config = ConfigDict(frozen=False)


class Outcome(BaseModel):
    """Market outcome.

    Represents a possible outcome for a market (e.g., YES, NO, or option name).
    Outcomes have prices between $0.00 and $1.00, representing probability.
    """

    id: str = Field(..., description="Polymarket outcome ID")
    market_id: str = Field(..., description="Parent market ID")
    name: str = Field(..., description="Outcome name (e.g., 'YES', 'NO', or option)")
    clob_token_id: Optional[str] = Field(None, description="CLOB token ID for trading")
    price: Decimal = Field(default=Decimal("0"), ge=0, le=1, description="Current price (0.00 to 1.00)")
    resolved_price: Optional[Decimal] = Field(None, ge=0, le=1, description="Final price after resolution (0 or 1)")
    is_winning: Optional[bool] = Field(None, description="True if this outcome won (None if not resolved)")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Creation time (UTC)")
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Last update time (UTC)")

    @field_validator("price", "resolved_price")
    @classmethod
    def validate_price_range(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        """Validate price is in valid range [0, 1].

        Args:
            v: Price value.

        Returns:
            Validated price.

        Raises:
            ValidationError: If price is outside [0, 1] range.
        """
        if v is not None and (v < Decimal("0") or v > Decimal("1")):
            raise ValidationError(f"Outcome price must be between 0 and 1, got {v}")
        return v

    def is_resolved(self) -> bool:
        """Check if outcome is resolved.

        Returns:
            True if resolved_price is set.
        """
        return self.resolved_price is not None

    def current_probability(self) -> Decimal:
        """Get current price as probability.

        Returns:
            Current price (which represents probability in prediction markets).
        """
        return self.price

    model_config = ConfigDict(frozen=False)


class OrderbookSnapshot(BaseModel):
    """Orderbook snapshot for a market outcome.

    Represents a point-in-time snapshot of the orderbook (bids and asks).
    Enhanced with depth data for microstructure analysis.
    """

    id: Optional[int] = Field(None, description="Snapshot ID (database primary key)")
    market_id: str = Field(..., description="Market ID")
    outcome_id: str = Field(..., description="Outcome ID")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Snapshot time (UTC)")
    best_bid_price: Optional[Decimal] = Field(None, ge=0, le=1, description="Best bid price")
    best_bid_size: Optional[Decimal] = Field(None, ge=0, description="Best bid size")
    best_ask_price: Optional[Decimal] = Field(None, ge=0, le=1, description="Best ask price")
    best_ask_size: Optional[Decimal] = Field(None, ge=0, description="Best ask size")
    midpoint: Optional[Decimal] = Field(None, ge=0, le=1, description="Midpoint price")
    spread: Optional[Decimal] = Field(None, ge=0, description="Spread (ask - bid)")
    bids: Optional[list[dict]] = Field(None, description="Full orderbook bids (price, size)")
    asks: Optional[list[dict]] = Field(None, description="Full orderbook asks (price, size)")
    
    # Depth metrics for microstructure analysis
    bid_depth: Optional[Decimal] = Field(None, ge=0, description="Total bid liquidity")
    ask_depth: Optional[Decimal] = Field(None, ge=0, description="Total ask liquidity")
    total_depth: Optional[Decimal] = Field(None, ge=0, description="Total liquidity (bid + ask)")
    imbalance_ratio: Optional[float] = Field(None, description="Bid/Ask depth ratio")

    def best_bid(self) -> Optional[tuple[Decimal, Decimal]]:
        """Get best bid price and size.

        Returns:
            Tuple of (price, size) or None if no bids.
        """
        if self.best_bid_price is None or self.best_bid_size is None:
            return None
        return (self.best_bid_price, self.best_bid_size)

    def best_ask(self) -> Optional[tuple[Decimal, Decimal]]:
        """Get best ask price and size.

        Returns:
            Tuple of (price, size) or None if no asks.
        """
        if self.best_ask_price is None or self.best_ask_size is None:
            return None
        return (self.best_ask_price, self.best_ask_size)

    def calculate_depth_metrics(self) -> None:
        """Calculate depth metrics from bids and asks.
        
        Updates bid_depth, ask_depth, total_depth, and imbalance_ratio.
        """
        if not self.bids or not self.asks:
            return
        
        # Calculate bid depth (sum of all bid sizes)
        bid_total = sum(Decimal(str(bid.get("size", 0))) for bid in self.bids)
        ask_total = sum(Decimal(str(ask.get("size", 0))) for ask in self.asks)
        
        self.bid_depth = bid_total
        self.ask_depth = ask_total
        self.total_depth = bid_total + ask_total
        
        # Calculate imbalance ratio (avoid division by zero)
        if ask_total > 0:
            self.imbalance_ratio = float(bid_total / ask_total)
        else:
            self.imbalance_ratio = None
    
    def calculate_spread(self) -> Optional[Decimal]:
        """Calculate spread if both bid and ask are available.

        Returns:
            Spread (ask - bid) or None if either is missing.
        """
        if self.best_bid_price is None or self.best_ask_price is None:
            return None
        return self.best_ask_price - self.best_bid_price

    def calculate_midpoint(self) -> Optional[Decimal]:
        """Calculate midpoint if both bid and ask are available.

        Returns:
            Midpoint ((bid + ask) / 2) or None if either is missing.
        """
        if self.best_bid_price is None or self.best_ask_price is None:
            return None
        return (self.best_bid_price + self.best_ask_price) / Decimal("2")

    model_config = ConfigDict(frozen=True)


class UserPosition(BaseModel):
    """User position data from Polymarket Data API.
    
    Represents a user's position in a specific market outcome with comprehensive
    P&L tracking, entry/exit data, and market context.
    """
    
    proxy_wallet: str = Field(..., description="User wallet address (0x-prefixed)")
    asset: str = Field(..., description="Token ID for this position")
    condition_id: str = Field(..., description="Market condition ID")
    size: Decimal = Field(..., ge=0, description="Current position size (tokens)")
    avg_price: Decimal = Field(..., ge=0, le=1, description="Average entry price")
    initial_value: Decimal = Field(..., ge=0, description="Initial investment value")
    current_value: Decimal = Field(..., ge=0, description="Current position value")
    cash_pnl: Decimal = Field(..., description="Cash profit/loss (can be negative)")
    percent_pnl: Decimal = Field(..., description="Percentage profit/loss")
    total_bought: Decimal = Field(..., ge=0, description="Total tokens bought")
    realized_pnl: Decimal = Field(..., description="Realized profit/loss")
    percent_realized_pnl: Decimal = Field(..., description="Percentage realized P&L")
    cur_price: Decimal = Field(..., ge=0, le=1, description="Current market price")
    redeemable: bool = Field(..., description="Whether position is redeemable")
    mergeable: bool = Field(..., description="Whether position is mergeable")
    
    # Market metadata
    title: Optional[str] = Field(None, description="Market title/question")
    slug: Optional[str] = Field(None, description="Market slug")
    icon: Optional[str] = Field(None, description="Market icon URL")
    event_slug: Optional[str] = Field(None, description="Event slug")
    outcome: Optional[str] = Field(None, description="Outcome name")
    outcome_index: Optional[int] = Field(None, description="Outcome index")
    opposite_outcome: Optional[str] = Field(None, description="Opposite outcome name")
    opposite_asset: Optional[str] = Field(None, description="Opposite asset ID")
    end_date: Optional[str] = Field(None, description="Market end date")
    negative_risk: Optional[bool] = Field(None, description="Whether negative risk position")
    
    def is_profitable(self) -> bool:
        """Check if position is currently profitable.
        
        Returns:
            True if cash P&L is positive.
        """
        return self.cash_pnl > 0
    
    def is_winning(self) -> bool:
        """Check if position is a winning position.
        
        Returns:
            True if percent P&L is positive.
        """
        return self.percent_pnl > 0
    
    def unrealized_pnl(self) -> Decimal:
        """Calculate unrealized P&L.
        
        Returns:
            Unrealized P&L (total P&L - realized P&L).
        """
        return self.cash_pnl - self.realized_pnl
    
    def roi(self) -> Decimal:
        """Calculate return on investment.
        
        Returns:
            ROI as decimal (P&L / initial value).
        """
        if self.initial_value == 0:
            return Decimal("0")
        return self.cash_pnl / self.initial_value

    model_config = ConfigDict(frozen=False)


# Rebuild Market model to resolve forward reference to Outcome (defined below Market)
Market.model_rebuild()
