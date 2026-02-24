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
from polytrader.data.ingestion.pipeline_monitor import PipelineMonitor
from polytrader.data.polymarket import WebSocketClient
from polytrader.data.storage import Database, OrderbookSnapshotRepository, OutcomeRepository, get_database
from polytrader.observability import record_realtime_ingestion_skip

logger = get_logger(__name__)


class RealtimeIngestionService:
    """Service for ingesting real-time WebSocket updates."""

    def __init__(
        self,
        database: Optional[Database] = None,
        monitor: Optional[PipelineMonitor] = None,
    ) -> None:
        """Initialize real-time ingestion service.

        Args:
            database: Database instance (uses global if None).
            monitor: Pipeline monitor (creates default if None).
        """
        self.database = database or get_database()
        self.websocket_client: Optional[WebSocketClient] = None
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

    def _normalize_market_id_for_heartbeat(self, market_id: Optional[str]) -> Optional[str]:
        """Resolve wire market_id (e.g. condition_id 0x...) to numeric for subscription_id alignment with register."""
        if not market_id or not str(market_id).strip().lower().startswith("0x"):
            return market_id
        cache = self._market_id_resolve_cache
        if market_id in cache:
            return cache[market_id]
        with self.database.session() as session:
            from polytrader.data.storage.repositories import MarketRepository
            resolved = MarketRepository(session).resolve_to_db_market_id(market_id)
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
        self.websocket_client = WebSocketClient()
        # Use "market" channel for price and orderbook updates
        # "user" channel is only needed for authenticated order status updates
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

        # Subscribe to price updates
        for market_id, outcome_id in market_outcomes:
            await self.websocket_client.subscribe_price(
                market_id,
                outcome_id,
                self._handle_price_update,
            )

        # Subscribe to orderbook updates
        for market_id, outcome_id in market_outcomes:
            await self.websocket_client.subscribe_orderbook(
                market_id,
                outcome_id,
                self._handle_orderbook_update,
            )

        self.running = True

        # Start pipeline monitor
        await self.monitor.start()

        logger.info("realtime_ingestion_started", subscriptions=len(market_outcomes))

        # Start listening in background (store ref to prevent silent GC)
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
        normalized_mid = self._normalize_market_id_for_heartbeat(market_id)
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

            # Component: Database update
            with self.latency_tracker.measure_component("websocket_db_update"):
                # Update outcome price in database
                with self.database.session() as session:
                    repo = OutcomeRepository(session)
                    repo.update_price(outcome_id, price_decimal)

                    # Also update positions with this outcome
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
        normalized_mid = self._normalize_market_id_for_heartbeat(market_id)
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

        try:
            # Component: Database update (orderbook ingestion)
            with self.latency_tracker.measure_component("websocket_db_update"):
                # Ingest orderbook snapshot
                from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService

                ingestion_service = OrderbookIngestionService(self.database)
                ingestion_service.ingest_snapshot(market_id, outcome_id)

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
                # Find order by broker_order_id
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
                            status=status,
                        )

        except Exception as e:
            logger.error(
                "order_update_failed",
                order_id=order_id,
                error=str(e),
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
        if self.websocket_client:
            await self.websocket_client.disconnect()
        logger.info("realtime_ingestion_stopped")
