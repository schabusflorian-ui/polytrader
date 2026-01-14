"""Exchange protocol definition."""

from abc import abstractmethod
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Protocol, runtime_checkable

from polytrader.core import (
    Balance,
    Market,
    Order,
    OrderBook,
    OrderSide,
    OrderType,
    Position,
    Quote,
    Trade,
)


@runtime_checkable
class Exchange(Protocol):
    """Protocol for exchange adapters.

    All exchange implementations must implement this protocol to ensure
    consistent behavior across different prediction markets.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Return exchange name."""
        ...

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        """Return True if connected to exchange."""
        ...

    # Connection management
    @abstractmethod
    async def connect(self) -> None:
        """Connect to the exchange."""
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        """Disconnect from the exchange."""
        ...

    # Market data
    @abstractmethod
    async def get_markets(self) -> list[Market]:
        """Get all available markets."""
        ...

    @abstractmethod
    async def get_market(self, market_id: str) -> Market:
        """Get a specific market by ID."""
        ...

    @abstractmethod
    async def get_quote(self, market_id: str) -> Quote:
        """Get current quote for a market."""
        ...

    @abstractmethod
    async def get_orderbook(self, market_id: str, depth: int = 10) -> OrderBook:
        """Get order book for a market."""
        ...

    @abstractmethod
    async def subscribe_quotes(self, market_ids: list[str]) -> AsyncIterator[Quote]:
        """Subscribe to quote updates for markets."""
        ...

    # Account data
    @abstractmethod
    async def get_balance(self) -> Balance:
        """Get account balance."""
        ...

    @abstractmethod
    async def get_positions(self) -> list[Position]:
        """Get all open positions."""
        ...

    @abstractmethod
    async def get_position(self, market_id: str) -> Position:
        """Get position for a specific market."""
        ...

    # Order management
    @abstractmethod
    async def place_order(
        self,
        market_id: str,
        side: OrderSide,
        size: Decimal,
        order_type: OrderType = OrderType.MARKET,
        price: Decimal | None = None,
        client_order_id: str | None = None,
    ) -> Order:
        """Place a new order."""
        ...

    @abstractmethod
    async def cancel_order(self, order_id: str) -> Order:
        """Cancel an existing order."""
        ...

    @abstractmethod
    async def get_order(self, order_id: str) -> Order:
        """Get order by ID."""
        ...

    @abstractmethod
    async def get_open_orders(self, market_id: str | None = None) -> list[Order]:
        """Get all open orders, optionally filtered by market."""
        ...

    @abstractmethod
    async def get_trades(
        self, market_id: str | None = None, limit: int = 100
    ) -> list[Trade]:
        """Get recent trades, optionally filtered by market."""
        ...


class ExchangeEvents(Protocol):
    """Protocol for exchange event callbacks."""

    async def on_quote(self, quote: Quote) -> None:
        """Called when a quote update is received."""
        ...

    async def on_trade(self, trade: Trade) -> None:
        """Called when a trade is executed."""
        ...

    async def on_order_update(self, order: Order) -> None:
        """Called when an order status changes."""
        ...

    async def on_position_update(self, position: Position) -> None:
        """Called when a position changes."""
        ...

    async def on_balance_update(self, balance: Balance) -> None:
        """Called when balance changes."""
        ...

    async def on_disconnect(self) -> None:
        """Called when disconnected from exchange."""
        ...
