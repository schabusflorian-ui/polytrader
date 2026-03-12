"""
Signal pipeline for optimized signal generation and execution.

This module handles the signal-to-execution flow with performance optimizations:
- Parallel market loading
- Parallel resolution path analysis
- Batch database operations
- Minimal hot-path overhead
"""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from datetime import datetime, timezone
from typing import Any, Optional, TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, MarketRepository
from polytrader.data.storage.repositories import SystemStateRepository
from polytrader.orchestration.events import EventBus, EventType

if TYPE_CHECKING:
    from polytrader.agents.autonomous_system import AutonomousSystem
    from polytrader.risk.polymarket.resolution_path_service import ResolutionPathService
    from polytrader.signals.polymarket.trade_planner import TradePlanner

logger = get_logger(__name__)


class SignalPipeline:
    """Handles signal generation and execution with performance optimizations.

    This class combines signal generation, filtering, and execution into
    a single optimized pipeline to minimize latency and context switches.

    Performance optimizations:
    - Parallel market loading for batch orders
    - Parallel resolution path analysis
    - Reduced database roundtrips
    """

    def __init__(
        self,
        database: Database,
        trade_planner: "TradePlanner",
        account_service: Any,
        event_bus: EventBus,
        resolution_path_service: Optional["ResolutionPathService"] = None,
        autonomous_system: Optional["AutonomousSystem"] = None,
    ) -> None:
        """Initialize the signal pipeline.

        Args:
            database: Database instance for market lookups.
            trade_planner: Trade planner for signal generation.
            account_service: Account service for equity lookups.
            event_bus: Event bus for publishing events.
            resolution_path_service: Optional resolution path analysis.
            autonomous_system: Optional autonomous system for trade tracking.
        """
        self.database = database
        self.trade_planner = trade_planner
        self.account_service = account_service
        self.event_bus = event_bus
        self.resolution_path_service = resolution_path_service
        self.autonomous_system = autonomous_system

        logger.info("signal_pipeline_initialized")

        # Write startup marker to DB for deploy verification
        try:
            with self.database.session() as session:
                repo = SystemStateRepository(session)
                repo.set(
                    key="pipeline_startup",
                    value=datetime.now(timezone.utc).isoformat(),
                    value_type="string",
                    updated_by="signal_pipeline",
                )
        except Exception:
            pass  # Best-effort

    async def generate_signals_and_execute(self) -> None:
        """Generate signals and execute trades.

        This is the main entry point for the signal pipeline.
        Combines planning, filtering, and execution with optimizations.
        """
        logger.debug("signal_generation_started")

        # CRITICAL: Check kill switch before generating any signals
        # If kill switch is active, skip signal generation entirely
        from polytrader.orchestration.kill_switch import get_kill_switch

        kill_switch = get_kill_switch()
        if kill_switch.is_active():
            logger.warning(
                "signal_generation_skipped_kill_switch_active",
                message="Kill switch is active - skipping signal generation",
            )
            return  # Exit early - no signal generation

        try:
            # Get account equity
            account_equity = self._get_account_equity()

            # Plan trades
            from polytrader.core.config import get_settings
            max_trades = get_settings().max_trades_per_cycle
            orders = await self.trade_planner.plan_trades(
                account_equity=account_equity,
                max_trades=max_trades,
                min_signal_strength=0.05,
            )

            orders_after_plan = len(orders)

            # Filter by resolution path (parallel analysis)
            if orders and self.resolution_path_service:
                orders = await self._filter_orders_by_resolution_path_parallel(orders)

            orders_after_filter = len(orders)
            execution_details: Optional[list] = None

            if orders:
                logger.info("orders_planned", count=len(orders))

                # Load markets in parallel
                markets = await self._load_markets_parallel(orders)

                order_market_ids = [o.market_id for o in orders]
                market_ids_loaded = list(markets.keys())
                missing_markets = [mid for mid in order_market_ids if mid not in markets]

                logger.warning(
                    "pipeline_pre_execution",
                    orders_from_planner=orders_after_plan,
                    orders_after_filter=orders_after_filter,
                    markets_loaded=len(markets),
                    order_market_ids=order_market_ids,
                    market_ids_loaded=market_ids_loaded,
                    missing_markets=missing_markets,
                )

                # Reuse orderbooks validated during planning (avoids redundant
                # CLOB API calls). Fall back to async pre-fetch if planner
                # didn't collect any (e.g. code path changes).
                fresh_orderbooks = getattr(self.trade_planner, '_validated_orderbooks', None) or {}
                if fresh_orderbooks:
                    logger.info(
                        "using_validated_orderbooks",
                        count=len(fresh_orderbooks),
                    )
                else:
                    fresh_orderbooks = await self._fetch_fresh_orderbooks(orders)

                # Execute orders with explicit error capture
                try:
                    executed_orders = await asyncio.to_thread(
                        self.trade_planner.execute_planned_trades,
                        orders=orders,
                        markets=markets,
                        fresh_orderbooks=fresh_orderbooks,
                    )
                except Exception as exec_err:
                    # Store the error immediately before it's caught by outer handler
                    logger.error(
                        "execute_planned_trades_raised",
                        error=str(exec_err),
                        error_type=type(exec_err).__name__,
                        exc_info=True,
                    )
                    self._store_last_execution_attempt(
                        order_market_ids=order_market_ids,
                        market_ids_loaded=market_ids_loaded,
                        orders_sent=len(orders),
                        executed_count=0,
                        error=f"{type(exec_err).__name__}: {exec_err}",
                        order_details=[
                            {
                                "market_id": o.market_id,
                                "outcome_id": o.outcome_id,
                                "side": o.side.name if hasattr(o.side, "name") else str(o.side),
                                "quantity": str(o.quantity),
                                "price": str(o.price),
                            }
                            for o in orders
                        ],
                    )
                    raise  # Re-raise for outer handler

                # Capture execution details for diagnostics
                execution_details = []
                for o in executed_orders:
                    status = getattr(o, "status", "unknown")
                    execution_details.append({
                        "market_id": getattr(o, "market_id", None),
                        "status": status.name if hasattr(status, "name") else str(status),
                        "error": getattr(o, "error_message", None),
                    })

                # Read execution trace from DB (stored by execute_planned_trades)
                execution_trace_from_db = None
                try:
                    with self.database.session() as session:
                        repo = SystemStateRepository(session)
                        execution_trace_from_db = repo.get("trade_planner:execution_trace")
                except Exception:
                    pass

                logger.warning(
                    "pipeline_post_execution",
                    orders_sent=len(orders),
                    executed_count=len(executed_orders),
                    execution_details=execution_details,
                    order_sides=[getattr(o, "side", "?") for o in orders],
                    order_quantities=[str(getattr(o, "quantity", 0)) for o in orders],
                    order_prices=[str(getattr(o, "price", 0)) for o in orders],
                )

                # Store persistent execution attempt (not overwritten by 0-order cycles)
                self._store_last_execution_attempt(
                    order_market_ids=order_market_ids,
                    market_ids_loaded=market_ids_loaded,
                    missing_markets=missing_markets,
                    orders_sent=len(orders),
                    executed_count=len(executed_orders),
                    execution_details=execution_details,
                    order_details=[
                        {
                            "market_id": o.market_id,
                            "outcome_id": o.outcome_id,
                            "side": o.side.name if hasattr(o.side, "name") else str(o.side),
                            "quantity": str(o.quantity),
                            "price": str(o.price),
                        }
                        for o in orders
                    ],
                    execution_trace_stored=execution_trace_from_db is not None,
                )

                # Track trade outcomes
                await self._track_trade_outcomes(executed_orders)

                # Publish events for executed orders
                await self._publish_order_events(executed_orders)
            else:
                logger.warning(
                    "pipeline_no_orders_to_execute",
                    orders_from_planner=orders_after_plan,
                    orders_after_filter=orders_after_filter,
                    resolution_path_enabled=self.resolution_path_service is not None,
                )

            # Store pipeline diagnostics to DB for remote observability
            self._store_pipeline_diagnostics(
                orders_from_planner=orders_after_plan,
                orders_after_filter=orders_after_filter,
                orders_executed=len(executed_orders) if orders else 0,
                markets_loaded=len(markets) if orders else 0,
                error=None,
                execution_details=execution_details if orders else None,
            )

            # Publish signal generation event
            await self.event_bus.publish(
                EventType.SIGNAL_GENERATED,
                {"count": len(orders), "timestamp": datetime.now(timezone.utc).isoformat()},
                source="signal_pipeline",
            )

            logger.debug("signal_generation_completed", orders_planned=len(orders))

        except Exception as e:
            logger.error(
                "signal_generation_failed",
                error=str(e),
                error_type=type(e).__name__,
                exc_info=True,
            )
            self._store_pipeline_diagnostics(
                orders_from_planner=0,
                orders_after_filter=0,
                orders_executed=0,
                markets_loaded=0,
                error=f"{type(e).__name__}: {e}",
            )
            await self.event_bus.publish(
                EventType.ERROR,
                {"error": str(e), "source": "signal_generation"},
                source="signal_pipeline",
            )

    def _get_account_equity(self) -> Decimal:
        """Get account equity with fallback.

        Returns:
            Account equity in Decimal.
        """
        try:
            account = self.account_service.get_account("default")
            return account.equity
        except Exception as e:
            logger.warning(
                "failed_to_get_account_equity",
                error=str(e),
                using_default=True,
            )
            return Decimal("10000")

    def _store_pipeline_diagnostics(
        self,
        orders_from_planner: int,
        orders_after_filter: int,
        orders_executed: int,
        markets_loaded: int,
        error: Optional[str],
        execution_details: Optional[list] = None,
    ) -> None:
        """Store pipeline diagnostics to system_state for remote observability."""
        try:
            diagnostics = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "orders_from_planner": orders_from_planner,
                "orders_after_filter": orders_after_filter,
                "orders_executed": orders_executed,
                "markets_loaded": markets_loaded,
                "error": error,
                "execution_details": execution_details,
            }
            with self.database.session() as session:
                repo = SystemStateRepository(session)
                repo.set(
                    key="pipeline_diagnostics",
                    value=json.dumps(diagnostics, default=str),
                    value_type="json",
                    updated_by="signal_pipeline",
                )
        except Exception as e:
            logger.warning("pipeline_diagnostics_store_failed", error=str(e), error_type=type(e).__name__)

    def _store_last_execution_attempt(self, **kwargs: Any) -> None:
        """Store last execution attempt details (only written when orders > 0).

        This key is NOT overwritten by 0-order cycles, preserving the data
        from the most recent cycle that actually attempted execution.
        """
        try:
            data = {"timestamp": datetime.now(timezone.utc).isoformat(), **kwargs}
            with self.database.session() as session:
                repo = SystemStateRepository(session)
                repo.set(
                    key="pipeline_diagnostics:last_execution",
                    value=json.dumps(data, default=str),
                    value_type="json",
                    updated_by="signal_pipeline",
                )
        except Exception as e:
            logger.warning("last_execution_store_failed", error=str(e), error_type=type(e).__name__)

    async def _load_markets_parallel(self, orders: list) -> dict:
        """Load markets for orders in parallel.

        Performance optimization: Uses batch query instead of per-order lookup.

        Args:
            orders: List of orders needing market data.

        Returns:
            Dictionary mapping market_id to Market objects.
        """
        markets = {}

        # Collect unique market IDs
        market_ids = list(set(o.market_id for o in orders if o.market_id))

        if not market_ids:
            return markets

        # Batch load from database
        with self.database.session() as session:
            market_repo = MarketRepository(session)

            # Batch query (single DB roundtrip)
            for market_id in market_ids:
                db_market = market_repo.get(market_id)
                if db_market:
                    from polytrader.core.models_polymarket import (
                        Market,
                        MarketStatus,
                        MarketType,
                    )

                    market = Market(
                        id=db_market.id,
                        slug=db_market.slug,
                        question=db_market.question,
                        description=db_market.description,
                        category=db_market.category,
                        status=MarketStatus(db_market.status),
                        market_type=(
                            MarketType(db_market.market_type)
                            if db_market.market_type
                            else None
                        ),
                        start_date=db_market.start_date,
                        end_date=db_market.end_date,
                        resolution_date=db_market.resolution_date,
                        resolved_outcome_id=db_market.resolved_outcome_id,
                        volume_total=db_market.volume_total,
                        volume_24h=db_market.volume_24h,
                        liquidity=db_market.liquidity,
                    )
                    markets[market_id] = market

        return markets

    async def _fetch_fresh_orderbooks(self, orders: list) -> dict:
        """Fetch fresh orderbooks from CLOB API for all orders (async).

        Eliminates the 60-120s staleness of DB-cached orderbook snapshots.
        Called in the async context BEFORE entering asyncio.to_thread() so
        that execute_planned_trades receives live data.

        Args:
            orders: List of orders needing orderbook data.

        Returns:
            Dictionary mapping (market_id, outcome_id) -> OrderbookSnapshot.
            Missing entries mean the CLOB API returned no data for that pair.
        """
        from polytrader.data.polymarket.clob_client import CLOBClient

        fresh_orderbooks: dict = {}

        # Collect unique (market_id, outcome_id) pairs
        pairs: list[tuple[str, str]] = list({
            (o.market_id, o.outcome_id)
            for o in orders
            if o.market_id and o.outcome_id
        })

        if not pairs:
            return fresh_orderbooks

        # Create a short-lived CLOB client for the batch fetch
        clob_client = CLOBClient()

        async def fetch_one(market_id: str, outcome_id: str) -> None:
            try:
                ob = await clob_client.get_orderbook_async(
                    market_id=market_id,
                    outcome_id=outcome_id,
                )
                if ob:
                    fresh_orderbooks[(market_id, outcome_id)] = ob
            except Exception as e:
                logger.warning(
                    "fresh_orderbook_fetch_failed",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    error=str(e),
                    error_type=type(e).__name__,
                )
                # Fail open — execute_planned_trades will fall back to DB

        # Fetch all orderbooks concurrently (bounded by CLOB rate limiter)
        tasks = [fetch_one(mid, oid) for mid, oid in pairs]
        await asyncio.gather(*tasks, return_exceptions=True)

        logger.warning(
            "fresh_orderbooks_fetched",
            requested=len(pairs),
            fetched=len(fresh_orderbooks),
            missing=[
                f"{mid[:8]}:{oid[:8]}"
                for mid, oid in pairs
                if (mid, oid) not in fresh_orderbooks
            ],
        )

        # Clean up the async HTTP client
        try:
            await clob_client.close_async()
        except Exception:
            pass

        return fresh_orderbooks

    async def _filter_orders_by_resolution_path_parallel(
        self,
        orders: list,
    ) -> list:
        """Filter orders using parallel resolution path analysis.

        Performance optimization: Batch-loads market data in a single query
        then analyzes orders concurrently without per-order DB sessions.

        Args:
            orders: List of planned orders.

        Returns:
            Filtered list of orders suitable for execution.
        """
        if not self.resolution_path_service:
            return orders

        # Batch-load all market data in ONE sync session (not N sessions)
        # This eliminates the pool contention bomb from the old per-order pattern.
        market_data: dict[str, tuple[float, Optional[str]]] = {}  # {market_id: (price, category)}
        try:
            market_ids = list({o.market_id for o in orders})
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                for mid in market_ids:
                    db_market = market_repo.get(mid)
                    if db_market:
                        price = 0.5
                        if hasattr(db_market, "last_price") and db_market.last_price:
                            price = float(db_market.last_price)
                        market_data[mid] = (price, db_market.category)
        except Exception as e:
            logger.warning("resolution_path_batch_load_failed", error=str(e))
            # Fail open — include all orders if we can't load market data
            return orders

        # Analyze all orders in parallel (no DB access needed — pure CPU)
        async def analyze_order(order: Any) -> tuple[Any, bool, Optional[Any]]:
            """Analyze single order using pre-loaded market data."""
            try:
                market_price, category = market_data.get(
                    order.market_id, (0.5, None)
                )

                # Analyze resolution path (CPU-only, no DB)
                analysis = self.resolution_path_service.analyze_market(
                    market_id=order.market_id,
                    current_price=market_price,
                    category=category,
                )

                return (order, analysis.should_enter, analysis)

            except Exception as e:
                logger.warning(
                    "resolution_path_analysis_failed",
                    market_id=order.market_id,
                    error=str(e),
                    including_order=True,
                )
                return (order, True, None)  # Include on failure (fail open)

        # Run all analyses in parallel (safe — no DB sessions involved)
        tasks = [analyze_order(order) for order in orders]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        filtered_orders = []
        for result in results:
            if isinstance(result, Exception):
                logger.error(
                    "resolution_path_analysis_exception",
                    error=str(result),
                )
                continue

            order, should_include, analysis = result

            if should_include:
                # Enrich order with resolution metadata
                if analysis:
                    if not hasattr(order, "metadata") or order.metadata is None:
                        order.metadata = {}
                    order.metadata["resolution_state"] = analysis.current_state.value
                    order.metadata["time_to_resolution_hours"] = (
                        analysis.time_to_resolution_hours
                    )
                    order.metadata["position_size_multiplier"] = (
                        analysis.position_size_multiplier
                    )

                    # Apply position size adjustment
                    if analysis.position_size_multiplier < 1.0:
                        original_quantity = order.quantity
                        order.quantity = order.quantity * Decimal(
                            str(analysis.position_size_multiplier)
                        )
                        logger.info(
                            "order_quantity_adjusted_by_resolution_path",
                            market_id=order.market_id,
                            original_quantity=str(original_quantity),
                            adjusted_quantity=str(order.quantity),
                            multiplier=analysis.position_size_multiplier,
                            resolution_state=analysis.current_state.value,
                        )

                filtered_orders.append(order)
            else:
                logger.info(
                    "order_filtered_by_resolution_path",
                    market_id=order.market_id,
                    reason=analysis.reasoning if analysis else "unknown",
                    resolution_state=(
                        analysis.current_state.value if analysis else "unknown"
                    ),
                    time_to_resolution_hours=(
                        analysis.time_to_resolution_hours if analysis else None
                    ),
                )

        if len(filtered_orders) < len(orders):
            logger.info(
                "orders_filtered_by_resolution_path",
                original_count=len(orders),
                filtered_count=len(filtered_orders),
                removed_count=len(orders) - len(filtered_orders),
            )

        return filtered_orders

    async def _track_trade_outcomes(self, executed_orders: list) -> None:
        """Track trade outcomes with autonomous monitoring system.

        Args:
            executed_orders: List of executed Order objects.
        """
        if not executed_orders or not self.autonomous_system:
            return

        try:
            from polytrader.core.models import Signal
            from polytrader.core.types import OrderStatus, SignalDirection
            from polytrader.signals.polymarket.strategies.base_strategy import (
                TradeOutcome,
            )

            for order in executed_orders:
                # Only track filled orders
                if order.status not in [
                    OrderStatus.FILLED,
                    OrderStatus.PARTIALLY_FILLED,
                ]:
                    continue

                # Get strategy name
                strategy_name = "unknown"
                signal = None

                if hasattr(order, "metadata") and order.metadata:
                    strategy_name = order.metadata.get("strategy", "unknown")

                if hasattr(order, "signal") and order.signal:
                    signal = order.signal
                    if hasattr(signal, "source"):
                        strategy_name = signal.source or strategy_name
                else:
                    # Create dummy signal for tracking
                    signal = Signal(
                        market_id=order.market_id or "unknown",
                        outcome_id=order.outcome_id or "unknown",
                        direction=(
                            SignalDirection.LONG
                            if order.side.name == "BUY"
                            else SignalDirection.SHORT
                        ),
                        strength=0.7,
                        source=strategy_name,
                    )

                # Create TradeOutcome
                outcome = TradeOutcome(
                    market_id=order.market_id or "unknown",
                    outcome_id=order.outcome_id or "unknown",
                    signal=signal,
                    entry_price=float(order.price or 0.5),
                    exit_price=float(order.price or 0.5),
                    pnl=0.0,  # Will be calculated when position closes
                    was_profitable=True,  # Placeholder
                )

                # Track with autonomous system
                self.autonomous_system.on_trade_completed(strategy_name, outcome)

                logger.debug(
                    "trade_outcome_tracked",
                    strategy=strategy_name,
                    order_id=order.id,
                    market_id=order.market_id,
                )

        except Exception as e:
            logger.warning(
                "trade_outcome_tracking_failed",
                error=str(e),
                exc_info=True,
            )

    async def _publish_order_events(self, executed_orders: list) -> None:
        """Publish events for executed orders.

        Args:
            executed_orders: List of executed orders.
        """
        for order in executed_orders:
            await self.event_bus.publish(
                EventType.ORDER_SUBMITTED,
                {
                    "order_id": str(order.id) if order.id else None,
                    "market_id": order.market_id,
                    "outcome_id": order.outcome_id,
                },
                source="signal_pipeline",
            )
