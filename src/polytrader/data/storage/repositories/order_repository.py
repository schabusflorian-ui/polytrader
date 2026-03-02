"""
Repository for order operations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from polytrader.core.exceptions import DataNotFoundError
from polytrader.core.logging import get_logger
from polytrader.core.models import Order
from polytrader.data.storage.models import OrderModel

logger = get_logger(__name__)


class OrderRepository:
    """Repository for order operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, order: Order) -> OrderModel:
        """Create a new order with FK validation.

        Args:
            order: Order model.

        Returns:
            Created order model.

        Raises:
            ValueError: If market_id is hex format (condition_id) instead of numeric DB ID.
        """
        # CRITICAL: Validate market_id format before persistence
        # Reject hex condition_ids - they cannot be foreign keys
        if order.market_id:
            market_id_str = str(order.market_id).strip().lower()
            if market_id_str.startswith("0x"):
                raise ValueError(
                    f"Cannot create order with hex market_id '{order.market_id[:42] if len(str(order.market_id)) > 42 else order.market_id}'. "
                    f"Market must be resolved to numeric DB ID first. "
                    f"This indicates a bug in order creation logic."
                )

        db_order = OrderModel(
            id=order.id or f"order_{datetime.now(timezone.utc).timestamp()}",
            symbol=order.symbol,
            market_id=order.market_id,
            outcome_id=order.outcome_id,
            side=order.side.name,
            order_type=order.order_type.value,
            quantity=order.quantity,
            price=order.price,
            status=order.status.value,
            created_at=order.created_at,
            filled_quantity=order.filled_quantity,
            filled_price=order.filled_price,
            broker_order_id=order.broker_order_id,
            error_message=order.error_message,
            filled_at=getattr(order, "filled_at", None),
        )
        self.session.add(db_order)
        return db_order

    def get(self, order_id: str) -> Optional[OrderModel]:
        """Get order by ID.

        Args:
            order_id: Order ID.

        Returns:
            Order model or None if not found.
        """
        return self.session.query(OrderModel).filter(OrderModel.id == order_id).first()

    def update_status(
        self,
        order_id: str,
        status: str,
        filled_quantity: Optional[Decimal] = None,
        filled_price: Optional[Decimal] = None,
    ) -> OrderModel:
        """Update order status.

        Args:
            order_id: Order ID.
            status: New status.
            filled_quantity: Filled quantity (optional).
            filled_price: Fill price (optional).

        Returns:
            Updated order model.

        Raises:
            DataNotFoundError: If order not found.
        """
        db_order = self.get(order_id)
        if not db_order:
            raise DataNotFoundError(f"Order not found: {order_id}")

        db_order.status = status
        if filled_quantity is not None:
            db_order.filled_quantity = filled_quantity
        if filled_price is not None:
            db_order.filled_price = filled_price
        # Record fill timestamp for execution telemetry
        if status in ("FILLED", "PARTIALLY_FILLED") and db_order.filled_at is None:
            db_order.filled_at = datetime.now(timezone.utc)

        return db_order

    def get_by_status(self, statuses: list[str]) -> list[OrderModel]:
        """Get orders by status list.

        Args:
            statuses: List of status strings.

        Returns:
            List of order models.
        """
        return (
            self.session.query(OrderModel)
            .filter(OrderModel.status.in_(statuses))
            .all()
        )

    def get_by_broker_order_id(self, broker_order_id: str) -> Optional[OrderModel]:
        """Get order by broker order ID.

        Args:
            broker_order_id: Broker order ID.

        Returns:
            Order model or None if not found.
        """
        return (
            self.session.query(OrderModel)
            .filter(OrderModel.broker_order_id == broker_order_id)
            .first()
        )

    def update_filled_quantity(self, order_id: str, filled_quantity: Decimal) -> OrderModel:
        """Update order filled quantity.

        Args:
            order_id: Order ID.
            filled_quantity: New filled quantity.

        Returns:
            Updated order model.

        Raises:
            DataNotFoundError: If order not found.
        """
        db_order = self.get(order_id)
        if not db_order:
            raise DataNotFoundError(f"Order not found: {order_id}")

        db_order.filled_quantity = filled_quantity
        return db_order
