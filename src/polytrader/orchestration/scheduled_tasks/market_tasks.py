"""
Market-related scheduled tasks for discovery and context calculation.

This module contains scheduled tasks for market operations:
- Market discovery
- Orderbook subscription
- Market context calculation (Tier 1 and Tier 2)
- Context cleanup
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any, Optional, TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, MarketRepository
from polytrader.orchestration.events import EventBus, EventType

if TYPE_CHECKING:
    from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService
    from polytrader.data.ingestion.polymarket import MarketDiscoveryService
    from polytrader.orchestration.market_context_service import MarketContextService

logger = get_logger(__name__)


class MarketTasks:
    """Scheduled tasks for market discovery and context calculation.

    Contains tasks for:
    - Market discovery
    - Orderbook subscription
    - Tier 1/Tier 2 market context calculation
    - Context cleanup
    """

    def __init__(
        self,
        database: Database,
        event_bus: EventBus,
        market_discovery: "MarketDiscoveryService",
        settings: Any,
        orderbook_streaming: Optional["OrderbookStreamingService"] = None,
        market_context_service: Optional["MarketContextService"] = None,
    ) -> None:
        """Initialize market tasks.

        Args:
            database: Database instance.
            event_bus: Event bus for publishing events.
            market_discovery: Market discovery service.
            settings: Application settings.
            orderbook_streaming: Optional orderbook streaming service.
            market_context_service: Optional market context service.
        """
        self.database = database
        self.event_bus = event_bus
        self.market_discovery = market_discovery
        self.settings = settings
        self.orderbook_streaming = orderbook_streaming
        self.market_context_service = market_context_service

        logger.info("market_tasks_initialized")

    async def discover_markets(self) -> None:
        """Discover new markets."""
        logger.debug("market_discovery_started")
        start = time.perf_counter()
        try:
            # Run in thread since it's sync; cap per run and smaller batch (root cause fix for timeout + connection resets)
            max_markets = getattr(self.settings, "market_discovery_max_markets_per_run", 400)
            if max_markets == 0:  # 0 explicitly means no limit
                max_markets = None

            batch_size = getattr(self.settings, "market_discovery_batch_size", 50)
            if batch_size is None or batch_size == 0:  # None or 0 -> use default
                batch_size = 100

            # Use a short lock timeout so the trading loop fast-fails when
            # overlapping with data-collection's longer discovery cycles.
            # Rows locked by data-collection are skipped instead of blocking
            # for 10s (the global default), which would cascade into pool
            # exhaustion and starve signal_generation / position_valuation.
            lock_timeout_ms = getattr(self.settings, "market_discovery_lock_timeout_ms", 500)

            count = await asyncio.to_thread(
                self.market_discovery.discover_markets,
                status="open",
                limit=batch_size,
                incremental=True,
                max_markets=max_markets if max_markets and max_markets > 0 else None,
                lock_timeout_ms=lock_timeout_ms,
            )

            # Subscribe to orderbook updates for discovered markets
            if self.orderbook_streaming and count > 0:
                await self._subscribe_to_active_markets()

            duration_seconds = time.perf_counter() - start
            await self.event_bus.publish(
                EventType.MARKET_DISCOVERED,
                {"count": count, "timestamp": datetime.now(timezone.utc).isoformat()},
                source="market_tasks",
            )

            logger.debug(
                "market_discovery_completed",
                count=count,
                duration_seconds=round(duration_seconds, 2),
            )
            slow_threshold = getattr(
                self.settings, "market_discovery_slow_threshold_seconds", 250
            )
            if slow_threshold > 0 and duration_seconds > slow_threshold:
                logger.warning(
                    "market_discovery_slow",
                    duration_seconds=round(duration_seconds, 2),
                    count=count,
                    threshold_seconds=slow_threshold,
                    message=f"Discovery took >{slow_threshold}s; consider increasing timeout or reducing batch size",
                )

        except Exception as e:
            logger.error("market_discovery_failed", error=str(e), exc_info=True)
            await self.event_bus.publish(
                EventType.ERROR,
                {"error": str(e), "source": "market_discovery"},
                source="market_tasks",
            )

    async def _subscribe_to_active_markets(self) -> None:
        """Subscribe to orderbook updates for active markets."""
        if not self.orderbook_streaming:
            return

        try:
            with self.database.session() as session:
                from polytrader.data.storage.models import MarketModel
                from polytrader.data.storage.repositories import OutcomeRepository

                # Get open markets (limit to avoid overwhelming the system)
                active_markets = (
                    session.query(MarketModel)
                    .filter(MarketModel.status == "open")
                    .limit(50)
                    .all()
                )

                subscribed_count = 0
                for market in active_markets:
                    # Get outcomes for this market
                    outcome_repo = OutcomeRepository(session)
                    outcomes = outcome_repo.get_by_market(market.id)

                    # Subscribe to each outcome's orderbook
                    for outcome in outcomes:
                        key = (market.id, outcome.id)
                        if key not in self.orderbook_streaming.subscribed_markets:
                            self.orderbook_streaming.subscribe_orderbook(
                                market.id, outcome.id
                            )
                            subscribed_count += 1

                logger.info("orderbook_markets_subscribed", count=subscribed_count)

        except Exception as e:
            logger.error("orderbook_subscription_failed", error=str(e), exc_info=True)

    async def discover_markets_task(self) -> None:
        """Scheduled task for market discovery."""
        await self.discover_markets()

    async def calculate_market_context_tier1_task(self) -> None:
        """Scheduled task for Tier 1 market context calculation (every 15 min).

        Calculates unified context (factors + metrics + exploitability)
        for top 100 markets by volume.
        """
        if not self.market_context_service:
            return

        try:
            # Ensure service is initialized
            if not self.market_context_service.is_initialized():
                await self.market_context_service.initialize()

            logger.debug("market_context_tier1_calculation_starting")

            count = await self.market_context_service.calculate_tier1_markets()

            logger.debug(
                "market_context_tier1_calculation_completed",
                markets_processed=count,
            )

        except Exception as e:
            logger.error(
                "market_context_tier1_calculation_failed",
                error=str(e),
                exc_info=True,
            )

    async def _calculate_market_context_tier2(self) -> None:
        """Inner implementation for Tier 2 market context calculation."""
        if not self.market_context_service:
            return

        # Ensure service is initialized
        if not self.market_context_service.is_initialized():
            await self.market_context_service.initialize()

        logger.debug("market_context_tier2_calculation_starting")

        count = await self.market_context_service.calculate_tier2_markets()

        logger.debug(
            "market_context_tier2_calculation_completed",
            markets_processed=count,
        )

    async def calculate_market_context_tier2_task(self) -> None:
        """Scheduled task for Tier 2 market context calculation with timeout protection.

        Calculates unified context for all active markets (every 60 min).
        """
        timeout_seconds = 600  # 10 minute timeout for Tier2 (more markets than Tier1)
        try:
            await asyncio.wait_for(
                self._calculate_market_context_tier2(),
                timeout=timeout_seconds,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "market_context_tier2_timeout",
                timeout_seconds=timeout_seconds,
                message="Task timed out - will retry next scheduled run",
            )
        except asyncio.CancelledError:
            logger.info("market_context_tier2_cancelled_gracefully")
            raise  # Re-raise to let scheduler handle cleanup properly
        except Exception as e:
            logger.error(
                "market_context_tier2_calculation_failed",
                error=str(e),
                exc_info=True,
            )

    async def cleanup_market_context_task(self) -> None:
        """Scheduled task for daily cleanup of old market context records.

        Removes context records older than 90 days to manage database size.
        """
        if not self.market_context_service:
            return

        try:
            logger.debug("market_context_cleanup_starting")

            # Default retention of 90 days
            retention_days = getattr(
                self.settings, "market_context_retention_days", 90
            )

            count = await self.market_context_service.cleanup_old_records(
                retention_days
            )

            logger.debug(
                "market_context_cleanup_completed",
                records_deleted=count,
                retention_days=retention_days,
            )

        except Exception as e:
            logger.error("market_context_cleanup_failed", error=str(e), exc_info=True)
