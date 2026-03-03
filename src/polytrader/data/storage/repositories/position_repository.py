"""
Repository for position operations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import and_
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.core.models import Position
from polytrader.data.storage.latency_wrapper import track_query_latency
from polytrader.data.storage.models import PositionModel

logger = get_logger(__name__)


class PositionRepository:
    """Repository for position operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    @track_query_latency("position_get")
    def get(
        self,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        symbol: Optional[str] = None,
        for_update: bool = False,
    ) -> Optional[PositionModel]:
        """Get position.

        Args:
            market_id: Market ID (for Polymarket).
            outcome_id: Outcome ID (for Polymarket).
            symbol: Symbol (for traditional trading).
            for_update: If True, lock row with SELECT FOR UPDATE (prevents concurrent modification).

        Returns:
            Position model or None if not found.
        """
        query = self.session.query(PositionModel)

        if market_id and outcome_id:
            query = query.filter(
                and_(
                    PositionModel.market_id == market_id,
                    PositionModel.outcome_id == outcome_id,
                )
            )
        elif symbol:
            query = query.filter(PositionModel.symbol == symbol)
        else:
            return None

        # Apply row-level lock if requested (prevents race conditions)
        if for_update:
            query = query.with_for_update()

        return query.first()

    def get_by_market(self, market_id: str) -> list[PositionModel]:
        """Get all positions for a market.

        Args:
            market_id: Market ID.

        Returns:
            List of position models for the market.
        """
        return (
            self.session.query(PositionModel)
            .filter(PositionModel.market_id == market_id)
            .all()
        )

    @track_query_latency("position_get_all_open")
    def get_all_active_positions(self) -> list[PositionModel]:
        """Get all active positions (non-zero quantity).

        Returns:
            List of active position models.
        """
        return (
            self.session.query(PositionModel)
            .filter(PositionModel.quantity != 0)
            .all()
        )

    def update(self, position: PositionModel) -> PositionModel:
        """Flush changes to a tracked position model.

        The caller has already modified attributes on the model in-place.
        This method sets updated_at and flushes to the database.

        Args:
            position: Tracked PositionModel with modified attributes.

        Returns:
            The same PositionModel after flush.
        """
        position.updated_at = datetime.now(timezone.utc)
        self.session.flush()
        return position

    def delete(self, position_id: int) -> None:
        """Delete a position by ID.

        Args:
            position_id: Primary key of the position to delete.
        """
        db_position = self.session.query(PositionModel).get(position_id)
        if db_position:
            self.session.delete(db_position)

    def create_or_update(self, position: Position) -> PositionModel:
        """Create or update position.

        Args:
            position: Position model.

        Returns:
            Position model (created or updated).

        Raises:
            ValueError: If position.market_id looks like condition_id (0x...); resolve via MarketRepository.resolve_to_db_market_id first.
        """
        if position.market_id and str(position.market_id).strip().lower().startswith("0x"):
            raise ValueError(
                "market_id must be DB market id, got condition_id; "
                "resolve via MarketRepository.resolve_to_db_market_id before create_or_update"
            )
        db_position = self.get(
            market_id=position.market_id,
            outcome_id=position.outcome_id,
            symbol=position.symbol,
        )

        if db_position:
            db_position.quantity = position.quantity
            db_position.outcome_token_quantity = position.outcome_token_quantity
            db_position.entry_price = position.entry_price
            db_position.current_price = position.current_price
            # Update strategy_id if provided
            if position.strategy_id:
                db_position.strategy_id = position.strategy_id
            db_position.updated_at = datetime.now(timezone.utc)
            return db_position
        else:
            db_position = PositionModel(
                symbol=position.symbol,
                market_id=position.market_id,
                outcome_id=position.outcome_id,
                quantity=position.quantity,
                outcome_token_quantity=position.outcome_token_quantity,
                entry_price=position.entry_price,
                current_price=position.current_price,
                strategy_id=position.strategy_id,  # Save strategy_id
            )
            self.session.add(db_position)
            return db_position
