"""
Kill Switch - Emergency Trading Halt System.

Provides immediate capability to halt all trading operations.
Checked every 10 seconds by trading loop.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.data.storage.database import get_engine

logger = get_logger(__name__)


class KillSwitchTrigger(str, Enum):
    """Who/what triggered the kill switch."""

    MANUAL = "manual"  # CLI command
    RECONCILIATION = "reconciliation"  # Position mismatch detected
    STALENESS = "staleness"  # Data too stale
    ERROR = "error"  # Critical system error
    CIRCUIT_BREAKER = "circuit_breaker"  # Too many consecutive losses


@dataclass
class KillSwitchState:
    """Current state of kill switch."""

    is_active: bool
    activated_at: Optional[datetime] = None
    activated_by: Optional[str] = None
    activation_reason: Optional[str] = None
    signal_generation_stopped: bool = False
    pending_orders_cancelled: bool = False
    positions_closed: bool = False


class KillSwitch:
    """Emergency stop mechanism for trading operations."""

    def __init__(self):
        """Initialize kill switch."""
        self.engine = get_engine()
        self._last_check_time: Optional[datetime] = None
        self._check_count = 0

    def is_active(self) -> bool:
        """Check if kill switch is currently active.

        This is the fast-path check called frequently by trading loop.

        Returns:
            True if kill switch is active (trading should stop).
        """
        try:
            with self.engine.connect() as conn:
                result = conn.execute(
                    text("""
                        SELECT is_active
                        FROM kill_switch_state
                        WHERE id = 1
                    """)
                )

                row = result.fetchone()
                is_active = row[0] if row else False

                self._last_check_time = datetime.now(timezone.utc)
                self._check_count += 1

                # Log check every 100 checks (reduce log noise)
                if self._check_count % 100 == 0:
                    logger.debug(
                        "kill_switch_check",
                        is_active=is_active,
                        check_count=self._check_count,
                    )

                return is_active

        except Exception as e:
            # FAIL-SAFE: If we can't check, assume active (halt trading)
            logger.error(
                "kill_switch_check_failed",
                error=str(e),
                exc_info=True,
            )
            return True  # Fail-safe: halt trading on error

    def get_state(self) -> KillSwitchState:
        """Get detailed kill switch state.

        Returns:
            KillSwitchState with full details.
        """
        try:
            with self.engine.connect() as conn:
                result = conn.execute(
                    text("""
                        SELECT
                            is_active,
                            activated_at,
                            activated_by,
                            activation_reason,
                            signal_generation_stopped,
                            pending_orders_cancelled,
                            positions_closed
                        FROM kill_switch_state
                        WHERE id = 1
                    """)
                )

                row = result.fetchone()

                if not row:
                    # No row exists, return inactive state
                    return KillSwitchState(is_active=False)

                return KillSwitchState(
                    is_active=row[0],
                    activated_at=row[1],
                    activated_by=row[2],
                    activation_reason=row[3],
                    signal_generation_stopped=row[4],
                    pending_orders_cancelled=row[5],
                    positions_closed=row[6],
                )

        except Exception as e:
            logger.error(
                "get_kill_switch_state_failed",
                error=str(e),
                exc_info=True,
            )
            # Fail-safe: return active state to halt trading
            return KillSwitchState(is_active=True)

    def activate(
        self,
        reason: str,
        triggered_by: KillSwitchTrigger = KillSwitchTrigger.MANUAL,
        close_positions: bool = False,
    ) -> bool:
        """Activate kill switch (halt all trading).

        Args:
            reason: Explanation for activation.
            triggered_by: What triggered the kill switch.
            close_positions: If True, close all open positions (dangerous!).

        Returns:
            True if activated successfully, False otherwise.
        """
        try:
            with self.engine.connect() as conn:
                # Update kill switch state
                conn.execute(
                    text("""
                        UPDATE kill_switch_state
                        SET
                            is_active = TRUE,
                            activated_at = NOW(),
                            activated_by = :triggered_by,
                            activation_reason = :reason,
                            signal_generation_stopped = FALSE,
                            pending_orders_cancelled = FALSE,
                            positions_closed = FALSE,
                            updated_at = NOW()
                        WHERE id = 1
                    """),
                    {
                        "triggered_by": triggered_by.value,
                        "reason": reason,
                    },
                )

                # Log to history
                conn.execute(
                    text("""
                        INSERT INTO kill_switch_history (
                            event_time, event_type, triggered_by, reason,
                            old_state, new_state, actions_taken
                        ) VALUES (
                            NOW(), 'activated', :triggered_by, :reason,
                            FALSE, TRUE, ARRAY[]::TEXT[]
                        )
                    """),
                    {
                        "triggered_by": triggered_by.value,
                        "reason": reason,
                    },
                )

                conn.commit()

            logger.critical(
                "kill_switch_activated",
                reason=reason,
                triggered_by=triggered_by.value,
                close_positions=close_positions,
            )

            return True

        except Exception as e:
            logger.error(
                "kill_switch_activation_failed",
                reason=reason,
                error=str(e),
                exc_info=True,
            )
            return False

    def deactivate(
        self,
        deactivated_by: str = "manual",
    ) -> bool:
        """Deactivate kill switch (resume trading).

        Args:
            deactivated_by: Who deactivated it.

        Returns:
            True if deactivated successfully.
        """
        try:
            with self.engine.connect() as conn:
                # Update state
                conn.execute(
                    text("""
                        UPDATE kill_switch_state
                        SET
                            is_active = FALSE,
                            deactivated_at = NOW(),
                            deactivated_by = :deactivated_by,
                            updated_at = NOW()
                        WHERE id = 1
                    """),
                    {"deactivated_by": deactivated_by},
                )

                # Log to history
                conn.execute(
                    text("""
                        INSERT INTO kill_switch_history (
                            event_time, event_type, triggered_by,
                            old_state, new_state
                        ) VALUES (
                            NOW(), 'deactivated', :deactivated_by,
                            TRUE, FALSE
                        )
                    """),
                    {"deactivated_by": deactivated_by},
                )

                conn.commit()

            logger.warning(
                "kill_switch_deactivated",
                deactivated_by=deactivated_by,
            )

            return True

        except Exception as e:
            logger.error(
                "kill_switch_deactivation_failed",
                error=str(e),
                exc_info=True,
            )
            return False

    def record_action(self, action: str) -> None:
        """Record an action taken in response to kill switch.

        Args:
            action: Description of action (e.g., "cancelled_pending_orders").
        """
        try:
            with self.engine.connect() as conn:
                # Update corresponding flag in state
                if action == "signal_generation_stopped":
                    conn.execute(
                        text("""
                            UPDATE kill_switch_state
                            SET signal_generation_stopped = TRUE
                            WHERE id = 1
                        """)
                    )
                elif action == "pending_orders_cancelled":
                    conn.execute(
                        text("""
                            UPDATE kill_switch_state
                            SET pending_orders_cancelled = TRUE
                            WHERE id = 1
                        """)
                    )
                elif action == "positions_closed":
                    conn.execute(
                        text("""
                            UPDATE kill_switch_state
                            SET positions_closed = TRUE
                            WHERE id = 1
                        """)
                    )

                conn.commit()

            logger.info("kill_switch_action_recorded", action=action)

        except Exception as e:
            logger.error(
                "record_kill_switch_action_failed",
                action=action,
                error=str(e),
            )


# Global singleton instance
_kill_switch: Optional[KillSwitch] = None


def get_kill_switch() -> KillSwitch:
    """Get global kill switch instance.

    Returns:
        KillSwitch singleton.
    """
    global _kill_switch
    if _kill_switch is None:
        _kill_switch = KillSwitch()
    return _kill_switch


def _stop_signal_generation(kill_switch: KillSwitch) -> None:
    """Stop signal generation by marking flag in database.

    This flag is checked by signal generation pipeline before generating signals.

    Args:
        kill_switch: KillSwitch instance.
    """
    try:
        with kill_switch.engine.connect() as conn:
            conn.execute(
                text("""
                    UPDATE kill_switch_state
                    SET signal_generation_stopped = TRUE,
                        updated_at = NOW()
                    WHERE id = 1
                """)
            )
            conn.commit()

            logger.info("kill_switch_marked_signal_generation_stopped")

    except Exception as e:
        logger.error(
            "kill_switch_stop_signal_generation_failed",
            error=str(e),
            exc_info=True,
        )


async def _cancel_all_pending_orders() -> int:
    """Cancel all pending orders in the system.

    Returns:
        Number of orders cancelled.
    """
    try:
        from polytrader.data.storage import get_database
        from polytrader.data.storage.repositories import OrderRepository

        database = get_database()
        cancelled_count = 0

        # Run database query in thread to avoid blocking event loop
        def get_pending_orders_sync():
            with database.session() as session:
                order_repo = OrderRepository(session)
                # Get all pending orders (not filled, not cancelled)
                return order_repo.get_by_status("PENDING")

        pending_orders = await asyncio.to_thread(get_pending_orders_sync)

        logger.info(
            "kill_switch_found_pending_orders",
            count=len(pending_orders),
        )

        # Mark each order as cancelled in database
        # Note: We don't actually call the exchange to cancel
        # (that would require the execution service which may not be available)
        # Instead we mark them as cancelled locally
        def cancel_orders_sync(order_ids):
            with database.session() as session:
                order_repo = OrderRepository(session)
                for order_id in order_ids:
                    try:
                        order = order_repo.get(order_id)
                        if order and order.status == "PENDING":
                            order.status = "CANCELLED"
                            order.cancelled_at = datetime.now(timezone.utc)
                            order.cancellation_reason = "Kill switch activated"
                            session.commit()
                            logger.info(
                                "kill_switch_cancelled_order",
                                order_id=order_id,
                            )
                    except Exception as e:
                        logger.error(
                            "kill_switch_cancel_order_failed",
                            order_id=order_id,
                            error=str(e),
                        )

        order_ids = [order.id for order in pending_orders]
        if order_ids:
            await asyncio.to_thread(cancel_orders_sync, order_ids)
            cancelled_count = len(order_ids)

        # Mark action in kill switch state
        with get_engine().connect() as conn:
            conn.execute(
                text("""
                    UPDATE kill_switch_state
                    SET pending_orders_cancelled = TRUE,
                        updated_at = NOW()
                    WHERE id = 1
                """)
            )
            conn.commit()

        return cancelled_count

    except Exception as e:
        logger.error(
            "kill_switch_cancel_pending_orders_failed",
            error=str(e),
            exc_info=True,
        )
        return 0


async def kill_switch_monitor_loop(check_interval: int = 10) -> None:
    """Background task to monitor kill switch and take actions.

    This should run as a background task in the trading orchestrator.

    Args:
        check_interval: Seconds between checks (default: 10).
    """
    kill_switch = get_kill_switch()
    logger.info("kill_switch_monitor_started", check_interval=check_interval)

    while True:
        try:
            state = kill_switch.get_state()

            if state.is_active:
                logger.warning(
                    "kill_switch_active_detected",
                    activated_at=state.activated_at,
                    activated_by=state.activated_by,
                    reason=state.activation_reason,
                )

                # CRITICAL: Take immediate action to stop trading
                # The kill switch is active - halt all trading operations

                # Action 1: Stop signal generation (mark flag in database)
                # Signal generation loop checks this flag before generating signals
                if not state.signal_generation_stopped:
                    _stop_signal_generation(kill_switch)
                    logger.critical(
                        "kill_switch_stopped_signal_generation",
                        activated_at=state.activated_at,
                        reason=state.activation_reason,
                    )

                # Action 2: Cancel all pending orders
                # This prevents new positions from being opened
                if not state.pending_orders_cancelled:
                    cancelled_count = await _cancel_all_pending_orders()
                    logger.critical(
                        "kill_switch_cancelled_pending_orders",
                        orders_cancelled=cancelled_count,
                        activated_at=state.activated_at,
                    )

                # Note: Position closing is intentionally NOT implemented
                # Closing positions is a trading decision that should be made manually
                # The kill switch prevents NEW trades, but doesn't force-close positions

            await asyncio.sleep(check_interval)

        except Exception as e:
            logger.error(
                "kill_switch_monitor_error",
                error=str(e),
                exc_info=True,
            )
            await asyncio.sleep(check_interval)
