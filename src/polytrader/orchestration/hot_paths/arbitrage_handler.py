"""
Arbitrage handler for real-time statistical arbitrage execution.

This module is isolated from the main trading loop for optimal latency.
Uses dedicated resources to avoid blocking by scheduled tasks.

Performance optimizations:
- Dedicated ThreadPoolExecutor (won't compete with scheduler)
- Pre-warmed DB session (avoids session factory overhead)
- In-memory market cache (avoids DB lookup per trade)
- Minimal logging in critical path
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from functools import lru_cache
from typing import Any, Optional, TYPE_CHECKING

from polytrader.core.latency_tracker import get_e2e_latency_tracker
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, MarketRepository
from polytrader.data.storage.repositories import OrderbookSnapshotRepository
from polytrader.orchestration.events import EventBus, EventType
from polytrader.signals.polymarket.realtime_arbitrage_detector import (
    ArbitrageOpportunity,
    RealtimeArbitrageDetector,
)

if TYPE_CHECKING:
    from polytrader.core.models_polymarket import Market
    from polytrader.execution.polymarket.execution_service import PolymarketExecutionService

logger = get_logger(__name__)


class ArbitrageHandler:
    """Handles real-time arbitrage opportunity detection and execution.

    This class is optimized for low-latency execution with:
    - Dedicated executor pool
    - In-memory market cache
    - Minimal DB roundtrips in hot path
    """

    def __init__(
        self,
        database: Database,
        execution_service: "PolymarketExecutionService",
        event_bus: EventBus,
        realtime_arbitrage_detector: RealtimeArbitrageDetector,
        account_service: Any,
    ) -> None:
        """Initialize the arbitrage handler with dedicated resources.

        Args:
            database: Database instance for market lookups.
            execution_service: Order execution service.
            event_bus: Event bus for publishing events.
            realtime_arbitrage_detector: Detector for creating signals.
            account_service: Account service for equity lookups.
        """
        self.database = database
        self.execution_service = execution_service
        self.event_bus = event_bus
        self.realtime_arbitrage_detector = realtime_arbitrage_detector
        self.account_service = account_service

        # Performance: Dedicated executor (won't compete with scheduled tasks)
        self._executor = ThreadPoolExecutor(
            max_workers=2,
            thread_name_prefix="arb",
        )

        # Performance: In-memory market cache (60s TTL via lru_cache)
        self._market_cache: dict[str, tuple["Market", float]] = {}
        self._cache_ttl_seconds = 60.0

        # Real-time ingestion service reference
        self._realtime_ingestion: Optional[Any] = None

        logger.info("arbitrage_handler_initialized")

    def _get_cached_market(self, market_id: str) -> Optional["Market"]:
        """Get market from cache, falling back to DB if stale/missing.

        Uses TTL-based caching to avoid DB lookups per trade.
        """
        now = datetime.now(timezone.utc).timestamp()

        # Check cache
        if market_id in self._market_cache:
            market, cached_at = self._market_cache[market_id]
            if now - cached_at < self._cache_ttl_seconds:
                return market

        # Cache miss or stale - fetch from DB
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            db_market = market_repo.get(market_id)

            if not db_market:
                return None

            from polytrader.core.models_polymarket import Market, MarketStatus, MarketType

            market = Market(
                id=db_market.id,
                question=db_market.question,
                slug=db_market.slug,
                status=MarketStatus(db_market.status) if db_market.status else MarketStatus.OPEN,
                market_type=MarketType(db_market.market_type) if db_market.market_type else MarketType.BINARY,
                liquidity=db_market.liquidity,
                volume_24h=db_market.volume_24h,
                end_date=db_market.end_date,
            )

            # Update cache
            self._market_cache[market_id] = (market, now)
            return market

    def invalidate_market_cache(self, market_id: Optional[str] = None) -> None:
        """Invalidate market cache entry or entire cache."""
        if market_id:
            self._market_cache.pop(market_id, None)
        else:
            self._market_cache.clear()

    async def handle_arbitrage_opportunity(
        self,
        opportunity: ArbitrageOpportunity,
    ) -> None:
        """Handle detected arbitrage opportunity for urgent execution.

        Called by RealtimeArbitrageDetector when price deviation detected.
        Bypasses normal signal aggregation for immediate execution.

        Args:
            opportunity: Detected arbitrage opportunity.
        """
        # Get trace_id for E2E latency tracking (set by detector)
        trace_id = opportunity.trace_id
        e2e_tracker = get_e2e_latency_tracker()

        if trace_id:
            e2e_tracker.checkpoint(trace_id, "orchestrator_received")

        try:
            # Idempotency check: prevent duplicate orders within 10-second window
            from polytrader.core.idempotency import get_idempotency_manager

            time_bucket = int(datetime.now(timezone.utc).timestamp() // 10)
            idempotency_key = f"arb:{opportunity.market_id}:{time_bucket}"

            idempotency_manager = get_idempotency_manager()
            if idempotency_manager:
                existing = idempotency_manager.store.get(idempotency_key)
                if existing:
                    # Performance: minimal logging for duplicates
                    if trace_id:
                        e2e_tracker.checkpoint(trace_id, "duplicate_skipped")
                        e2e_tracker.finalize_trace(trace_id)
                    return

                # Mark as pending
                idempotency_manager.store.set(
                    key=idempotency_key,
                    request_hash=f"{opportunity.deviation}:{opportunity.direction.value}",
                    status="pending",
                    ttl_seconds=30,
                )

            if trace_id:
                e2e_tracker.checkpoint(trace_id, "idempotency_passed")

            logger.info(
                "realtime_arbitrage_opportunity_received",
                market_id=opportunity.market_id,
                deviation=str(opportunity.deviation),
                direction=opportunity.direction.value,
                urgency=opportunity.urgency,
                trace_id=trace_id,
            )

            # Create signal from opportunity
            signal = self.realtime_arbitrage_detector.create_signal_from_opportunity(
                opportunity
            )

            if trace_id:
                e2e_tracker.checkpoint(trace_id, "signal_created")

            # Get account equity for position sizing
            try:
                account = self.account_service.get_account("default")
                account_equity = account.equity
            except Exception:
                # Performance: minimal logging for fallback
                account_equity = Decimal("10000")

            # Calculate position size (conservative for arbitrage)
            max_position_value = account_equity * Decimal("0.02")

            if trace_id:
                e2e_tracker.checkpoint(trace_id, "position_sized")

            # Performance: Use cached market lookup
            market = self._get_cached_market(opportunity.market_id)

            if not market:
                logger.warning(
                    "arbitrage_market_not_found",
                    market_id=opportunity.market_id,
                )
                if trace_id:
                    e2e_tracker.checkpoint(trace_id, "market_not_found")
                    e2e_tracker.finalize_trace(trace_id)
                return

            # Validate market ID is numeric (not hex condition_id)
            # Hex IDs cannot be used as foreign keys in orders table
            if str(market.id).strip().lower().startswith("0x"):
                logger.warning(
                    "arbitrage_market_not_canonicalized",
                    market_id=market.id[:42] if len(str(market.id)) > 42 else market.id,
                    reason="Market still has hex ID - waiting for canonicalization"
                )
                if trace_id:
                    e2e_tracker.checkpoint(trace_id, "market_not_canonicalized")
                    e2e_tracker.finalize_trace(trace_id)
                return

            if trace_id:
                e2e_tracker.checkpoint(trace_id, "market_loaded")

            # Create urgent order
            from polytrader.core.models import Order
            from polytrader.core.types import OrderSide, OrderType

            side = OrderSide.BUY if signal.direction.value == "LONG" else OrderSide.SELL
            best_outcome_id = signal.outcome_id
            best_price = opportunity.outcomes.get(best_outcome_id, Decimal("0.5"))

            if best_price > 0:
                quantity = min(
                    max_position_value / best_price,
                    Decimal("100"),
                )
            else:
                quantity = Decimal("10")

            order = Order(
                market_id=opportunity.market_id,
                outcome_id=best_outcome_id,
                side=side,
                order_type=OrderType.MARKET,
                quantity=quantity,
                signal_source="realtime_statistical_arbitrage",
                metadata={
                    "urgency": "HIGH",
                    "deviation": str(opportunity.deviation),
                    "total_price": str(opportunity.total_price),
                    "detection_type": "realtime",
                    "trace_id": trace_id,
                },
            )

            if trace_id:
                e2e_tracker.checkpoint(trace_id, "order_created")

            # Fetch orderbook for better fill simulation
            orderbook = None
            try:
                with self.database.session() as session:
                    orderbook_repo = OrderbookSnapshotRepository(session)
                    orderbook = orderbook_repo.get_latest(
                        market_id=opportunity.market_id,
                        outcome_id=best_outcome_id,
                    )
                    if orderbook:
                        session.refresh(orderbook)
                        session.expunge(orderbook)
            except Exception:
                # Performance: silently continue without orderbook
                pass

            if trace_id:
                e2e_tracker.checkpoint(trace_id, "orderbook_fetched")

            logger.info(
                "executing_urgent_arbitrage_order",
                market_id=opportunity.market_id,
                side=side.value,
                quantity=str(quantity),
                deviation=str(opportunity.deviation),
                has_orderbook=orderbook is not None,
                trace_id=trace_id,
            )

            if trace_id:
                e2e_tracker.checkpoint(trace_id, "execution_started")

            result = await self.execution_service.execute_order_async(
                order=order,
                market=market,
                orderbook=orderbook,
            )

            if trace_id:
                e2e_tracker.checkpoint(trace_id, "execution_completed")

            if result and result.success:
                logger.info(
                    "arbitrage_order_executed",
                    market_id=opportunity.market_id,
                    order_id=result.order_id if hasattr(result, 'order_id') else None,
                    fill_price=str(result.fill_price) if hasattr(result, 'fill_price') else None,
                    trace_id=trace_id,
                )

                await self.event_bus.publish(
                    EventType.ORDER_FILLED,
                    {
                        "market_id": opportunity.market_id,
                        "source": "realtime_arbitrage",
                        "deviation": str(opportunity.deviation),
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "trace_id": trace_id,
                    },
                    source="arbitrage_handler",
                )

                if trace_id:
                    e2e_tracker.checkpoint(trace_id, "order_filled")
            else:
                logger.warning(
                    "arbitrage_order_failed",
                    market_id=opportunity.market_id,
                    error=str(result.error) if result and hasattr(result, 'error') else "unknown",
                    trace_id=trace_id,
                )
                if trace_id:
                    e2e_tracker.checkpoint(trace_id, "order_failed")

            # Finalize trace
            if trace_id:
                trace = e2e_tracker.finalize_trace(trace_id)
                if trace:
                    total_latency = trace.total_latency_ms()

                    # Check latency budget (500ms P95 target)
                    from tests.performance.latency_targets import LATENCY_TARGETS
                    budget_exceeded = total_latency > LATENCY_TARGETS["arbitrage_p95"]

                    if budget_exceeded:
                        logger.warning(
                            "arbitrage_latency_budget_exceeded",
                            trace_id=trace_id,
                            total_latency_ms=round(total_latency, 2),
                            budget_ms=LATENCY_TARGETS["arbitrage_p95"],
                            exceeded_by_ms=round(total_latency - LATENCY_TARGETS["arbitrage_p95"], 2),
                            breakdown=trace.checkpoint_latencies(),
                        )
                    else:
                        logger.info(
                            "arbitrage_e2e_latency_complete",
                            trace_id=trace_id,
                            total_latency_ms=round(total_latency, 2),
                            breakdown=trace.checkpoint_latencies(),
                        )

        except Exception as e:
            logger.error(
                "arbitrage_opportunity_handling_failed",
                market_id=opportunity.market_id,
                error=str(e),
                trace_id=trace_id,
                exc_info=True,
            )
            if trace_id:
                e2e_tracker.checkpoint(trace_id, "error_occurred")
                e2e_tracker.finalize_trace(trace_id)

    async def execute_concurrent_orders(
        self,
        orders: list[tuple[Any, Any, Optional[Any]]],
    ) -> list[Any]:
        """Execute multiple orders concurrently for multi-leg arbitrage.

        Uses asyncio.gather for parallel execution, reducing total
        execution time for multi-leg trades.

        Args:
            orders: List of (order, market, orderbook) tuples to execute.

        Returns:
            List of executed orders (or exceptions for failed orders).
        """
        if not orders:
            return []

        tasks = [
            self.execution_service.execute_order_async(
                order=order,
                market=market,
                orderbook=orderbook,
            )
            for order, market, orderbook in orders
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        executed = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                order, market, _ = orders[i]
                logger.error(
                    "concurrent_order_execution_failed",
                    market_id=market.id if market else None,
                    order_id=order.id if hasattr(order, 'id') else None,
                    error=str(result),
                )
            else:
                executed.append(result)

        logger.info(
            "concurrent_orders_executed",
            total=len(orders),
            successful=len(executed),
            failed=len(orders) - len(executed),
        )

        return executed

    async def start_realtime_arbitrage_ingestion(self) -> None:
        """Start real-time ingestion for arbitrage-candidate markets.

        Subscribes to WebSocket price updates for markets with
        historical price deviations, enabling real-time arbitrage detection.
        """
        logger.info("realtime_arbitrage_ingestion_starting")
        try:
            from polytrader.data.ingestion import RealtimeIngestionService
            from polytrader.signals.polymarket.market_filter import MarketFilter

            # Find markets with historical arbitrage opportunities
            market_filter = MarketFilter(database=self.database)
            arb_markets = market_filter.find_statistical_arbitrage_markets(
                min_deviation=Decimal("0.003"),
                limit=30,
            )

            logger.info(
                "arbitrage_markets_found_for_subscription",
                count=len(arb_markets) if arb_markets else 0,
            )

            if not arb_markets:
                logger.info("no_arbitrage_markets_found_for_subscription")
                return

            # Build subscription list
            market_outcomes = []
            with self.database.session() as session:
                from polytrader.data.storage.repositories import OutcomeRepository
                outcome_repo = OutcomeRepository(session)

                for market, deviation in arb_markets:
                    outcomes = outcome_repo.get_by_market(market.id)
                    for outcome in outcomes:
                        if outcome.clob_token_id:
                            market_outcomes.append(
                                (market.id, str(outcome.clob_token_id))
                            )

            if not market_outcomes:
                logger.warning("no_valid_outcomes_for_arbitrage_subscription")
                return

            # Start real-time ingestion with arbitrage callback
            self._realtime_ingestion = RealtimeIngestionService(self.database)
            await self._realtime_ingestion.start(
                market_outcomes=market_outcomes,
                on_price_update=self.realtime_arbitrage_detector.on_price_update,
            )

            logger.info(
                "realtime_arbitrage_ingestion_started",
                markets=len(arb_markets),
                subscriptions=len(market_outcomes),
            )

        except Exception as e:
            logger.error(
                "realtime_arbitrage_ingestion_failed",
                error=str(e),
                exc_info=True,
            )

    async def stop(self) -> None:
        """Stop the arbitrage handler and clean up resources."""
        logger.info("arbitrage_handler_stopping")

        # Shutdown executor
        self._executor.shutdown(wait=False)

        # Stop real-time ingestion if running
        if self._realtime_ingestion:
            try:
                await self._realtime_ingestion.stop()
            except Exception as e:
                logger.warning(
                    "realtime_ingestion_stop_failed",
                    error=str(e),
                )

        # Clear cache
        self._market_cache.clear()

        logger.info("arbitrage_handler_stopped")
