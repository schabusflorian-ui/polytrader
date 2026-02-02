"""
Paper trading execution service for Polymarket.

Simulates order execution without calling the CLOB API.
Perfect for testing and development, especially when CLOB API is geo-restricted.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional
from datetime import datetime
import uuid

from polytrader.core.account_service import AccountService
from polytrader.core.logging import get_logger, log_trading_decision
from polytrader.core.models import Order, Position, RiskControl, Trade
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderStatus, OrderType, RiskControlStatus, RiskControlType
from polytrader.data.storage import Database, OrderRepository, PositionRepository, TradeRepository, get_database
from polytrader.data.storage.repositories import OrderbookSnapshotRepository, RiskControlRepository
from polytrader.backtest.simulator import Simulator, FillResult

logger = get_logger(__name__)


class PaperExecutionService:
    """Paper trading execution service that simulates orders without CLOB API."""

    def __init__(
        self,
        database: Optional[Database] = None,
        slippage_bps: int = 10,
        fee_rate: Decimal = Decimal("0.025"),
    ) -> None:
        """Initialize paper execution service.

        Args:
            database: Database instance (uses global if None).
            slippage_bps: Slippage in basis points (default 10 = 0.1%).
            fee_rate: Trading fee rate (default 0.025 = 2.5%).
        """
        self.database = database or get_database()
        self.account_service = AccountService(database=self.database)
        self.simulator = Simulator(
            slippage_bps=slippage_bps,
            fee_rate=fee_rate,
            enable_slippage=True,
            enable_fees=True,
        )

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
        logger.info(
            "paper_order_execution_started",
            order_id=order.id,
            market_id=market.id,
            outcome_id=order.outcome_id,
            side=order.side.name,
            quantity=str(order.quantity),
            order_type=order.order_type.value,
        )

        try:
            # Get current price if not provided
            if current_price is None and orderbook:
                if order.side == OrderSide.BUY:
                    current_price = orderbook.best_ask_price or orderbook.midpoint
                else:
                    current_price = orderbook.best_bid_price or orderbook.midpoint

            if current_price is None:
                # Fallback to market price from market data
                current_price = Decimal("0.5")  # Default midpoint for binary markets
                logger.warning(
                    "no_price_available_using_default",
                    order_id=order.id,
                    default_price=str(current_price),
                )

            # Simulate order fill
            fill_result = self.simulator.simulate_fill(
                order=order,
                orderbook_snapshot=orderbook,
                current_price=current_price,
            )

            if not fill_result.trade:
                # Order couldn't be filled
                order.status = OrderStatus.REJECTED
                order.error_message = "Insufficient liquidity or price out of range"
                logger.warning(
                    "paper_order_rejected",
                    order_id=order.id,
                    reason=order.error_message,
                )
            else:
                # Order filled successfully
                trade = fill_result.trade
                # Propagate strategy_id from order to trade
                if order.strategy_id and not trade.strategy_id:
                    trade.strategy_id = order.strategy_id
                
                order.broker_order_id = f"PAPER-{uuid.uuid4().hex[:16]}"
                order.status = OrderStatus.FILLED
                order.filled_price = trade.price
                order.filled_quantity = trade.quantity
                order.filled_at = trade.timestamp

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

                    # Wire recommend_exit_time: create time-based risk control so monitor will exit before acceleration (Agent 08)
                    if trade.side == OrderSide.BUY and getattr(order, "metadata", None) and order.metadata.get("recommend_exit_time"):
                        try:
                            exit_at_str = order.metadata["recommend_exit_time"]
                            exit_at = datetime.fromisoformat(exit_at_str.replace("Z", "+00:00"))
                            db_position = position_repo.get(market_id=market.id, outcome_id=order.outcome_id or "")
                            if db_position and getattr(db_position, "id", None):
                                risk_repo = RiskControlRepository(session)
                                control = RiskControl(
                                    control_id=str(uuid.uuid4()),
                                    position_id=db_position.id,
                                    market_id=market.id,
                                    outcome_id=order.outcome_id or "",
                                    control_type=RiskControlType.TIME_BASED_EXIT,
                                    time_based_exit_at=exit_at,
                                    status=RiskControlStatus.ACTIVE,
                                    created_at=datetime.utcnow(),
                                    metadata={"source": "recommend_exit_time", "reason": order.metadata.get("recommend_exit_reason", "exit_before_acceleration")},
                                )
                                risk_repo.create(control)
                                logger.info(
                                    "recommend_exit_time_risk_control_created",
                                    market_id=market.id,
                                    outcome_id=order.outcome_id,
                                    time_based_exit_at=exit_at_str,
                                )
                        except (ValueError, TypeError) as e:
                            logger.warning(
                                "recommend_exit_time_risk_control_skip",
                                market_id=market.id,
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
            position_repo.create(position)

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
