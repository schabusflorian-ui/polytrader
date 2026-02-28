"""Repository for risk control operations."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from polytrader.core.exceptions import DataNotFoundError
from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl
from polytrader.data.storage.models import RiskControlModel

logger = get_logger(__name__)


class RiskControlRepository:
    """Repository for risk control operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, risk_control: RiskControl) -> RiskControlModel:
        """Create a new risk control.

        Args:
            risk_control: RiskControl domain model.

        Returns:
            Created risk control model.
        """
        db_control = RiskControlModel(
            control_id=risk_control.control_id,
            position_id=risk_control.position_id,
            market_id=risk_control.market_id,
            outcome_id=risk_control.outcome_id,
            control_type=risk_control.control_type.value,
            trigger_price=risk_control.trigger_price,
            trigger_pnl_pct=Decimal(str(risk_control.trigger_pnl_pct)) if risk_control.trigger_pnl_pct else None,
            trailing_distance=risk_control.trailing_distance,
            trailing_high_water_mark=risk_control.trailing_high_water_mark,
            time_based_exit_at=risk_control.time_based_exit_at,
            status=risk_control.status.value,
            created_at=risk_control.created_at,
            triggered_at=risk_control.triggered_at,
            trigger_reason=risk_control.trigger_reason,
            exit_order_id=risk_control.exit_order_id,
            metadata=risk_control.metadata,
        )

        self.session.add(db_control)
        self.session.flush()

        logger.info("risk_control_created", control_id=risk_control.control_id, type=risk_control.control_type)
        return db_control

    def get(self, control_id: str) -> Optional[RiskControlModel]:
        """Get risk control by ID.

        Args:
            control_id: Control identifier.

        Returns:
            Risk control model or None.
        """
        return self.session.query(RiskControlModel).filter(
            RiskControlModel.control_id == control_id
        ).first()

    def get_by_position(self, position_id: str, active_only: bool = False) -> list[RiskControlModel]:
        """Get all risk controls for a position.

        Args:
            position_id: Position identifier.
            active_only: If True, only return active controls.

        Returns:
            List of risk control models.
        """
        query = self.session.query(RiskControlModel).filter(
            RiskControlModel.position_id == position_id
        )

        if active_only:
            query = query.filter(RiskControlModel.status == "active")

        return query.order_by(RiskControlModel.created_at).all()

    def get_active_controls(self, limit: Optional[int] = None) -> list[RiskControlModel]:
        """Get all active risk controls across all positions.

        Args:
            limit: Maximum number of results (optional).

        Returns:
            List of active risk control models.
        """
        query = self.session.query(RiskControlModel).filter(
            RiskControlModel.status == "active"
        ).order_by(RiskControlModel.created_at)

        if limit:
            query = query.limit(limit)

        return query.all()

    def update(self, risk_control: RiskControl) -> RiskControlModel:
        """Update an existing risk control.

        Args:
            risk_control: RiskControl domain model.

        Returns:
            Updated risk control model.

        Raises:
            DataNotFoundError: If control not found.
        """
        db_control = self.get(risk_control.control_id)
        if not db_control:
            raise DataNotFoundError(
                f"Risk control not found: {risk_control.control_id}",
                context={"control_id": risk_control.control_id},
            )

        # Update fields
        db_control.status = risk_control.status.value
        db_control.trigger_price = risk_control.trigger_price
        db_control.trailing_high_water_mark = risk_control.trailing_high_water_mark
        db_control.triggered_at = risk_control.triggered_at
        db_control.trigger_reason = risk_control.trigger_reason
        db_control.exit_order_id = risk_control.exit_order_id
        db_control.metadata = risk_control.metadata

        self.session.flush()

        logger.info("risk_control_updated", control_id=risk_control.control_id, status=risk_control.status)
        return db_control

    def cancel(self, control_id: str) -> RiskControlModel:
        """Cancel a risk control.

        Args:
            control_id: Control identifier.

        Returns:
            Updated risk control model.

        Raises:
            DataNotFoundError: If control not found.
        """
        db_control = self.get(control_id)
        if not db_control:
            raise DataNotFoundError(
                f"Risk control not found: {control_id}",
                context={"control_id": control_id},
            )

        db_control.status = "cancelled"
        self.session.flush()

        logger.info("risk_control_cancelled", control_id=control_id)
        return db_control

    def trigger(
        self,
        control_id: str,
        trigger_reason: str,
        exit_order_id: Optional[str] = None,
    ) -> RiskControlModel:
        """Mark a risk control as triggered.

        Args:
            control_id: Control identifier.
            trigger_reason: Reason for trigger.
            exit_order_id: Exit order ID (if applicable).

        Returns:
            Updated risk control model.

        Raises:
            DataNotFoundError: If control not found.
        """
        db_control = self.get(control_id)
        if not db_control:
            raise DataNotFoundError(
                f"Risk control not found: {control_id}",
                context={"control_id": control_id},
            )

        db_control.status = "triggered"
        db_control.triggered_at = datetime.now(timezone.utc)
        db_control.trigger_reason = trigger_reason
        db_control.exit_order_id = exit_order_id
        self.session.flush()

        logger.info("risk_control_triggered", control_id=control_id, reason=trigger_reason)
        return db_control

    def get_by_market(self, market_id: str, outcome_id: str, active_only: bool = False) -> list[RiskControlModel]:
        """Get risk controls for a specific market/outcome.

        Args:
            market_id: Market identifier.
            outcome_id: Outcome identifier.
            active_only: If True, only return active controls.

        Returns:
            List of risk control models.
        """
        query = self.session.query(RiskControlModel).filter(
            RiskControlModel.market_id == market_id,
            RiskControlModel.outcome_id == outcome_id,
        )

        if active_only:
            query = query.filter(RiskControlModel.status == "active")

        return query.order_by(RiskControlModel.created_at).all()

    def get_triggered_controls(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 1000,
    ) -> list[RiskControlModel]:
        """Get triggered risk controls within date range.

        Args:
            start_date: Start date (optional).
            end_date: End date (optional).
            limit: Maximum number of results.

        Returns:
            List of triggered risk control models.
        """
        query = self.session.query(RiskControlModel).filter(
            RiskControlModel.status == "triggered"
        )

        if start_date:
            query = query.filter(RiskControlModel.triggered_at >= start_date)

        if end_date:
            query = query.filter(RiskControlModel.triggered_at <= end_date)

        return query.order_by(desc(RiskControlModel.triggered_at)).limit(limit).all()

    def count_active(self) -> int:
        """Count active risk controls.

        Returns:
            Number of active controls.
        """
        return self.session.query(func.count(RiskControlModel.control_id)).filter(
            RiskControlModel.status == "active"
        ).scalar() or 0
