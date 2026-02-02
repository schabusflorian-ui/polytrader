"""
Polygon Event Subscriber for real-time trade detection.

Subscribes to CTF Exchange OrderFilled events via Polygon WebSocket RPC
to detect new traders as they execute trades on-chain.

Features:
- WebSocket subscription to OrderFilled events
- Automatic reconnection with exponential backoff
- Event decoding from raw log data
- Trade normalization (USDC amounts, token IDs)
- Dual contract support (current + legacy exchanges)

Usage:
    subscriber = PolygonEventSubscriber(wss_url="wss://polygon-mainnet.g.alchemy.com/v2/KEY")
    
    async def handle_trade(trade: ParsedTrade):
        print(f"New trade: {trade.maker} <-> {trade.taker}, ${trade.usd_value}")
    
    await subscriber.subscribe(on_trade=handle_trade)
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Callable, Optional, List, Any, Dict
from enum import Enum

from polytrader.core.logging import get_logger
from polytrader.core.config import get_settings

logger = get_logger(__name__)


# USDC has 6 decimals
USDC_DECIMALS = 6
# Outcome tokens have 6 decimals on Polymarket
TOKEN_DECIMALS = 6


class TradeSide(Enum):
    """Trade side from perspective of detected address."""
    BUY = "buy"
    SELL = "sell"
    UNKNOWN = "unknown"


@dataclass
class ParsedTrade:
    """A parsed trade from OrderFilled event."""
    
    # Transaction info
    tx_hash: str
    block_number: int
    log_index: int
    timestamp: datetime
    
    # Participants
    maker: str
    taker: str
    
    # Assets
    maker_asset_id: str  # Asset ID maker is giving
    taker_asset_id: str  # Asset ID taker is giving
    
    # Amounts (normalized to human-readable)
    maker_amount: Decimal  # Amount maker gave
    taker_amount: Decimal  # Amount taker gave
    fee: Decimal
    
    # Derived fields
    usd_value: Decimal  # Trade value in USD
    price: float  # Price per token (if determinable)
    side: TradeSide  # Buy or sell (if determinable)
    
    # Contract
    exchange_contract: str  # Which exchange (current vs legacy)
    
    def is_maker_giving_usdc(self) -> bool:
        """Check if maker is giving USDC (asset ID = 0)."""
        return self.maker_asset_id == "0"
    
    def is_taker_giving_usdc(self) -> bool:
        """Check if taker is giving USDC (asset ID = 0)."""
        return self.taker_asset_id == "0"
    
    def get_buyer(self) -> str:
        """Get the buyer address (who received outcome tokens)."""
        if self.is_maker_giving_usdc():
            return self.maker  # Maker gave USDC, got tokens
        elif self.is_taker_giving_usdc():
            return self.taker  # Taker gave USDC, got tokens
        return self.taker  # Default: taker is buyer
    
    def get_seller(self) -> str:
        """Get the seller address (who gave outcome tokens)."""
        if self.is_maker_giving_usdc():
            return self.taker  # Taker gave tokens
        elif self.is_taker_giving_usdc():
            return self.maker  # Maker gave tokens
        return self.maker  # Default: maker is seller
    
    def get_outcome_token_id(self) -> str:
        """Get the outcome token ID being traded."""
        if self.is_maker_giving_usdc():
            return self.taker_asset_id
        elif self.is_taker_giving_usdc():
            return self.maker_asset_id
        return self.maker_asset_id  # Default


class PolygonEventSubscriber:
    """
    Real-time subscriber for Polygon CTF Exchange events.
    
    Connects to Polygon via WebSocket and subscribes to OrderFilled
    events from both current and legacy CTF Exchange contracts.
    
    Attributes:
        wss_url: Polygon WebSocket RPC URL
        http_url: Polygon HTTP RPC URL (for historical queries)
        on_trade: Callback for new trades
        reconnect_delay: Seconds to wait before reconnecting
        max_reconnect_attempts: Maximum reconnection attempts
    """
    
    def __init__(
        self,
        wss_url: Optional[str] = None,
        http_url: Optional[str] = None,
        reconnect_delay: float = 5.0,
        max_reconnect_attempts: int = 10,
    ):
        """
        Initialize the event subscriber.
        
        Args:
            wss_url: Polygon WebSocket URL (defaults to config)
            http_url: Polygon HTTP URL (defaults to config)
            reconnect_delay: Base delay for reconnection
            max_reconnect_attempts: Max attempts before giving up
        """
        settings = get_settings()
        
        self.wss_url = wss_url or settings.polygon_wss_url
        self.http_url = http_url or settings.polygon_http_url
        self.reconnect_delay = reconnect_delay
        self.max_reconnect_attempts = max_reconnect_attempts
        
        # Contract addresses from config
        self.exchange_current = settings.ctf_exchange_current
        self.exchange_legacy = settings.ctf_exchange_legacy
        
        # State
        self._running = False
        self._subscription_ids: List[str] = []
        self._reconnect_count = 0
        self._on_trade_callback: Optional[Callable[[ParsedTrade], Any]] = None
        self._on_error_callback: Optional[Callable[[Exception], Any]] = None
        
        # Statistics
        self.stats = {
            "events_received": 0,
            "trades_parsed": 0,
            "parse_errors": 0,
            "reconnections": 0,
        }
        
        self.logger = logger
    
    async def subscribe(
        self,
        on_trade: Callable[[ParsedTrade], Any],
        on_error: Optional[Callable[[Exception], Any]] = None,
    ) -> None:
        """
        Start subscribing to OrderFilled events.
        
        Args:
            on_trade: Async callback for each parsed trade
            on_error: Optional callback for errors
        """
        if not self.wss_url:
            raise ValueError(
                "Polygon WebSocket URL not configured. "
                "Set POLYGON_WSS_URL environment variable or polygon_wss_url in config."
            )
        
        self._on_trade_callback = on_trade
        self._on_error_callback = on_error
        self._running = True
        
        self.logger.info(
            "polygon_subscriber_starting",
            wss_url=self.wss_url[:50] + "..." if len(self.wss_url) > 50 else self.wss_url,
            contracts=[self.exchange_current[:10], self.exchange_legacy[:10]],
        )
        
        while self._running and self._reconnect_count < self.max_reconnect_attempts:
            try:
                await self._connect_and_subscribe()
            except Exception as e:
                self._reconnect_count += 1
                self.stats["reconnections"] += 1
                
                if self._on_error_callback:
                    try:
                        result = self._on_error_callback(e)
                        if asyncio.iscoroutine(result):
                            await result
                    except Exception:
                        pass
                
                self.logger.error(
                    "polygon_subscription_error",
                    error=str(e),
                    reconnect_count=self._reconnect_count,
                    max_attempts=self.max_reconnect_attempts,
                )
                
                if self._running and self._reconnect_count < self.max_reconnect_attempts:
                    delay = self.reconnect_delay * (2 ** min(self._reconnect_count, 5))
                    self.logger.info("reconnecting_in_seconds", delay=delay)
                    await asyncio.sleep(delay)
        
        if self._reconnect_count >= self.max_reconnect_attempts:
            self.logger.error("max_reconnect_attempts_reached")
    
    async def _connect_and_subscribe(self) -> None:
        """Connect to WebSocket and subscribe to events."""
        try:
            from web3 import AsyncWeb3
            from web3.providers import WebSocketProvider
        except ImportError:
            raise ImportError("web3 package not installed. Run: pip install web3>=7.0.0")
        
        self.logger.info("connecting_to_polygon_websocket")
        
        async with AsyncWeb3(WebSocketProvider(self.wss_url)) as w3:
            self._reconnect_count = 0  # Reset on successful connection
            
            chain_id = await w3.eth.chain_id
            self.logger.info(
                "polygon_websocket_connected",
                chain_id=chain_id,
            )
            
            # Subscribe to logs from both exchange contracts
            subscription_params = {
                "address": [self.exchange_current, self.exchange_legacy],
            }
            
            subscription_id = await w3.eth.subscribe("logs", subscription_params)
            self._subscription_ids.append(subscription_id)
            
            self.logger.info(
                "subscribed_to_logs",
                subscription_id=subscription_id,
                addresses=[self.exchange_current[:10], self.exchange_legacy[:10]],
            )
            
            # Process incoming events
            async for event in w3.socket.process_subscriptions():
                if not self._running:
                    break
                
                try:
                    await self._handle_event(event)
                except Exception as e:
                    self.stats["parse_errors"] += 1
                    self.logger.debug("event_parse_error", error=str(e))
    
    async def _handle_event(self, event: Dict[str, Any]) -> None:
        """Handle a raw log event from subscription."""
        self.stats["events_received"] += 1
        
        # Extract the result from subscription notification
        if "result" not in event:
            return
        
        log = event["result"]
        
        # Check if this is an OrderFilled event (has topics)
        topics = log.get("topics", [])
        if not topics:
            return
        
        # Parse the OrderFilled event
        trade = await self._parse_order_filled(log)
        
        if trade:
            self.stats["trades_parsed"] += 1
            
            # Invoke callback
            if self._on_trade_callback:
                try:
                    result = self._on_trade_callback(trade)
                    if asyncio.iscoroutine(result):
                        await result
                except Exception as e:
                    self.logger.error("trade_callback_error", error=str(e))
    
    async def _parse_order_filled(self, log: Dict[str, Any]) -> Optional[ParsedTrade]:
        """
        Parse OrderFilled event from raw log.
        
        OrderFilled event structure:
        - topics[0]: Event signature hash
        - topics[1]: orderHash (indexed)
        - topics[2]: maker address (indexed)
        - topics[3]: taker address (indexed)
        - data: makerAssetId, takerAssetId, makerAmountFilled, takerAmountFilled, fee
        """
        try:
            topics = log.get("topics", [])
            data = log.get("data", "0x")
            
            if len(topics) < 4:
                return None
            
            # Convert topics to strings if they're bytes
            topics = [t.hex() if isinstance(t, bytes) else str(t) for t in topics]
            
            # Extract indexed parameters from topics
            # Topics are hex strings, addresses are 20 bytes padded to 32
            maker_topic = topics[2]
            taker_topic = topics[3]
            
            # Handle both "0x..." format and raw hex
            if maker_topic.startswith("0x"):
                maker = "0x" + maker_topic[-40:]
            else:
                maker = "0x" + maker_topic[-40:]
            
            if taker_topic.startswith("0x"):
                taker = "0x" + taker_topic[-40:]
            else:
                taker = "0x" + taker_topic[-40:]
            
            # Decode data (non-indexed parameters)
            if isinstance(data, bytes):
                data_hex = data.hex()
            else:
                data_hex = data[2:] if data.startswith("0x") else data
            
            if len(data_hex) < 320:  # 5 * 64 hex chars for 5 uint256
                return None
            
            # Parse uint256 values from data
            maker_asset_id = str(int(data_hex[0:64], 16))
            taker_asset_id = str(int(data_hex[64:128], 16))
            maker_amount_raw = int(data_hex[128:192], 16)
            taker_amount_raw = int(data_hex[192:256], 16)
            fee_raw = int(data_hex[256:320], 16)
            
            # Normalize amounts
            maker_amount = Decimal(maker_amount_raw) / Decimal(10 ** TOKEN_DECIMALS)
            taker_amount = Decimal(taker_amount_raw) / Decimal(10 ** TOKEN_DECIMALS)
            fee = Decimal(fee_raw) / Decimal(10 ** USDC_DECIMALS)
            
            # Calculate USD value and price
            if maker_asset_id == "0":
                # Maker gave USDC, taker gave tokens
                usd_value = maker_amount
                price = float(maker_amount / taker_amount) if taker_amount > 0 else 0.0
                side = TradeSide.BUY
            elif taker_asset_id == "0":
                # Taker gave USDC, maker gave tokens
                usd_value = taker_amount
                price = float(taker_amount / maker_amount) if maker_amount > 0 else 0.0
                side = TradeSide.SELL
            else:
                # Token for token swap (unusual)
                usd_value = Decimal("0")
                price = 0.0
                side = TradeSide.UNKNOWN
            
            # Get contract address
            contract_address = log.get("address", "")
            if isinstance(contract_address, bytes):
                contract_address = "0x" + contract_address.hex()
            contract_address = contract_address.lower()
            
            # Get block number
            block_num = log.get("blockNumber", 0)
            if isinstance(block_num, str):
                block_num = int(block_num, 16) if block_num.startswith("0x") else int(block_num)
            
            # Get log index
            log_idx = log.get("logIndex", 0)
            if isinstance(log_idx, str):
                log_idx = int(log_idx, 16) if log_idx.startswith("0x") else int(log_idx)
            
            # Get tx hash
            tx_hash = log.get("transactionHash", "")
            if isinstance(tx_hash, bytes):
                tx_hash = "0x" + tx_hash.hex()
            
            return ParsedTrade(
                tx_hash=tx_hash,
                block_number=block_num,
                log_index=log_idx,
                timestamp=datetime.utcnow(),
                maker=maker.lower(),
                taker=taker.lower(),
                maker_asset_id=maker_asset_id,
                taker_asset_id=taker_asset_id,
                maker_amount=maker_amount,
                taker_amount=taker_amount,
                fee=fee,
                usd_value=usd_value,
                price=price,
                side=side,
                exchange_contract=contract_address,
            )
            
        except Exception as e:
            self.logger.debug("parse_order_filled_error", error=str(e))
            return None
    
    def stop(self) -> None:
        """Stop the subscription."""
        self._running = False
        self.logger.info("polygon_subscriber_stopping")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get subscriber statistics."""
        return {
            **self.stats,
            "is_running": self._running,
            "reconnect_count": self._reconnect_count,
            "subscription_count": len(self._subscription_ids),
        }
    
    async def get_historical_trades(
        self,
        from_block: int,
        to_block: Optional[int] = None,
        limit: int = 1000,
    ) -> List[ParsedTrade]:
        """
        Get historical trades from past blocks.
        
        Uses eth_getLogs to fetch historical OrderFilled events.
        
        Args:
            from_block: Starting block number
            to_block: Ending block (defaults to latest)
            limit: Maximum trades to return
            
        Returns:
            List of parsed trades
        """
        try:
            from web3 import AsyncWeb3
            from web3.providers import AsyncHTTPProvider
        except ImportError:
            raise ImportError("web3 package not installed")
        
        async with AsyncWeb3(AsyncHTTPProvider(self.http_url)) as w3:
            if to_block is None:
                to_block = await w3.eth.block_number
            
            # Query logs
            logs = await w3.eth.get_logs({
                "fromBlock": from_block,
                "toBlock": to_block,
                "address": [self.exchange_current, self.exchange_legacy],
            })
            
            trades = []
            for log in logs[:limit]:
                trade = await self._parse_order_filled(dict(log))
                if trade:
                    trades.append(trade)
            
            return trades


# Convenience function
async def create_polygon_subscriber(
    wss_url: Optional[str] = None,
) -> PolygonEventSubscriber:
    """
    Create and return a configured Polygon event subscriber.
    
    Args:
        wss_url: Optional WebSocket URL override
        
    Returns:
        Configured PolygonEventSubscriber
    """
    return PolygonEventSubscriber(wss_url=wss_url)
