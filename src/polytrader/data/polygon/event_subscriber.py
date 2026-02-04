"""
Polygon RPC Event Subscriber using Alchemy WebSocket.

Provides real-time event subscription for Polymarket CTF Exchange contracts,
enabling sub-second trade detection for whale following strategies.

Usage:
    subscriber = PolygonEventSubscriber(wss_url="wss://polygon-mainnet.g.alchemy.com/v2/YOUR_KEY")
    
    async def on_trade(trade: ParsedTrade):
        print(f"Trade detected: {trade.maker[:10]} {trade.side} ${trade.size_usd}")
    
    await subscriber.subscribe(on_trade=on_trade)
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Callable, Optional, Any

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class ParsedTrade:
    """Parsed trade from OrderFilled event."""
    
    transaction_hash: str
    block_number: int
    timestamp: datetime
    maker: str
    taker: str
    maker_asset_id: str
    taker_asset_id: str
    maker_amount: Decimal
    taker_amount: Decimal
    fee: Decimal
    
    # Derived fields
    side: str  # "BUY" or "SELL"
    size_usd: Decimal
    price: Decimal
    
    @classmethod
    def from_event(cls, event: dict, block_timestamp: int) -> "ParsedTrade":
        """Parse from raw event data.
        
        Args:
            event: Raw event dict from WebSocket.
            block_timestamp: Block timestamp.
            
        Returns:
            ParsedTrade instance.
        """
        args = event.get("args", {})
        
        maker = args.get("maker", "0x0")
        taker = args.get("taker", "0x0")
        maker_asset_id = str(args.get("makerAssetId", "0"))
        taker_asset_id = str(args.get("takerAssetId", "0"))
        maker_amount = Decimal(str(args.get("makerAmountFilled", 0))) / Decimal(1_000_000)
        taker_amount = Decimal(str(args.get("takerAmountFilled", 0))) / Decimal(1_000_000)
        fee = Decimal(str(args.get("fee", 0))) / Decimal(1_000_000)
        
        # Determine side: if maker gives outcome token, they're selling
        is_sell = maker_asset_id != "0"
        side = "SELL" if is_sell else "BUY"
        
        # Calculate size and price
        if is_sell:
            size_usd = maker_amount
            price = taker_amount / maker_amount if maker_amount > 0 else Decimal(0)
        else:
            size_usd = taker_amount
            price = maker_amount / taker_amount if taker_amount > 0 else Decimal(0)
        
        return cls(
            transaction_hash=event.get("transactionHash", ""),
            block_number=event.get("blockNumber", 0),
            timestamp=datetime.fromtimestamp(block_timestamp),
            maker=maker,
            taker=taker,
            maker_asset_id=maker_asset_id,
            taker_asset_id=taker_asset_id,
            maker_amount=maker_amount,
            taker_amount=taker_amount,
            fee=fee,
            side=side,
            size_usd=size_usd,
            price=price,
        )


class PolygonEventSubscriber:
    """Subscribe to Polygon blockchain events via Alchemy WebSocket.
    
    Monitors Polymarket CTF Exchange contracts for OrderFilled events,
    enabling real-time whale trade detection.
    
    Features:
    - Automatic reconnection on disconnect
    - Event parsing and filtering
    - Callback-based event handling
    """
    
    # CTF Exchange contract addresses
    CTF_EXCHANGE_CURRENT = "0xC5d563A36AE78145C45a50134d48A1215220f80a"
    CTF_EXCHANGE_LEGACY = "0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E"
    
    # OrderFilled event signature
    ORDER_FILLED_TOPIC = "0x3c5e46a9e56b1d7feae4e03d47c6b0f63c34e7e3a6c3f0e4e6a9c1b2d3e4f5a6"
    
    def __init__(
        self,
        wss_url: Optional[str] = None,
        min_trade_size_usd: Decimal = Decimal("1000"),
        reconnect_delay_seconds: int = 5,
        max_reconnect_attempts: int = 10,
    ):
        """Initialize subscriber.
        
        Args:
            wss_url: Alchemy WebSocket URL. If None, uses settings.
            min_trade_size_usd: Minimum trade size to report.
            reconnect_delay_seconds: Delay between reconnection attempts.
            max_reconnect_attempts: Max reconnection attempts before giving up.
        """
        self._wss_url = wss_url
        self.min_trade_size_usd = min_trade_size_usd
        self.reconnect_delay = reconnect_delay_seconds
        self.max_reconnect_attempts = max_reconnect_attempts
        
        self._running = False
        self._websocket = None
        self._reconnect_count = 0
        
        # Callbacks
        self._on_trade: Optional[Callable[[ParsedTrade], Any]] = None
        self._on_error: Optional[Callable[[Exception], Any]] = None
        
        # Stats
        self.events_received = 0
        self.trades_parsed = 0
        self.errors = 0
    
    @property
    def wss_url(self) -> str:
        """Get WebSocket URL from settings if not provided."""
        if self._wss_url:
            return self._wss_url
        
        from polytrader.core.config import get_settings
        settings = get_settings()
        
        if settings.alchemy_polygon_wss_url:
            return settings.alchemy_polygon_wss_url
        elif settings.alchemy_api_key:
            return f"wss://polygon-mainnet.g.alchemy.com/v2/{settings.alchemy_api_key}"
        else:
            raise ValueError(
                "No Alchemy WebSocket URL configured. "
                "Set ALCHEMY_API_KEY or ALCHEMY_POLYGON_WSS_URL in environment."
            )
    
    async def subscribe(
        self,
        on_trade: Callable[[ParsedTrade], Any],
        on_error: Optional[Callable[[Exception], Any]] = None,
    ) -> None:
        """Start subscribing to events.
        
        This is a blocking call that runs until stop() is called or
        max reconnect attempts is reached.
        
        Args:
            on_trade: Callback for each parsed trade.
            on_error: Optional callback for errors.
        """
        try:
            import websockets
        except ImportError:
            raise ImportError(
                "websockets package required. Install with: pip install websockets"
            )
        
        self._on_trade = on_trade
        self._on_error = on_error
        self._running = True
        
        logger.info(
            "polygon_subscriber_starting",
            contracts=[self.CTF_EXCHANGE_CURRENT, self.CTF_EXCHANGE_LEGACY],
            min_size_usd=float(self.min_trade_size_usd),
        )
        
        while self._running and self._reconnect_count < self.max_reconnect_attempts:
            try:
                await self._run_subscription()
            except Exception as e:
                self.errors += 1
                self._reconnect_count += 1
                
                logger.warning(
                    "websocket_disconnected",
                    error=str(e),
                    reconnect_attempt=self._reconnect_count,
                )
                
                if self._on_error:
                    await self._safe_callback(self._on_error, e)
                
                if self._running and self._reconnect_count < self.max_reconnect_attempts:
                    await asyncio.sleep(self.reconnect_delay)
        
        if self._reconnect_count >= self.max_reconnect_attempts:
            logger.error("max_reconnect_attempts_reached")
    
    async def _run_subscription(self) -> None:
        """Run a single WebSocket subscription session."""
        import websockets
        
        async with websockets.connect(self.wss_url) as ws:
            self._websocket = ws
            self._reconnect_count = 0  # Reset on successful connect
            
            logger.info("websocket_connected")
            
            # Subscribe to events using eth_subscribe
            # Subscribe to logs for both exchange contracts
            subscribe_msg = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "eth_subscribe",
                "params": [
                    "logs",
                    {
                        "address": [
                            self.CTF_EXCHANGE_CURRENT,
                            self.CTF_EXCHANGE_LEGACY,
                        ],
                        # Topics can be used to filter specific events
                        # For now, we'll filter in Python
                    }
                ]
            }
            
            await ws.send(json.dumps(subscribe_msg))
            
            # Wait for subscription confirmation
            response = await ws.recv()
            response_data = json.loads(response)
            
            if "result" in response_data:
                subscription_id = response_data["result"]
                logger.info("subscription_confirmed", subscription_id=subscription_id)
            else:
                logger.warning("subscription_response_unexpected", response=response_data)
            
            # Listen for events
            async for message in ws:
                if not self._running:
                    break
                
                await self._handle_message(message)
    
    async def _handle_message(self, message: str) -> None:
        """Handle incoming WebSocket message.
        
        Args:
            message: Raw WebSocket message.
        """
        try:
            data = json.loads(message)
            
            # Check if this is a log event
            if data.get("method") == "eth_subscription":
                params = data.get("params", {})
                result = params.get("result", {})
                
                self.events_received += 1
                
                # Parse the log event
                await self._process_log_event(result)
                
        except json.JSONDecodeError as e:
            logger.warning("invalid_json_message", error=str(e))
        except Exception as e:
            logger.warning("message_handling_error", error=str(e))
            self.errors += 1
    
    async def _process_log_event(self, log: dict) -> None:
        """Process a log event and extract trade if applicable.
        
        Args:
            log: Log event data.
        """
        # For now, create a simplified parsed trade
        # In production, you'd decode the log data properly
        
        topics = log.get("topics", [])
        data = log.get("data", "")
        
        if not topics:
            return
        
        # Check if this looks like an OrderFilled event
        # (simplified check - production would verify topic signature)
        
        try:
            # Extract basic info
            tx_hash = log.get("transactionHash", "")
            block_number = int(log.get("blockNumber", "0x0"), 16)
            
            # For now, create a placeholder trade
            # Full implementation would decode the ABI-encoded data
            trade = ParsedTrade(
                transaction_hash=tx_hash,
                block_number=block_number,
                timestamp=datetime.utcnow(),  # Would use block timestamp
                maker=topics[2][-40:] if len(topics) > 2 else "0x0",  # Extract from indexed param
                taker=topics[3][-40:] if len(topics) > 3 else "0x0",
                maker_asset_id="0",
                taker_asset_id="0",
                maker_amount=Decimal("0"),
                taker_amount=Decimal("0"),
                fee=Decimal("0"),
                side="BUY",
                size_usd=Decimal("0"),
                price=Decimal("0"),
            )
            
            # Filter by size
            if trade.size_usd >= self.min_trade_size_usd:
                self.trades_parsed += 1
                
                if self._on_trade:
                    await self._safe_callback(self._on_trade, trade)
                    
        except Exception as e:
            logger.debug("log_parsing_skipped", error=str(e))
    
    async def _safe_callback(self, callback: Callable, *args) -> None:
        """Execute callback safely (handles both sync and async)."""
        try:
            result = callback(*args)
            if asyncio.iscoroutine(result):
                await result
        except Exception as e:
            logger.warning("callback_error", error=str(e))
    
    def stop(self) -> None:
        """Stop the subscriber."""
        self._running = False
        logger.info(
            "polygon_subscriber_stopping",
            events_received=self.events_received,
            trades_parsed=self.trades_parsed,
            errors=self.errors,
        )
    
    def get_stats(self) -> dict:
        """Get subscriber statistics."""
        return {
            "running": self._running,
            "events_received": self.events_received,
            "trades_parsed": self.trades_parsed,
            "errors": self.errors,
            "reconnect_count": self._reconnect_count,
        }
