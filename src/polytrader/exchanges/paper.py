"""Paper trading exchange for testing strategies without real money."""

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, UTC
from decimal import Decimal
from typing import Any
from uuid import UUID

from polytrader.core import (
    Balance,
    ExchangeError,
    InsufficientFundsError,
    Market,
    MarketNotFoundError,
    MarketStatus,
    Order,
    OrderBook,
    OrderNotFoundError,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    Quote,
    Trade,
)


class PaperExchange:
    """Paper trading exchange for testing strategies.

    Simulates order execution with configurable slippage and fees.
    """

    def __init__(
        self,
        initial_balance: Decimal = Decimal("10000"),
        fee_rate: Decimal = Decimal("0.001"),
        slippage: Decimal = Decimal("0.001"),
    ) -> None:
        """Initialize paper exchange.

        Args:
            initial_balance: Starting balance in USDC.
            fee_rate: Fee rate as decimal (0.001 = 0.1%).
            slippage: Simulated slippage as decimal.
        """
        self._name = "paper"
        self._connected = False
        self._fee_rate = fee_rate
        self._slippage = slippage

        self._balance = Balance(
            currency="USDC",
            total=initial_balance,
            available=initial_balance,
            reserved=Decimal("0"),
        )

        self._markets: dict[str, Market] = {}
        self._quotes: dict[str, Quote] = {}
        self._positions: dict[str, Position] = {}
        self._orders: dict[UUID, Order] = {}
        self._trades: list[Trade] = []
        self._quote_subscribers: list[asyncio.Queue[Quote]] = []

    @property
    def name(self) -> str:
        """Return exchange name."""
        return self._name

    @property
    def is_connected(self) -> bool:
        """Return True if connected."""
        return self._connected

    async def connect(self) -> None:
        """Connect to exchange (no-op for paper trading)."""
        self._connected = True

    async def disconnect(self) -> None:
        """Disconnect from exchange."""
        self._connected = False

    def add_market(self, market: Market, initial_quote: Quote | None = None) -> None:
        """Add a market for paper trading.

        Args:
            market: Market to add.
            initial_quote: Initial quote for the market.
        """
        self._markets[market.id] = market
        if initial_quote:
            self._quotes[market.id] = initial_quote
        else:
            self._quotes[market.id] = Quote(
                market_id=market.id,
                bid=Decimal("0.50"),
                ask=Decimal("0.51"),
                last=Decimal("0.505"),
            )

    def set_quote(self, market_id: str, quote: Quote) -> None:
        """Update quote for a market."""
        self._quotes[market_id] = quote
        for queue in self._quote_subscribers:
            try:
                queue.put_nowait(quote)
            except asyncio.QueueFull:
                pass

    async def get_markets(self) -> list[Market]:
        """Get all available markets."""
        return list(self._markets.values())

    async def get_market(self, market_id: str) -> Market:
        """Get a specific market by ID."""
        if market_id not in self._markets:
            raise MarketNotFoundError(f"Market {market_id} not found")
        return self._markets[market_id]

    async def get_quote(self, market_id: str) -> Quote:
        """Get current quote for a market."""
        if market_id not in self._quotes:
            raise MarketNotFoundError(f"Market {market_id} not found")
        return self._quotes[market_id]

    async def get_orderbook(self, market_id: str, depth: int = 10) -> OrderBook:
        """Get order book for a market."""
        quote = await self.get_quote(market_id)
        bids: list[tuple[Decimal, Decimal]] = []
        asks: list[tuple[Decimal, Decimal]] = []

        if quote.bid:
            for i in range(depth):
                price = quote.bid - (Decimal(str(i)) * Decimal("0.01"))
                if price > 0:
                    bids.append((price, Decimal("100")))

        if quote.ask:
            for i in range(depth):
                price = quote.ask + (Decimal(str(i)) * Decimal("0.01"))
                if price < 1:
                    asks.append((price, Decimal("100")))

        return OrderBook(market_id=market_id, bids=bids, asks=asks)

    async def subscribe_quotes(self, market_ids: list[str]) -> AsyncIterator[Quote]:
        """Subscribe to quote updates."""
        queue: asyncio.Queue[Quote] = asyncio.Queue(maxsize=1000)
        self._quote_subscribers.append(queue)
        try:
            while True:
                quote = await queue.get()
                if quote.market_id in market_ids:
                    yield quote
        finally:
            self._quote_subscribers.remove(queue)

    async def get_balance(self) -> Balance:
        """Get account balance."""
        return self._balance

    async def get_positions(self) -> list[Position]:
        """Get all open positions."""
        return [p for p in self._positions.values() if not p.is_flat]

    async def get_position(self, market_id: str) -> Position:
        """Get position for a specific market."""
        if market_id not in self._positions:
            return Position(market_id=market_id, exchange=self._name)
        return self._positions[market_id]

    async def place_order(
        self,
        market_id: str,
        side: OrderSide,
        size: Decimal,
        order_type: OrderType = OrderType.MARKET,
        price: Decimal | None = None,
        client_order_id: str | None = None,
    ) -> Order:
        """Place a new order with immediate fill simulation."""
        if market_id not in self._markets:
            raise MarketNotFoundError(f"Market {market_id} not found")

        market = self._markets[market_id]
        if market.status != MarketStatus.OPEN:
            raise ExchangeError(f"Market {market_id} is not open for trading")

        quote = self._quotes[market_id]

        # Create order
        order = Order(
            market_id=market_id,
            exchange=self._name,
            side=side,
            order_type=order_type,
            size=size,
            price=price,
            client_order_id=client_order_id,
            status=OrderStatus.PENDING,
        )

        # Calculate fill price with slippage
        if side == OrderSide.BUY:
            base_price = quote.ask if quote.ask else Decimal("0.51")
            fill_price = base_price * (1 + self._slippage)
        else:
            base_price = quote.bid if quote.bid else Decimal("0.50")
            fill_price = base_price * (1 - self._slippage)

        # For limit orders, use limit price if better
        if order_type == OrderType.LIMIT and price is not None:
            if side == OrderSide.BUY and price < fill_price:
                fill_price = price
            elif side == OrderSide.SELL and price > fill_price:
                fill_price = price

        # Calculate order value and fee
        order_value = size * fill_price
        fee = order_value * self._fee_rate
        total_cost = order_value + fee if side == OrderSide.BUY else fee

        # Check sufficient balance
        if total_cost > self._balance.available:
            raise InsufficientFundsError(
                f"Insufficient funds: need {total_cost}, have {self._balance.available}"
            )

        # Execute fill
        self._orders[order.id] = order
        order = order.with_fill(size, fill_price)
        order = order.with_status(OrderStatus.FILLED)
        self._orders[order.id] = order

        # Create trade
        trade = Trade(
            order_id=order.id,
            market_id=market_id,
            exchange=self._name,
            side=side,
            size=size,
            price=fill_price,
            fee=fee,
        )
        self._trades.append(trade)

        # Update position
        if market_id not in self._positions:
            self._positions[market_id] = Position(market_id=market_id, exchange=self._name)
        self._positions[market_id] = self._positions[market_id].with_trade(trade)

        # Update balance
        # Balance tracks cash only; positions track asset holdings separately
        if side == OrderSide.BUY:
            # Buying: spend cash (order_value + fee)
            new_available = self._balance.available - order_value - fee
            new_total = self._balance.total - order_value - fee
        else:
            # Selling: receive cash (order_value - fee)
            new_available = self._balance.available + order_value - fee
            new_total = self._balance.total + order_value - fee

        self._balance = Balance(
            currency=self._balance.currency,
            total=new_total,
            available=new_available,
            reserved=Decimal("0"),
        )

        return order

    async def cancel_order(self, order_id: str) -> Order:
        """Cancel an existing order."""
        uuid_id = UUID(order_id)
        if uuid_id not in self._orders:
            raise OrderNotFoundError(f"Order {order_id} not found")

        order = self._orders[uuid_id]
        if order.status.is_terminal:
            raise ExchangeError(f"Cannot cancel order in {order.status} status")

        order = order.with_status(OrderStatus.CANCELLED)
        self._orders[uuid_id] = order
        return order

    async def get_order(self, order_id: str) -> Order:
        """Get order by ID."""
        uuid_id = UUID(order_id)
        if uuid_id not in self._orders:
            raise OrderNotFoundError(f"Order {order_id} not found")
        return self._orders[uuid_id]

    async def get_open_orders(self, market_id: str | None = None) -> list[Order]:
        """Get all open orders."""
        orders = [o for o in self._orders.values() if o.status.is_active]
        if market_id:
            orders = [o for o in orders if o.market_id == market_id]
        return orders

    async def get_trades(
        self, market_id: str | None = None, limit: int = 100
    ) -> list[Trade]:
        """Get recent trades."""
        trades = self._trades
        if market_id:
            trades = [t for t in trades if t.market_id == market_id]
        return sorted(trades, key=lambda t: t.timestamp, reverse=True)[:limit]

    def reset(self, initial_balance: Decimal | None = None) -> None:
        """Reset exchange state.

        Args:
            initial_balance: New initial balance, or keep current if None.
        """
        if initial_balance is not None:
            self._balance = Balance(
                currency="USDC",
                total=initial_balance,
                available=initial_balance,
                reserved=Decimal("0"),
            )
        self._positions.clear()
        self._orders.clear()
        self._trades.clear()
