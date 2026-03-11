"""
Paper trading execution service for Polymarket.

Simulates order execution without calling the CLOB API.
Perfect for testing and development, especially when CLOB API is geo-restricted.

Includes CLV tracking integration for edge validation.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional, TYPE_CHECKING
from datetime import datetime, timedelta, timezone
import uuid

from polytrader.core.account_service import AccountService
from polytrader.core.logging import get_logger, log_trading_decision
from polytrader.core.models import Order, Position, RiskControl, Signal, Trade
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderStatus, OrderType, RiskControlStatus, RiskControlType, SignalDirection
from polytrader.data.storage import Database, OrderRepository, PositionRepository, TradeRepository, get_database
from polytrader.data.storage.repositories import OrderbookSnapshotRepository, RiskControlRepository
from polytrader.backtest.simulator import Simulator, FillResult
from polytrader.risk.polymarket.clv_service import CLVService, get_clv_service

if TYPE_CHECKING:
    from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine

logger = get_logger(__name__)


class PaperExecutionService:
    """Paper trading execution service that simulates orders without CLOB API.
    
    Includes CLV tracking for edge validation:
    - Records entry prices when orders are filled
    - Integrates with Kelly engine for CLV updates on resolution
    - Reports CLV statistics via CLV service
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        slippage_bps: int = 20,
        fee_rate: Decimal = Decimal("0.025"),
        kelly_engine: Optional["KellyBetSizingEngine"] = None,
        clv_service: Optional[CLVService] = None,
        bankruptcy_threshold_pct: float = 0.10,
        default_stop_loss_pct: float = 0.25,
    ) -> None:
        """Initialize paper execution service.

        Args:
            database: Database instance (uses global if None).
            slippage_bps: Slippage in basis points (default 20 = 0.2%, matches backtest).
            fee_rate: Trading fee rate (default 0.025 = 2.5%).
            kelly_engine: Optional Kelly bet sizing engine for CLV tracking.
            clv_service: Optional CLV service (uses global if None and kelly_engine provided).
            bankruptcy_threshold_pct: Halt trading if equity falls below this % of initial capital (default 10%).
            default_stop_loss_pct: Default stop-loss % for positions without strategy controls (0.25 = 25%).
        """
        self.database = database or get_database()
        self.account_service = AccountService(database=self.database)
        self.simulator = Simulator(
            slippage_bps=slippage_bps,
            fee_rate=fee_rate,
            enable_slippage=True,
            enable_fees=True,
        )

        # CLV tracking integration
        self.kelly_engine = kelly_engine
        self.clv_service = clv_service or (get_clv_service() if kelly_engine else None)

        # Track bet entries for CLV (bet_id -> entry info)
        self._bet_entries: dict[str, dict] = {}

        # Bankruptcy protection (mirrors backtest engine behavior)
        self.bankruptcy_threshold_pct = Decimal(str(bankruptcy_threshold_pct))
        self._initial_capital: Optional[Decimal] = None
        self._bankruptcy_triggered = False

        # Default stop-loss for positions without strategy-specific risk controls
        self.default_stop_loss_pct = default_stop_loss_pct

    def execute_order(
        self,
        order: Order,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        current_price: Optional[Decimal] = None,
    ) -> Order:
        """Simulate order execution (paper trading).

        Args:
            order: Order to execute.
            market: Market being traded.
            orderbook: Current orderbook snapshot (optional, for better fill simulation).
            current_price: Current market price (optional, fallback if no orderbook).

        Returns:
            Updated order with execution details.
        """
        is_exit = (order.metadata or {}).get("is_exit", False)
        logger.info(
            "paper_order_execution_started",
            order_id=order.id,
            market_id=market.id,
            outcome_id=order.outcome_id,
            side=order.side.name,
            quantity=str(order.quantity),
            order_type=order.order_type.value,
            has_orderbook=orderbook is not None,
            is_exit=is_exit,
            exit_reason=(order.metadata or {}).get("exit_reason") if is_exit else None,
        )

        try:
            # === RISK CONTROLS (mirrors backtest engine) ===

            # 0. Post-bankruptcy cooldown check (database-backed, reliable across instances)
            try:
                with self.database.session() as session:
                    from polytrader.data.storage.repositories import SystemStateRepository
                    cooldown_str = SystemStateRepository(session).get("bankruptcy_cooldown_until")
                    if cooldown_str:
                        cooldown_until = datetime.fromisoformat(cooldown_str)
                        if datetime.now(timezone.utc) < cooldown_until:
                            remaining = (cooldown_until - datetime.now(timezone.utc)).total_seconds()
                            order.status = OrderStatus.REJECTED
                            order.error_message = f"Post-bankruptcy cooldown active ({remaining:.0f}s remaining)"
                            logger.warning(
                                "order_rejected_bankruptcy_cooldown",
                                order_id=order.id,
                                cooldown_until=cooldown_until.isoformat(),
                                remaining_seconds=remaining,
                            )
                            with self.database.session() as s2:
                                OrderRepository(s2).create(order)
                            return order
            except Exception:
                pass  # Don't block orders if cooldown check fails (fail-open)

            # 1. Bankruptcy halt check - if already triggered, check for reset
            if self._bankruptcy_triggered:
                # Self-healing: check if account was reset (equity restored)
                try:
                    current_equity = self.account_service.calculate_equity("default")
                    if (
                        self._initial_capital
                        and current_equity > self._initial_capital * self.bankruptcy_threshold_pct
                    ):
                        # Account was reset — clear bankruptcy flag and re-baseline
                        self.reset_bankruptcy_state(new_initial_capital=current_equity)
                        logger.info(
                            "bankruptcy_auto_cleared_after_reset",
                            new_equity=str(current_equity),
                        )
                    else:
                        # Still bankrupt — reject order
                        order.status = OrderStatus.REJECTED
                        order.error_message = "Trading halted: bankruptcy protection active"
                        logger.critical("paper_order_rejected_bankruptcy_halt", order_id=order.id)
                        with self.database.session() as session:
                            OrderRepository(session).create(order)
                        return order
                except Exception:
                    # Can't verify — stay in bankruptcy mode (fail closed)
                    order.status = OrderStatus.REJECTED
                    order.error_message = "Trading halted: bankruptcy protection active (equity check failed)"
                    logger.critical("paper_order_rejected_bankruptcy_halt_verify_failed", order_id=order.id)
                    with self.database.session() as session:
                        OrderRepository(session).create(order)
                    return order

            # 2. Check current equity against bankruptcy threshold
            try:
                current_equity = self.account_service.calculate_equity("default")

                # Lazy initialize initial capital on first trade
                if self._initial_capital is None:
                    self._initial_capital = current_equity
                    logger.info(
                        "paper_trading_initial_capital_set",
                        initial_capital=str(self._initial_capital),
                    )

                min_equity_threshold = self._initial_capital * self.bankruptcy_threshold_pct

                if current_equity <= min_equity_threshold:
                    self._bankruptcy_triggered = True
                    logger.critical(
                        "bankruptcy_detected_halting_paper_trading",
                        current_equity=str(current_equity),
                        min_equity_threshold=str(min_equity_threshold),
                        initial_capital=str(self._initial_capital),
                    )
                    order.status = OrderStatus.REJECTED
                    order.error_message = (
                        f"Bankruptcy protection: equity {current_equity} <= "
                        f"threshold {min_equity_threshold} (10% of initial {self._initial_capital})"
                    )
                    with self.database.session() as session:
                        OrderRepository(session).create(order)
                    return order
            except Exception as e:
                logger.error("bankruptcy_check_failed", error=str(e), exc_info=True)
                # Fail CLOSED: reject order if we can't verify equity
                order.status = OrderStatus.REJECTED
                order.error_message = f"Bankruptcy check failed (equity unknown): {e}"
                with self.database.session() as session:
                    OrderRepository(session).create(order)
                return order

            # 3. Pre-execution cash validation (BUY orders only)
            if order.side == OrderSide.BUY:
                try:
                    account = self.account_service.get_account("default")

                    # Estimate trade cost using best available price
                    estimated_price = current_price
                    if estimated_price is None and orderbook:
                        estimated_price = orderbook.best_ask_price or orderbook.midpoint
                    if estimated_price is None:
                        estimated_price = Decimal("0.5")  # Fallback

                    estimated_cost = order.quantity * estimated_price * (1 + self.simulator.fee_rate)

                    if estimated_cost > account.cash:
                        order.status = OrderStatus.REJECTED
                        order.error_message = (
                            f"Insufficient cash: need {estimated_cost:.2f}, have {account.cash:.2f}"
                        )
                        logger.warning(
                            "paper_order_rejected_insufficient_cash",
                            order_id=order.id,
                            estimated_cost=str(estimated_cost),
                            available_cash=str(account.cash),
                        )
                        with self.database.session() as session:
                            OrderRepository(session).create(order)
                        return order
                except Exception as e:
                    logger.warning("cash_check_failed", error=str(e))
                    # Continue execution if check fails - fail-open for this check

            # Pre-execution liquidity validation
            if orderbook:
                # Check orderbook staleness (> 5 minutes is stale)
                if orderbook.timestamp:
                    age_seconds = (datetime.now(timezone.utc) - orderbook.timestamp).total_seconds()
                    if age_seconds > 300:  # 5 minutes
                        logger.warning(
                            "stale_orderbook_for_execution",
                            order_id=order.id,
                            age_seconds=age_seconds,
                        )

                # Check available liquidity
                if order.side == OrderSide.BUY:
                    available_liq = sum(
                        Decimal(str(ask.get("size", 0))) for ask in (orderbook.asks or [])
                    )
                    # Fall back to best-level size when depth arrays are absent
                    if available_liq <= 0 and orderbook.best_ask_size:
                        available_liq = orderbook.best_ask_size
                    best_price = orderbook.best_ask_price
                else:
                    available_liq = sum(
                        Decimal(str(bid.get("size", 0))) for bid in (orderbook.bids or [])
                    )
                    if available_liq <= 0 and orderbook.best_bid_size:
                        available_liq = orderbook.best_bid_size
                    best_price = orderbook.best_bid_price

                logger.info(
                    "liquidity_check",
                    order_id=order.id,
                    side=order.side.name,
                    order_quantity=str(order.quantity),
                    available_liquidity=str(available_liq),
                    best_price=str(best_price) if best_price else None,
                )

                # Reject if no liquidity at all
                if available_liq <= 0:
                    order.status = OrderStatus.REJECTED
                    order.error_message = f"No liquidity available on {order.side.name} side"
                    logger.warning(
                        "paper_order_rejected_no_liquidity",
                        order_id=order.id,
                        side=order.side.name,
                    )
                    with self.database.session() as session:
                        order_repo = OrderRepository(session)
                        order_repo.create(order)
                    return order

                # Reject if best price not available
                if best_price is None:
                    order.status = OrderStatus.REJECTED
                    order.error_message = f"No executable price available on {order.side.name} side"
                    logger.warning(
                        "paper_order_rejected_no_price",
                        order_id=order.id,
                        side=order.side.name,
                    )
                    with self.database.session() as session:
                        order_repo = OrderRepository(session)
                        order_repo.create(order)
                    return order

            # Get current price if not provided
            if current_price is None and orderbook:
                if order.side == OrderSide.BUY:
                    current_price = orderbook.best_ask_price or orderbook.midpoint
                else:
                    current_price = orderbook.best_bid_price or orderbook.midpoint

            if current_price is None:
                # Reject if no orderbook and no price provided
                order.status = OrderStatus.REJECTED
                order.error_message = "No orderbook or price data available for execution"
                logger.warning(
                    "paper_order_rejected_no_data",
                    order_id=order.id,
                )
                with self.database.session() as session:
                    order_repo = OrderRepository(session)
                    order_repo.create(order)
                return order

            # For LIMIT orders: adjust price to current market if within tolerance.
            # The order's limit price was set from an earlier orderbook snapshot (during
            # signal generation). By execution time, the market may have moved slightly.
            # A real CLOB fills "in the money" limits at the better price — we replicate
            # that by bumping the limit to the current ask/bid when the gap is small.
            if (
                order.order_type == OrderType.LIMIT
                and orderbook is not None
                and order.price is not None
            ):
                ob_market_price = (
                    orderbook.best_ask_price
                    if order.side == OrderSide.BUY
                    else orderbook.best_bid_price
                )
                if ob_market_price is not None and ob_market_price > 0:
                    if order.side == OrderSide.BUY and order.price < ob_market_price:
                        price_gap_pct = float(
                            (ob_market_price - order.price) / ob_market_price
                        ) * 100
                        if price_gap_pct <= 5.0:
                            logger.info(
                                "paper_limit_price_adjusted_to_market",
                                order_id=order.id,
                                side="BUY",
                                original_price=str(order.price),
                                market_ask=str(ob_market_price),
                                gap_pct=round(price_gap_pct, 2),
                            )
                            order.price = ob_market_price
                    elif order.side == OrderSide.SELL and order.price > ob_market_price:
                        price_gap_pct = float(
                            (order.price - ob_market_price) / ob_market_price
                        ) * 100
                        if price_gap_pct <= 5.0:
                            logger.info(
                                "paper_limit_price_adjusted_to_market",
                                order_id=order.id,
                                side="SELL",
                                original_price=str(order.price),
                                market_bid=str(ob_market_price),
                                gap_pct=round(price_gap_pct, 2),
                            )
                            order.price = ob_market_price

            # Simulate order fill
            fill_result = self.simulator.simulate_fill(
                order=order,
                orderbook_snapshot=orderbook,
                current_price=current_price,
            )

            if not fill_result.trade:
                # Order couldn't be filled - provide specific, actionable reason
                order.status = OrderStatus.REJECTED
                if orderbook:
                    ob_ask = orderbook.best_ask_price
                    ob_bid = orderbook.best_bid_price
                    if order.side == OrderSide.BUY:
                        avail_liq = sum(Decimal(str(a.get("size", 0))) for a in (orderbook.asks or []))
                    else:
                        avail_liq = sum(Decimal(str(b.get("size", 0))) for b in (orderbook.bids or []))

                    if order.quantity > avail_liq and avail_liq >= 0:
                        order.error_message = (
                            f"Insufficient liquidity: needed {order.quantity}, available {avail_liq}"
                        )
                    elif (
                        order.price is not None
                        and order.side == OrderSide.BUY
                        and ob_ask is not None
                        and order.price < ob_ask
                    ):
                        gap_pct = float((ob_ask - order.price) / ob_ask * 100) if ob_ask > 0 else 0
                        order.error_message = (
                            f"Limit BUY {order.price} < ask {ob_ask} (gap: {gap_pct:.1f}%)"
                        )
                    elif (
                        order.price is not None
                        and order.side == OrderSide.SELL
                        and ob_bid is not None
                        and order.price > ob_bid
                    ):
                        gap_pct = float((order.price - ob_bid) / ob_bid * 100) if ob_bid > 0 else 0
                        order.error_message = (
                            f"Limit SELL {order.price} > bid {ob_bid} (gap: {gap_pct:.1f}%)"
                        )
                    else:
                        order.error_message = (
                            f"Order fill failed: price out of valid range after slippage "
                            f"(limit={order.price}, ask={ob_ask}, bid={ob_bid})"
                        )
                else:
                    order.error_message = "Order fill failed: no orderbook data available"
                logger.warning(
                    "paper_order_rejected",
                    order_id=order.id,
                    reason=order.error_message,
                    market_id=order.market_id,
                    side=order.side.name,
                    limit_price=str(order.price) if order.price else None,
                )

                # Save rejected order to database
                with self.database.session() as session:
                    order_repo = OrderRepository(session)
                    order_repo.create(order)
            else:
                # Order filled successfully
                trade = fill_result.trade

                # Build trade update dict (Trade is frozen, use model_copy)
                trade_updates: dict = {}
                if order.strategy_id and not trade.strategy_id:
                    trade_updates["strategy_id"] = order.strategy_id

                # Compute slippage telemetry for persistence
                expected_price = order.price or current_price
                if expected_price and expected_price > 0:
                    slippage_abs = trade.price - expected_price
                    if order.side == OrderSide.BUY:
                        trade_updates["slippage_bps"] = float(slippage_abs / expected_price * 10000)
                    else:
                        trade_updates["slippage_bps"] = float(-slippage_abs / expected_price * 10000)
                    trade_updates["expected_price"] = expected_price

                if trade_updates:
                    trade = trade.model_copy(update=trade_updates)

                order.broker_order_id = f"PAPER-{uuid.uuid4().hex[:16]}"
                order.status = OrderStatus.FILLED
                order.filled_price = trade.price
                order.filled_quantity = trade.quantity
                order.filled_at = datetime.now(timezone.utc)

                # Save order and trade to database
                with self.database.session() as session:
                    order_repo = OrderRepository(session)
                    trade_repo = TradeRepository(session)
                    position_repo = PositionRepository(session)

                    # Save order
                    db_order = order_repo.create(order)

                    # Save trade
                    db_trade = trade_repo.create(trade)

                    # Update or create position
                    self._update_position(
                        position_repo,
                        trade,
                        market.id,
                        order.outcome_id or "",
                    )

                    # Create risk controls (non-fatal: failures must not roll back the trade)
                    if trade.side == OrderSide.BUY:
                        try:
                            self._create_strategy_risk_controls(
                                session=session,
                                order=order,
                                trade=trade,
                                market_id=market.id,
                                outcome_id=order.outcome_id or "",
                                market=market,
                            )
                        except Exception as e:
                            logger.warning(
                                "risk_controls_creation_failed_non_fatal",
                                order_id=order.id,
                                error=str(e),
                            )

                    # Update account cash balance
                    trade_cost = trade.quantity * trade.price + trade.fee
                    if trade.side == OrderSide.BUY:
                        # Debit cash for BUY
                        cash_delta = -trade_cost
                    else:
                        # Credit cash for SELL (minus fee)
                        cash_delta = (trade.quantity * trade.price) - trade.fee

                    self.account_service.update_cash(
                        account_id="default",
                        delta=cash_delta,
                        reason=f"Paper trade: {order.id}",
                        transaction_type="TRADE",
                        reference_id=trade.id or order.id,
                        metadata={"order_id": order.id, "trade_id": trade.id, "market_id": market.id},
                        session=session,
                    )

                log_trading_decision(
                    logger,
                    event="paper_order_executed",
                    symbol=None,
                    direction=order.side.name,
                    quantity=float(order.quantity),
                    price=float(trade.price),
                    reason=f"Paper trading: {order.id}",
                    market_id=market.id,
                    outcome_id=order.outcome_id,
                )
                
                # Record CLV entry for edge tracking
                self._record_clv_entry(
                    market=market,
                    order=order,
                    trade=trade,
                )

                logger.info(
                    "paper_order_execution_completed",
                    order_id=order.id,
                    trade_id=trade.id,
                    fill_price=str(trade.price),
                    fill_quantity=str(trade.quantity),
                    slippage=str(fill_result.slippage),
                    fee=str(trade.fee),
                )

            return order

        except Exception as e:
            logger.error("paper_order_execution_failed", order_id=order.id, error=str(e), exc_info=True)
            order.status = OrderStatus.REJECTED
            order.error_message = str(e)

            # Save failed order
            with self.database.session() as session:
                order_repo = OrderRepository(session)
                order_repo.create(order)

            return order

    def _update_position(
        self,
        position_repo: PositionRepository,
        trade: Trade,
        market_id: str,
        outcome_id: str,
    ) -> None:
        """Update or create position after trade.

        Args:
            position_repo: Position repository.
            trade: Executed trade.
            market_id: Market ID.
            outcome_id: Outcome ID.
        """
        # Get existing position
        existing = position_repo.get(market_id=market_id, outcome_id=outcome_id)

        if existing:
            # Update existing position
            if trade.side == OrderSide.BUY:
                # Increase LONG position or reduce SHORT position
                if existing.quantity >= 0:
                    # Adding to LONG position
                    existing.quantity += trade.quantity
                    # Update average entry price
                    if existing.entry_price:
                        existing.entry_price = (
                            (existing.entry_price * abs(existing.quantity - trade.quantity) + trade.price * trade.quantity)
                            / abs(existing.quantity)
                        )
                    else:
                        existing.entry_price = trade.price
                else:
                    # Reducing SHORT position (quantity is negative)
                    existing.quantity += trade.quantity  # Adding positive reduces negative
                    if existing.quantity >= 0:
                        # Position flipped to LONG or closed
                        if existing.quantity == 0:
                            position_repo.delete(existing.id)
                            return
                        else:
                            # Flipped to LONG
                            existing.entry_price = trade.price
            else:  # SELL
                # Increase SHORT position or reduce LONG position
                if existing.quantity <= 0:
                    # Adding to SHORT position (quantity is negative)
                    existing.quantity -= trade.quantity  # Subtracting positive makes more negative
                    # Update average entry price
                    if existing.entry_price:
                        existing.entry_price = (
                            (existing.entry_price * abs(existing.quantity + trade.quantity) + trade.price * trade.quantity)
                            / abs(existing.quantity)
                        )
                    else:
                        existing.entry_price = trade.price
                else:
                    # Reducing LONG position
                    existing.quantity -= trade.quantity
                    if existing.quantity <= 0:
                        # Position flipped to SHORT or closed
                        if existing.quantity == 0:
                            position_repo.delete(existing.id)
                            return
                        else:
                            # Flipped to SHORT
                            existing.entry_price = trade.price

            existing.current_price = trade.price
            existing.updated_at = trade.timestamp
            position_repo.update(existing)
        else:
            # Create new position for both BUY and SELL orders
            from polytrader.core.models import Position
            from polytrader.core.types import PositionDirection

            if trade.side == OrderSide.BUY:
                # LONG position: positive quantity
                direction = PositionDirection.LONG
                quantity = trade.quantity
            else:  # SELL
                # SHORT position: negative quantity
                direction = PositionDirection.SHORT
                quantity = -trade.quantity  # Negative for SHORT

            # Propagate strategy_id from trade to position
            position = Position(
                market_id=market_id,
                outcome_id=outcome_id,
                direction=direction,
                quantity=quantity,
                entry_price=trade.price,  # Use entry_price instead of avg_entry_price
                current_price=trade.price,
                strategy_id=trade.strategy_id,  # Propagate strategy_id from trade
            )
            position_repo.create_or_update(position)

    def _create_strategy_risk_controls(
        self,
        session: "Session",
        order: Order,
        trade: Trade,
        market_id: str,
        outcome_id: str,
        market=None,
    ) -> None:
        """Create risk controls after order fill.

        Handles three sources of risk controls with a single position lookup:
        1. Strategy-specific (stop-loss, take-profit, trailing stop) via
           get_risk_controls_for_signal()
        2. Time-based exit from order metadata (recommend_exit_time)
        3. Default time-based exit from market.end_date (fallback when no
           strategy-specific controls exist — every position must have at
           least one risk control)

        All controls are monitored continuously by PositionMonitoringService.

        Args:
            session: Active DB session (reused from the fill transaction).
            order: Filled order (has strategy_id and metadata).
            trade: Executed trade (has actual fill price).
            market_id: Market ID.
            outcome_id: Outcome ID.
            market: Market object (for end_date fallback).
        """
        # Single position lookup shared by both strategy and time-based controls
        position_repo = PositionRepository(session)
        db_position = position_repo.get(market_id=market_id, outcome_id=outcome_id)
        if not db_position or not getattr(db_position, "id", None):
            logger.warning("risk_controls_no_position", market_id=market_id, outcome_id=outcome_id)
            return

        position_id = str(db_position.id)
        risk_repo = RiskControlRepository(session)
        has_strategy_controls = False

        # --- 1. Strategy-specific risk controls ---
        strategy_name = order.strategy_id or (order.metadata or {}).get("strategy_name")
        if strategy_name:
            self._create_strategy_type_controls(
                risk_repo, strategy_name, order, trade, market_id, outcome_id, position_id,
            )
            has_strategy_controls = True
        else:
            logger.warning(
                "risk_controls_no_strategy_id",
                order_id=order.id,
                market_id=market_id,
                has_order_strategy_id=bool(order.strategy_id),
                has_metadata_strategy_name=bool((order.metadata or {}).get("strategy_name")),
            )

        # --- 2. Time-based exit from recommend_exit_time metadata ---
        has_time_exit = False
        order_meta = getattr(order, "metadata", None) or {}
        exit_time_str = order_meta.get("recommend_exit_time")
        if exit_time_str:
            try:
                exit_at = datetime.fromisoformat(exit_time_str.replace("Z", "+00:00"))
                control = RiskControl(
                    control_id=str(uuid.uuid4()),
                    position_id=position_id,
                    market_id=market_id,
                    outcome_id=outcome_id,
                    control_type=RiskControlType.TIME_BASED_EXIT,
                    time_based_exit_at=exit_at,
                    status=RiskControlStatus.ACTIVE,
                    created_at=datetime.now(timezone.utc),
                    metadata={
                        "source": "recommend_exit_time",
                        "reason": order_meta.get("recommend_exit_reason", "exit_before_acceleration"),
                    },
                )
                risk_repo.create(control)
                has_time_exit = True
                logger.info(
                    "recommend_exit_time_risk_control_created",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    time_based_exit_at=exit_time_str,
                )
            except (ValueError, TypeError) as e:
                logger.warning(
                    "recommend_exit_time_risk_control_skip",
                    market_id=market_id,
                    error=str(e),
                )

        # --- 3. Default stop-loss (when no strategy controls) ---
        # Every position should have downside protection. If no strategy-specific
        # controls were created, add a default stop-loss based on P&L %.
        if not has_strategy_controls and self.default_stop_loss_pct > 0:
            try:
                control = RiskControl(
                    control_id=str(uuid.uuid4()),
                    position_id=position_id,
                    market_id=market_id,
                    outcome_id=outcome_id,
                    control_type=RiskControlType.STOP_LOSS,
                    trigger_pnl_pct=-self.default_stop_loss_pct,
                    status=RiskControlStatus.ACTIVE,
                    created_at=datetime.now(timezone.utc),
                    metadata={
                        "source": "default_stop_loss",
                        "reason": "no_strategy_controls_fallback",
                        "entry_price": str(trade.price),
                        "stop_pct": str(self.default_stop_loss_pct),
                    },
                )
                risk_repo.create(control)
                logger.warning(
                    "default_stop_loss_created",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    entry_price=float(trade.price),
                    trigger_pnl_pct=-self.default_stop_loss_pct,
                )
            except Exception as e:
                logger.error(
                    "default_stop_loss_creation_failed",
                    market_id=market_id,
                    error=str(e),
                )

        # --- 4. Default time-based exit (fallback) ---
        # Every position must have at least one risk control. If neither strategy
        # controls nor an explicit exit time were created, fall back to market end_date.
        if not has_strategy_controls and not has_time_exit:
            market_end = getattr(market, "end_date", None) if market else None
            if market_end:
                # Exit 1 hour before market end to avoid resolution-period illiquidity
                if hasattr(market_end, "tzinfo") and market_end.tzinfo is None:
                    market_end = market_end.replace(tzinfo=timezone.utc)
                exit_at = market_end - timedelta(hours=1)
                # Only create if exit is still in the future
                if exit_at > datetime.now(timezone.utc):
                    control = RiskControl(
                        control_id=str(uuid.uuid4()),
                        position_id=position_id,
                        market_id=market_id,
                        outcome_id=outcome_id,
                        control_type=RiskControlType.TIME_BASED_EXIT,
                        time_based_exit_at=exit_at,
                        status=RiskControlStatus.ACTIVE,
                        created_at=datetime.now(timezone.utc),
                        metadata={
                            "source": "default_market_end",
                            "reason": "no_strategy_controls_fallback",
                        },
                    )
                    risk_repo.create(control)
                    logger.warning(
                        "default_risk_control_created",
                        market_id=market_id,
                        outcome_id=outcome_id,
                        time_based_exit_at=exit_at.isoformat(),
                        reason="no strategy_id on order, using market end_date as fallback",
                    )
                else:
                    logger.warning(
                        "default_risk_control_skipped_past_exit",
                        market_id=market_id,
                        exit_at=exit_at.isoformat(),
                    )
            else:
                logger.warning(
                    "position_has_no_risk_controls",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    position_id=position_id,
                    reason="no strategy_id, no recommend_exit_time, no market end_date",
                )

    def _create_strategy_type_controls(
        self,
        risk_repo: RiskControlRepository,
        strategy_name: str,
        order: Order,
        trade: Trade,
        market_id: str,
        outcome_id: str,
        position_id: str,
    ) -> None:
        """Create strategy-type-specific controls (stop-loss, take-profit, trailing stop).

        Args:
            risk_repo: Risk control repository (reuses session).
            strategy_name: Strategy name for registry lookup.
            order: Filled order.
            trade: Executed trade (has actual fill price).
            market_id: Market ID.
            outcome_id: Outcome ID.
            position_id: DB position ID.
        """
        try:
            from polytrader.signals.polymarket.strategies import get_default_registry

            registry = get_default_registry()
            strategy = registry.create_instance(strategy_name)
        except (ValueError, Exception) as e:
            logger.warning(
                "risk_controls_strategy_instantiation_failed",
                strategy_name=strategy_name,
                error=str(e),
            )
            return

        # Build minimal Signal from order context
        signal = Signal(
            market_id=market_id,
            outcome_id=outcome_id,
            direction=SignalDirection.LONG if order.side == OrderSide.BUY else SignalDirection.SHORT,
            strength=float((order.metadata or {}).get("signal_strength", 0.5)),
            source=strategy_name,
            metadata={
                "edge": (order.metadata or {}).get("edge", 0.0),
            },
        )

        try:
            controls = strategy.get_risk_controls_for_signal(
                signal=signal,
                position_id=position_id,
                entry_price=trade.price,
            )
        except Exception as e:
            logger.warning(
                "risk_controls_generation_failed",
                strategy_name=strategy_name,
                error=str(e),
            )
            return

        if not controls:
            logger.debug("risk_controls_empty", strategy_name=strategy_name, market_id=market_id)
            return

        # Cancel any existing active controls on this position
        # (e.g., if adding to an existing position, old controls are stale)
        existing = risk_repo.get_by_position(position_id, active_only=True)
        for old_control in existing:
            # Don't cancel TIME_BASED_EXIT controls — those are independent
            if old_control.control_type != RiskControlType.TIME_BASED_EXIT:
                risk_repo.cancel(old_control.control_id)
                logger.debug(
                    "risk_control_cancelled_stale",
                    control_id=old_control.control_id,
                    control_type=old_control.control_type,
                )

        # Persist new risk controls
        created_count = 0
        for control in controls:
            try:
                risk_repo.create(control)
                created_count += 1
            except Exception as e:
                logger.warning(
                    "risk_control_persist_failed",
                    control_type=str(control.control_type),
                    error=str(e),
                )

        logger.info(
            "strategy_risk_controls_created",
            strategy_name=strategy_name,
            market_id=market_id,
            outcome_id=outcome_id,
            position_id=position_id,
            controls_created=created_count,
            control_types=[str(c.control_type) for c in controls],
            entry_price=str(trade.price),
        )

    def _record_clv_entry(
        self,
        market: Market,
        order: Order,
        trade: Trade,
    ) -> None:
        """Record CLV entry for edge tracking.
        
        Args:
            market: Market being traded.
            order: Executed order.
            trade: Executed trade.
        """
        try:
            bet_id = f"{market.id}_{order.outcome_id}"
            
            # Get strategy name from order metadata
            strategy_name = "unknown"
            if hasattr(order, "metadata") and order.metadata:
                strategy_name = order.metadata.get("strategy_name", order.strategy_id or "unknown")
            elif order.strategy_id:
                strategy_name = order.strategy_id
            
            # Store entry info
            self._bet_entries[bet_id] = {
                "market_id": market.id,
                "outcome_id": order.outcome_id,
                "entry_price": trade.price,
                "quantity": trade.quantity,
                "side": order.side.name.lower(),
                "strategy_name": strategy_name,
                "timestamp": trade.timestamp,
                "category": market.category if hasattr(market, "category") else None,
            }
            
            # Record in Kelly engine's CLV tracker if available
            if self.kelly_engine and hasattr(self.kelly_engine, "clv_tracker"):
                self.kelly_engine.clv_tracker.record_entry(
                    bet_id=bet_id,
                    entry_price=trade.price,
                    strategy_name=strategy_name,
                )
            
            logger.debug(
                "clv_entry_recorded",
                bet_id=bet_id,
                entry_price=float(trade.price),
                strategy=strategy_name,
            )
            
        except Exception as e:
            logger.warning(
                "clv_entry_recording_failed",
                error=str(e),
                market_id=market.id,
            )
    
    def record_clv_closing(
        self,
        market_id: str,
        outcome_id: str,
        closing_price: Decimal,
    ) -> Optional[dict]:
        """Record closing price and calculate CLV.
        
        Call this when a market resolves or when updating closing line.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            closing_price: Final/closing price.
            
        Returns:
            CLV record dict if entry was found, None otherwise.
        """
        bet_id = f"{market_id}_{outcome_id}"
        entry_info = self._bet_entries.get(bet_id)
        
        if not entry_info:
            logger.debug("clv_closing_no_entry", bet_id=bet_id)
            return None
        
        try:
            entry_price = entry_info["entry_price"]
            strategy_name = entry_info["strategy_name"]
            quantity = entry_info["quantity"]
            side = entry_info["side"]
            category = entry_info.get("category")
            
            # Update Kelly engine CLV tracker
            if self.kelly_engine and hasattr(self.kelly_engine, "clv_tracker"):
                self.kelly_engine.clv_tracker.update_closing_line(
                    bet_id=bet_id,
                    closing_price=closing_price,
                    strategy_name=strategy_name,
                )
            
            # Record in CLV service for aggregated statistics
            if self.clv_service:
                clv_record = self.clv_service.record_clv(
                    bet_id=bet_id,
                    market_id=market_id,
                    outcome_id=outcome_id,
                    strategy_name=strategy_name,
                    entry_price=entry_price,
                    closing_price=closing_price,
                    bet_size=quantity * entry_price,
                    side=side,
                    category=category,
                )
                
                logger.info(
                    "clv_closing_recorded",
                    bet_id=bet_id,
                    entry_price=float(entry_price),
                    closing_price=float(closing_price),
                    clv=clv_record.clv,
                    strategy=strategy_name,
                )
                
                # Clean up entry
                del self._bet_entries[bet_id]
                
                return {
                    "bet_id": bet_id,
                    "clv": clv_record.clv,
                    "clv_dollars": float(clv_record.clv_dollars),
                    "is_positive": clv_record.is_positive,
                }
            
            return None
            
        except Exception as e:
            logger.warning(
                "clv_closing_recording_failed",
                error=str(e),
                bet_id=bet_id,
            )
            return None
    
    def get_pending_clv_entries(self) -> list[dict]:
        """Get list of bets waiting for closing prices.
        
        Returns:
            List of pending entry dicts.
        """
        return [
            {"bet_id": bet_id, **info}
            for bet_id, info in self._bet_entries.items()
        ]

    def cancel_order(self, order_id: str) -> bool:
        """Cancel a paper trading order.

        Args:
            order_id: Order ID to cancel.

        Returns:
            True if order was cancelled successfully.
        """
        with self.database.session() as session:
            order_repo = OrderRepository(session)
            order = order_repo.get_by_id(order_id)

            if not order:
                logger.warning("paper_order_not_found", order_id=order_id)
                return False

            if order.status in (OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED):
                logger.warning(
                    "paper_order_already_final",
                    order_id=order_id,
                    status=order.status.value,
                )
                return False

            order.status = OrderStatus.CANCELLED
            order_repo.update(order)

            logger.info("paper_order_cancelled", order_id=order_id)
            return True

    def reset_bankruptcy_state(self, new_initial_capital: Optional[Decimal] = None) -> None:
        """Reset bankruptcy protection state.

        Use when reinitializing the account or for testing.

        Args:
            new_initial_capital: If provided, sets a new initial capital baseline.
                                 If None, initial capital will be re-detected on next trade.
        """
        self._bankruptcy_triggered = False
        if new_initial_capital is not None:
            self._initial_capital = new_initial_capital
        else:
            self._initial_capital = None  # Will be re-detected on next trade
        logger.info(
            "bankruptcy_state_reset",
            new_initial_capital=str(new_initial_capital) if new_initial_capital else "auto-detect",
        )
