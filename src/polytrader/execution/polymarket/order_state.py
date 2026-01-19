"""
Order state machine for tracking order lifecycle.

Defines valid state transitions and enforces order state rules.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from polytrader.core.exceptions import ExecutionError
from polytrader.core.logging import get_logger
from polytrader.core.types import OrderStatus

logger = get_logger(__name__)


class OrderState(Enum):
    """Order state enumeration."""

    PENDING = "PENDING"  # Order created but not yet submitted
    SUBMITTED = "SUBMITTED"  # Order submitted to broker
    PARTIALLY_FILLED = "PARTIALLY_FILLED"  # Order partially filled
    FILLED = "FILLED"  # Order completely filled
    CANCELLED = "CANCELLED"  # Order cancelled
    REJECTED = "REJECTED"  # Order rejected by broker
    EXPIRED = "EXPIRED"  # Order expired (time-based)


class OrderStateMachine:
    """State machine for order lifecycle management."""

    # Valid state transitions
    VALID_TRANSITIONS: dict[OrderState, set[OrderState]] = {
        OrderState.PENDING: {OrderState.SUBMITTED, OrderState.CANCELLED, OrderState.REJECTED},
        OrderState.SUBMITTED: {
            OrderState.PARTIALLY_FILLED,
            OrderState.FILLED,
            OrderState.CANCELLED,
            OrderState.REJECTED,
            OrderState.EXPIRED,
        },
        OrderState.PARTIALLY_FILLED: {
            OrderState.PARTIALLY_FILLED,  # More fills
            OrderState.FILLED,  # Complete fill
            OrderState.CANCELLED,
            OrderState.REJECTED,
        },
        OrderState.FILLED: set(),  # Terminal state
        OrderState.CANCELLED: set(),  # Terminal state
        OrderState.REJECTED: set(),  # Terminal state
        OrderState.EXPIRED: set(),  # Terminal state
    }

    @classmethod
    def can_transition(cls, from_state: OrderState, to_state: OrderState) -> bool:
        """Check if state transition is valid.

        Args:
            from_state: Current state.
            to_state: Target state.

        Returns:
            True if transition is valid.
        """
        return to_state in cls.VALID_TRANSITIONS.get(from_state, set())

    @classmethod
    def transition(
        cls,
        current_state: OrderState,
        new_state: OrderState,
        order_id: Optional[str] = None,
    ) -> OrderState:
        """Transition order to new state.

        Args:
            current_state: Current order state.
            new_state: Target state.
            order_id: Order ID for logging.

        Returns:
            New state.

        Raises:
            ExecutionError: If transition is invalid.
        """
        if current_state == new_state:
            return current_state  # No-op

        if not cls.can_transition(current_state, new_state):
            error_msg = f"Invalid state transition from {current_state.value} to {new_state.value}"
            if order_id:
                error_msg += f" for order {order_id}"
            logger.error("invalid_state_transition", from_state=current_state.value, to_state=new_state.value, order_id=order_id)
            raise ExecutionError(error_msg)

        logger.info(
            "order_state_transition",
            order_id=order_id,
            from_state=current_state.value,
            to_state=new_state.value,
        )

        return new_state

    @classmethod
    def from_order_status(cls, status: OrderStatus) -> OrderState:
        """Convert OrderStatus enum to OrderState.

        Args:
            status: OrderStatus enum value.

        Returns:
            Corresponding OrderState.
        """
        status_map = {
            OrderStatus.PENDING: OrderState.PENDING,
            OrderStatus.SUBMITTED: OrderState.SUBMITTED,
            OrderStatus.PARTIALLY_FILLED: OrderState.PARTIALLY_FILLED,
            OrderStatus.FILLED: OrderState.FILLED,
            OrderStatus.CANCELLED: OrderState.CANCELLED,
            OrderStatus.REJECTED: OrderState.REJECTED,
        }

        return status_map.get(status, OrderState.PENDING)

    @classmethod
    def is_terminal_state(cls, state: OrderState) -> bool:
        """Check if state is terminal (no further transitions possible).

        Args:
            state: Order state to check.

        Returns:
            True if state is terminal.
        """
        return len(cls.VALID_TRANSITIONS.get(state, set())) == 0

    @classmethod
    def is_active_state(cls, state: OrderState) -> bool:
        """Check if state is active (order can still be filled or cancelled).

        Args:
            state: Order state to check.

        Returns:
            True if state is active.
        """
        return state in {OrderState.PENDING, OrderState.SUBMITTED, OrderState.PARTIALLY_FILLED}
