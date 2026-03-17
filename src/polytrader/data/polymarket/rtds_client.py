"""
Real-Time Data Stream (RTDS) Client for ultra-low latency market data.

Polymarket's RTDS provides significantly lower latency than standard WebSocket,
critical for market makers competing on speed.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Optional

import websockets
from websockets.client import WebSocketClientProtocol

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import OrderbookSnapshot

logger = get_logger(__name__)


class RTDSClient:
    """Real-Time Data Stream client for ultra-low latency market data.
    
    RTDS provides:
    - Ultra-low latency (< 10ms vs 50-100ms for standard WebSocket)
    - Direct crypto price feeds
    - Real-time orderbook updates
    - Trade execution streams
    
    Use for latency-critical market making strategies.
    """

    # RTDS endpoints
    CRYPTO_PRICES_ENDPOINT = "wss://rtds.polymarket.com/crypto-prices"
    ORDERBOOK_ENDPOINT = "wss://rtds.polymarket.com/orderbook"
    TRADES_ENDPOINT = "wss://rtds.polymarket.com/trades"

    def __init__(
        self,
        endpoint: str = "wss://rtds.polymarket.com",
        reconnect_delay: float = 1.0,
        max_reconnect_attempts: int = 10,
    ):
        """Initialize RTDS client.

        Args:
            endpoint: RTDS WebSocket endpoint.
            reconnect_delay: Delay between reconnection attempts (seconds).
            max_reconnect_attempts: Maximum number of reconnection attempts.
        """
        self.endpoint = endpoint
        self.reconnect_delay = reconnect_delay
        self.max_reconnect_attempts = max_reconnect_attempts

        # Connection state
        self.connection: Optional[WebSocketClientProtocol] = None
        self.connected = False
        self.reconnect_count = 0

        # Subscriptions
        self.crypto_subscriptions: set[str] = set()
        self.orderbook_subscriptions: set[str] = set()
        self.trade_subscriptions: set[str] = set()

        # Callbacks
        self.crypto_handlers: list[Callable[[dict], None]] = []
        self.orderbook_handlers: list[Callable[[OrderbookSnapshot], None]] = []
        self.trade_handlers: list[Callable[[dict], None]] = []

        # Performance tracking
        self.last_message_time: Optional[datetime] = None
        self.message_count = 0
        self.latency_samples: list[float] = []

    async def connect(self) -> bool:
        """Connect to RTDS endpoint.

        Returns:
            True if connected successfully.
        """
        try:
            logger.info("rtds_connecting", endpoint=self.endpoint)

            self.connection = await websockets.connect(
                self.endpoint,
                ping_interval=20,
                ping_timeout=10,
                close_timeout=5,
            )

            self.connected = True
            self.reconnect_count = 0

            logger.info("rtds_connected", endpoint=self.endpoint)
            return True

        except Exception as e:
            logger.error("rtds_connection_failed", error=str(e), exc_info=True)
            self.connected = False
            return False

    async def disconnect(self) -> None:
        """Disconnect from RTDS."""
        if self.connection:
            await self.connection.close()
            self.connection = None
            self.connected = False
            logger.info("rtds_disconnected")

    async def reconnect(self) -> bool:
        """Attempt to reconnect to RTDS.

        Returns:
            True if reconnected successfully.
        """
        if self.reconnect_count >= self.max_reconnect_attempts:
            logger.error(
                "rtds_max_reconnects_exceeded",
                count=self.reconnect_count,
            )
            return False

        self.reconnect_count += 1
        logger.info("rtds_reconnecting", attempt=self.reconnect_count)

        await asyncio.sleep(self.reconnect_delay)
        return await self.connect()

    async def subscribe_crypto_prices(self, symbols: list[str]) -> None:
        """Subscribe to real-time crypto price updates.

        Args:
            symbols: List of crypto symbols to subscribe to (e.g., ["BTC", "ETH"]).
        """
        if not self.connected or not self.connection:
            logger.warning("rtds_not_connected_for_subscribe")
            return

        subscribe_msg = {
            "type": "subscribe",
            "channel": "crypto-prices",
            "symbols": symbols,
        }

        await self.connection.send(json.dumps(subscribe_msg))

        for symbol in symbols:
            self.crypto_subscriptions.add(symbol)

        logger.info("rtds_crypto_subscribed", symbols=symbols)

    async def subscribe_orderbook(self, market_ids: list[str]) -> None:
        """Subscribe to real-time orderbook updates.

        Args:
            market_ids: List of market IDs to subscribe to.
        """
        if not self.connected or not self.connection:
            logger.warning("rtds_not_connected_for_subscribe")
            return

        subscribe_msg = {
            "type": "subscribe",
            "channel": "orderbook",
            "markets": market_ids,
        }

        await self.connection.send(json.dumps(subscribe_msg))

        for market_id in market_ids:
            self.orderbook_subscriptions.add(market_id)

        logger.info("rtds_orderbook_subscribed", markets=len(market_ids))

    async def subscribe_trades(self, market_ids: list[str]) -> None:
        """Subscribe to real-time trade execution updates.

        Args:
            market_ids: List of market IDs to subscribe to.
        """
        if not self.connected or not self.connection:
            logger.warning("rtds_not_connected_for_subscribe")
            return

        subscribe_msg = {
            "type": "subscribe",
            "channel": "trades",
            "markets": market_ids,
        }

        await self.connection.send(json.dumps(subscribe_msg))

        for market_id in market_ids:
            self.trade_subscriptions.add(market_id)

        logger.info("rtds_trades_subscribed", markets=len(market_ids))

    def register_crypto_handler(self, handler: Callable[[dict], None]) -> None:
        """Register callback for crypto price updates.

        Args:
            handler: Callback function that receives price data.
        """
        self.crypto_handlers.append(handler)

    def register_orderbook_handler(
        self, handler: Callable[[OrderbookSnapshot], None]
    ) -> None:
        """Register callback for orderbook updates.

        Args:
            handler: Callback function that receives orderbook snapshot.
        """
        self.orderbook_handlers.append(handler)

    def register_trade_handler(self, handler: Callable[[dict], None]) -> None:
        """Register callback for trade updates.

        Args:
            handler: Callback function that receives trade data.
        """
        self.trade_handlers.append(handler)

    async def listen(self) -> None:
        """Listen for messages from RTDS.

        Continuously processes incoming messages and dispatches to handlers.
        Automatically reconnects on connection loss.
        """
        while True:
            try:
                if not self.connected or not self.connection:
                    if not await self.reconnect():
                        break
                    continue

                # Receive message
                message = await self.connection.recv()
                receive_time = datetime.now(timezone.utc)

                # Parse message
                data = json.loads(message)

                # Update stats
                self.message_count += 1
                self.last_message_time = receive_time

                # Calculate latency if timestamp included
                if "timestamp" in data:
                    message_time = datetime.fromisoformat(data["timestamp"].replace("Z", "+00:00"))
                    latency_ms = (receive_time - message_time).total_seconds() * 1000
                    self.latency_samples.append(latency_ms)

                    # Keep only last 100 samples
                    if len(self.latency_samples) > 100:
                        self.latency_samples.pop(0)

                # Route to appropriate handler
                channel = data.get("channel")

                if channel == "crypto-prices":
                    await self._handle_crypto_price(data)
                elif channel == "orderbook":
                    await self._handle_orderbook(data)
                elif channel == "trades":
                    await self._handle_trade(data)
                elif data.get("type") == "pong":
                    # Heartbeat response
                    pass
                else:
                    logger.debug("rtds_unknown_message", channel=channel, type=data.get("type"))

            except websockets.exceptions.ConnectionClosed:
                logger.warning("rtds_connection_closed")
                self.connected = False

                if not await self.reconnect():
                    break

            except Exception as e:
                logger.error("rtds_listen_error", error=str(e), exc_info=True)
                await asyncio.sleep(1)

    async def _handle_crypto_price(self, data: dict) -> None:
        """Handle crypto price update.

        Args:
            data: Price update data.
        """
        for handler in self.crypto_handlers:
            try:
                handler(data)
            except Exception as e:
                logger.error("rtds_crypto_handler_error", error=str(e))

    async def _handle_orderbook(self, data: dict) -> None:
        """Handle orderbook update.

        Args:
            data: Orderbook update data.
        """
        try:
            # Parse orderbook snapshot
            snapshot = self._parse_orderbook(data)

            if snapshot:
                for handler in self.orderbook_handlers:
                    try:
                        handler(snapshot)
                    except Exception as e:
                        logger.error("rtds_orderbook_handler_error", error=str(e))

        except Exception as e:
            logger.error("rtds_orderbook_parse_error", error=str(e))

    async def _handle_trade(self, data: dict) -> None:
        """Handle trade update.

        Args:
            data: Trade update data.
        """
        for handler in self.trade_handlers:
            try:
                handler(data)
            except Exception as e:
                logger.error("rtds_trade_handler_error", error=str(e))

    def _parse_orderbook(self, data: dict) -> Optional[OrderbookSnapshot]:
        """Parse RTDS orderbook data into OrderbookSnapshot.

        Args:
            data: Raw orderbook data from RTDS.

        Returns:
            OrderbookSnapshot or None if parse fails.
        """
        try:
            market_id = data.get("market_id")
            outcome_id = data.get("outcome_id")

            if not market_id or not outcome_id:
                return None

            # Parse bids and asks
            bids = []
            for bid in data.get("bids", []):
                price = Decimal(str(bid["price"]))
                size = Decimal(str(bid["size"]))
                bids.append({"price": price, "size": size})

            asks = []
            for ask in data.get("asks", []):
                price = Decimal(str(ask["price"]))
                size = Decimal(str(ask["size"]))
                asks.append({"price": price, "size": size})

            # Sort: bids descending (best first), asks ascending (best first)
            bids.sort(key=lambda x: x["price"], reverse=True)
            asks.sort(key=lambda x: x["price"])

            # Calculate best bid/ask
            best_bid_price = bids[0]["price"] if bids else None
            best_bid_size = bids[0]["size"] if bids else None
            best_ask_price = asks[0]["price"] if asks else None
            best_ask_size = asks[0]["size"] if asks else None

            # Calculate midpoint and spread
            midpoint = None
            spread = None
            if best_bid_price and best_ask_price:
                midpoint = (best_bid_price + best_ask_price) / 2
                spread = best_ask_price - best_bid_price

            return OrderbookSnapshot(
                id=f"rtds_{market_id}_{outcome_id}_{int(datetime.now(timezone.utc).timestamp())}",
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=datetime.now(timezone.utc),
                best_bid_price=best_bid_price,
                best_bid_size=best_bid_size,
                best_ask_price=best_ask_price,
                best_ask_size=best_ask_size,
                midpoint=midpoint,
                spread=spread,
                bids=bids,
                asks=asks,
            )

        except Exception as e:
            logger.error("orderbook_parse_error", error=str(e))
            return None

    def get_avg_latency_ms(self) -> float:
        """Get average message latency in milliseconds.

        Returns:
            Average latency or 0 if no samples.
        """
        if not self.latency_samples:
            return 0.0
        return sum(self.latency_samples) / len(self.latency_samples)

    def get_stats(self) -> dict[str, Any]:
        """Get RTDS client statistics.

        Returns:
            Dictionary with connection stats.
        """
        return {
            "connected": self.connected,
            "reconnect_count": self.reconnect_count,
            "message_count": self.message_count,
            "avg_latency_ms": self.get_avg_latency_ms(),
            "last_message": self.last_message_time.isoformat() if self.last_message_time else None,
            "subscriptions": {
                "crypto": len(self.crypto_subscriptions),
                "orderbook": len(self.orderbook_subscriptions),
                "trades": len(self.trade_subscriptions),
            },
        }
