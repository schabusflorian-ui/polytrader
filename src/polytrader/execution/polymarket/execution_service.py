"""
Execution service for Polymarket.

Handles order execution, position updates, and trade tracking.

Enhanced with:
- Squeeze detection (blocks orders against active squeezes)
- Position concentration checks (blocks orders in extremely concentrated markets)
- Hard liquidity utilization limits
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Optional

from polytrader.core.account_service import AccountService
from polytrader.core.config import get_settings
from polytrader.core.exceptions import RiskLimitExceededError
from polytrader.core.logging import get_logger, log_trading_decision, log_position_update
from polytrader.core.models import Order, Position, RiskControl, Trade
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderStatus, OrderType, RiskControlStatus, RiskControlType
from polytrader.data.polymarket import CLOBClient
from polytrader.data.storage import Database, OrderRepository, PositionRepository, TradeRepository, get_database
from polytrader.data.storage.repositories import RiskControlRepository
from polytrader.execution.polymarket.paper_execution import PaperExecutionService
from polytrader.execution.polymarket.slippage_tracker import SlippageTracker, get_slippage_tracker
from polytrader.execution.polymarket.smart_router import SmartOrderRouter, ExecutionStrategy
from polytrader.execution.polymarket.execution_quality import ExecutionQualityTracker, get_execution_quality_tracker
from polytrader.core.latency_tracker import get_latency_tracker
from polytrader.core.idempotency import get_idempotency_manager, IdempotencyError
from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer
from polytrader.risk.polymarket.risk_events import get_risk_event_handler
from polytrader.execution.polymarket.adaptive_execution import (
    AdaptiveArbitrageExecutor,
    ExecutionUrgency,
)
from polytrader.execution.polymarket.order_queue import OrderQueue, get_order_queue
import hashlib
import json
import uuid
from datetime import datetime as dt, timezone

logger = get_logger(__name__)

# Strategies that use adaptive execution (sliced orders by urgency)
ARBITRAGE_STRATEGIES = frozenset({
    "statistical_arbitrage",
    "triangular_arbitrage",
    "correlation_arbitrage",
    "cross_platform_arbitrage",
})


class PolymarketExecutionService:
    """Service for executing orders on Polymarket.

    Supports both live trading (via CLOB API) and paper trading (simulated).
    Automatically uses paper trading if configured or if CLOB API is unavailable.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        clob_client: Optional[CLOBClient] = None,
        paper_service: Optional[PaperExecutionService] = None,
        slippage_tracker: Optional[SlippageTracker] = None,
        smart_router: Optional[SmartOrderRouter] = None,
        use_smart_routing: bool = True,
        risk_manager: Optional["PolymarketRiskManager"] = None,
        enable_enhanced_validation: bool = True,
        lifecycle_manager: Optional[PositionLifecycleManager] = None,
    ) -> None:
        """Initialize execution service.

        Args:
            database: Database instance (uses global if None).
            clob_client: CLOB API client (creates new if None, only for live trading).
            paper_service: Paper trading service (creates new if None, only for paper trading).
            slippage_tracker: Optional slippage tracker (uses global if None).
            smart_router: Optional smart order router (creates default if None).
            use_smart_routing: Whether to use smart routing (default True).
            risk_manager: Optional existing risk manager (for drawdown checks).
            enable_enhanced_validation: Enable squeeze/concentration checks (default True).
            lifecycle_manager: Optional position lifecycle manager for state tracking.
        """
        self.database = database or get_database()
        self.settings = get_settings()
        self.account_service = AccountService(database=self.database)
        self.clob_client = clob_client or CLOBClient() if not self.settings.paper_trading else None
        self.paper_service = paper_service or PaperExecutionService(
            database=self.database,
            bankruptcy_threshold_pct=0.10,  # Halt trading if equity falls below 10% of initial capital
        )
        self.slippage_tracker = slippage_tracker or get_slippage_tracker()
        self.latency_tracker = get_latency_tracker()
        self.smart_router = smart_router or SmartOrderRouter()
        self.use_smart_routing = use_smart_routing
        self.execution_quality_tracker = get_execution_quality_tracker()
        self.idempotency_manager = get_idempotency_manager(database=self.database)
        self.risk_manager = risk_manager
        self.enable_enhanced_validation = enable_enhanced_validation
        self.lifecycle_manager = lifecycle_manager
        
        # Risk budgeting (optional - for multi-strategy/agent setups)
        self.risk_budget_manager = None  # Will be set if needed

        # Order queue for CLOB outage resilience
        self.order_queue: OrderQueue = get_order_queue()

        # Warm up in-memory trackers from DB (survives restarts)
        self._warm_up_trackers()

    def _warm_up_trackers(self) -> None:
        """Load recent telemetry from DB into in-memory trackers."""
        try:
            self.slippage_tracker.warm_up_from_db(self.database)
        except Exception as e:
            logger.warning("slippage_tracker_warm_up_error", error=str(e))
        try:
            self.execution_quality_tracker.warm_up_from_db(self.database)
        except Exception as e:
            logger.warning("execution_quality_warm_up_error", error=str(e))

    def execute_order(
        self,
        order: Order,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        current_price: Optional[Decimal] = None,
    ) -> Order:
        """Execute an order on Polymarket.

        Uses paper trading if configured, otherwise attempts live trading via CLOB API.
        Falls back to paper trading if CLOB API is unavailable (e.g., geo-restrictions).

        Args:
            order: Order to execute.
            market: Market being traded.
            orderbook: Current orderbook snapshot (optional, for paper trading fill simulation).
            current_price: Current market price (optional, fallback for paper trading).

        Returns:
            Updated order with execution details.

        Raises:
            ExecutionError: If order execution fails (live trading only).
        """
        # Extract trace_id from order metadata for E2E latency tracking
        from polytrader.core.latency_tracker import get_e2e_latency_tracker
        e2e_tracker = get_e2e_latency_tracker()
        trace_id = order.metadata.get("trace_id") if order.metadata else None

        if trace_id:
            e2e_tracker.checkpoint(trace_id, "execution_received")

        # Track latency
        with self.latency_tracker.measure("order_execution", metadata={"order_id": order.id}):
            # CRITICAL: Capture original order params BEFORE risk adjustment
            # These are used for idempotency key generation to ensure:
            # - Same original request always gets same idempotency key
            # - Risk-adjusted quantities don't change the key
            # - Retries of same request are properly deduplicated
            original_quantity = order.quantity
            original_price = order.price

            # Risk validation (enforce critical limits)
            if trace_id:
                e2e_tracker.checkpoint(trace_id, "risk_validation_started")

            with self.latency_tracker.measure_component("risk_validation"):
                try:
                    # Get current equity for risk validation
                    with self.latency_tracker.measure_component("equity_lookup"):
                        try:
                            account = self.account_service.get_account("default")
                            current_equity = account.equity
                        except Exception as e:
                            logger.error(
                                "equity_retrieval_failed_blocking_order",
                                error=str(e),
                                order_id=order.id,
                            )
                            raise RiskLimitExceededError(
                                f"Cannot retrieve account equity for risk validation: {e}"
                            ) from e

                    # Create risk enforcer with existing risk manager for drawdown checks
                    risk_enforcer = RiskEnforcer(
                        database=self.database,
                        risk_manager=self.risk_manager,
                    )

                    # Check risk budget if strategy is known (optional check)
                    strategy_name = None
                    # Try to get strategy from order metadata if available
                    if hasattr(order, "metadata") and order.metadata and isinstance(order.metadata, dict):
                        strategy_name = order.metadata.get("strategy_name")
                    if strategy_name and self.risk_budget_manager:
                        budget_result = self.risk_budget_manager.check_budget_available(
                            strategy_name=strategy_name,
                            proposed_order=order,
                            market=market,
                        )
                        if not budget_result.approved:
                            logger.warning(
                                "order_blocked_by_risk_budget",
                                order_id=order.id,
                                strategy_name=strategy_name,
                                reason=budget_result.message,
                            )
                            raise RiskLimitExceededError(
                                f"Order blocked by risk budget: {budget_result.message}"
                            )

                    # Validate order against risk limits (basic sync validation)
                    with self.latency_tracker.measure_component("risk_rules"):
                        validation_result = risk_enforcer.validate_order(
                            order=order,
                            market=market,
                            current_equity=current_equity,
                            account_id="default",
                        )

                    # Enhanced validation: squeeze detection and concentration checks
                    if self.enable_enhanced_validation and validation_result.approved:
                        with self.latency_tracker.measure_component("enhanced_validation"):
                            validation_result = self._run_enhanced_validation(
                                risk_enforcer=risk_enforcer,
                                order=order,
                                market=market,
                                current_equity=current_equity,
                            )

                    if not validation_result.approved:
                        # Critical limit violation - block trade
                        logger.critical(
                            "order_blocked_by_risk_enforcer",
                            order_id=order.id,
                            reason=validation_result.reason,
                            severity=validation_result.severity,
                        )

                        # Emit risk event
                        event_handler = get_risk_event_handler()
                        event_handler.emit_limit_violation(
                            limit_name="order_validation",
                            actual_value=order.quantity,
                            limit_value=0,  # Would need to get actual limit
                            account_id="default",
                            market_id=order.market_id,
                            severity=validation_result.severity,
                        )

                        raise RiskLimitExceededError(
                            f"Order blocked by risk enforcer: {validation_result.reason}"
                        )

                    # Log warnings if any
                    if validation_result.warnings:
                        logger.warning(
                            "order_risk_warnings",
                            order_id=order.id,
                            warnings=validation_result.warnings,
                        )

                        # Emit exposure warnings
                        event_handler = get_risk_event_handler()
                        for warning in validation_result.warnings:
                            if "exposure" in warning.lower():
                                event_handler.emit_exposure_warning(
                                    exposure_type="order",
                                    current_exposure=order.quantity,
                                    limit=order.quantity * 2,  # Placeholder
                                    utilization=0.8,  # Placeholder
                                    account_id="default",
                                )

                    # Apply adjusted quantity if risk enforcer modified it
                    if validation_result.adjusted_quantity is not None:
                        logger.info(
                            "order_quantity_adjusted_by_risk",
                            order_id=order.id,
                            original_quantity=str(order.quantity),
                            adjusted_quantity=str(validation_result.adjusted_quantity),
                        )
                        order.quantity = validation_result.adjusted_quantity

                except RiskLimitExceededError:
                    # Re-raise risk limit exceptions
                    raise
                except Exception as e:
                    # Fail closed - unexpected risk validation errors should block trades
                    logger.error(
                        "risk_validation_error",
                        order_id=order.id,
                        error=str(e),
                        exc_info=True,
                    )
                    raise RiskLimitExceededError(
                        f"Risk validation failed unexpectedly: {e}. Order blocked for safety."
                    ) from e

            # Risk validation completed successfully
            if trace_id:
                e2e_tracker.checkpoint(trace_id, "risk_validation_completed")

            # Arbitrage: use adaptive execution (sliced orders by urgency)
            strategy_name = None
            if hasattr(order, "metadata") and order.metadata and isinstance(order.metadata, dict):
                strategy_name = order.metadata.get("strategy_name")
            is_adaptive_slice = (
                hasattr(order, "metadata") and order.metadata
                and order.metadata.get("_adaptive_slice") is True
            )
            if strategy_name in ARBITRAGE_STRATEGIES and not is_adaptive_slice:
                urgency_str = (order.metadata or {}).get("urgency", "medium").upper()
                try:
                    urgency = ExecutionUrgency[urgency_str]
                except KeyError:
                    urgency = ExecutionUrgency.MEDIUM
                liquidity_depth = getattr(market, "liquidity", None)
                if liquidity_depth is not None:
                    liquidity_depth = Decimal(str(liquidity_depth))
                price = order.price or current_price or Decimal("0.5")
                executor = AdaptiveArbitrageExecutor()
                plan = executor.create_execution_plan(
                    market_id=order.market_id or market.id,
                    outcome_id=order.outcome_id or "",
                    side=order.side.name,
                    size=order.quantity,
                    urgency=urgency,
                    current_price=price,
                    liquidity_depth=liquidity_depth,
                )
                logger.info(
                    "adaptive_execution_plan_created",
                    order_id=order.id,
                    strategy_name=strategy_name,
                    num_slices=len(plan.orders),
                    urgency=urgency.value,
                )
                total_filled = Decimal("0")
                for eo in plan.orders:
                    slice_order = Order(
                        market_id=eo.market_id,
                        outcome_id=eo.outcome_id,
                        side=OrderSide.BUY if eo.side == "BUY" else OrderSide.SELL,
                        quantity=eo.size,
                        price=eo.limit_price or price,
                        order_type=OrderType.MARKET if eo.order_type == "MARKET" else OrderType.LIMIT,
                        metadata={"_adaptive_slice": True},
                    )
                    slice_result = self._execute_single_order(
                        slice_order, market, orderbook, current_price or price
                    )
                    if slice_result.filled_quantity:
                        total_filled += slice_result.filled_quantity
                order.filled_quantity = total_filled
                order.status = (
                    OrderStatus.FILLED if total_filled >= order.quantity else OrderStatus.PARTIALLY_FILLED
                )
                if total_filled > 0 and orderbook:
                    self._track_slippage(order, order, orderbook, market)
                return order

            return self._execute_single_order(order, market, orderbook, current_price)

    def _execute_single_order(
        self,
        order: Order,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        current_price: Optional[Decimal] = None,
    ) -> Order:
        """Execute a single order (smart routing + paper/live). Used for non-arbitrage or per-slice."""
        # Smart routing: route order for optimal execution
        routed_order = None
        if self.use_smart_routing:
            with self.latency_tracker.measure_component("smart_routing"):
                routed_order = self.smart_router.route_order(
                    order=order,
                    market=market,
                    orderbook=orderbook,
                )
                if routed_order.market_impact.recommended_split:
                    logger.info(
                        "order_routed_with_split",
                        order_id=order.id,
                        strategy=routed_order.execution_strategy.value,
                        num_chunks=len(routed_order.child_orders),
                        estimated_impact_bps=routed_order.market_impact.estimated_impact_bps,
                    )
        # Check if we should use paper trading
        use_paper_trading = self.settings.paper_trading
        if use_paper_trading:
            logger.info("using_paper_trading", order_id=order.id)
            with self.latency_tracker.measure_component("paper_execution"):
                if routed_order and routed_order.child_orders:
                    result = order
                    for child_order in routed_order.child_orders:
                        child_result = self.paper_service.execute_order(
                            child_order, market, orderbook, current_price
                        )
                        if child_result.status == OrderStatus.FILLED:
                            result.status = OrderStatus.PARTIALLY_FILLED if result.status != OrderStatus.FILLED else OrderStatus.FILLED
                            result.filled_quantity = (result.filled_quantity or Decimal("0")) + (child_result.filled_quantity or Decimal("0"))
                else:
                    result = self.paper_service.execute_order(order, market, orderbook, current_price)
            if result.status in [OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED] and orderbook:
                self._track_slippage(order, result, orderbook, market)
            return result
        # Attempt live trading
        try:
            # Build request_data using ORIGINAL params for idempotency
            # CRITICAL: Use original_quantity/original_price captured before risk adjustment
            # This ensures same original request always gets same idempotency key,
            # regardless of how risk validation adjusts the quantity
            request_data = {
                "market_id": order.market_id or market.id,
                "outcome_id": order.outcome_id,
                "side": order.side.name,
                "quantity": str(original_quantity),  # Use ORIGINAL, not risk-adjusted
                "price": str(original_price) if original_price else None,  # Use ORIGINAL
            }
            if not order.idempotency_key:
                order.idempotency_key = self.idempotency_manager.generate_key(
                    "order", request_data
                )
            request_hash = hashlib.sha256(
                json.dumps(request_data, sort_keys=True).encode()
            ).hexdigest()
            is_duplicate, cached_result = self.idempotency_manager.check_duplicate(
                order.idempotency_key, request_hash
            )
            if is_duplicate:
                if cached_result:
                    logger.info("idempotent_order_retry", order_id=order.id, idempotency_key=order.idempotency_key)
                else:
                    raise IdempotencyError(
                        f"Order with idempotency key '{order.idempotency_key}' is already in progress"
                    )
            self.idempotency_manager.record_request(order.idempotency_key, request_hash)
            self.execution_quality_tracker.record_order_submission(order)
            logger.info(
                "order_execution_started",
                order_id=order.id,
                market_id=market.id,
                outcome_id=order.outcome_id,
                side=order.side.name,
                quantity=str(order.quantity),
                idempotency_key=order.idempotency_key,
            )
            if not self.clob_client:
                raise Exception("CLOB client not available")

            # Track CLOB API call latency separately
            with self.latency_tracker.measure_component("clob_api_call"):
                response = self.clob_client.place_order(
                    market_id=order.market_id or market.id,
                    outcome_id=order.outcome_id or "",
                    side=order.side,
                    size=float(order.quantity),
                    price=float(order.price) if order.price else None,
                    order_type=order.order_type,
                )

            order.broker_order_id = response.get("orderId")
            order.status = OrderStatus.SUBMITTED

            # E2E checkpoint: order submitted
            if trace_id:
                e2e_tracker.checkpoint(trace_id, "order_submitted")

            # CRITICAL: Record idempotency result IMMEDIATELY after successful API call
            # This must happen BEFORE database persistence to minimize the window
            # where a crash could lead to duplicate orders on restart.
            # If we crash after API call but before this, the idempotency record
            # prevents duplicate submission on retry.
            if order.idempotency_key:
                self.idempotency_manager.record_result(
                    order.idempotency_key,
                    result={
                        "order_id": order.id,
                        "broker_order_id": order.broker_order_id,
                        "status": order.status.value,
                    },
                    status="pending",  # Will be updated to "completed" when filled
                )

            with self.database.session() as session:
                order_repo = OrderRepository(session)
                order_repo.create(order)
            log_trading_decision(
                logger,
                event="order_executed",
                symbol=None,
                direction=order.side.name,
                quantity=float(order.quantity),
                reason=f"Signal: {order.id}",
                market_id=market.id,
                outcome_id=order.outcome_id,
            )
            logger.info("order_execution_completed", order_id=order.id, broker_order_id=order.broker_order_id)
            self.execution_quality_tracker.record_order_update(order)
            if order.status == OrderStatus.FILLED:
                self._track_slippage(order, order, orderbook, market)
                self._track_bet_for_expert_metrics(order, market)

                # E2E checkpoint: order filled
                if trace_id:
                    e2e_tracker.checkpoint(trace_id, "order_filled")
                    e2e_tracker.finalize_trace(trace_id)

            return order
        except Exception as e:
            # Queue orders during circuit breaker outage instead of losing them
            from polytrader.core.circuit_breaker import CircuitBreakerOpenError
            if isinstance(e, CircuitBreakerOpenError):
                if self.order_queue.enqueue(order, market, orderbook, current_price):
                    logger.warning(
                        "order_queued_circuit_breaker_open",
                        order_id=order.id,
                        queue_size=self.order_queue.size(),
                    )
                    order.status = OrderStatus.PENDING
                    return order
                # Queue full — fall through to normal error handling

            logger.error(
                "clob_api_failed",
                order_id=order.id,
                error=str(e),
                exc_info=True,
            )

            # Only fall back to paper trading if explicitly configured
            if self.settings.fallback_to_paper_on_error:
                logger.warning(
                    "falling_back_to_paper_trading",
                    order_id=order.id,
                    reason="CLOB API failure with fallback enabled",
                )

                # CRITICAL: Re-run risk validation before paper trading fallback
                # Market conditions may have changed, and paper trading should
                # respect the same risk limits as live trading
                try:
                    # Get fresh equity
                    try:
                        account = self.account_service.get_account("default")
                        fallback_equity = account.equity
                    except (ValueError, KeyError, AttributeError) as e:
                        logger.warning("fallback_equity_retrieval_failed", error=str(e))
                        fallback_equity = None

                    risk_enforcer = RiskEnforcer(
                        database=self.database,
                        risk_manager=self.risk_manager,
                    )
                    fallback_validation = risk_enforcer.validate_order(
                        order=order,
                        market=market,
                        current_equity=fallback_equity,
                        account_id="default",
                    )

                    if not fallback_validation.approved:
                        logger.warning(
                            "paper_trading_fallback_blocked_by_risk",
                            order_id=order.id,
                            reason=fallback_validation.reason,
                            message="Order would have been placed via paper trading but failed risk re-validation",
                        )
                        raise RiskLimitExceededError(
                            f"Paper trading fallback blocked by risk: {fallback_validation.reason}"
                        )

                except RiskLimitExceededError:
                    raise
                except Exception as risk_error:
                    # Fail closed on risk validation error
                    logger.error(
                        "paper_trading_fallback_risk_check_failed",
                        order_id=order.id,
                        error=str(risk_error),
                    )
                    raise RiskLimitExceededError(
                        f"Paper trading fallback blocked - risk check failed: {risk_error}"
                    )

                result = self.paper_service.execute_order(order, market, orderbook, current_price)
                self.execution_quality_tracker.record_order_update(result)
                if result.status == OrderStatus.FILLED and orderbook:
                    self._track_slippage(order, result, orderbook, market)
                    self._track_bet_for_expert_metrics(result, market)
                return result
            else:
                from polytrader.core.exceptions import ExecutionError
                raise ExecutionError(
                    f"CLOB API failed and paper trading fallback is disabled: {e}"
                ) from e

    def _track_slippage(
        self,
        order: Order,
        executed_order: Order,
        orderbook: Optional[OrderbookSnapshot],
        market: Market,
    ) -> None:
        """Track slippage for executed order.
        
        Args:
            order: Original order.
            executed_order: Executed order (may have different fill price).
            orderbook: Orderbook snapshot.
            market: Market.
        """
        try:
            # Get expected price (from order or orderbook)
            expected_price = order.price
            if expected_price is None and orderbook:
                if order.side == OrderSide.BUY:
                    expected_price = orderbook.best_ask_price or orderbook.midpoint
                else:
                    expected_price = orderbook.best_bid_price or orderbook.midpoint
            
            if expected_price is None:
                return
            
            # Get actual fill price
            actual_price = executed_order.filled_price or executed_order.price
            if actual_price is None:
                return
            
            # Create trade for slippage tracking
            from polytrader.core.models import Trade
            trade = Trade(
                order_id=order.id,
                market_id=order.market_id or market.id,
                outcome_id=order.outcome_id or "",
                side=order.side,
                quantity=executed_order.filled_quantity or order.quantity,
                price=actual_price,
            )
            
            # Record slippage
            self.slippage_tracker.record_trade(
                order=order,
                trade=trade,
                expected_price=expected_price,
                market_liquidity=market.liquidity,
            )
        except Exception as e:
            logger.debug("slippage_tracking_failed", order_id=order.id, error=str(e))

    def update_order_status(self, order_id: str, status: OrderStatus) -> Order:
        """Update order status (typically from WebSocket updates).

        Args:
            order_id: Order ID.
            status: New status.

        Returns:
            Updated order.
        """
        with self.database.session() as session:
            order_repo = OrderRepository(session)
            order_repo.update_status(order_id, status.value)

            db_order = order_repo.get(order_id)
            if not db_order:
                raise ValueError(f"Order not found: {order_id}")

            # Convert to domain model
            from polytrader.core.models import Order as OrderModel
            from polytrader.core.types import OrderSide as OrderSideEnum, OrderType as OrderTypeEnum

            return OrderModel(
                id=db_order.id,
                symbol=db_order.symbol,
                market_id=db_order.market_id,
                outcome_id=db_order.outcome_id,
                side=OrderSideEnum[db_order.side],
                order_type=OrderTypeEnum(db_order.order_type),
                quantity=db_order.quantity,
                price=db_order.price,
                status=OrderStatus(db_order.status),
                created_at=db_order.created_at,
                filled_quantity=db_order.filled_quantity,
                filled_price=db_order.filled_price,
                broker_order_id=db_order.broker_order_id,
                error_message=db_order.error_message,
            )

    def record_trade(self, trade: Trade, order: Optional[Order] = None) -> Trade:
        """Record a trade execution.

        Args:
            trade: Trade to record.
            order: Optional original order (for slippage tracking).

        Returns:
            Recorded trade.
        """
        # Build update dict for frozen Trade model
        trade_updates: dict = {}

        # Propagate strategy_id from order if not already set
        if order and not trade.strategy_id:
            trade_updates["strategy_id"] = order.strategy_id

        # Track slippage if order provided — persist on Trade for DB durability
        if order:
            try:
                measurement = self.slippage_tracker.record_trade(
                    order=order,
                    trade=trade,
                    expected_price=order.price,
                )
                trade_updates["expected_price"] = measurement.expected_price
                trade_updates["slippage_bps"] = measurement.slippage_bps
            except Exception as e:
                logger.warning("slippage_tracking_failed", trade_id=trade.id, error=str(e))

        if trade_updates:
            trade = trade.model_copy(update=trade_updates)

        with self.database.session() as session:
            trade_repo = TradeRepository(session)
            trade_repo.create(trade)

            # Update position (with row-level lock to prevent race conditions)
            position_repo = PositionRepository(session)
            position = position_repo.get(
                market_id=trade.market_id,
                outcome_id=trade.outcome_id,
                for_update=True,  # SELECT FOR UPDATE: prevents concurrent modification
            )

            if position:
                # Update existing position
                if trade.side == OrderSide.BUY:
                    # Calculate weighted average entry price BEFORE updating quantity
                    old_quantity = position.quantity
                    if position.entry_price and old_quantity > 0:
                        total_cost = (position.entry_price * old_quantity) + (
                            trade.price * trade.quantity
                        )
                        position.entry_price = total_cost / (old_quantity + trade.quantity)
                    else:
                        position.entry_price = trade.price

                    position.quantity += trade.quantity
                    position.outcome_token_quantity = (
                        (position.outcome_token_quantity or Decimal("0")) + trade.quantity
                    )
                else:
                    # SELL: reduce position size, do NOT change entry price
                    position.quantity -= trade.quantity
                    position.outcome_token_quantity = (
                        (position.outcome_token_quantity or Decimal("0")) - trade.quantity
                    )

                position.current_price = trade.price

                log_position_update(
                    logger,
                    event="position_updated_after_fill",
                    market_id=trade.market_id,
                    outcome_id=trade.outcome_id,
                    old_quantity=old_quantity,
                    new_quantity=position.quantity,
                    fill_price=trade.price,
                    trade_id=trade.id,
                    side=trade.side.value,
                )
            else:
                # Create new position
                from polytrader.core.models import Position as PositionModel

                # Propagate strategy_id from order to position
                strategy_id = trade.strategy_id or (order.strategy_id if order else None)

                new_position = PositionModel(
                    market_id=trade.market_id,
                    outcome_id=trade.outcome_id,
                    quantity=trade.quantity if trade.side == OrderSide.BUY else -trade.quantity,
                    outcome_token_quantity=trade.quantity if trade.side == OrderSide.BUY else -trade.quantity,
                    entry_price=trade.price,
                    current_price=trade.price,
                    strategy_id=strategy_id,
                )
                position_repo.create_or_update(new_position)

                log_position_update(
                    logger,
                    event="position_opened",
                    market_id=trade.market_id,
                    outcome_id=trade.outcome_id,
                    old_quantity=Decimal("0"),
                    new_quantity=new_position.quantity,
                    fill_price=trade.price,
                    trade_id=trade.id,
                    side=trade.side.value,
                )

            # Track position lifecycle state (if lifecycle manager available)
            if self.lifecycle_manager:
                try:
                    position_id = f"{trade.market_id}_{trade.outcome_id}"
                    existing_ctx = self.lifecycle_manager.get_position(position_id)
                    
                    if not existing_ctx and trade.side == OrderSide.BUY:
                        # New position - open and track
                        target_size = order.quantity if order else trade.quantity
                        ctx = self.lifecycle_manager.open_position(
                            market_id=trade.market_id,
                            position_id=position_id,
                            side="yes" if trade.outcome_id else "no",
                            target_size=target_size,
                            entry_price=trade.price,
                            entry_reason=f"Trade {trade.id}",
                        )
                        # Confirm signal and handle fill
                        self.lifecycle_manager.confirm_signal(position_id)
                        self.lifecycle_manager.handle_fill(position_id, trade.quantity, trade.price)
                        logger.debug(
                            "position_lifecycle_opened",
                            position_id=position_id,
                            state=ctx.current_state.value if ctx else "unknown",
                        )
                    elif existing_ctx:
                        # Existing position - update with fill
                        new_size = existing_ctx.current_size + (
                            trade.quantity if trade.side == OrderSide.BUY else -trade.quantity
                        )
                        if new_size > 0:
                            self.lifecycle_manager.handle_fill(position_id, new_size, trade.price)
                        else:
                            # Position closed
                            self.lifecycle_manager.handle_fill(position_id, Decimal("0"), trade.price)
                        logger.debug(
                            "position_lifecycle_updated",
                            position_id=position_id,
                            new_size=str(new_size),
                        )
                except Exception as e:
                    logger.warning(
                        "position_lifecycle_tracking_failed",
                        trade_id=trade.id,
                        error=str(e),
                    )

            # Wire recommend_exit_time: create time-based risk control (Agent 08)
            if trade.side == OrderSide.BUY and order and getattr(order, "metadata", None) and order.metadata.get("recommend_exit_time"):
                try:
                    exit_at_str = order.metadata["recommend_exit_time"]
                    exit_at = dt.fromisoformat(exit_at_str.replace("Z", "+00:00"))
                    pos = position_repo.get(market_id=trade.market_id, outcome_id=trade.outcome_id)
                    if pos and getattr(pos, "id", None):
                        risk_repo = RiskControlRepository(session)
                        control = RiskControl(
                            control_id=str(uuid.uuid4()),
                            position_id=pos.id,
                            market_id=trade.market_id,
                            outcome_id=trade.outcome_id or "",
                            control_type=RiskControlType.TIME_BASED_EXIT,
                            time_based_exit_at=exit_at,
                            status=RiskControlStatus.ACTIVE,
                            created_at=dt.now(timezone.utc),
                            metadata={"source": "recommend_exit_time", "reason": order.metadata.get("recommend_exit_reason", "exit_before_acceleration")},
                        )
                        risk_repo.create(control)
                        logger.info(
                            "recommend_exit_time_risk_control_created",
                            market_id=trade.market_id,
                            outcome_id=trade.outcome_id,
                            time_based_exit_at=exit_at_str,
                        )
                except (ValueError, TypeError) as e:
                    logger.warning(
                        "recommend_exit_time_risk_control_skip",
                        market_id=trade.market_id,
                        error=str(e),
                    )

            # Update account cash balance (CRITICAL: Must be in same transaction as trade/position)
            trade_cost = trade.quantity * trade.price + trade.fee
            if trade.side == OrderSide.BUY:
                # Debit cash for BUY
                cash_delta = -trade_cost
            else:
                # Credit cash for SELL (minus fee)
                cash_delta = (trade.quantity * trade.price) - trade.fee

            try:
                # Pass session so cash update participates in same transaction
                # This ensures atomicity: trade, position, and cash all commit together
                self.account_service.update_cash(
                    account_id="default",
                    delta=cash_delta,
                    reason=f"Trade execution: {trade.id}",
                    transaction_type="TRADE",
                    reference_id=trade.id or trade.order_id,
                    metadata={"order_id": trade.order_id, "trade_id": trade.id, "market_id": trade.market_id},
                    session=session,  # CRITICAL: Use same session for atomicity
                )
                logger.info("trade_recorded_with_cash_update", trade_id=trade.id, order_id=trade.order_id, cash_delta=str(cash_delta))
            except Exception as e:
                logger.error(
                    "account_cash_update_failed_rolling_back",
                    trade_id=trade.id,
                    error=str(e),
                    exc_info=True,
                )
                # Re-raise to rollback entire transaction (trade, position, and cash)
                raise

        return trade

    def cancel_order(self, order_id: str) -> bool:
        """Cancel an order.

        Args:
            order_id: Order ID to cancel.

        Returns:
            True if order was cancelled successfully.
        """
        logger.info("order_cancellation_started", order_id=order_id)

        # CRITICAL: Add idempotency protection for cancel operations
        # This prevents duplicate cancel attempts if the operation succeeds
        # on the broker but fails to update local database
        cancel_idempotency_key = self.idempotency_manager.generate_key(
            "cancel", {"order_id": order_id}
        )
        cancel_hash = hashlib.sha256(f"cancel:{order_id}".encode()).hexdigest()

        is_duplicate, cached_result = self.idempotency_manager.check_duplicate(
            cancel_idempotency_key, cancel_hash
        )
        if is_duplicate:
            if cached_result:
                logger.info(
                    "idempotent_cancel_retry",
                    order_id=order_id,
                    idempotency_key=cancel_idempotency_key,
                    message="Cancel already processed - returning cached result",
                )
                return cached_result.get("success", True)
            else:
                logger.warning(
                    "cancel_already_in_progress",
                    order_id=order_id,
                    idempotency_key=cancel_idempotency_key,
                )
                return False

        self.idempotency_manager.record_request(cancel_idempotency_key, cancel_hash)

        try:
            # Get order to find broker_order_id
            with self.database.session() as session:
                order_repo = OrderRepository(session)
                db_order = order_repo.get(order_id)

                if not db_order:
                    logger.warning("order_not_found", order_id=order_id)
                    self.idempotency_manager.record_result(
                        cancel_idempotency_key,
                        result={"success": False, "reason": "order_not_found"},
                        status="completed",
                    )
                    return False

                if not db_order.broker_order_id:
                    logger.warning("order_no_broker_id", order_id=order_id)
                    self.idempotency_manager.record_result(
                        cancel_idempotency_key,
                        result={"success": False, "reason": "no_broker_id"},
                        status="completed",
                    )
                    return False

                # Cancel via CLOB API (if available)
                if self.clob_client:
                    self.clob_client.cancel_order(db_order.broker_order_id)
                elif db_order.broker_order_id and db_order.broker_order_id.startswith("PAPER-"):
                    # Paper trading order - just update status
                    logger.info("paper_order_cancel", order_id=order_id)
                else:
                    logger.warning("cannot_cancel_order_no_client", order_id=order_id)
                    self.idempotency_manager.record_result(
                        cancel_idempotency_key,
                        result={"success": False, "reason": "no_client"},
                        status="completed",
                    )
                    return False

                # Update status
                order_repo.update_status(order_id, OrderStatus.CANCELLED.value)

            # Record successful cancellation
            self.idempotency_manager.record_result(
                cancel_idempotency_key,
                result={"success": True, "order_id": order_id},
                status="completed",
            )

            logger.info("order_cancelled", order_id=order_id)
            return True

        except Exception as e:
            logger.error("order_cancellation_failed", order_id=order_id, error=str(e), exc_info=True)
            # Don't record failure result - allow retry
            return False

    def drain_queued_orders(self) -> list[Order]:
        """Re-submit orders that were queued during CLOB outage.

        Call this after the circuit breaker transitions back to CLOSED,
        or periodically from the trading loop.

        Returns:
            List of orders that were re-submitted (results may be FILLED, REJECTED, etc.)
        """
        queued = self.order_queue.drain()
        if not queued:
            return []

        logger.info("draining_queued_orders", count=len(queued))
        results: list[Order] = []

        for item in queued:
            try:
                result = self.execute_order(
                    item.order, item.market, item.orderbook, item.current_price
                )
                results.append(result)
                logger.info(
                    "queued_order_resubmitted",
                    order_id=item.order.id,
                    status=result.status.value if hasattr(result.status, "value") else str(result.status),
                    age_seconds=(dt.now(timezone.utc) - item.queued_at).total_seconds(),
                )
            except Exception as e:
                logger.error(
                    "queued_order_resubmit_failed",
                    order_id=item.order.id,
                    error=str(e),
                    exc_info=True,
                )

        logger.info("queued_orders_drain_complete", submitted=len(results), total=len(queued))
        return results

    def close(self) -> None:
        """Close API client connections."""
        if self.clob_client:
            self.clob_client.close()

    def _run_enhanced_validation(
        self,
        risk_enforcer: RiskEnforcer,
        order: Order,
        market: Market,
        current_equity: Optional[Decimal],
    ):
        """Run enhanced validation including squeeze and concentration checks.
        
        This runs the async validation synchronously. If already in an event loop,
        it creates a new thread to avoid blocking.
        
        Args:
            risk_enforcer: Risk enforcer instance.
            order: Order to validate.
            market: Market being traded.
            current_equity: Current account equity.
            
        Returns:
            RiskValidationResult from enhanced validation.
        """
        try:
            # Try to get running loop
            try:
                loop = asyncio.get_running_loop()
                # We're already in an async context - need to handle differently
                # Use a thread pool to run the async code
                import concurrent.futures
                
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                    future = executor.submit(
                        self._run_async_validation_in_thread,
                        risk_enforcer, order, market, current_equity
                    )
                    return future.result(timeout=5.0)  # 5 second timeout
                    
            except RuntimeError:
                # No running loop - we can use asyncio.run()
                return asyncio.run(
                    risk_enforcer.validate_order_async(
                        order=order,
                        market=market,
                        current_equity=current_equity,
                        account_id="default",
                        check_squeeze=True,
                        check_concentration=True,
                    )
                )
                
        except Exception as e:
            # On failure, BLOCK the order - enhanced validation failure is critical
            logger.error(
                "enhanced_validation_failed_blocking_order",
                order_id=order.id,
                error=str(e),
            )
            # Return rejection result - fail-safe approach
            from polytrader.risk.polymarket.risk_enforcer import RiskValidationResult
            return RiskValidationResult(
                approved=False,
                reason=f"Enhanced validation failed: {e}",
                severity="critical",
                warnings=["Enhanced validation system error - order blocked for safety"],
            )
    
    def _run_async_validation_in_thread(
        self,
        risk_enforcer: RiskEnforcer,
        order: Order,
        market: Market,
        current_equity: Optional[Decimal],
    ):
        """Helper to run async validation in a separate thread."""
        # Create new event loop for this thread
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            return loop.run_until_complete(
                risk_enforcer.validate_order_async(
                    order=order,
                    market=market,
                    current_equity=current_equity,
                    account_id="default",
                    check_squeeze=True,
                    check_concentration=True,
                )
            )
        finally:
            loop.close()

    def _track_bet_for_expert_metrics(self, order: Order, market: Market) -> None:
        """Track bet in expert metrics system for CLV and performance tracking.
        
        Args:
            order: Filled order to track.
            market: Market being traded.
        """
        try:
            from polytrader.data.metrics.expert_integration_accessor import get_expert_metrics_integration
            
            with self.database.session() as session:
                integration = get_expert_metrics_integration(session)
                
                # Determine strategy name from order metadata or default
                strategy_name = None
                if hasattr(order, 'strategy_name'):
                    strategy_name = order.strategy_name
                elif hasattr(order, 'metadata') and isinstance(order.metadata, dict):
                    strategy_name = order.metadata.get('strategy_name')
                
                # Track bet placement for CLV calculation
                integration.on_bet_placed(
                    bet_id=order.id,
                    market_id=order.market_id,
                    outcome_id=order.outcome_id,
                    bet_price=float(order.average_fill_price or order.price),
                    bet_size=float(order.filled_quantity or order.quantity),
                    side='buy' if order.side == OrderSide.BUY else 'sell',
                    strategy_name=strategy_name,
                    category=market.category if hasattr(market, 'category') else None,
                )
                
                session.commit()
                
                logger.debug(
                    "bet_tracked_for_expert_metrics",
                    bet_id=order.id,
                    market_id=order.market_id[:16],
                    strategy=strategy_name
                )
        except Exception as e:
            logger.error("bet_tracking_failed", order_id=order.id, error=str(e))
            # Don't fail order execution if tracking fails

    # =========================================================================
    # ASYNC EXECUTION METHODS
    # =========================================================================
    # Use these methods in async contexts for better latency (no thread blocking):
    #   - execute_order_async() instead of execute_order()
    #   - cancel_order_async() instead of cancel_order()
    # =========================================================================

    async def execute_order_async(
        self,
        order: Order,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        current_price: Optional[Decimal] = None,
    ) -> Order:
        """Async version of execute_order for better latency.

        Use this in async contexts to avoid thread blocking during CLOB API calls.
        Reduces latency by 100-300ms per order compared to sync version.

        Args:
            order: Order to execute.
            market: Market being traded.
            orderbook: Current orderbook snapshot (optional).
            current_price: Current market price (optional).

        Returns:
            Updated order with execution details.

        Raises:
            ExecutionError: If order execution fails.
            RiskLimitExceededError: If risk validation fails.
        """
        # Track latency
        with self.latency_tracker.measure("order_execution_async", metadata={"order_id": order.id}):
            # Risk validation (sync - fast, CPU-bound)
            try:
                # Get current equity for risk validation
                try:
                    account = self.account_service.get_account("default")
                    current_equity = account.equity
                except Exception as e:
                    logger.error(
                        "equity_retrieval_failed_blocking_order",
                        error=str(e),
                        order_id=order.id,
                    )
                    raise RiskLimitExceededError(
                        f"Cannot retrieve account equity for risk validation: {e}"
                    ) from e

                # Create risk enforcer
                risk_enforcer = RiskEnforcer(
                    database=self.database,
                    risk_manager=self.risk_manager,
                )

                # Check risk budget if strategy is known
                strategy_name = None
                if hasattr(order, "metadata") and order.metadata and isinstance(order.metadata, dict):
                    strategy_name = order.metadata.get("strategy_name")
                if strategy_name and self.risk_budget_manager:
                    budget_result = self.risk_budget_manager.check_budget_available(
                        strategy_name=strategy_name,
                        proposed_order=order,
                        market=market,
                    )
                    if not budget_result.approved:
                        logger.warning(
                            "order_blocked_by_risk_budget",
                            order_id=order.id,
                            strategy_name=strategy_name,
                            reason=budget_result.message,
                        )
                        raise RiskLimitExceededError(
                            f"Order blocked by risk budget: {budget_result.message}"
                        )

                # Validate order against risk limits
                validation_result = risk_enforcer.validate_order(
                    order=order,
                    market=market,
                    current_equity=current_equity,
                    account_id="default",
                )

                # Enhanced validation (squeeze/concentration checks)
                if self.enable_enhanced_validation and validation_result.approved:
                    validation_result = self._run_enhanced_validation(
                        risk_enforcer=risk_enforcer,
                        order=order,
                        market=market,
                        current_equity=current_equity,
                    )

                if not validation_result.approved:
                    logger.critical(
                        "order_blocked_by_risk_enforcer",
                        order_id=order.id,
                        reason=validation_result.reason,
                        severity=validation_result.severity,
                    )
                    raise RiskLimitExceededError(
                        f"Order blocked by risk enforcer: {validation_result.reason}"
                    )

                # Apply adjusted quantity if modified by risk
                if validation_result.adjusted_quantity is not None:
                    logger.info(
                        "order_quantity_adjusted_by_risk",
                        order_id=order.id,
                        original_quantity=str(order.quantity),
                        adjusted_quantity=str(validation_result.adjusted_quantity),
                    )
                    order.quantity = validation_result.adjusted_quantity

            except RiskLimitExceededError:
                raise
            except Exception as e:
                logger.error("risk_validation_error", order_id=order.id, error=str(e), exc_info=True)
                raise RiskLimitExceededError(
                    f"Risk validation failed unexpectedly: {e}. Order blocked for safety."
                ) from e

            # Execute the order (async)
            return await self._execute_single_order_async(order, market, orderbook, current_price)

    async def _execute_single_order_async(
        self,
        order: Order,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        current_price: Optional[Decimal] = None,
    ) -> Order:
        """Async execution of a single order."""
        # Smart routing (sync - CPU-bound, fast)
        routed_order = None
        if self.use_smart_routing:
            with self.latency_tracker.measure_component("smart_routing"):
                routed_order = self.smart_router.route_order(
                    order=order,
                    market=market,
                    orderbook=orderbook,
                )

        # Paper trading (sync - in-memory, fast)
        if self.settings.paper_trading:
            logger.info("using_paper_trading_async", order_id=order.id)
            result = self.paper_service.execute_order(order, market, orderbook, current_price)
            if result.status in [OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED] and orderbook:
                self._track_slippage(order, result, orderbook, market)
            return result

        # Live trading - use async CLOB method
        try:
            # Build request_data for idempotency
            request_data = {
                "market_id": order.market_id or market.id,
                "outcome_id": order.outcome_id,
                "side": order.side.name,
                "quantity": str(order.quantity),
                "price": str(order.price) if order.price else None,
            }
            if not order.idempotency_key:
                order.idempotency_key = self.idempotency_manager.generate_key("order", request_data)

            request_hash = hashlib.sha256(
                json.dumps(request_data, sort_keys=True).encode()
            ).hexdigest()

            is_duplicate, cached_result = self.idempotency_manager.check_duplicate(
                order.idempotency_key, request_hash
            )
            if is_duplicate:
                if cached_result:
                    logger.info("idempotent_order_retry_async", order_id=order.id)
                else:
                    raise IdempotencyError(
                        f"Order with idempotency key '{order.idempotency_key}' is already in progress"
                    )

            self.idempotency_manager.record_request(order.idempotency_key, request_hash)
            self.execution_quality_tracker.record_order_submission(order)

            logger.info(
                "order_execution_started_async",
                order_id=order.id,
                market_id=market.id,
                outcome_id=order.outcome_id,
                side=order.side.name,
                quantity=str(order.quantity),
            )

            if not self.clob_client:
                raise Exception("CLOB client not available")

            # ASYNC CLOB API call - non-blocking
            response = await self.clob_client.place_order_async(
                market_id=order.market_id or market.id,
                outcome_id=order.outcome_id or "",
                side=order.side,
                size=float(order.quantity),
                price=float(order.price) if order.price else None,
                order_type=order.order_type,
            )

            order.broker_order_id = response.get("orderId")
            order.status = OrderStatus.SUBMITTED

            # Database persistence (sync - SQLAlchemy session not async)
            with self.database.session() as session:
                order_repo = OrderRepository(session)
                order_repo.create(order)

            log_trading_decision(
                logger,
                event="order_executed_async",
                symbol=None,
                direction=order.side.name,
                quantity=float(order.quantity),
                reason=f"Signal: {order.id}",
                market_id=market.id,
                outcome_id=order.outcome_id,
            )

            logger.info("order_execution_completed_async", order_id=order.id, broker_order_id=order.broker_order_id)

            if order.idempotency_key:
                self.idempotency_manager.record_result(
                    order.idempotency_key,
                    result={"order_id": order.id, "status": order.status.value},
                    status="completed" if order.status == OrderStatus.FILLED else "pending",
                )

            self.execution_quality_tracker.record_order_update(order)

            if order.status == OrderStatus.FILLED:
                self._track_slippage(order, order, orderbook, market)
                self._track_bet_for_expert_metrics(order, market)

            return order

        except Exception as e:
            logger.error("clob_api_failed_async", order_id=order.id, error=str(e), exc_info=True)

            if self.settings.fallback_to_paper_on_error:
                logger.warning("falling_back_to_paper_trading_async", order_id=order.id)
                result = self.paper_service.execute_order(order, market, orderbook, current_price)
                self.execution_quality_tracker.record_order_update(result)
                if result.status == OrderStatus.FILLED and orderbook:
                    self._track_slippage(order, result, orderbook, market)
                    self._track_bet_for_expert_metrics(result, market)
                return result
            else:
                from polytrader.core.exceptions import ExecutionError
                raise ExecutionError(f"CLOB API failed and paper trading fallback is disabled: {e}") from e

    async def cancel_order_async(self, order_id: str) -> bool:
        """Async order cancellation for better latency.

        Args:
            order_id: ID of order to cancel.

        Returns:
            True if cancellation successful.
        """
        if not self.clob_client:
            logger.warning("cancel_order_async_no_clob_client", order_id=order_id)
            return False

        try:
            await self.clob_client.cancel_order_async(order_id)
            logger.info("order_cancelled_async", order_id=order_id)
            return True
        except Exception as e:
            logger.error("cancel_order_async_failed", order_id=order_id, error=str(e))
            return False
