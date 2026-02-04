"""
Maximum Drawdown Protector.

Portfolio-level drawdown protection with automatic position closing on breach.
Implements hard stop-loss at maximum drawdown threshold.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional, TYPE_CHECKING

from polytrader.core.account_service import AccountService
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, PositionRepository, get_database
from polytrader.risk.polymarket.drawdown_protection import DrawdownProtection, DrawdownStatus, DrawdownState

if TYPE_CHECKING:
    from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
    from polytrader.analytics.regime.integration import PositionLifecycleManager

logger = get_logger(__name__)


class MaximumDrawdownProtector:
    """Portfolio-level drawdown protection with automatic position closing.

    Monitors portfolio equity and automatically closes all positions when
    drawdown threshold is breached. Implements hard stop-loss protection.
    """

    def __init__(
        self,
        drawdown_protection: Optional[DrawdownProtection] = None,
        account_service: Optional[AccountService] = None,
        execution_service: Optional[PolymarketExecutionService] = None,
        database: Optional[Database] = None,
        account_id: str = "default",
        lifecycle_manager: Optional["PositionLifecycleManager"] = None,
    ):
        """Initialize drawdown protector.

        Args:
            drawdown_protection: Drawdown protection instance (creates default if None).
            account_service: Account service (creates default if None).
            execution_service: Execution service for closing positions (optional).
            database: Database instance (uses global if None).
            account_id: Account identifier.
            lifecycle_manager: Position lifecycle manager for state tracking (optional).
        """
        self.drawdown_protection = drawdown_protection or DrawdownProtection()
        self.account_service = account_service or AccountService(database=database)
        self.execution_service = execution_service
        self.lifecycle_manager = lifecycle_manager
        self.database = database or get_database()
        self.account_id = account_id
        self._positions_closed = False
        self._last_check_time = None

    def check_and_protect(self) -> DrawdownState:
        """Check drawdown and protect if necessary.

        Monitors current equity, checks drawdown status, and automatically
        closes positions if drawdown threshold is breached.

        Returns:
            Current DrawdownState.
        """
        # Get current equity
        try:
            account = self.account_service.get_account(self.account_id)
            current_equity = account.equity
        except Exception as e:
            logger.error("failed_to_get_account_equity", error=str(e), account_id=self.account_id)
            # Return current state without updating
            return self.drawdown_protection.update_equity(Decimal("0"))

        # Update drawdown protection
        drawdown_state = self.drawdown_protection.update_equity(current_equity)

        # Check if positions should be closed
        if self.drawdown_protection.should_close_positions(drawdown_state):
            if not self._positions_closed:
                logger.critical(
                    "drawdown_threshold_breached_closing_positions",
                    current_drawdown=drawdown_state.current_drawdown,
                    threshold=drawdown_state.max_drawdown_threshold,
                    equity=float(current_equity),
                )
                self._close_all_positions()
                self._positions_closed = True

        # Reset flag if recovered
        if drawdown_state.status in [DrawdownStatus.NORMAL, DrawdownStatus.RECOVERED]:
            if self._positions_closed:
                logger.info(
                    "drawdown_recovered_positions_can_resume",
                    current_drawdown=drawdown_state.current_drawdown,
                )
                self._positions_closed = False

        return drawdown_state

    def _close_all_positions(self) -> None:
        """Close all open positions.

        Attempts to close all positions via execution service.
        Logs errors but does not raise exceptions.
        """
        if not self.execution_service:
            logger.warning(
                "cannot_close_positions_no_execution_service",
                message="Execution service not available, positions cannot be closed automatically",
            )
            return

        try:
            with self.database.session() as session:
                position_repo = PositionRepository(session)
                positions = position_repo.get_all_active_positions()

                if not positions:
                    logger.info("no_positions_to_close")
                    return

                logger.info("closing_all_positions", count=len(positions))

                # Close each position
                for position in positions:
                    try:
                        # Create close order
                        from polytrader.core.models import Order
                        from polytrader.core.types import OrderSide, OrderType

                        # Determine close side (opposite of position)
                        close_side = OrderSide.SELL if position.quantity > 0 else OrderSide.BUY

                        close_order = Order(
                            market_id=position.market_id,
                            outcome_id=position.outcome_id,
                            side=close_side,
                            order_type=OrderType.MARKET,
                            quantity=abs(position.quantity),
                            price=position.current_price if position.current_price else None,
                        )

                        # Get market for execution
                        from polytrader.data.storage.repositories import MarketRepository

                        market_repo = MarketRepository(session)
                        market = market_repo.get(position.market_id)

                        if market:
                            # Convert to Market model
                            from polytrader.core.models_polymarket import Market as MarketModel

                            market_model = MarketModel.from_db_model(market)

                            # Execute close order
                            self.execution_service.execute_order(close_order, market_model)

                            # Update lifecycle state if manager available
                            if self.lifecycle_manager:
                                try:
                                    position_id = f"{position.market_id}_{position.outcome_id}"
                                    self.lifecycle_manager.trigger_stop_loss(position_id)
                                    logger.debug(
                                        "position_lifecycle_stop_loss_triggered",
                                        position_id=position_id,
                                        reason="max_drawdown_protection",
                                    )
                                except Exception as lifecycle_err:
                                    logger.warning(
                                        "position_lifecycle_update_failed",
                                        position_id=position.id,
                                        error=str(lifecycle_err),
                                    )

                            logger.info(
                                "position_closed_for_drawdown",
                                position_id=position.id,
                                market_id=position.market_id,
                                quantity=str(position.quantity),
                            )
                        else:
                            logger.warning(
                                "market_not_found_for_position",
                                position_id=position.id,
                                market_id=position.market_id,
                            )

                    except Exception as e:
                        logger.error(
                            "failed_to_close_position",
                            position_id=position.id,
                            error=str(e),
                        )

        except Exception as e:
            logger.error("failed_to_close_positions", error=str(e))

    def get_status(self) -> DrawdownState:
        """Get current drawdown status.

        Returns:
            Current DrawdownState.
        """
        try:
            account = self.account_service.get_account(self.account_id)
            return self.drawdown_protection.update_equity(account.equity)
        except Exception:
            return self.drawdown_protection.update_equity(Decimal("0"))

    def should_allow_trading(self) -> bool:
        """Check if trading should be allowed.

        Returns:
            True if trading is allowed.
        """
        state = self.get_status()
        return self.drawdown_protection.should_allow_new_positions(state)

    def reset(self) -> None:
        """Reset drawdown protection state.

        Use with caution - only for testing or manual intervention.
        """
        self.drawdown_protection.reset()
        self._positions_closed = False
        logger.warning("drawdown_protector_reset", account_id=self.account_id)
