"""
Position monitoring service for automated risk controls.

Continuously monitors active positions and triggers risk controls (stop-loss, take-profit, etc.)
when conditions are met.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.core.models import Order, RiskControl
from polytrader.core.types import OrderSide, OrderStatus, OrderType, RiskControlStatus, RiskControlType
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import (
    OrderRepository,
    PositionRepository,
    RiskControlRepository,
)

if TYPE_CHECKING:
    from polytrader.data.storage import Database
    from polytrader.execution.polymarket.execution_service import PolymarketExecutionService

logger = get_logger(__name__)


class PositionMonitoringService:
    """Service for monitoring positions and triggering risk controls.
    
    Continuously monitors active positions and checks all active risk controls
    for trigger conditions. When a control triggers, automatically executes
    an exit order to close the position.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        execution_service: Optional[PolymarketExecutionService] = None,
    ) -> None:
        """Initialize position monitoring service.

        Args:
            database: Database instance (uses global if None).
            execution_service: Execution service for placing orders.
        """
        self.database = database or get_database()
        self.settings = get_settings()
        
        # Lazy load execution service to avoid circular import
        self._execution_service = execution_service
        
        # State tracking
        self.running = False
        self.monitor_task: Optional[asyncio.Task] = None
        
        # Statistics
        self.checks_performed = 0
        self.controls_triggered = 0
        self.exit_orders_placed = 0
        self.last_check_time: Optional[datetime] = None

    @property
    def execution_service(self) -> PolymarketExecutionService:
        """Get execution service (lazy load to avoid circular import)."""
        if self._execution_service is None:
            from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
            self._execution_service = PolymarketExecutionService(database=self.database)
        return self._execution_service

    async def start(self) -> None:
        """Start position monitoring loop."""
        if self.running:
            logger.warning("position_monitoring_already_running")
            return

        logger.info("position_monitoring_starting")
        self.running = True
        self.monitor_task = asyncio.create_task(self._monitoring_loop())
        logger.info("position_monitoring_started")

    async def stop(self) -> None:
        """Stop position monitoring loop."""
        if not self.running:
            return

        logger.info("position_monitoring_stopping")
        self.running = False

        if self.monitor_task:
            self.monitor_task.cancel()
            try:
                await self.monitor_task
            except asyncio.CancelledError:
                pass

        logger.info("position_monitoring_stopped")

    async def _monitoring_loop(self) -> None:
        """Main monitoring loop."""
        interval = self.settings.risk_monitoring_interval_seconds

        while self.running:
            try:
                # Check all active positions
                await self._check_positions()

                # Update statistics
                self.last_check_time = datetime.now(timezone.utc)
                self.checks_performed += 1

                # Log status periodically
                if self.checks_performed % 10 == 0:
                    logger.info(
                        "position_monitoring_status",
                        checks=self.checks_performed,
                        triggers=self.controls_triggered,
                        exits=self.exit_orders_placed,
                    )

            except Exception as e:
                logger.error(
                    "position_monitoring_error",
                    error=str(e),
                    exc_info=True,
                )

            # Wait for next interval
            await asyncio.sleep(interval)

    async def _check_positions(self) -> None:
        """Check all active positions and their risk controls."""
        # Run in thread since database operations are sync
        await asyncio.to_thread(self._check_positions_sync)

    def _check_positions_sync(self) -> None:
        """Synchronous position checking (runs in thread)."""
        with self.database.session() as session:
            risk_repo = RiskControlRepository(session)
            position_repo = PositionRepository(session)

            # Get all active risk controls
            active_controls = risk_repo.get_active_controls()

            if not active_controls:
                return

            logger.debug(
                "checking_risk_controls",
                count=len(active_controls),
            )

            # Check each control
            for db_control in active_controls:
                try:
                    # Convert to domain model
                    control = self._db_to_domain(db_control)

                    # Get position
                    db_position = position_repo.get(
                        market_id=control.market_id,
                        outcome_id=control.outcome_id
                    )
                    if not db_position:
                        logger.warning(
                            "position_not_found_for_control",
                            position_id=control.position_id,
                            control_id=control.control_id,
                        )
                        continue

                    # Check if position is still open (quantity == 0 means closed)
                    if db_position.quantity == 0:
                        # Position closed, cancel control
                        risk_repo.cancel(control.control_id)
                        logger.info(
                            "control_cancelled_position_closed",
                            control_id=control.control_id,
                        )
                        continue

                    # Get current price from database (latest trade or market price)
                    current_price = self._get_current_price(session, control.market_id, control.outcome_id)
                    if current_price is None:
                        logger.debug(
                            "no_price_data",
                            market_id=control.market_id,
                            outcome_id=control.outcome_id,
                        )
                        continue

                    # Calculate current P&L
                    entry_price = db_position.entry_price or Decimal("0.5")
                    current_pnl_pct = float((current_price - entry_price) / entry_price)

                    # Check trigger conditions
                    triggered = False
                    trigger_reason = None

                    # Price-based trigger
                    if control.should_trigger_price(current_price, entry_price):
                        triggered = True
                        trigger_reason = f"{control.control_type} triggered at price {current_price}"

                    # P&L-based trigger
                    elif control.should_trigger_pnl(current_pnl_pct):
                        triggered = True
                        trigger_reason = f"{control.control_type} triggered at P&L {current_pnl_pct:.2%}"

                    # Time-based trigger
                    elif control.should_trigger_time(datetime.now(timezone.utc)):
                        triggered = True
                        trigger_reason = f"Time-based exit triggered"

                    # Execute trigger
                    if triggered and trigger_reason:
                        logger.info(
                            "risk_control_triggering",
                            control_id=control.control_id,
                            type=control.control_type,
                            reason=trigger_reason,
                        )

                        # Place exit order
                        exit_order_id = self._place_exit_order(
                            session=session,
                            control=control,
                            position=db_position,
                            current_price=current_price,
                        )

                        # Mark control as triggered
                        risk_repo.trigger(
                            control_id=control.control_id,
                            trigger_reason=trigger_reason,
                            exit_order_id=exit_order_id,
                        )

                        self.controls_triggered += 1

                        # Commit the transaction
                        session.commit()

                except Exception as e:
                    logger.error(
                        "control_check_failed",
                        control_id=db_control.control_id,
                        error=str(e),
                        exc_info=True,
                    )
                    session.rollback()

    def _get_current_price(self, session, market_id: str, outcome_id: str) -> Optional[Decimal]:
        """Get current price for market/outcome.

        Args:
            session: Database session.
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            Current price or None if unavailable.
        """
        # Try to get latest trade price
        from polytrader.data.storage.repositories import TradeRepository

        trade_repo = TradeRepository(session)
        recent_trades = trade_repo.get_by_market(
            market_id=market_id,
            outcome_id=outcome_id,
            limit=1,
        )

        if recent_trades:
            return recent_trades[0].price

        # Fallback: Try to get outcome price from database
        from polytrader.data.storage.repositories import OutcomeRepository

        outcome_repo = OutcomeRepository(session)
        db_outcome = outcome_repo.get(outcome_id)

        if db_outcome and db_outcome.price:
            return db_outcome.price

        # No price data available
        return None

    def _place_exit_order(
        self,
        session,
        control: RiskControl,
        position,
        current_price: Decimal,
    ) -> Optional[str]:
        """Place exit order to close position.

        Args:
            session: Database session.
            control: Risk control that triggered.
            position: Position database model.
            current_price: Current market price.

        Returns:
            Exit order ID or None if failed.
        """
        try:
            # Determine order side (opposite of position)
            # If we're long (quantity > 0), we SELL to exit
            # If we're short (quantity < 0), we BUY to exit
            order_side = OrderSide.SELL if position.quantity > 0 else OrderSide.BUY
            order_quantity = abs(position.quantity)

            # Determine order type and price
            # For stop-loss, use market order to ensure execution
            # For take-profit, can use limit order at target
            if control.control_type == RiskControlType.STOP_LOSS:
                order_type = OrderType.MARKET
                order_price = None  # Market order
            elif control.control_type == RiskControlType.TRAILING_STOP:
                order_type = OrderType.MARKET
                order_price = None
            else:
                # Take profit - use limit order
                order_type = OrderType.LIMIT
                order_price = control.trigger_price or current_price

            # Create order
            order = Order(
                id=str(uuid.uuid4()),
                market_id=control.market_id,
                outcome_id=control.outcome_id,
                side=order_side,
                order_type=order_type,
                quantity=Decimal(str(order_quantity)),
                price=order_price,
                status=OrderStatus.PENDING,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "risk_control_id": control.control_id,
                    "control_type": control.control_type.value,
                    "trigger_reason": control.trigger_reason,
                    "auto_exit": True,
                },
            )

            # Save order to database
            order_repo = OrderRepository(session)
            order_repo.create(order)

            logger.info(
                "exit_order_created",
                order_id=order.id,
                control_id=control.control_id,
                side=str(order_side),
                quantity=float(order_quantity),
            )

            self.exit_orders_placed += 1

            # Execute order (async) - will be picked up by execution service
            # For now, just mark as submitted
            order.status = OrderStatus.SUBMITTED
            order_repo.update(order)

            return order.id

        except Exception as e:
            logger.error(
                "exit_order_failed",
                control_id=control.control_id,
                error=str(e),
                exc_info=True,
            )
            return None

    def _db_to_domain(self, db_control) -> RiskControl:
        """Convert database model to domain model.

        Args:
            db_control: RiskControlModel.

        Returns:
            RiskControl domain model.
        """
        return RiskControl(
            control_id=db_control.control_id,
            position_id=db_control.position_id,
            market_id=db_control.market_id,
            outcome_id=db_control.outcome_id,
            control_type=RiskControlType(db_control.control_type),
            trigger_price=db_control.trigger_price,
            trigger_pnl_pct=float(db_control.trigger_pnl_pct) if db_control.trigger_pnl_pct else None,
            trailing_distance=db_control.trailing_distance,
            trailing_high_water_mark=db_control.trailing_high_water_mark,
            time_based_exit_at=db_control.time_based_exit_at,
            status=RiskControlStatus(db_control.status),
            created_at=db_control.created_at,
            triggered_at=db_control.triggered_at,
            trigger_reason=db_control.trigger_reason,
            exit_order_id=db_control.exit_order_id,
            metadata=db_control.metadata or {},
        )

    def get_statistics(self) -> dict:
        """Get monitoring statistics.

        Returns:
            Dictionary with statistics.
        """
        return {
            "running": self.running,
            "checks_performed": self.checks_performed,
            "controls_triggered": self.controls_triggered,
            "exit_orders_placed": self.exit_orders_placed,
            "last_check_time": self.last_check_time.isoformat() if self.last_check_time else None,
        }
