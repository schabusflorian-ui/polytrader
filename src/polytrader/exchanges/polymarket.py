"""Polymarket exchange adapter."""

import asyncio
import hashlib
import hmac
import time
from collections.abc import AsyncIterator
from datetime import datetime, UTC
from decimal import Decimal
from typing import Any
from uuid import uuid4

import httpx
import structlog
import websockets

from polytrader.core import (
    Balance,
    ExchangeError,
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


log = structlog.get_logger()


class PolymarketExchange:
    """Polymarket exchange adapter.

    Implements the Exchange protocol for Polymarket's CLOB API.
    """

    BASE_URL = "https://clob.polymarket.com"
    WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"

    def __init__(
        self,
        api_key: str | None = None,
        api_secret: str | None = None,
        passphrase: str | None = None,
    ) -> None:
        """Initialize Polymarket exchange adapter.

        Args:
            api_key: Polymarket API key.
            api_secret: Polymarket API secret.
            passphrase: Polymarket API passphrase.
        """
        self._name = "polymarket"
        self._api_key = api_key
        self._api_secret = api_secret
        self._passphrase = passphrase
        self._connected = False
        self._client: httpx.AsyncClient | None = None
        self._ws: Any = None
        self._markets_cache: dict[str, Market] = {}
        self._positions_cache: dict[str, Position] = {}

    @property
    def name(self) -> str:
        """Return exchange name."""
        return self._name

    @property
    def is_connected(self) -> bool:
        """Return True if connected."""
        return self._connected

    def _get_headers(self, method: str, path: str, body: str = "") -> dict[str, str]:
        """Generate authenticated headers for API requests."""
        if not all([self._api_key, self._api_secret, self._passphrase]):
            return {}

        timestamp = str(int(time.time() * 1000))
        message = f"{timestamp}{method}{path}{body}"
        signature = hmac.new(
            self._api_secret.encode() if self._api_secret else b"",
            message.encode(),
            hashlib.sha256,
        ).hexdigest()

        return {
            "POLY_API_KEY": self._api_key or "",
            "POLY_SIGNATURE": signature,
            "POLY_TIMESTAMP": timestamp,
            "POLY_PASSPHRASE": self._passphrase or "",
        }

    async def connect(self) -> None:
        """Connect to Polymarket API."""
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            timeout=30.0,
        )
        self._connected = True
        log.info("Connected to Polymarket")

    async def disconnect(self) -> None:
        """Disconnect from Polymarket API."""
        if self._client:
            await self._client.aclose()
            self._client = None
        if self._ws:
            await self._ws.close()
            self._ws = None
        self._connected = False
        log.info("Disconnected from Polymarket")

    async def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        """Make authenticated API request."""
        if not self._client:
            raise ExchangeError("Not connected to Polymarket")

        body = ""
        if json:
            import json as json_lib
            body = json_lib.dumps(json)

        headers = self._get_headers(method, path, body)

        try:
            response = await self._client.request(
                method,
                path,
                params=params,
                json=json,
                headers=headers,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            log.error("API request failed", status=e.response.status_code, path=path)
            raise ExchangeError(f"API request failed: {e.response.status_code}") from e

    async def get_markets(self) -> list[Market]:
        """Get all available markets."""
        data = await self._request("GET", "/markets")

        markets = []
        for item in data:
            market = self._parse_market(item)
            self._markets_cache[market.id] = market
            markets.append(market)

        return markets

    async def get_market(self, market_id: str) -> Market:
        """Get a specific market by ID."""
        if market_id in self._markets_cache:
            return self._markets_cache[market_id]

        data = await self._request("GET", f"/markets/{market_id}")
        market = self._parse_market(data)
        self._markets_cache[market_id] = market
        return market

    def _parse_market(self, data: dict[str, Any]) -> Market:
        """Parse market data from API response."""
        status = MarketStatus.OPEN
        if data.get("closed", False):
            status = MarketStatus.CLOSED
        elif data.get("resolved", False):
            status = MarketStatus.RESOLVED

        end_date = None
        if data.get("end_date_iso"):
            end_date = datetime.fromisoformat(data["end_date_iso"].replace("Z", "+00:00"))

        return Market(
            id=data["condition_id"],
            exchange=self._name,
            question=data.get("question", ""),
            description=data.get("description", ""),
            status=status,
            end_date=end_date,
            metadata={
                "token_id": data.get("token_id"),
                "slug": data.get("slug"),
                "category": data.get("category"),
            },
        )

    async def get_quote(self, market_id: str) -> Quote:
        """Get current quote for a market."""
        data = await self._request("GET", f"/book", params={"token_id": market_id})

        best_bid = None
        best_ask = None

        if data.get("bids"):
            best_bid = Decimal(str(data["bids"][0]["price"]))
        if data.get("asks"):
            best_ask = Decimal(str(data["asks"][0]["price"]))

        return Quote(
            market_id=market_id,
            bid=best_bid,
            ask=best_ask,
            last=None,  # Last trade price not in book endpoint
        )

    async def get_orderbook(self, market_id: str, depth: int = 10) -> OrderBook:
        """Get order book for a market."""
        data = await self._request("GET", f"/book", params={"token_id": market_id})

        bids = [
            (Decimal(str(b["price"])), Decimal(str(b["size"])))
            for b in data.get("bids", [])[:depth]
        ]
        asks = [
            (Decimal(str(a["price"])), Decimal(str(a["size"])))
            for a in data.get("asks", [])[:depth]
        ]

        return OrderBook(market_id=market_id, bids=bids, asks=asks)

    async def subscribe_quotes(self, market_ids: list[str]) -> AsyncIterator[Quote]:
        """Subscribe to quote updates via WebSocket."""
        import json

        async with websockets.connect(self.WS_URL) as ws:
            self._ws = ws

            # Subscribe to markets
            subscribe_msg = {
                "type": "subscribe",
                "channel": "market",
                "markets": market_ids,
            }
            await ws.send(json.dumps(subscribe_msg))

            async for message in ws:
                try:
                    data = json.loads(message)
                    if data.get("type") == "price_change":
                        quote = Quote(
                            market_id=data["market"],
                            bid=Decimal(str(data.get("bid"))) if data.get("bid") else None,
                            ask=Decimal(str(data.get("ask"))) if data.get("ask") else None,
                            last=Decimal(str(data.get("last"))) if data.get("last") else None,
                        )
                        yield quote
                except Exception as e:
                    log.warning("Failed to parse WebSocket message", error=str(e))

    async def get_balance(self) -> Balance:
        """Get account balance."""
        data = await self._request("GET", "/balance")

        return Balance(
            currency="USDC",
            total=Decimal(str(data.get("total", 0))),
            available=Decimal(str(data.get("available", 0))),
            reserved=Decimal(str(data.get("reserved", 0))),
        )

    async def get_positions(self) -> list[Position]:
        """Get all open positions."""
        data = await self._request("GET", "/positions")

        positions = []
        for item in data:
            position = self._parse_position(item)
            self._positions_cache[position.market_id] = position
            if not position.is_flat:
                positions.append(position)

        return positions

    async def get_position(self, market_id: str) -> Position:
        """Get position for a specific market."""
        try:
            data = await self._request("GET", f"/positions/{market_id}")
            position = self._parse_position(data)
            self._positions_cache[market_id] = position
            return position
        except ExchangeError:
            return Position(market_id=market_id, exchange=self._name)

    def _parse_position(self, data: dict[str, Any]) -> Position:
        """Parse position data from API response."""
        return Position(
            market_id=data["asset_id"],
            exchange=self._name,
            size=Decimal(str(data.get("size", 0))),
            average_entry_price=Decimal(str(data["avg_price"])) if data.get("avg_price") else None,
            realized_pnl=Decimal(str(data.get("realized_pnl", 0))),
        )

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
        order_data = {
            "token_id": market_id,
            "side": "BUY" if side == OrderSide.BUY else "SELL",
            "size": str(size),
            "type": "GTC" if order_type == OrderType.LIMIT else "FOK",
        }

        if price is not None:
            order_data["price"] = str(price)

        data = await self._request("POST", "/order", json=order_data)

        status = OrderStatus.PENDING
        if data.get("status") == "FILLED":
            status = OrderStatus.FILLED
        elif data.get("status") == "OPEN":
            status = OrderStatus.OPEN
        elif data.get("status") == "CANCELLED":
            status = OrderStatus.CANCELLED

        return Order(
            id=uuid4(),
            market_id=market_id,
            exchange=self._name,
            side=side,
            order_type=order_type,
            size=size,
            price=price,
            status=status,
            filled_size=Decimal(str(data.get("filled_size", 0))),
            average_fill_price=Decimal(str(data["avg_price"])) if data.get("avg_price") else None,
            exchange_order_id=data.get("id"),
            client_order_id=client_order_id,
        )

    async def cancel_order(self, order_id: str) -> Order:
        """Cancel an existing order."""
        data = await self._request("DELETE", f"/order/{order_id}")

        return Order(
            id=uuid4(),
            market_id=data.get("token_id", ""),
            exchange=self._name,
            side=OrderSide.BUY if data.get("side") == "BUY" else OrderSide.SELL,
            order_type=OrderType.LIMIT,
            size=Decimal(str(data.get("size", 0))),
            price=Decimal(str(data["price"])) if data.get("price") else None,
            status=OrderStatus.CANCELLED,
            exchange_order_id=order_id,
        )

    async def get_order(self, order_id: str) -> Order:
        """Get order by ID."""
        data = await self._request("GET", f"/order/{order_id}")

        if not data:
            raise OrderNotFoundError(f"Order {order_id} not found")

        status = OrderStatus.PENDING
        if data.get("status") == "FILLED":
            status = OrderStatus.FILLED
        elif data.get("status") == "OPEN":
            status = OrderStatus.OPEN
        elif data.get("status") == "CANCELLED":
            status = OrderStatus.CANCELLED

        return Order(
            id=uuid4(),
            market_id=data.get("token_id", ""),
            exchange=self._name,
            side=OrderSide.BUY if data.get("side") == "BUY" else OrderSide.SELL,
            order_type=OrderType.LIMIT if data.get("type") == "GTC" else OrderType.MARKET,
            size=Decimal(str(data.get("original_size", 0))),
            price=Decimal(str(data["price"])) if data.get("price") else None,
            status=status,
            filled_size=Decimal(str(data.get("size_matched", 0))),
            exchange_order_id=order_id,
        )

    async def get_open_orders(self, market_id: str | None = None) -> list[Order]:
        """Get all open orders."""
        params = {}
        if market_id:
            params["token_id"] = market_id

        data = await self._request("GET", "/orders", params=params)

        orders = []
        for item in data:
            if item.get("status") not in ["FILLED", "CANCELLED"]:
                order = Order(
                    id=uuid4(),
                    market_id=item.get("token_id", ""),
                    exchange=self._name,
                    side=OrderSide.BUY if item.get("side") == "BUY" else OrderSide.SELL,
                    order_type=OrderType.LIMIT,
                    size=Decimal(str(item.get("original_size", 0))),
                    price=Decimal(str(item["price"])) if item.get("price") else None,
                    status=OrderStatus.OPEN,
                    filled_size=Decimal(str(item.get("size_matched", 0))),
                    exchange_order_id=item.get("id"),
                )
                orders.append(order)

        return orders

    async def get_trades(
        self, market_id: str | None = None, limit: int = 100
    ) -> list[Trade]:
        """Get recent trades."""
        params = {"limit": limit}
        if market_id:
            params["token_id"] = market_id

        data = await self._request("GET", "/trades", params=params)

        trades = []
        for item in data:
            trade = Trade(
                id=uuid4(),
                order_id=uuid4(),  # Order ID not available in trades endpoint
                market_id=item.get("token_id", ""),
                exchange=self._name,
                side=OrderSide.BUY if item.get("side") == "BUY" else OrderSide.SELL,
                size=Decimal(str(item.get("size", 0))),
                price=Decimal(str(item.get("price", 0))),
                fee=Decimal(str(item.get("fee", 0))),
                timestamp=datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00"))
                if item.get("timestamp")
                else datetime.now(UTC),
                exchange_trade_id=item.get("id"),
            )
            trades.append(trade)

        return trades
