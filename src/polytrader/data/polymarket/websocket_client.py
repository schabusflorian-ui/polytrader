"""
WebSocket client for Polymarket real-time updates.

Provides real-time subscriptions for price updates, orderbook changes, and order status.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Callable, Optional

import websockets
from websockets.client import WebSocketClientProtocol

from polytrader.core.circuit_breaker import get_circuit_breaker, CircuitBreakerConfig, CircuitBreakerOpenError
from polytrader.core.config import get_settings
from polytrader.core.exceptions import BrokerConnectionError
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class WebSocketClient:
    """Client for Polymarket WebSocket subscriptions."""

    BASE_URL = "wss://ws-subscriptions-clob.polymarket.com"

    def __init__(self, base_url: Optional[str] = None) -> None:
        """Initialize WebSocket client.

        Args:
            base_url: Override base URL (defaults to production).
        """
        self.base_url = base_url or self.BASE_URL
        self.settings = get_settings()
        self.websocket: Optional[WebSocketClientProtocol] = None
        self.subscriptions: dict[str, Callable] = {}
        self.subscription_messages: list[dict[str, Any]] = []  # Store subscription messages for reconnection
        self.order_update_handler: Optional[Callable] = None  # Generic handler for all order updates
        self.orderbook_update_handler: Optional[Callable] = None  # Handler for orderbook updates
        self.trade_update_handler: Optional[Callable] = None  # Handler for trade execution events
        self.running = False
        self.reconnect_attempts = 0
        self.max_reconnect_attempts = 10
        self.reconnect_delay = 1.0  # Initial delay in seconds
        
        # Initialize circuit breaker for WebSocket
        self.circuit_breaker = get_circuit_breaker(
            "websocket",
            config=CircuitBreakerConfig(
                failure_threshold=3,
                timeout_seconds=30,
                expected_exception=BrokerConnectionError,
            ),
        )

    async def connect(self, channel: str = "market") -> None:
        """Connect to WebSocket server.

        Args:
            channel: WebSocket channel type - "market" or "user" (default: "market").

        Raises:
            BrokerConnectionError: If connection fails.
            CircuitBreakerOpenError: If circuit breaker is open.
        """
        # Market channel uses /ws/market, user channel uses /ws/user
        url = f"{self.base_url}/ws/{channel}"
        
        # Check circuit breaker state before attempting connection
        state = self.circuit_breaker.get_state()
        if state.state.value == "open":
            # Check if we should attempt recovery
            if not self.circuit_breaker._should_attempt_recovery():
                logger.warning(
                    "websocket_circuit_breaker_open",
                    message="WebSocket circuit breaker is open, consider using polling fallback",
                )
                raise CircuitBreakerOpenError("WebSocket circuit breaker is open")
        
        # Attempt connection
        try:
            self.websocket = await websockets.connect(url)
            self.running = True
            self.reconnect_attempts = 0
            # Record success
            self.circuit_breaker._on_success()
            logger.info("websocket_connected", url=url, channel=channel)
        except Exception as e:
            # Record failure
            self.circuit_breaker._on_failure()
            logger.error("websocket_connection_failed", url=url, channel=channel, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to WebSocket: {e}") from e

    def is_circuit_open(self) -> bool:
        """Check if WebSocket circuit breaker is open.
        
        Returns:
            True if circuit breaker is open and not ready for recovery.
        """
        state = self.circuit_breaker.get_state()
        if state.state.value == "open":
            return not self.circuit_breaker._should_attempt_recovery()
        return False

    async def subscribe_price(
        self,
        market_id: str,
        outcome_id: str,
        callback: Callable[[dict[str, Any]], None],
    ) -> None:
        """Subscribe to price updates for a market outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).
            callback: Callback function to handle price updates.
        """
        if not self.websocket or not self.running:
            raise BrokerConnectionError("WebSocket not connected")

        subscription_id = f"price:{market_id}:{outcome_id}"
        # WebSocket uses "market" channel with assets_ids array
        message = {
            "type": "market",
            "assets_ids": [outcome_id],  # Use clobTokenId (outcome_id) in assets_ids
        }

        await self.websocket.send(json.dumps(message))
        self.subscriptions[subscription_id] = callback
        # Store subscription message for reconnection
        self.subscription_messages.append({
            "message": message,
            "subscription_id": subscription_id,
            "callback": callback,
        })
        logger.info("websocket_subscribed", subscription=subscription_id)

    async def subscribe_orderbook(
        self,
        market_id: str,
        outcome_id: str,
        callback: Callable[[dict[str, Any]], None],
    ) -> None:
        """Subscribe to orderbook updates for a market outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).
            callback: Callback function to handle orderbook updates.
        """
        if not self.websocket or not self.running:
            raise BrokerConnectionError("WebSocket not connected")

        subscription_id = f"orderbook:{market_id}:{outcome_id}"
        # WebSocket uses "market" channel with assets_ids array for orderbook
        message = {
            "type": "market",
            "assets_ids": [outcome_id],  # Use clobTokenId (outcome_id) in assets_ids
        }

        await self.websocket.send(json.dumps(message))
        self.subscriptions[subscription_id] = callback
        # Store subscription message for reconnection
        self.subscription_messages.append({
            "message": message,
            "subscription_id": subscription_id,
            "callback": callback,
        })
        logger.info("websocket_subscribed", subscription=subscription_id)

    async def subscribe_trades(
        self,
        market_id: str,
        outcome_id: str,
        callback: Callable[[dict[str, Any]], None],
    ) -> None:
        """Subscribe to trade execution events for a market outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).
            callback: Callback function to handle trade events.
        """
        if not self.websocket or not self.running:
            raise BrokerConnectionError("WebSocket not connected")

        subscription_id = f"trade:{market_id}:{outcome_id}"
        # WebSocket uses "market" channel with assets_ids array for trades
        message = {
            "type": "market",
            "assets_ids": [outcome_id],  # Use clobTokenId (outcome_id) in assets_ids
        }

        await self.websocket.send(json.dumps(message))
        self.subscriptions[subscription_id] = callback
        # Store subscription message for reconnection
        self.subscription_messages.append({
            "message": message,
            "subscription_id": subscription_id,
            "callback": callback,
        })
        logger.info("websocket_subscribed", subscription=subscription_id)

    async def subscribe_order_status(
        self,
        order_id: str,
        callback: Callable[[dict[str, Any]], None],
    ) -> None:
        """Subscribe to order status updates.

        Note: This requires connecting to the "user" channel. If not already connected
        to the user channel, you should call connect(channel="user") first.

        Args:
            order_id: Order ID to monitor.
            callback: Callback function to handle order status updates.
        """
        if not self.websocket or not self.running:
            # Try to connect to user channel if not connected
            await self.connect(channel="user")

        subscription_id = f"order:{order_id}"
        # User channel requires authentication for order status
        message = {
            "type": "user",
            "auth": {
                "apiKey": self.settings.broker_api_key,
                "secret": self.settings.broker_api_secret,
                "passphrase": self.settings.broker_api_passphrase,
            },
            "markets": [],  # Can filter by markets if needed
        }

        await self.websocket.send(json.dumps(message))
        self.subscriptions[subscription_id] = callback
        # Store subscription message for reconnection
        self.subscription_messages.append({
            "message": message,
            "subscription_id": subscription_id,
            "callback": callback,
        })
        logger.info("websocket_subscribed", subscription=subscription_id)

    async def listen(self) -> None:
        """Listen for incoming messages and route to callbacks.

        This method runs indefinitely until stopped.
        """
        if not self.websocket or not self.running:
            raise BrokerConnectionError("WebSocket not connected")

        try:
            async for message in self.websocket:
                try:
                    data = json.loads(message)
                    await self._handle_message(data)
                except json.JSONDecodeError as e:
                    logger.warning("websocket_invalid_json", error=str(e))
                except Exception as e:
                    logger.error("websocket_message_error", error=str(e))

        except websockets.exceptions.ConnectionClosed:
            logger.warning("websocket_connection_closed")
            self.running = False
            # Attempt reconnection
            if self.reconnect_attempts < self.max_reconnect_attempts:
                await self._reconnect()
        except Exception as e:
            logger.error("websocket_listen_error", error=str(e))
            self.running = False
            # Attempt reconnection for connection errors
            if isinstance(e, (ConnectionError, OSError)) and self.reconnect_attempts < self.max_reconnect_attempts:
                await self._reconnect()
            else:
                raise

    async def _handle_message(self, data: dict[str, Any]) -> None:
        """Handle incoming WebSocket message.

        Args:
            data: Message data dictionary.
        """
        channel = data.get("channel")
        event_type = data.get("type")  # Some messages use "type" instead of "channel"
        market_id = data.get("market")
        outcome_id = data.get("asset")
        order_id = data.get("orderId")

        # Route to appropriate callback
        if channel == "price" and market_id and outcome_id:
            subscription_id = f"price:{market_id}:{outcome_id}"
            callback = self.subscriptions.get(subscription_id)
            if callback:
                callback(data)

        elif channel == "orderbook" or event_type == "book":
            # Orderbook updates
            if market_id and outcome_id:
                subscription_id = f"orderbook:{market_id}:{outcome_id}"
                callback = self.subscriptions.get(subscription_id)
                if callback:
                    callback(data)
            # Also call generic orderbook handler if set
            if self.orderbook_update_handler:
                self.orderbook_update_handler(data)

        elif channel == "trade" or event_type == "trade":
            # Trade execution events
            if market_id and outcome_id:
                # Call specific callback if exists
                subscription_id = f"trade:{market_id}:{outcome_id}"
                callback = self.subscriptions.get(subscription_id)
                if callback:
                    callback(data)
            # Also call generic trade handler if set
            if self.trade_update_handler:
                self.trade_update_handler(data)

        elif channel == "order" and order_id:
            subscription_id = f"order:{order_id}"
            callback = self.subscriptions.get(subscription_id)
            if callback:
                callback(data)
            # Also call generic order handler if set
            if self.order_update_handler:
                self.order_update_handler(data)

        else:
            logger.debug("websocket_unhandled_message", channel=channel, type=event_type)

    async def _reconnect(self) -> None:
        """Reconnect to WebSocket server with exponential backoff.

        Resubscribes to all previous subscriptions.
        """
        self.reconnect_attempts += 1
        delay = min(self.reconnect_delay * (2 ** (self.reconnect_attempts - 1)), 60.0)  # Max 60 seconds

        logger.info(
            "websocket_reconnecting",
            attempt=self.reconnect_attempts,
            max_attempts=self.max_reconnect_attempts,
            delay=delay,
        )

        await asyncio.sleep(delay)

        try:
            # Close existing connection if any
            if self.websocket:
                try:
                    await self.websocket.close()
                except Exception:
                    pass

            # Reconnect - determine channel from subscription messages
            # If we have user subscriptions, use user channel, otherwise market
            channel = "user" if any(
                sub.get("message", {}).get("type") == "user"
                for sub in self.subscription_messages
            ) else "market"
            await self.connect(channel=channel)

            # Resubscribe to all previous subscriptions
            for sub_info in self.subscription_messages:
                try:
                    await self.websocket.send(json.dumps(sub_info["message"]))
                    self.subscriptions[sub_info["subscription_id"]] = sub_info["callback"]
                    logger.debug("websocket_resubscribed", subscription=sub_info["subscription_id"])
                except Exception as e:
                    logger.error("websocket_resubscribe_failed", subscription=sub_info["subscription_id"], error=str(e))

            # Reset reconnect attempts on successful reconnection
            self.reconnect_attempts = 0
            self.reconnect_delay = 1.0

            logger.info("websocket_reconnected")

            # Restart listening
            asyncio.create_task(self.listen())

        except Exception as e:
            logger.error("websocket_reconnection_failed", error=str(e))
            if self.reconnect_attempts < self.max_reconnect_attempts:
                # Try again
                await self._reconnect()
            else:
                logger.error("websocket_max_reconnect_attempts_reached")
                self.running = False

    def set_orderbook_handler(self, handler: Callable[[dict[str, Any]], None]) -> None:
        """Set generic handler for all orderbook updates.

        Args:
            handler: Callback function for orderbook updates.
        """
        self.orderbook_update_handler = handler

    def set_trade_handler(self, handler: Callable[[dict[str, Any]], None]) -> None:
        """Set generic handler for all trade execution events.

        Args:
            handler: Callback function for trade events.
        """
        self.trade_update_handler = handler

    async def disconnect(self) -> None:
        """Disconnect from WebSocket server."""
        self.running = False
        self.reconnect_attempts = self.max_reconnect_attempts  # Prevent reconnection
        if self.websocket:
            await self.websocket.close()
            logger.info("websocket_disconnected")

    async def close(self) -> None:
        """Close WebSocket connection (alias for disconnect)."""
        await self.disconnect()

    async def __aenter__(self) -> "WebSocketClient":
        """Async context manager entry."""
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        await self.disconnect()
