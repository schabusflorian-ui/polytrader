"""
Real-time ingestion service.

Ingests real-time updates from WebSocket into database.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from typing import Callable, Optional

from polytrader.core.config import get_settings
from polytrader.core.latency_tracker import get_latency_tracker
from polytrader.core.logging import get_logger, sampled_debug
from polytrader.core.price_message_parsing import parse_orderbook_message, parse_price_message
from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService
from polytrader.data.ingestion.pipeline_monitor import PipelineMonitor
from polytrader.data.polymarket import CLOBClient, GammaClient, WebSocketClient
from polytrader.data.storage import Database, OrderbookSnapshotRepository, OutcomeRepository, get_database
from polytrader.observability import record_realtime_ingestion_skip

logger = get_logger(__name__)


class RealtimeIngestionService:
    """Service for ingesting real-time WebSocket updates."""

    def __init__(
        self,
        database: Optional[Database] = None,
        monitor: Optional[PipelineMonitor] = None,
        websocket_client: Optional[WebSocketClient] = None,
    ) -> None:
        """Initialize real-time ingestion service.

        Args:
            database: Database instance (uses global if None).
            monitor: Pipeline monitor (creates default if None).
            websocket_client: Existing WebSocket client to reuse. If provided,
                the service subscribes on this client without creating a new
                connection or starting a listen loop.
        """
        self.database = database or get_database()
        self.websocket_client: Optional[WebSocketClient] = websocket_client
        self._owns_websocket = websocket_client is None
        self.running = False
        self._listen_task: Optional[asyncio.Task] = None
        self._external_price_callback = None
        self._external_orderbook_callback = None
        self.monitor = monitor or PipelineMonitor(
            stale_threshold_seconds=get_settings().pipeline_stale_threshold_seconds
        )
        # Cache wire market_id (e.g. condition_id 0x...) -> numeric for heartbeat subscription_id alignment
        self._market_id_resolve_cache: OrderedDict[str, str] = OrderedDict()
        self._market_id_resolve_cache_max = 1000

        # Heartbeat skip tracking: counts messages where market_id normalization failed.
        # This is a SESSION-TOTAL counter (never resets during service lifetime).
        # High counts indicate markets missing from DB - check market discovery service.
        # INFO log emitted every 300s to surface issue without DEBUG logging.
        self._heartbeat_skip_count = 0
        self._last_heartbeat_skip_info_log_at: float = 0.0
        self._heartbeat_skip_info_interval_seconds = 300.0

        # Latency tracking for component-level measurement
        self.latency_tracker = get_latency_tracker()

        # Shared orderbook ingestion service — reuse clients + connection pools across messages
        self._orderbook_service = OrderbookIngestionService(
            database=self.database,
            clob_client=CLOBClient(),
            gamma_client=GammaClient(),
        )

        # Per-outcome write throttle: outcome_id -> last write timestamp (monotonic).
        # Prevents flooding DB with orderbook writes for rapidly-updating markets.
        self._orderbook_write_timestamps: dict[str, float] = {}
        self._orderbook_write_interval_seconds = 10.0

    def _normalize_market_id_for_heartbeat(self, market_id: Optional[str]) -> Optional[str]:
        """Resolve wire market_id (e.g. condition_id 0x...) to numeric for subscription_id alignment with register."""
        if not market_id or not str(market_id).strip().lower().startswith("0x"):
            return market_id
        cache = self._market_id_resolve_cache
        if market_id in cache:
            return cache[market_id]
        resolved = self._resolve_market_id_sync(market_id)
        if resolved is not None:
            if len(cache) >= self._market_id_resolve_cache_max:
                cache.popitem(last=False)
            cache[market_id] = resolved
        return resolved

    def _resolve_market_id_sync(self, market_id: str) -> Optional[str]:
        """Resolve market ID via sync session (called from thread pool in async context)."""
        with self.database.session() as session:
            from polytrader.data.storage.repositories import MarketRepository
            return MarketRepository(session).resolve_to_db_market_id(market_id)

    async def _normalize_market_id_async(self, market_id: Optional[str]) -> Optional[str]:
        """Async version of _normalize_market_id_for_heartbeat (runs DB lookup in thread pool)."""
        if not market_id or not str(market_id).strip().lower().startswith("0x"):
            return market_id
        cache = self._market_id_resolve_cache
        if market_id in cache:
            return cache[market_id]
        resolved = await asyncio.to_thread(self._resolve_market_id_sync, market_id)
        if resolved is not None:
            if len(cache) >= self._market_id_resolve_cache_max:
                cache.popitem(last=False)
            cache[market_id] = resolved
        return resolved

    async def start(
        self,
        market_outcomes: list[tuple[str, str]],
        on_price_update: Optional[Callable] = None,
        on_orderbook_update: Optional[Callable] = None,
        on_order_update: Optional[Callable] = None,
    ) -> None:
        """Start real-time ingestion service.

        Args:
            market_outcomes: List of (market_id, outcome_id) tuples to subscribe to.
            on_price_update: Optional callback for price updates.
            on_orderbook_update: Optional callback for orderbook updates.
            on_order_update: Optional callback for order status updates.
        """
        # Use existing WebSocket if provided, otherwise create and connect a new one
        if self._owns_websocket:
            self.websocket_client = WebSocketClient()
            await self.websocket_client.connect(channel="market")

        # Store external callbacks for forwarding
        self._external_price_callback = on_price_update
        self._external_orderbook_callback = on_orderbook_update

        # Set generic order update handler
        if on_order_update:
            self.websocket_client.order_update_handler = on_order_update
        else:
            self.websocket_client.order_update_handler = self._handle_order_update

        # Register subscriptions with heartbeat monitor.
        # Subscription ID must match between register and record_message.
        # Normalize market_id to numeric (if hex condition_id) so IDs align with record_message calls.
        for market_id, outcome_id in market_outcomes:
            # Normalize market_id for subscription ID consistency
            normalized_mid = self._normalize_market_id_for_heartbeat(market_id)
            subscription_id = normalized_mid or market_id

            self.monitor.heartbeat.register(f"price:{subscription_id}:{outcome_id}")
            self.monitor.heartbeat.register(f"orderbook:{subscription_id}:{outcome_id}")

        # Subscribe using batched messages to avoid flooding the connection.
        # Polymarket delivers all event types (price, orderbook, trade) for
        # subscribed assets — one wire subscription covers both price and
        # orderbook callbacks.  We collect unique outcome_ids, send them in
        # batches of 50, and register per-subscription callbacks locally.
        BATCH_SIZE = 50
        unique_outcome_ids: list[str] = []
        seen_outcomes: set[str] = set()
        subscriptions_meta: list[dict] = []

        for market_id, outcome_id in market_outcomes:
            # Collect unique asset_ids for the wire message
            if outcome_id not in seen_outcomes:
                unique_outcome_ids.append(outcome_id)
                seen_outcomes.add(outcome_id)

            # Register both price and orderbook callbacks for client-side routing
            subscriptions_meta.append({
                "subscription_id": f"price:{market_id}:{outcome_id}",
                "callback": self._handle_price_update,
            })
            subscriptions_meta.append({
                "subscription_id": f"orderbook:{market_id}:{outcome_id}",
                "callback": self._handle_orderbook_update,
            })

        # Send batched subscription messages
        for i in range(0, len(unique_outcome_ids), BATCH_SIZE):
            batch_ids = unique_outcome_ids[i : i + BATCH_SIZE]
            # Gather meta entries whose outcome_id is in this batch
            batch_meta = [
                m for m in subscriptions_meta
                if any(m["subscription_id"].endswith(f":{oid}") for oid in batch_ids)
            ]
            await self.websocket_client.subscribe_batch(batch_ids, batch_meta)
            # Small throttle between batches
            if i + BATCH_SIZE < len(unique_outcome_ids):
                await asyncio.sleep(0.1)

        logger.info(
            "realtime_subscriptions_batched",
            unique_assets=len(unique_outcome_ids),
            messages_sent=(len(unique_outcome_ids) + BATCH_SIZE - 1) // BATCH_SIZE,
            total_callbacks=len(subscriptions_meta),
        )

        self.running = True

        # Start pipeline monitor
        await self.monitor.start()

        logger.info("realtime_ingestion_started", subscriptions=len(market_outcomes))

        # Start listening in background only if we own the WebSocket.
        # When a shared client is provided, the caller manages the listen loop.
        if self._owns_websocket:
            self._listen_task = asyncio.create_task(self.websocket_client.listen())

    async def _handle_price_update(self, data: dict) -> None:
        """Handle price update from WebSocket.

        Args:
            data: Price update data.
        """
        t0 = time.monotonic()

        # Component: Message parsing
        with self.latency_tracker.measure_component("websocket_message_parse"):
            market_id, outcome_id, price = parse_price_message(data)

        if not all([market_id, outcome_id, price]):
            logger.debug(
                "price_update_missing_fields",
                has_market=market_id is not None,
                has_outcome=outcome_id is not None,
                has_price=price is not None,
                data_keys=list(data.keys())[:10]
            )
            return

        # Normalize wire market_id (e.g. condition_id) to numeric so subscription_id matches register (Option B alignment).
        normalized_mid = await self._normalize_market_id_async(market_id)
        sub_id = f"price:{normalized_mid or market_id}:{outcome_id}"
        if normalized_mid is None and market_id and str(market_id).strip().lower().startswith("0x"):
            self._heartbeat_skip_count += 1
            logger.debug(
                "heartbeat_skip_unresolved_market",
                wire_id=market_id,
                stream="price",
            )
            record_realtime_ingestion_skip("heartbeat_unresolved_market", wire_id=market_id)
            _now = time.monotonic()
            if _now - self._last_heartbeat_skip_info_log_at >= self._heartbeat_skip_info_interval_seconds:
                logger.info(
                    "heartbeat_skipped_unresolved_market",
                    total_skips=self._heartbeat_skip_count,
                    stream="price",
                    hint="condition_id in message not resolved to numeric DB id; subscription_health_check may stay 100% stale",
                )
                self._last_heartbeat_skip_info_log_at = _now
        else:
            self.monitor.record_message("price", sub_id)

        try:
            from decimal import Decimal

            price_decimal = Decimal(str(price))

            # Component: Database update (run sync DB ops in thread pool to avoid blocking event loop)
            with self.latency_tracker.measure_component("websocket_db_update"):
                await asyncio.to_thread(self._update_price_sync, outcome_id, price_decimal)

            latency_ms = (time.monotonic() - t0) * 1000
            self.monitor.record_latency("price", latency_ms)
            # Use 1% sampling to avoid Railway rate limiting while maintaining visibility
            sampled_debug(logger, "price_updated", market_id=market_id, outcome_id=outcome_id, price=str(price_decimal))

            # Component: External callback invocation
            if self._external_price_callback:
                with self.latency_tracker.measure_component("websocket_callback_invoke"):
                    try:
                        # Pass the data with normalized fields
                        callback_data = {
                            "market": market_id,
                            "outcome_id": outcome_id,
                            "price": float(price),
                            "timestamp": data.get("timestamp"),
                        }
                        await self._external_price_callback(callback_data)
                    except Exception as callback_error:
                        logger.debug("external_price_callback_error", error=str(callback_error))

        except Exception as e:
            self.monitor.record_error(sub_id, str(e))
            logger.error(
                "price_update_failed",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
            )

    async def _handle_orderbook_update(self, data: dict) -> None:
        """Handle orderbook update from WebSocket.

        Args:
            data: Orderbook update data.
        """
        t0 = time.monotonic()

        # Component: Message parsing
        with self.latency_tracker.measure_component("websocket_message_parse"):
            market_id, outcome_id = parse_orderbook_message(data)

        if not all([market_id, outcome_id]):
            logger.debug(
                "subscription_heartbeat_skipped",
                stream="orderbook",
                reason="missing market_id or outcome_id",
                has_market=market_id is not None,
                has_outcome=outcome_id is not None,
                data_keys=list(data.keys())[:12],
            )
            return

        # Normalize wire market_id (e.g. condition_id) to numeric so subscription_id matches register (Option B alignment).
        normalized_mid = await self._normalize_market_id_async(market_id)
        sub_id = f"orderbook:{normalized_mid or market_id}:{outcome_id}"
        if normalized_mid is None and market_id and str(market_id).strip().lower().startswith("0x"):
            self._heartbeat_skip_count += 1
            logger.debug(
                "heartbeat_skip_unresolved_market",
                wire_id=market_id,
                stream="orderbook",
            )
            record_realtime_ingestion_skip("heartbeat_unresolved_market", wire_id=market_id)
            _now = time.monotonic()
            if _now - self._last_heartbeat_skip_info_log_at >= self._heartbeat_skip_info_interval_seconds:
                logger.info(
                    "heartbeat_skipped_unresolved_market",
                    total_skips=self._heartbeat_skip_count,
                    stream="orderbook",
                    hint="condition_id in message not resolved to numeric DB id; subscription_health_check may stay 100% stale",
                )
                self._last_heartbeat_skip_info_log_at = _now
        else:
            self.monitor.record_message("orderbook", sub_id)

        # Diagnostic: log WS message keys once to verify bids/asks presence (remove after verification)
        if not getattr(self, "_ws_keys_logged", False):
            self._ws_keys_logged = True
            bids_sample = data.get("bids", [])[:2] if isinstance(data.get("bids"), list) else None
            asks_sample = data.get("asks", [])[:2] if isinstance(data.get("asks"), list) else None
            logger.warning(
                "ws_orderbook_message_keys_diagnostic",
                keys=sorted(data.keys()),
                has_bids="bids" in data,
                has_asks="asks" in data,
                bids_count=len(data.get("bids", [])) if isinstance(data.get("bids"), list) else 0,
                asks_count=len(data.get("asks", [])) if isinstance(data.get("asks"), list) else 0,
                bids_sample=bids_sample,
                asks_sample=asks_sample,
                event_type=data.get("event_type"),
            )

        # Throttle: skip DB write if we wrote this outcome recently
        last_write = self._orderbook_write_timestamps.get(outcome_id, 0.0)
        if (t0 - last_write) < self._orderbook_write_interval_seconds:
            return

        try:
            # Component: Database update (run sync DB ops in thread pool to avoid blocking event loop)
            with self.latency_tracker.measure_component("websocket_db_update"):
                await asyncio.to_thread(self._orderbook_service.ingest_snapshot, market_id, outcome_id)

            self._orderbook_write_timestamps[outcome_id] = time.monotonic()
            latency_ms = (time.monotonic() - t0) * 1000
            self.monitor.record_latency("orderbook", latency_ms)
            logger.debug("orderbook_updated", market_id=market_id, outcome_id=outcome_id, latency_ms=round(latency_ms, 1))

        except Exception as e:
            self.monitor.record_error(sub_id, str(e))
            logger.error(
                "orderbook_update_failed",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
            )

    async def _handle_order_update(self, data: dict) -> None:
        """Handle order status update from WebSocket.

        Args:
            data: Order update data.
        """
        order_id = data.get("orderId") or data.get("order_id")
        status = data.get("status")

        if not order_id or not status:
            return

        try:
            from polytrader.core.types import OrderStatus
            from polytrader.execution.polymarket.execution_service import PolymarketExecutionService

            execution_service = PolymarketExecutionService(database=self.database)

            # Map broker status to OrderStatus enum
            status_map = {
                "OPEN": OrderStatus.PENDING,
                "FILLED": OrderStatus.FILLED,
                "PARTIALLY_FILLED": OrderStatus.PARTIALLY_FILLED,
                "CANCELLED": OrderStatus.CANCELLED,
                "REJECTED": OrderStatus.REJECTED,
            }

            broker_status = status.upper()
            new_status = status_map.get(broker_status)

            if new_status:
                await asyncio.to_thread(
                    self._update_order_status_sync, execution_service, order_id, new_status
                )

        except Exception as e:
            logger.error(
                "order_update_failed",
                order_id=order_id,
                error=str(e),
            )

    def _update_price_sync(self, outcome_id: str, price_decimal) -> None:
        """Update outcome price and positions in a sync session (called from thread pool)."""
        with self.database.session() as session:
            repo = OutcomeRepository(session)
            repo.update_price(outcome_id, price_decimal)

            from polytrader.data.storage.repositories import PositionRepository

            position_repo = PositionRepository(session)
            positions = position_repo.get_all_active_positions()

            for position in positions:
                if position.outcome_id == outcome_id:
                    if position.current_price != price_decimal:
                        position.current_price = price_decimal
                        logger.debug(
                            "position_price_updated_from_websocket",
                            position_id=position.id,
                            outcome_id=outcome_id,
                            new_price=str(price_decimal),
                        )

    def _update_order_status_sync(self, execution_service, order_id: str, new_status) -> None:
        """Update order status in a sync session (called from thread pool)."""
        with self.database.session() as session:
            from polytrader.data.storage.repositories import OrderRepository

            order_repo = OrderRepository(session)
            order = order_repo.get_by_broker_order_id(order_id)

            if order:
                execution_service.update_order_status(order.id, new_status)
                logger.info(
                    "order_status_updated_from_websocket",
                    order_id=order.id,
                    broker_order_id=order_id,
                    new_status=new_status.value,
                )
            else:
                logger.warning(
                    "order_not_found_for_websocket_update",
                    broker_order_id=order_id,
                    status=str(new_status),
                )

    def health_check(self) -> dict:
        """Return pipeline health status.

        Returns:
            Dict with heartbeat, batcher, and latency metrics.
        """
        return self.monitor.health_check()

    async def stop(self) -> None:
        """Stop real-time ingestion service."""
        self.running = False
        self._external_price_callback = None
        self._external_orderbook_callback = None
        await self.monitor.stop()
        # Only disconnect if we created the WebSocket; shared clients are
        # managed by the caller (e.g. UnifiedCollectionService).
        if self.websocket_client and self._owns_websocket:
            await self.websocket_client.disconnect()
        logger.info("realtime_ingestion_stopped")
