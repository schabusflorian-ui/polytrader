"""
Real-time orderbook streaming service with WebSocket support.

Provides continuous orderbook updates, diff tracking, and trade execution monitoring.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable, Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.orderbook_utils import complement_orderbook, is_binary_no_outcome
from polytrader.data.polymarket import WebSocketClient
from polytrader.data.storage import (
    Database,
    MarketModel,
    OrderbookSnapshotRepository,
    OutcomeRepository,
    get_database,
)
from polytrader.observability import record_orderbook_streaming_skip
from sqlalchemy import or_

logger = get_logger(__name__)


@dataclass
class OrderbookDiff:
    """Orderbook differential - what changed from previous snapshot."""

    market_id: str
    outcome_id: str
    timestamp: datetime
    prev_snapshot: Optional[OrderbookSnapshot]
    current_snapshot: OrderbookSnapshot

    # Changes
    bid_price_change: Optional[Decimal] = None
    ask_price_change: Optional[Decimal] = None
    bid_depth_change: Optional[Decimal] = None
    ask_depth_change: Optional[Decimal] = None
    spread_change: Optional[Decimal] = None

    # New orders/cancellations (if tracked)
    new_bids: list[tuple[Decimal, Decimal]] = None  # (price, size)
    new_asks: list[tuple[Decimal, Decimal]] = None
    cancelled_bids: list[tuple[Decimal, Decimal]] = None
    cancelled_asks: list[tuple[Decimal, Decimal]] = None

    def __post_init__(self):
        """Calculate changes after initialization."""
        if self.prev_snapshot and self.current_snapshot:
            # Price changes
            if self.prev_snapshot.best_bid_price and self.current_snapshot.best_bid_price:
                self.bid_price_change = self.current_snapshot.best_bid_price - self.prev_snapshot.best_bid_price

            if self.prev_snapshot.best_ask_price and self.current_snapshot.best_ask_price:
                self.ask_price_change = self.current_snapshot.best_ask_price - self.prev_snapshot.best_ask_price

            # Depth changes
            if self.prev_snapshot.bid_depth and self.current_snapshot.bid_depth:
                self.bid_depth_change = self.current_snapshot.bid_depth - self.prev_snapshot.bid_depth

            if self.prev_snapshot.ask_depth and self.current_snapshot.ask_depth:
                self.ask_depth_change = self.current_snapshot.ask_depth - self.prev_snapshot.ask_depth

            # Spread change
            if self.prev_snapshot.spread and self.current_snapshot.spread:
                self.spread_change = self.current_snapshot.spread - self.prev_snapshot.spread


@dataclass
class TradeExecution:
    """Trade execution event."""

    market_id: str
    outcome_id: str
    timestamp: datetime
    side: str  # "BUY" or "SELL"
    price: Decimal
    size: Decimal
    trade_id: Optional[str] = None

    def is_buy(self) -> bool:
        """Check if trade is a buy."""
        return self.side == "BUY"

    def is_sell(self) -> bool:
        """Check if trade is a sell."""
        return self.side == "SELL"


class OrderbookStreamingService:
    """Service for real-time orderbook streaming."""

    def __init__(
        self,
        database: Optional[Database] = None,
        websocket_client: Optional[WebSocketClient] = None,
        max_snapshot_history: int = 1000,
    ) -> None:
        """Initialize streaming service.

        Args:
            database: Database instance (uses global if None).
            websocket_client: WebSocket client (creates new if None).
            max_snapshot_history: Maximum number of snapshots to keep in memory per market.
        """
        self.database = database or get_database()
        self.websocket_client = websocket_client or WebSocketClient()
        self.max_snapshot_history = max_snapshot_history

        # In-memory storage for recent snapshots (for diff calculation)
        # Key: (market_id, outcome_id) -> deque of OrderbookSnapshot
        self.snapshot_history: dict[tuple[str, str], deque[OrderbookSnapshot]] = {}

        # Track background DB store tasks to prevent silent GC
        self._store_tasks: set[asyncio.Task] = set()

        # Callbacks
        self.orderbook_handlers: list[Callable[[OrderbookSnapshot], None]] = []
        self.diff_handlers: list[Callable[[OrderbookDiff], None]] = []
        self.trade_handlers: list[Callable[[TradeExecution], None]] = []

        # Running state
        self.running = False
        self.subscribed_markets: set[tuple[str, str]] = set()

    def subscribe_orderbook(self, market_id: str, outcome_id: str) -> None:
        """Subscribe to orderbook updates for a market/outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (token ID).
        """
        key = (market_id, outcome_id)
        if key not in self.subscribed_markets:
            self.subscribed_markets.add(key)
            # Initialize history deque
            if key not in self.snapshot_history:
                self.snapshot_history[key] = deque(maxlen=self.max_snapshot_history)
            logger.info("orderbook_subscribed", market_id=market_id, outcome_id=outcome_id)

    def unsubscribe_orderbook(self, market_id: str, outcome_id: str) -> None:
        """Unsubscribe from orderbook updates.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
        """
        key = (market_id, outcome_id)
        if key in self.subscribed_markets:
            self.subscribed_markets.remove(key)
            logger.info("orderbook_unsubscribed", market_id=market_id, outcome_id=outcome_id)

    def register_orderbook_handler(self, handler: Callable[[OrderbookSnapshot], None]) -> None:
        """Register a callback for orderbook updates.

        Args:
            handler: Callback function receiving OrderbookSnapshot.
        """
        self.orderbook_handlers.append(handler)

    def register_diff_handler(self, handler: Callable[[OrderbookDiff], None]) -> None:
        """Register a callback for orderbook diffs.

        Args:
            handler: Callback function receiving OrderbookDiff.
        """
        self.diff_handlers.append(handler)

    def register_trade_handler(self, handler: Callable[[TradeExecution], None]) -> None:
        """Register a callback for trade executions.

        Args:
            handler: Callback function receiving TradeExecution.
        """
        self.trade_handlers.append(handler)

    async def start(self) -> None:
        """Start streaming orderbook updates via WebSocket."""
        if self.running:
            logger.warning("orderbook_streaming_already_running")
            return

        self.running = True

        # Connect to WebSocket
        try:
            await self.websocket_client.connect(channel="market")

            # Register WebSocket handlers
            self.websocket_client.orderbook_update_handler = self._handle_orderbook_update
            self.websocket_client.trade_update_handler = self._handle_trade_update

            # Subscribe to all markets
            for market_id, outcome_id in self.subscribed_markets:
                await self.websocket_client.subscribe_orderbook(market_id, outcome_id)

            logger.info("orderbook_streaming_started", markets_count=len(self.subscribed_markets), orderbook_streaming_id_resolution="v1")

            # Start message loop
            await self.websocket_client.listen()

        except Exception as e:
            logger.error("orderbook_streaming_failed", error=str(e), exc_info=True)
            self.running = False
            raise

    async def stop(self) -> None:
        """Stop streaming."""
        if not self.running:
            return

        self.running = False

        # Disconnect WebSocket
        if self.websocket_client:
            await self.websocket_client.disconnect()

        logger.info("orderbook_streaming_stopped")

    def _handle_orderbook_update(self, data: dict) -> None:
        """Handle orderbook update from WebSocket.

        Args:
            data: WebSocket message data.
        """
        try:
            # Parse orderbook data
            snapshot = self._parse_orderbook_data(data)

            if not snapshot:
                return

            key = (snapshot.market_id, snapshot.outcome_id)

            # Check if subscribed
            if key not in self.subscribed_markets:
                return

            # Calculate depth metrics
            snapshot.calculate_depth_metrics()

            # Get previous snapshot for diff calculation
            history = self.snapshot_history.get(key, deque())
            prev_snapshot = history[-1] if history else None

            # Calculate diff
            diff = OrderbookDiff(
                market_id=snapshot.market_id,
                outcome_id=snapshot.outcome_id,
                timestamp=snapshot.timestamp,
                prev_snapshot=prev_snapshot,
                current_snapshot=snapshot,
            )

            # Store snapshot in history
            history.append(snapshot)
            self.snapshot_history[key] = history

            # Store in database (async in background, tracked to prevent silent GC)
            task = asyncio.create_task(self._store_snapshot(snapshot))
            self._store_tasks.add(task)
            task.add_done_callback(self._store_tasks.discard)

            # Notify handlers
            for handler in self.orderbook_handlers:
                try:
                    handler(snapshot)
                except Exception as e:
                    logger.error("orderbook_handler_failed", error=str(e))

            for handler in self.diff_handlers:
                try:
                    handler(diff)
                except Exception as e:
                    logger.error("diff_handler_failed", error=str(e))

        except Exception as e:
            logger.error("orderbook_update_processing_failed", error=str(e), exc_info=True)

    def _handle_trade_update(self, data: dict) -> None:
        """Handle trade execution from WebSocket.

        Args:
            data: WebSocket message data.
        """
        try:
            # Parse trade execution data
            trade = self._parse_trade_data(data)

            if not trade:
                return

            key = (trade.market_id, trade.outcome_id)

            # Check if subscribed
            if key not in self.subscribed_markets:
                return

            # Notify handlers
            for handler in self.trade_handlers:
                try:
                    handler(trade)
                except Exception as e:
                    logger.error("trade_handler_failed", error=str(e))

            logger.debug(
                "trade_execution_received",
                market_id=trade.market_id,
                side=trade.side,
                price=str(trade.price),
                size=str(trade.size),
            )

        except Exception as e:
            logger.error("trade_update_processing_failed", error=str(e), exc_info=True)

    def _parse_orderbook_data(self, data: dict) -> Optional[OrderbookSnapshot]:
        """Parse orderbook data from WebSocket message.

        Polymarket WebSocket format (verified 2026-01-21):
        {
          "event_type": "book",
          "asset_id": "...",
          "market": "...",
          "timestamp": 1234567890,  // milliseconds
          "hash": "...",
          "bids": [{"price": "0.5", "size": "100"}, ...],
          "asks": [{"price": "0.51", "size": "50"}, ...]
        }

        Args:
            data: Raw WebSocket data from Polymarket.

        Returns:
            OrderbookSnapshot or None if parsing failed.
        """
        try:
            # Verify this is a book event
            if data.get("event_type") != "book":
                return None

            # Extract fields from Polymarket WebSocket message
            market_id = data.get("market")
            outcome_id = data.get("asset_id")  # Token ID

            if not market_id or not outcome_id:
                return None

            bids = data.get("bids", [])
            asks = data.get("asks", [])

            # Parse timestamp (milliseconds from Polymarket)
            timestamp_ms = data.get("timestamp")
            if timestamp_ms:
                timestamp = datetime.fromtimestamp(timestamp_ms / 1000.0, tz=timezone.utc)
            else:
                timestamp = datetime.now(timezone.utc)

            # Parse bids and asks
            parsed_bids = [{"price": Decimal(str(b["price"])), "size": Decimal(str(b["size"]))} for b in bids]
            parsed_asks = [{"price": Decimal(str(a["price"])), "size": Decimal(str(a["size"]))} for a in asks]

            # Sort: bids descending (best first), asks ascending (best first)
            parsed_bids.sort(key=lambda x: x["price"], reverse=True)
            parsed_asks.sort(key=lambda x: x["price"])

            # Get best bid/ask
            best_bid_price = parsed_bids[0]["price"] if parsed_bids else None
            best_bid_size = parsed_bids[0]["size"] if parsed_bids else None
            best_ask_price = parsed_asks[0]["price"] if parsed_asks else None
            best_ask_size = parsed_asks[0]["size"] if parsed_asks else None

            snapshot = OrderbookSnapshot(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=timestamp,
                best_bid_price=best_bid_price,
                best_bid_size=best_bid_size,
                best_ask_price=best_ask_price,
                best_ask_size=best_ask_size,
                bids=parsed_bids,
                asks=parsed_asks,
            )

            # Calculate spread and midpoint
            snapshot.spread = snapshot.calculate_spread()
            snapshot.midpoint = snapshot.calculate_midpoint()

            return snapshot

        except Exception as e:
            logger.error("orderbook_parsing_failed", error=str(e), data=data)
            return None

    def _parse_trade_data(self, data: dict) -> Optional[TradeExecution]:
        """Parse trade execution data from WebSocket message.

        Polymarket WebSocket format (verified 2026-01-21):
        {
          "event_type": "last_trade_price",
          "asset_id": "...",
          "market": "...",
          "side": "BUY" or "SELL",
          "price": "0.5",
          "size": "100",
          "timestamp": 1234567890,  // milliseconds
          "fee_rate_bps": 200
        }

        Args:
            data: Raw WebSocket data from Polymarket.

        Returns:
            TradeExecution or None if parsing failed.
        """
        try:
            # Verify this is a trade event
            if data.get("event_type") != "last_trade_price":
                return None

            market_id = data.get("market")
            outcome_id = data.get("asset_id")
            side = data.get("side", "").upper()
            price = Decimal(str(data.get("price", 0)))
            size = Decimal(str(data.get("size", 0)))
            
            # Parse timestamp (milliseconds from Polymarket)
            timestamp_ms = data.get("timestamp")
            if timestamp_ms:
                timestamp = datetime.fromtimestamp(timestamp_ms / 1000.0, tz=timezone.utc)
            else:
                timestamp = datetime.now(timezone.utc)

            # Note: id field not present in last_trade_price events
            # Use timestamp as unique identifier
            trade_id = f"{market_id}_{outcome_id}_{timestamp_ms}"

            if not market_id or not outcome_id or not side:
                return None

            return TradeExecution(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=timestamp,
                side=side,
                price=price,
                size=size,
                trade_id=trade_id,
            )

        except Exception as e:
            logger.error("trade_parsing_failed", error=str(e), data=data)
            return None

    async def _store_snapshot(self, snapshot: OrderbookSnapshot) -> None:
        """Store snapshot in database.

        Resolves WebSocket identifiers (condition_id, token_id) to DB market_id and
        outcome_id so orderbook_snapshots FKs are satisfied. Skips persist if market
        or outcome is not in DB (avoids FK violations).

        Offloads sync DB I/O to a thread to avoid blocking the async event loop.
        """
        try:
            await asyncio.to_thread(self._store_snapshot_sync, snapshot)
        except Exception as e:
            logger.error("snapshot_storage_failed", error=str(e))

    def _store_snapshot_sync(self, snapshot: OrderbookSnapshot) -> None:
        """Sync implementation of snapshot storage (runs in thread pool)."""
        with self.database.session() as session:
            # Resolve market: WebSocket "market" is condition_id; we need markets.id
            market = session.query(MarketModel).filter(
                or_(
                    MarketModel.id == snapshot.market_id,
                    MarketModel.condition_id == snapshot.market_id,
                )
            ).first()
            if not market:
                logger.info(
                    "orderbook_stream_skip_market_not_found",
                    market_id=snapshot.market_id[:32] + "..." if len(snapshot.market_id) > 32 else snapshot.market_id,
                )
                record_orderbook_streaming_skip("market_not_found", wire_id=snapshot.market_id)
                return
            db_market_id = market.id
            if str(market.id).strip().lower().startswith("0x"):
                logger.info(
                    "orderbook_stream_skip_market_not_canonicalized",
                    market_id=market.id[:32] + "..." if len(market.id) > 32 else market.id,
                )
                record_orderbook_streaming_skip("market_not_canonicalized", wire_id=market.id)
                return
            # Resolve outcome: WebSocket "asset_id" is token_id; we need outcomes.id
            outcome_repo = OutcomeRepository(session)
            db_outcome = outcome_repo.get_by_clob_token_id(snapshot.outcome_id)
            if not db_outcome or db_outcome.market_id != db_market_id:
                logger.info(
                    "orderbook_stream_skip_outcome_not_found",
                    market_id=db_market_id[:32] + "..." if len(db_market_id) > 32 else db_market_id,
                    outcome_id=snapshot.outcome_id[:32] + "..." if len(str(snapshot.outcome_id)) > 32 else snapshot.outcome_id,
                )
                record_orderbook_streaming_skip("outcome_not_found", wire_id=snapshot.outcome_id)
                return
            db_outcome_id = db_outcome.id
            snapshot_for_db = snapshot.model_copy(
                update={"market_id": db_market_id, "outcome_id": db_outcome_id}
            )
            # Complement prices for binary No outcomes (CLOB is priced in Yes terms)
            if is_binary_no_outcome(db_outcome.name, market.market_type):
                snapshot_for_db = complement_orderbook(snapshot_for_db)
            repo = OrderbookSnapshotRepository(session)
            repo.create(snapshot_for_db)

    def get_latest_snapshot(self, market_id: str, outcome_id: str) -> Optional[OrderbookSnapshot]:
        """Get latest orderbook snapshot from memory.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            Latest snapshot or None if not available.
        """
        key = (market_id, outcome_id)
        history = self.snapshot_history.get(key)
        return history[-1] if history else None

    def get_snapshot_history(
        self, market_id: str, outcome_id: str, limit: int = 100
    ) -> list[OrderbookSnapshot]:
        """Get recent snapshot history from memory.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            limit: Maximum number of snapshots to return.

        Returns:
            List of recent snapshots (newest first).
        """
        key = (market_id, outcome_id)
        history = self.snapshot_history.get(key, deque())
        # Return newest first
        return list(reversed(list(history)))[:limit]
