"""
Polygon RPC Event Subscriber using Alchemy WebSocket.

Provides real-time event subscription for Polymarket CTF Exchange contracts,
enabling sub-second trade detection for whale following strategies.

Usage:
    subscriber = PolygonEventSubscriber(wss_url="wss://polygon-mainnet.g.alchemy.com/v2/YOUR_KEY")

    async def on_trade(trade: ParsedTrade):
        print(f"Trade detected: {trade.maker[:10]} {trade.side} ${trade.size_usd}")

    await subscriber.subscribe(on_trade=on_trade)

Event Structure (CTF Exchange OrderFilled):
    event OrderFilled(
        bytes32 indexed orderHash,
        address indexed maker,
        address indexed taker,
        uint256 makerAssetId,
        uint256 takerAssetId,
        uint256 makerAmountFilled,
        uint256 takerAmountFilled,
        uint256 fee
    );

    - topics[0]: event signature hash (ORDER_FILLED_TOPIC)
    - topics[1]: orderHash (indexed)
    - topics[2]: maker address (indexed, padded to 32 bytes)
    - topics[3]: taker address (indexed, padded to 32 bytes)
    - data: 5 x uint256 (makerAssetId, takerAssetId, amounts, fee)
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable, Optional, Any

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# CTF Exchange OrderFilled event signature
# keccak256("OrderFilled(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)")
# Computed using: Web3.keccak(text="OrderFilled(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)").hex()
ORDER_FILLED_EVENT_SIGNATURE = "OrderFilled(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)"


@dataclass
class ParsedTrade:
    """Parsed trade from OrderFilled event."""

    transaction_hash: str
    block_number: int
    timestamp: datetime
    order_hash: str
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

    # Market mapping (populated via IdentifierMapper)
    market_id: Optional[str] = None
    outcome_id: Optional[str] = None

    # Backward-compatible property aliases for NewTraderDetector integration
    @property
    def tx_hash(self) -> str:
        """Alias for transaction_hash (backward compatibility)."""
        return self.transaction_hash

    @property
    def usd_value(self) -> Decimal:
        """Alias for size_usd (backward compatibility)."""
        return self.size_usd

    def is_maker_giving_usdc(self) -> bool:
        """Check if maker is giving USDC (buying outcome tokens)."""
        return self.maker_asset_id == "0"

    def is_taker_giving_usdc(self) -> bool:
        """Check if taker is giving USDC (buying outcome tokens)."""
        return self.taker_asset_id == "0"

    def get_outcome_token_id(self) -> str:
        """Get the outcome token ID from this trade."""
        # The outcome token is whichever asset is NOT USDC (not "0")
        if self.maker_asset_id != "0":
            return self.maker_asset_id
        return self.taker_asset_id

    @classmethod
    def from_log_event(cls, log: dict, block_timestamp: Optional[int] = None) -> Optional["ParsedTrade"]:
        """Parse from raw Ethereum log event.

        Args:
            log: Raw log event from WebSocket eth_subscription.
            block_timestamp: Optional block timestamp (uses current time if not provided).

        Returns:
            ParsedTrade instance if successfully parsed, None otherwise.
        """
        topics = log.get("topics", [])
        data = log.get("data", "0x")

        # Need at least 4 topics: signature + orderHash + maker + taker
        if len(topics) < 4:
            logger.debug("insufficient_topics", topic_count=len(topics))
            return None

        # Validate event signature (topics[0])
        # Skip validation for now - we filter by contract address already

        try:
            # Parse indexed parameters from topics
            order_hash = topics[1] if len(topics) > 1 else "0x0"
            # Addresses are right-padded in topics, take last 40 hex chars (20 bytes)
            maker = "0x" + topics[2][-40:] if len(topics) > 2 else "0x0"
            taker = "0x" + topics[3][-40:] if len(topics) > 3 else "0x0"

            # Parse non-indexed parameters from data
            # Data format: 5 x uint256 (32 bytes each = 64 hex chars)
            # Remove 0x prefix
            data_hex = data[2:] if data.startswith("0x") else data

            if len(data_hex) < 320:  # 5 * 64 = 320 hex chars
                logger.debug("insufficient_data_length", length=len(data_hex))
                return None

            # Decode uint256 values (each is 64 hex chars = 32 bytes)
            maker_asset_id = str(int(data_hex[0:64], 16))
            taker_asset_id = str(int(data_hex[64:128], 16))
            maker_amount_raw = int(data_hex[128:192], 16)
            taker_amount_raw = int(data_hex[192:256], 16)
            fee_raw = int(data_hex[256:320], 16)

            # Convert to USDC (6 decimals)
            maker_amount = Decimal(maker_amount_raw) / Decimal(1_000_000)
            taker_amount = Decimal(taker_amount_raw) / Decimal(1_000_000)
            fee = Decimal(fee_raw) / Decimal(1_000_000)

            # Determine side based on asset IDs
            # If maker gives outcome tokens (non-zero makerAssetId), they're selling
            # If maker gives USDC (makerAssetId=0), they're buying
            maker_gives_tokens = maker_asset_id != "0"
            side = "SELL" if maker_gives_tokens else "BUY"

            # Calculate size_usd and price
            if maker_gives_tokens:
                # Maker sells tokens, receives USDC
                size_usd = taker_amount  # USDC amount taker pays
                price = taker_amount / maker_amount if maker_amount > 0 else Decimal(0)
            else:
                # Maker buys tokens with USDC
                size_usd = maker_amount  # USDC amount maker pays
                price = maker_amount / taker_amount if taker_amount > 0 else Decimal(0)

            # Extract transaction info
            tx_hash = log.get("transactionHash", "")
            block_number = int(log.get("blockNumber", "0x0"), 16) if isinstance(log.get("blockNumber"), str) else log.get("blockNumber", 0)

            # Timestamp
            if block_timestamp:
                timestamp = datetime.fromtimestamp(block_timestamp, tz=timezone.utc)
            else:
                timestamp = datetime.now(tz=timezone.utc)

            return cls(
                transaction_hash=tx_hash,
                block_number=block_number,
                timestamp=timestamp,
                order_hash=order_hash,
                maker=maker.lower(),  # Normalize to lowercase
                taker=taker.lower(),
                maker_asset_id=maker_asset_id,
                taker_asset_id=taker_asset_id,
                maker_amount=maker_amount,
                taker_amount=taker_amount,
                fee=fee,
                side=side,
                size_usd=size_usd,
                price=price,
                market_id=None,  # Will be populated by IdentifierMapper
                outcome_id=None,
            )

        except (ValueError, IndexError) as e:
            logger.debug("log_parsing_failed", error=str(e))
            return None

    @classmethod
    def from_event(cls, event: dict, block_timestamp: int) -> "ParsedTrade":
        """Parse from decoded event data (legacy method for compatibility).

        Args:
            event: Decoded event dict with args.
            block_timestamp: Block timestamp.

        Returns:
            ParsedTrade instance.
        """
        args = event.get("args", {})

        maker = args.get("maker", "0x0")
        taker = args.get("taker", "0x0")
        order_hash = args.get("orderHash", "0x0")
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
            size_usd = taker_amount
            price = taker_amount / maker_amount if maker_amount > 0 else Decimal(0)
        else:
            size_usd = maker_amount
            price = maker_amount / taker_amount if taker_amount > 0 else Decimal(0)

        return cls(
            transaction_hash=event.get("transactionHash", ""),
            block_number=event.get("blockNumber", 0),
            timestamp=datetime.fromtimestamp(block_timestamp, tz=timezone.utc),
            order_hash=order_hash,
            maker=maker.lower(),
            taker=taker.lower(),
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
    - Full ABI decoding of OrderFilled events
    - Token ID to Market ID mapping via IdentifierMapper
    - Callback-based event handling
    """

    # CTF Exchange contract addresses (checksummed)
    CTF_EXCHANGE_CURRENT = "0xC5d563A36AE78145C45a50134d48A1215220f80a"
    CTF_EXCHANGE_LEGACY = "0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E"

    # OrderFilled event topic hash
    # keccak256("OrderFilled(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)")
    ORDER_FILLED_TOPIC: Optional[str] = None  # Computed on first use

    @classmethod
    def _compute_event_topic(cls) -> str:
        """Compute keccak256 hash of OrderFilled event signature."""
        if cls.ORDER_FILLED_TOPIC is None:
            try:
                from web3 import Web3
                topic_bytes = Web3.keccak(text=ORDER_FILLED_EVENT_SIGNATURE)
                # Ensure 0x prefix for topic comparison
                topic_hex = topic_bytes.hex()
                cls.ORDER_FILLED_TOPIC = topic_hex if topic_hex.startswith("0x") else f"0x{topic_hex}"
                logger.debug("computed_order_filled_topic", topic=cls.ORDER_FILLED_TOPIC)
            except ImportError:
                # Fallback: pre-computed topic hash
                # keccak256("OrderFilled(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)")
                cls.ORDER_FILLED_TOPIC = "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6"
                logger.warning("web3_not_available_using_hardcoded_topic")
        return cls.ORDER_FILLED_TOPIC

    def __init__(
        self,
        wss_url: Optional[str] = None,
        min_trade_size_usd: Decimal = Decimal("500"),
        initial_reconnect_delay: float = 1.0,
        max_reconnect_delay: float = 64.0,
        backoff_multiplier: float = 2.0,
        jitter_max_ms: float = 250.0,
        max_reconnect_attempts: int = 10,
        enable_market_mapping: bool = True,
        on_fallback: Optional[Callable[[], Any]] = None,
    ):
        """Initialize subscriber.

        Args:
            wss_url: Alchemy WebSocket URL. If None, uses settings.
            min_trade_size_usd: Minimum trade size to report (default: $500).
            initial_reconnect_delay: Initial delay in seconds (Alchemy default: 1.0).
            max_reconnect_delay: Maximum delay cap in seconds (Alchemy: 32-64).
            backoff_multiplier: Exponential multiplier (Alchemy: 2.0 for 2^n).
            jitter_max_ms: Random jitter range in ms (Alchemy default: 250).
            max_reconnect_attempts: Max reconnection attempts before giving up.
            enable_market_mapping: Enable token_id to market_id mapping via DB.
            on_fallback: Optional callback when max attempts reached.

        Note:
            Backoff follows Alchemy recommended formula: min((2^n + random_ms), max_backoff)
            Source: https://www.alchemy.com/docs/reference/throughput
        """
        self._wss_url = wss_url
        self.min_trade_size_usd = min_trade_size_usd
        self.initial_reconnect_delay = initial_reconnect_delay
        self.max_reconnect_delay = max_reconnect_delay
        self.backoff_multiplier = backoff_multiplier
        self.jitter_max_ms = jitter_max_ms
        self.max_reconnect_attempts = max_reconnect_attempts
        self.enable_market_mapping = enable_market_mapping
        self._on_fallback = on_fallback

        self._running = False
        self._websocket = None
        self._reconnect_count = 0

        # IdentifierMapper for token -> market lookups
        self._identifier_mapper = None

        # Callbacks
        self._on_trade: Optional[Callable[[ParsedTrade], Any]] = None
        self._on_error: Optional[Callable[[Exception], Any]] = None

        # Stats
        self.events_received = 0
        self.trades_parsed = 0
        self.trades_mapped = 0
        self.trades_filtered = 0
        self.errors = 0

        # Pre-compute event topic
        self._compute_event_topic()

    def _get_identifier_mapper(self):
        """Lazy-load IdentifierMapper."""
        if self._identifier_mapper is None and self.enable_market_mapping:
            try:
                from polytrader.data.storage.identifier_mapper import IdentifierMapper
                self._identifier_mapper = IdentifierMapper()
                logger.debug("identifier_mapper_initialized")
            except Exception as e:
                logger.warning("identifier_mapper_init_failed", error=str(e))
                self.enable_market_mapping = False
        return self._identifier_mapper

    def _calculate_backoff(self, attempt: int) -> float:
        """Calculate delay with exponential backoff and jitter.

        Follows Alchemy recommended formula: min((2^n + random_ms), max_backoff)
        Source: https://www.alchemy.com/docs/reference/throughput

        Args:
            attempt: Current reconnection attempt number (1-based).

        Returns:
            Delay in seconds with exponential backoff and jitter.
        """
        import random

        # Calculate base delay: initial_delay * (multiplier ^ attempt)
        base_delay = min(
            self.initial_reconnect_delay * (self.backoff_multiplier ** attempt),
            self.max_reconnect_delay,
        )
        # Add jitter: random 0-250ms (Alchemy default)
        jitter_seconds = random.uniform(0, self.jitter_max_ms / 1000.0)
        return base_delay + jitter_seconds
    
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

                # Calculate exponential backoff delay
                delay = self._calculate_backoff(self._reconnect_count)

                logger.warning(
                    "websocket_disconnected",
                    error=str(e),
                    reconnect_attempt=self._reconnect_count,
                    next_retry_seconds=round(delay, 2),
                )

                if self._on_error:
                    await self._safe_callback(self._on_error, e)

                if self._running and self._reconnect_count < self.max_reconnect_attempts:
                    await asyncio.sleep(delay)

        if self._reconnect_count >= self.max_reconnect_attempts:
            logger.error(
                "max_reconnect_attempts_reached",
                total_attempts=self._reconnect_count,
            )
            # Call fallback if provided (e.g., switch to polling mode)
            if self._on_fallback:
                await self._safe_callback(self._on_fallback)
    
    async def _run_subscription(self) -> None:
        """Run a single WebSocket subscription session."""
        import websockets
        
        # Connection parameters for Alchemy reliability:
        # - ping_interval: Send ping every 30s to keep connection alive
        # - ping_timeout: Wait 10s for pong response
        # - close_timeout: Wait 5s for clean close
        async with websockets.connect(
            self.wss_url,
            ping_interval=30,
            ping_timeout=10,
            close_timeout=5,
        ) as ws:
            self._websocket = ws
            self._reconnect_count = 0  # Reset on successful connect
            
            logger.info(
                "websocket_connected",
                url=self.wss_url[:50] + "..." if len(self.wss_url) > 50 else self.wss_url,
            )

            # Subscribe to events using eth_subscribe
            # Subscribe to logs for both exchange contracts
            # CRITICAL: Filter by OrderFilled topic to reduce Alchemy CU consumption
            # Without topic filter, we receive ALL events (OrderFilled, OrderCancelled, etc.)
            # Each event costs ~40 CU, so filtering at subscription level is essential
            order_filled_topic = self._compute_event_topic()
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
                        "topics": [
                            order_filled_topic,  # Only OrderFilled events
                        ],
                    }
                ]
            }
            
            await ws.send(json.dumps(subscribe_msg))
            
            # Wait for subscription confirmation
            response = await ws.recv()
            response_data = json.loads(response)
            
            if "result" in response_data:
                subscription_id = response_data["result"]
                logger.info(
                    "subscription_confirmed",
                    subscription_id=subscription_id,
                    contracts=2,
                    topic_filter="OrderFilled",
                    cu_optimized=True,
                )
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
            log: Log event data from eth_subscription.
        """
        topics = log.get("topics", [])

        if not topics:
            return

        # Check if this is an OrderFilled event
        event_topic = topics[0] if topics else None
        expected_topic = self.ORDER_FILLED_TOPIC

        if event_topic != expected_topic:
            # Not an OrderFilled event, skip
            logger.debug(
                "skipping_non_order_filled_event",
                event_topic=event_topic[:20] if event_topic else None,
            )
            return

        try:
            # Parse the log event using our ParsedTrade class
            trade = ParsedTrade.from_log_event(log)

            if trade is None:
                logger.debug("trade_parsing_returned_none")
                return

            # Filter by size before expensive operations
            if trade.size_usd < self.min_trade_size_usd:
                self.trades_filtered += 1
                logger.debug(
                    "trade_filtered_by_size",
                    size_usd=float(trade.size_usd),
                    min_size=float(self.min_trade_size_usd),
                )
                return

            # Map token_id to market_id if enabled
            if self.enable_market_mapping:
                await self._map_trade_to_market(trade)

            self.trades_parsed += 1

            logger.info(
                "trade_detected",
                tx_hash=trade.transaction_hash[:16] + "...",
                maker=trade.maker[:12] + "...",
                taker=trade.taker[:12] + "...",
                side=trade.side,
                size_usd=float(trade.size_usd),
                price=float(trade.price),
                market_id=trade.market_id,
            )

            if self._on_trade:
                await self._safe_callback(self._on_trade, trade)

        except Exception as e:
            logger.warning("log_processing_error", error=str(e), exc_info=True)
            self.errors += 1

    async def _map_trade_to_market(self, trade: ParsedTrade) -> None:
        """Map token_id to market_id using IdentifierMapper.

        Args:
            trade: ParsedTrade to update with market_id.
        """
        mapper = self._get_identifier_mapper()
        if mapper is None:
            return

        try:
            # The relevant token_id depends on which side is the outcome token
            # If maker sells tokens (maker_asset_id != 0), use maker_asset_id
            # If taker sells tokens (taker_asset_id != 0), use taker_asset_id
            token_id = trade.maker_asset_id if trade.maker_asset_id != "0" else trade.taker_asset_id

            if token_id == "0":
                # No outcome token in this trade (shouldn't happen for valid OrderFilled)
                return

            # Look up market_id from token_id
            result = mapper.find_market_by_token(token_id)
            if result:
                trade.market_id = result.get("market_id")
                self.trades_mapped += 1
                logger.debug(
                    "mapped_token_to_market",
                    token_id=token_id[:20] + "..." if len(token_id) > 20 else token_id,
                    market_id=trade.market_id,
                )
            else:
                logger.debug(
                    "token_not_mapped",
                    token_id=token_id[:20] + "..." if len(token_id) > 20 else token_id,
                )

        except Exception as e:
            logger.debug("market_mapping_failed", error=str(e))
    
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
            "trades_mapped": self.trades_mapped,
            "trades_filtered": self.trades_filtered,
            "errors": self.errors,
            "reconnect_count": self._reconnect_count,
            "min_trade_size_usd": float(self.min_trade_size_usd),
            "market_mapping_enabled": self.enable_market_mapping,
        }
