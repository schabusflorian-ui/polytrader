"""
Repository for alert operations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import and_, desc
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.data.storage.models import AlertModel

logger = get_logger(__name__)


class AlertRepository:
    """Repository for alert operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(
        self,
        severity: str,
        title: str,
        message: str,
        strategy_name: Optional[str] = None,
        component: Optional[str] = None,
        alert_rule: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> AlertModel:
        """Create a new alert.

        Args:
            severity: Alert severity (critical, warning, info).
            title: Alert title.
            message: Alert message.
            strategy_name: Associated strategy name (optional).
            component: Component that generated the alert (optional).
            alert_rule: Alert rule that triggered (optional).
            metadata: Additional metadata (optional).

        Returns:
            Created alert model.
        """
        db_alert = AlertModel(
            severity=severity,
            title=title,
            message=message,
            strategy_name=strategy_name,
            component=component,
            alert_rule=alert_rule,
            alert_metadata=metadata,
        )
        self.session.add(db_alert)
        return db_alert

    def get_by_id(self, alert_id: int) -> Optional[AlertModel]:
        """Get alert by ID.

        Args:
            alert_id: Alert ID.

        Returns:
            Alert model or None if not found.
        """
        return self.session.query(AlertModel).filter(AlertModel.id == alert_id).first()

    def get_unacknowledged_since(
        self,
        since: datetime,
        limit: int = 100,
        severity: Optional[str] = None,
    ) -> list[AlertModel]:
        """Get unacknowledged alerts since a given time.

        Args:
            since: Get alerts created after this time.
            limit: Maximum number of results.
            severity: Filter by severity (optional).

        Returns:
            List of unacknowledged alert models.
        """
        query = self.session.query(AlertModel).filter(
            and_(
                AlertModel.acknowledged == False,  # noqa: E712
                AlertModel.created_at >= since,
            )
        )

        if severity:
            query = query.filter(AlertModel.severity == severity)

        return (
            query.order_by(desc(AlertModel.created_at))
            .limit(limit)
            .all()
        )

    def get_active(
        self,
        limit: int = 100,
        severity: Optional[str] = None,
    ) -> list[AlertModel]:
        """Get active (unresolved) alerts.

        Args:
            limit: Maximum number of results.
            severity: Filter by severity (optional).

        Returns:
            List of active alert models.
        """
        query = self.session.query(AlertModel).filter(
            AlertModel.resolved == False  # noqa: E712
        )

        if severity:
            query = query.filter(AlertModel.severity == severity)

        return (
            query.order_by(desc(AlertModel.created_at))
            .limit(limit)
            .all()
        )

    def acknowledge(self, alert_id: int) -> Optional[AlertModel]:
        """Acknowledge an alert.

        Args:
            alert_id: Alert ID.

        Returns:
            Updated alert model or None if not found.
        """
        alert = self.get_by_id(alert_id)
        if alert:
            alert.acknowledged = True
            alert.acknowledged_at = datetime.now(timezone.utc)
        return alert

    def resolve(self, alert_id: int) -> Optional[AlertModel]:
        """Resolve an alert.

        Args:
            alert_id: Alert ID.

        Returns:
            Updated alert model or None if not found.
        """
        alert = self.get_by_id(alert_id)
        if alert:
            alert.resolved = True
            alert.resolved_at = datetime.now(timezone.utc)
        return alert

    def get_recent(
        self,
        limit: int = 100,
        severity: Optional[str] = None,
        strategy_name: Optional[str] = None,
        component: Optional[str] = None,
    ) -> list[AlertModel]:
        """Get recent alerts with optional filters.

        Args:
            limit: Maximum number of results.
            severity: Filter by severity (optional).
            strategy_name: Filter by strategy (optional).
            component: Filter by component (optional).

        Returns:
            List of alert models.
        """
        query = self.session.query(AlertModel)

        if severity:
            query = query.filter(AlertModel.severity == severity)
        if strategy_name:
            query = query.filter(AlertModel.strategy_name == strategy_name)
        if component:
            query = query.filter(AlertModel.component == component)

        return (
            query.order_by(desc(AlertModel.created_at))
            .limit(limit)
            .all()
        )
