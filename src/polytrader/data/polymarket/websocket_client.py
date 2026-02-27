"""
WebSocket client for Polymarket real-time updates.

Provides real-time subscriptions for price updates, orderbook changes, and order status.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Any, Callable, Optional

import websockets
from websockets import ClientConnection

from polytrader.core.circuit_breaker import get_circuit_breaker, CircuitBreakerConfig, CircuitBreakerOpenError
from polytrader.core.config import get_settings
from polytrader.core.exceptions import BrokerConnectionError
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class WebSocketStats:
    """Thread-safe statistics for WebSocket operations.

    Tracks connection events, message counts, and errors for observability
    via /health/websocket endpoint.
    """

    def __init__(self) -> None:
        """Initialize statistics counters."""
        self._lock = threading.Lock()
        # Connection stats
        self.total_connects = 0
        self.total_disconnects = 0
        self.total_reconnects = 0
        self.connection_failures = 0
        # Message stats
        self.messages_received = 0
        self.messages_sent = 0
        self.message_errors = 0
        # Current state
        self.connected = False
        self.connected_at: Optional[float] = None
        self.active_subscriptions = 0
        # Reconnection tracking
        self.current_reconnect_attempt = 0
        self.last_disconnect_at: Optional[float] = None

    def record_connect(self) -> None:
        """Record a successful connection."""
        with self._lock:
            self.total_connects += 1
            self.connected = True
            self.connected_at = time.time()
            self.current_reconnect_attempt = 0

    def record_disconnect(self) -> None:
        """Record a disconnection."""
        with self._lock:
            self.total_disconnects += 1
            self.connected = False
            self.last_disconnect_at = time.time()

    def record_reconnect(self, attempt: int) -> None:
        """Record a reconnection attempt.

        Args:
            attempt: Current reconnect attempt number.
        """
        with self._lock:
            self.total_reconnects += 1
            self.current_reconnect_attempt = attempt

    def record_connection_failure(self) -> None:
        """Record a connection failure."""
        with self._lock:
            self.connection_failures += 1

    def record_message_received(self) -> None:
        """Record a message received."""
        with self._lock:
            self.messages_received += 1

    def record_message_sent(self) -> None:
        """Record a message sent."""
        with self._lock:
            self.messages_sent += 1

    def record_message_error(self) -> None:
        """Record a message processing error."""
        with self._lock:
            self.message_errors += 1

    def update_subscriptions(self, count: int) -> None:
        """Update active subscription count.

        Args:
            count: Current number of active subscriptions.
        """
        with self._lock:
            self.active_subscriptions = count

    def to_dict(self) -> dict:
        """Get statistics as dictionary for health endpoint.

        Returns:
            Dictionary with all stats including uptime.
        """
        with self._lock:
            uptime_seconds = None
            if self.connected and self.connected_at:
                uptime_seconds = round(time.time() - self.connected_at, 1)

            return {
                "connected": self.connected,
                "uptime_seconds": uptime_seconds,
                "active_subscriptions": self.active_subscriptions,
                "total_connects": self.total_connects,
                "total_disconnects": self.total_disconnects,
                "total_reconnects": self.total_reconnects,
                "connection_failures": self.connection_failures,
                "current_reconnect_attempt": self.current_reconnect_attempt,
                "messages_received": self.messages_received,
                "messages_sent": self.messages_sent,
                "message_errors": self.message_errors,
            }

    def reset(self) -> None:
        """Reset all counters (for testing)."""
        with self._lock:
            self.total_connects = 0
            self.total_disconnects = 0
            self.total_reconnects = 0
            self.connection_failures = 0
            self.messages_received = 0
            self.messages_sent = 0
            self.message_errors = 0
            self.connected = False
            self.connected_at = None
            self.active_subscriptions = 0
            self.current_reconnect_attempt = 0
            self.last_disconnect_at = None


# Global stats instance
_websocket_stats = WebSocketStats()


def get_websocket_stats() -> dict:
    """Get global WebSocket statistics.

    Returns:
        Dictionary with WebSocket stats for /health/websocket endpoint.
    """
    return _websocket_stats.to_dict()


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
        self.websocket: Optional[ClientConnection] = None
        self.subscriptions: dict[str, Callable] = {}
        self.subscription_messages: dict[str, dict[str, Any]] = {}  # Keyed by subscription_id for dedup + reconnection
        self.order_update_handler: Optional[Callable] = None  # Generic handler for all order updates
        self.orderbook_update_handler: Optional[Callable] = None  # Handler for orderbook updates
        self.trade_update_handler: Optional[Callable] = None  # Handler for trade execution events
        self.running = False
        self.reconnect_attempts = 0
        self.max_reconnect_attempts = 10
        self.reconnect_delay = 1.0  # Initial delay in seconds
        self._listen_task: Optional[asyncio.Task] = None  # Track listen task to prevent leaks
        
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
            self.websocket = await websockets.connect(url, ping_interval=20, ping_timeout=60)
            self.running = True
            self.reconnect_attempts = 0
            
            # Send initial subscription message after connection
            # According to Polymarket docs: send subscription with type, assets_ids on connect
            if channel == "market":
                # Initial subscription for market channel (can be empty, will subscribe later)
                initial_message = {
                    "type": "MARKET",
                    "assets_ids": [],  # Will subscribe to specific assets via subscribe_price
                }
                await self.websocket.send(json.dumps(initial_message))
                logger.debug("websocket_initial_subscription_sent", channel=channel)
            
            # Record success
            self.circuit_breaker._on_success()
            _websocket_stats.record_connect()
            logger.info("websocket_connected", url=url, channel=channel)
        except Exception as e:
            # Record failure
            self.circuit_breaker._on_failure()
            _websocket_stats.record_connection_failure()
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
        # Polymarket WebSocket subscription format
        # According to docs: send subscription message with assets_ids array
        # The message should be sent after connecting to /ws/market
        # Polymarket WebSocket: use "operation" for dynamic subscriptions
        # Format: {"operation": "subscribe", "assets_ids": [...]}
        message = {
            "operation": "subscribe",
            "assets_ids": [outcome_id],  # Use clobTokenId (outcome_id) in assets_ids
        }

        await self.websocket.send(json.dumps(message))
        _websocket_stats.record_message_sent()
        logger.debug("websocket_subscription_sent", message=message)
        self.subscriptions[subscription_id] = callback
        # Store subscription message for reconnection
        self.subscription_messages[subscription_id] = {
            "message": message,
            "subscription_id": subscription_id,
            "callback": callback,
        }
        _websocket_stats.update_subscriptions(len(self.subscriptions))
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
        # Polymarket WebSocket subscription format for orderbook
        # Use "operation": "subscribe" for dynamic subscriptions
        message = {
            "operation": "subscribe",
            "assets_ids": [outcome_id],  # Use clobTokenId (outcome_id) in assets_ids
        }

        await self.websocket.send(json.dumps(message))
        _websocket_stats.record_message_sent()
        logger.debug("websocket_subscription_sent", subscription=subscription_id, asset_id=outcome_id[:16] + "...")
        self.subscriptions[subscription_id] = callback
        # Store subscription message for reconnection
        self.subscription_messages[subscription_id] = {
            "message": message,
            "subscription_id": subscription_id,
            "callback": callback,
        }
        _websocket_stats.update_subscriptions(len(self.subscriptions))
        logger.info("websocket_subscribed", subscription=subscription_id)

    async def subscribe_batch(
        self,
        asset_ids: list[str],
        subscriptions_meta: list[dict[str, Any]],
    ) -> None:
        """Subscribe to multiple assets in a single WebSocket message.

        Sends one ``{"operation": "subscribe", "assets_ids": [...]}`` message
        instead of one message per asset, dramatically reducing connection
        pressure during initial subscription and reconnection.

        Args:
            asset_ids: Unique CLOB token IDs to subscribe to.
            subscriptions_meta: List of dicts with ``subscription_id`` and
                ``callback`` keys for client-side routing registration.
        """
        if not self.websocket or not self.running:
            raise BrokerConnectionError("WebSocket not connected")

        if not asset_ids:
            return

        message = {
            "operation": "subscribe",
            "assets_ids": asset_ids,
        }

        await self.websocket.send(json.dumps(message))
        _websocket_stats.record_message_sent()

        # Register individual callbacks for client-side message routing
        for meta in subscriptions_meta:
            self.subscriptions[meta["subscription_id"]] = meta["callback"]
            self.subscription_messages[meta["subscription_id"]] = {
                "message": message,
                "subscription_id": meta["subscription_id"],
                "callback": meta["callback"],
            }

        _websocket_stats.update_subscriptions(len(self.subscriptions))
        logger.info(
            "websocket_batch_subscribed",
            asset_count=len(asset_ids),
            subscription_count=len(subscriptions_meta),
        )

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
        _websocket_stats.record_message_sent()
        self.subscriptions[subscription_id] = callback
        # Store subscription message for reconnection
        self.subscription_messages[subscription_id] = {
            "message": message,
            "subscription_id": subscription_id,
            "callback": callback,
        }
        _websocket_stats.update_subscriptions(len(self.subscriptions))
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
        _websocket_stats.record_message_sent()
        self.subscriptions[subscription_id] = callback
        # Store subscription message for reconnection
        self.subscription_messages[subscription_id] = {
            "message": message,
            "subscription_id": subscription_id,
            "callback": callback,
        }
        _websocket_stats.update_subscriptions(len(self.subscriptions))
        logger.info("websocket_subscribed", subscription=subscription_id)

    def _find_callback_by_asset_id(self, prefix: str, asset_id: str):
        """Find a subscription callback by asset_id (clob_token_id) when exact key fails.

        Polymarket may send market as condition_id (0x...) while we register with numeric
        market_id; this fallback matches by asset_id so price/orderbook updates are routed.
        """
        suffix = f":{asset_id}"
        for sub_id, cb in self.subscriptions.items():
            if sub_id.startswith(prefix) and sub_id.endswith(suffix):
                return sub_id, cb
        return None

    async def listen(self) -> None:
        """Listen for incoming messages and route to callbacks.

        This method runs indefinitely until stopped.
        """
        if not self.websocket or not self.running:
            raise BrokerConnectionError("WebSocket not connected")

        try:
            async for message in self.websocket:
                try:
                    # Skip empty messages (common WebSocket keep-alive)
                    if not message or not message.strip():
                        continue
                    
                    # Handle both string and bytes messages
                    if isinstance(message, bytes):
                        message = message.decode('utf-8')
                    
                    # Skip non-JSON messages (like "INVALID OPERATION" text)
                    if not message.strip().startswith('{') and not message.strip().startswith('['):
                        logger.debug("websocket_non_json_message", message_preview=message[:50])
                        continue
                    
                    data = json.loads(message)
                    
                    # Handle both dict and list responses
                    if isinstance(data, list):
                        # If response is a list, process each item
                        for item in data:
                            if isinstance(item, dict):
                                _websocket_stats.record_message_received()
                                await self._handle_message(item)
                    elif isinstance(data, dict):
                        _websocket_stats.record_message_received()
                        await self._handle_message(data)
                    else:
                        logger.debug("websocket_unexpected_message_type", type=type(data).__name__)
                except json.JSONDecodeError as e:
                    # Only log if message is not empty (empty messages are normal keep-alives)
                    if message and message.strip():
                        _websocket_stats.record_message_error()
                        logger.debug("websocket_invalid_json", error=str(e), message_preview=message[:50])
                except (KeyError, ValueError, TypeError) as e:
                    _websocket_stats.record_message_error()
                    logger.error("websocket_message_error", error=str(e), exc_info=True)

        except websockets.exceptions.ConnectionClosed as e:
            code = None
            reason = None
            rcvd = getattr(e, "rcvd", None)
            sent = getattr(e, "sent", None)
            if rcvd is not None:
                code = getattr(rcvd, "code", None)
                reason = getattr(rcvd, "reason", None)
            if code is None and sent is not None:
                code = getattr(sent, "code", None)
                reason = getattr(sent, "reason", None)
            if code is None:
                code = getattr(e, "code", None)
            if reason is None:
                reason = getattr(e, "reason", None)
            logger.warning(
                "websocket_connection_closed",
                code=code,
                reason=reason,
            )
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
        event_type = data.get("type") or data.get("event_type")  # Messages may use "type" or "event_type"
        market_id = data.get("market")
        outcome_id = data.get("asset") or data.get("asset_id")  # Polymarket uses asset_id
        order_id = data.get("orderId")

        # Route price updates - Polymarket uses "price_change" or "last_trade_price" event_type
        # According to docs: event_type can be "price_change", "last_trade_price", or "best_bid_ask"
        is_price_update = (
            channel == "price" 
            or event_type == "price_change" 
            or event_type == "last_trade_price"
            or event_type == "best_bid_ask"
            or event_type == "price"
        )
        
        if is_price_update:
            # Handle price_change message format (array of changes)
            if event_type == "price_change" and "price_changes" in data:
                # New format (Sept 2025): price_changes is an array
                price_changes = data.get("price_changes", [])
                market_id = data.get("market")  # Market is at top level
                
                for price_change in price_changes:
                    asset_id = price_change.get("asset_id")
                    # Use best_bid or best_ask as price (midpoint)
                    best_bid = price_change.get("best_bid")
                    best_ask = price_change.get("best_ask")
                    price = price_change.get("price")  # Price level affected
                    
                    # Calculate mid price if both bid/ask available
                    if best_bid and best_ask:
                        try:
                            mid_price = (float(best_bid) + float(best_ask)) / 2
                            price = str(mid_price)
                        except (ValueError, TypeError):
                            pass
                    
                    if market_id and asset_id and price:
                        subscription_id = f"price:{market_id}:{asset_id}"
                        callback = self.subscriptions.get(subscription_id)
                        if not callback:
                            fallback = self._find_callback_by_asset_id("price:", asset_id)
                            if fallback:
                                subscription_id, callback = fallback
                        if callback:
                            # Create normalized message for callback
                            normalized_data = {
                                "market": market_id,
                                "asset": asset_id,
                                "asset_id": asset_id,
                                "price": price,
                                "best_bid": best_bid,
                                "best_ask": best_ask,
                            }
                            try:
                                if asyncio.iscoroutinefunction(callback):
                                    await callback(normalized_data)
                                else:
                                    callback(normalized_data)
                            except Exception as e:
                                logger.error("price_callback_error", error=str(e), subscription=subscription_id)
            else:
                # Handle last_trade_price or other formats
                # Try to get outcome_id from various fields
                if not outcome_id:
                    outcome_id = data.get("asset_id") or data.get("token_id")
                
                # Try to get market_id from various fields  
                if not market_id:
                    market_id = data.get("market") or data.get("condition_id")
                
                # Get price from various locations
                price = data.get("price")
                if not price:
                    # Try best_bid_ask format
                    best_bid = data.get("best_bid")
                    best_ask = data.get("best_ask")
                    if best_bid and best_ask:
                        try:
                            price = str((float(best_bid) + float(best_ask)) / 2)
                        except (ValueError, TypeError):
                            pass
                
                if market_id and outcome_id and price:
                    subscription_id = f"price:{market_id}:{outcome_id}"
                    callback = self.subscriptions.get(subscription_id)
                    if not callback:
                        fallback = self._find_callback_by_asset_id("price:", outcome_id)
                        if fallback:
                            subscription_id, callback = fallback
                    if callback:
                        try:
                            await callback(data)
                        except Exception as e:
                            logger.error("price_callback_error", error=str(e), subscription=subscription_id)
                    else:
                        logger.debug("price_callback_not_found", subscription=subscription_id, available=list(self.subscriptions.keys())[:5])

        elif channel == "orderbook" or event_type == "book":
            # Orderbook updates
            if market_id and outcome_id:
                subscription_id = f"orderbook:{market_id}:{outcome_id}"
                callback = self.subscriptions.get(subscription_id)
                if not callback:
                    fallback = self._find_callback_by_asset_id("orderbook:", outcome_id)
                    if fallback:
                        subscription_id, callback = fallback
                if callback:
                    await callback(data)
            # Also call generic orderbook handler if set
            if self.orderbook_update_handler:
                try:
                    if asyncio.iscoroutinefunction(self.orderbook_update_handler):
                        await self.orderbook_update_handler(data)
                    else:
                        self.orderbook_update_handler(data)
                except Exception as e:
                    logger.error("orderbook_handler_error", error=str(e), exc_info=True)

        elif channel == "trade" or event_type == "trade":
            # Trade execution events
            if market_id and outcome_id:
                # Call specific callback if exists
                subscription_id = f"trade:{market_id}:{outcome_id}"
                callback = self.subscriptions.get(subscription_id)
                if callback:
                    await callback(data)
            # Also call generic trade handler if set
            if self.trade_update_handler:
                try:
                    if asyncio.iscoroutinefunction(self.trade_update_handler):
                        await self.trade_update_handler(data)
                    else:
                        self.trade_update_handler(data)
                except Exception as e:
                    logger.error("trade_handler_error", error=str(e), exc_info=True)

        elif channel == "order" and order_id:
            subscription_id = f"order:{order_id}"
            callback = self.subscriptions.get(subscription_id)
            if callback:
                await callback(data)
            # Also call generic order handler if set
            if self.order_update_handler:
                await self.order_update_handler(data)

        else:
            # Log unhandled messages for debugging (but limit frequency)
            logger.debug(
                "websocket_unhandled_message",
                channel=channel,
                type=event_type,
                has_market=market_id is not None,
                has_outcome=outcome_id is not None,
                keys=list(data.keys())[:10]
            )

    async def _reconnect(self) -> None:
        """Reconnect to WebSocket server with exponential backoff.

        Resubscribes to all previous subscriptions.
        """
        self.reconnect_attempts += 1
        delay = min(self.reconnect_delay * (2 ** (self.reconnect_attempts - 1)), 60.0)  # Max 60 seconds

        # Record reconnect attempt
        _websocket_stats.record_reconnect(self.reconnect_attempts)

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
                except (RuntimeError, AttributeError, OSError):
                    pass  # Connection may already be closed or invalid

            # Reconnect - determine channel from subscription messages
            # If we have user subscriptions, use user channel, otherwise market
            channel = "user" if any(
                sub.get("message", {}).get("type") == "user"
                for sub in self.subscription_messages.values()
            ) else "market"
            await self.connect(channel=channel)

            # Resubscribe using batched, deduplicated messages.
            # Many subscription_messages entries share the same wire payload
            # (e.g. price:X:Y and orderbook:X:Y both subscribe to asset Y).
            # Deduplicate by collecting unique asset_ids, then send in batches.
            all_asset_ids: set[str] = set()
            for sub_info in self.subscription_messages.values():
                msg = sub_info.get("message", {})
                for aid in msg.get("assets_ids", []):
                    all_asset_ids.add(aid)

            # Send batched subscription messages (50 assets per message)
            batch_size = 50
            asset_list = list(all_asset_ids)
            for i in range(0, len(asset_list), batch_size):
                batch = asset_list[i : i + batch_size]
                try:
                    batch_msg = {"operation": "subscribe", "assets_ids": batch}
                    await self.websocket.send(json.dumps(batch_msg))
                    _websocket_stats.record_message_sent()
                    logger.debug("websocket_resubscribed_batch", batch_index=i // batch_size, asset_count=len(batch))
                except Exception as e:
                    logger.error("websocket_resubscribe_batch_failed", batch_index=i // batch_size, error=str(e))
                # Small throttle between batches to avoid flooding
                if i + batch_size < len(asset_list):
                    await asyncio.sleep(0.1)

            # Restore callback mappings
            for sub_info in self.subscription_messages.values():
                self.subscriptions[sub_info["subscription_id"]] = sub_info["callback"]

            _websocket_stats.update_subscriptions(len(self.subscriptions))
            logger.info(
                "websocket_resubscribed_all",
                unique_assets=len(all_asset_ids),
                messages_sent=(len(asset_list) + batch_size - 1) // batch_size,
                subscriptions=len(self.subscription_messages),
            )

            # Reset reconnect attempts on successful reconnection
            self.reconnect_attempts = 0
            self.reconnect_delay = 1.0

            logger.info("websocket_reconnected")

            # Cancel previous listen task if still running
            if self._listen_task and not self._listen_task.done():
                self._listen_task.cancel()
            # Restart listening (store reference to prevent leak)
            self._listen_task = asyncio.create_task(self.listen())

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
        # Cancel listen task to prevent orphaned coroutines
        if self._listen_task and not self._listen_task.done():
            self._listen_task.cancel()
            self._listen_task = None
        if self.websocket:
            await self.websocket.close()
            _websocket_stats.record_disconnect()
            _websocket_stats.update_subscriptions(0)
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
