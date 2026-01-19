"""
Repository for signal operations.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

from sqlalchemy import and_, desc
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.data.storage.models import SignalModel

logger = get_logger(__name__)


class SignalRepository:
    """Repository for signal operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, signal: Signal) -> SignalModel:
        """Create a new signal.

        Args:
            signal: Signal model.

        Returns:
            Created signal model.
        """
        db_signal = SignalModel(
            symbol=signal.symbol,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            outcome_direction=signal.outcome_direction,
            direction=signal.direction.value,
            strength=signal.strength,
            timestamp=signal.timestamp,
            source=signal.source,
            signal_metadata=json.dumps(signal.metadata) if signal.metadata else None,
        )
        self.session.add(db_signal)
        return db_signal

    def get_recent(
        self,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> list[SignalModel]:
        """Get recent signals.

        Args:
            market_id: Market ID (optional).
            outcome_id: Outcome ID (optional).
            limit: Maximum number of results.
            since: Get signals since this time (optional).

        Returns:
            List of signal models.
        """
        query = self.session.query(SignalModel)

        if market_id and outcome_id:
            query = query.filter(
                and_(
                    SignalModel.market_id == market_id,
                    SignalModel.outcome_id == outcome_id,
                )
            )

        if since:
            query = query.filter(SignalModel.timestamp >= since)

        return query.order_by(desc(SignalModel.timestamp)).limit(limit).all()
