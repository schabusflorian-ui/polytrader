"""
Repository for trade operations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.core.models import Trade
from polytrader.data.storage.models import TradeModel

logger = get_logger(__name__)


class TradeRepository:
    """Repository for trade operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, trade: Trade) -> TradeModel:
        """Create a new trade.

        Args:
            trade: Trade model.

        Returns:
            Created trade model.
        """
        db_trade = TradeModel(
            id=trade.id or f"trade_{datetime.now(timezone.utc).timestamp()}",
            order_id=trade.order_id,
            symbol=trade.symbol,
            market_id=trade.market_id,
            outcome_id=trade.outcome_id,
            side=trade.side.name,
            quantity=trade.quantity,
            price=trade.price,
            fee=trade.fee,
            timestamp=trade.timestamp,
            broker_trade_id=trade.broker_trade_id,
            expected_price=trade.expected_price,
            slippage_bps=trade.slippage_bps,
        )
        self.session.add(db_trade)
        return db_trade

    def get_by_order(self, order_id: str) -> list[TradeModel]:
        """Get all trades for an order.

        Args:
            order_id: Order ID.

        Returns:
            List of trade models.
        """
        return self.session.query(TradeModel).filter(TradeModel.order_id == order_id).all()
