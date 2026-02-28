"""
Alert management system for in-app notifications.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from polytrader.data.storage import Database

from polytrader.data.storage.models import AlertModel
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

_alert_manager: Optional["AlertManager"] = None


@dataclass(frozen=True)  # Immutable for safety
class AlertDTO:
    """Data transfer object for alerts. Decoupled from ORM lifecycle.

    This DTO prevents DetachedInstanceError by extracting all alert data
    before the database session closes. Use this instead of AlertModel
    when returning alerts from methods.
    """

    id: int
    severity: str
    title: str
    message: str
    strategy_name: Optional[str]
    component: Optional[str]
    alert_rule: Optional[str]
    metadata: Optional[dict]
    acknowledged: bool
    acknowledged_at: Optional[datetime]
    resolved: bool
    resolved_at: Optional[datetime]
    created_at: datetime
    updated_at: Optional[datetime]

    @classmethod
    def from_model(cls, model: AlertModel) -> "AlertDTO":
        """Convert AlertModel ORM instance to DTO.

        IMPORTANT: All model attributes are accessed immediately,
        before the database session closes. This prevents DetachedInstanceError.

        Args:
            model: AlertModel ORM instance.

        Returns:
            AlertDTO with all data copied from the model.
        """
        return cls(
            id=model.id,
            severity=model.severity,
            title=model.title,
            message=model.message,
            strategy_name=model.strategy_name,
            component=model.component,
            alert_rule=model.alert_rule,
            metadata=model.alert_metadata,  # Note: ORM column name is alert_metadata
            acknowledged=model.acknowledged,
            acknowledged_at=model.acknowledged_at,
            resolved=model.resolved,
            resolved_at=model.resolved_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )


class AlertManager:
    """Manages alerts for in-app notifications."""

    def __init__(self, database: Optional["Database"] = None):
        """Initialize alert manager.
        
        Args:
            database: Database instance (uses global if None).
        """
        if database is None:
            from polytrader.data.storage import get_database
            self.database = get_database()
        else:
            self.database = database

    def create_alert(
        self,
        severity: str,
        title: str,
        message: str,
        strategy_name: Optional[str] = None,
        component: Optional[str] = None,
        alert_rule: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> AlertDTO:
        """Create a new alert.

        Args:
            severity: Alert severity (critical, warning, info).
            title: Alert title.
            message: Alert message.
            strategy_name: Strategy name (optional).
            component: Component name (optional).
            alert_rule: Alert rule name (optional).
            metadata: Additional metadata (optional).

        Returns:
            Created alert DTO.
        """
        with self.database.session() as session:
            alert = AlertModel(
                severity=severity,
                title=title,
                message=message,
                strategy_name=strategy_name,
                component=component,
                alert_rule=alert_rule,
                alert_metadata=metadata,  # ORM attribute is alert_metadata
            )
            session.add(alert)
            session.commit()
            session.refresh(alert)

            # Convert to DTO BEFORE session closes
            alert_dto = AlertDTO.from_model(alert)

            logger.info(
                "alert_created",
                alert_id=alert_dto.id,
                severity=severity,
                title=title,
                strategy_name=strategy_name,
            )

            return alert_dto

    def get_active_alerts(
        self,
        severity: Optional[str] = None,
        strategy_name: Optional[str] = None,
        component: Optional[str] = None,
        alert_rule: Optional[str] = None,
        limit: int = 100,
    ) -> list[AlertDTO]:
        """Get active (unresolved) alerts.

        Args:
            severity: Filter by severity (optional).
            strategy_name: Filter by strategy (optional).
            component: Filter by component (optional).
            alert_rule: Filter by alert rule (optional).
            limit: Maximum number of results.

        Returns:
            List of active alert DTOs.
        """
        with self.database.session() as session:
            from sqlalchemy import desc

            query = session.query(AlertModel).filter(AlertModel.resolved == False)

            if severity:
                query = query.filter(AlertModel.severity == severity)
            if strategy_name:
                query = query.filter(AlertModel.strategy_name == strategy_name)
            if component:
                query = query.filter(AlertModel.component == component)
            if alert_rule:
                query = query.filter(AlertModel.alert_rule == alert_rule)

            alerts = query.order_by(desc(AlertModel.created_at)).limit(limit).all()

            # Convert ALL to DTOs BEFORE session closes
            return [AlertDTO.from_model(alert) for alert in alerts]

    def get_alert_summary(self) -> dict:
        """Get alert summary by severity.
        
        Returns:
            Dictionary with alert counts by severity.
        """
        with self.database.session() as session:
            from sqlalchemy import func

            result = (
                session.query(
                    AlertModel.severity,
                    func.count(AlertModel.id).label("count"),
                )
                .filter(AlertModel.resolved == False)
                .group_by(AlertModel.severity)
                .all()
            )

            summary = {"total": 0, "by_priority": {}}
            for severity, count in result:
                summary["by_priority"][severity] = count
                summary["total"] += count

            return summary

    def acknowledge_alert(self, alert_id: int) -> Optional[AlertDTO]:
        """Acknowledge an alert.

        Args:
            alert_id: Alert ID.

        Returns:
            Updated alert DTO or None if not found.
        """
        with self.database.session() as session:
            alert = session.query(AlertModel).filter(AlertModel.id == alert_id).first()
            if not alert:
                return None

            alert.acknowledged = True
            alert.acknowledged_at = datetime.now(timezone.utc)
            session.commit()
            session.refresh(alert)

            # Convert to DTO BEFORE session closes
            alert_dto = AlertDTO.from_model(alert)

            logger.info("alert_acknowledged", alert_id=alert_id)
            return alert_dto

    def resolve_alert(self, alert_id: int) -> Optional[AlertDTO]:
        """Resolve an alert.

        Args:
            alert_id: Alert ID.

        Returns:
            Updated alert DTO or None if not found.
        """
        with self.database.session() as session:
            alert = session.query(AlertModel).filter(AlertModel.id == alert_id).first()
            if not alert:
                return None

            alert.resolved = True
            alert.resolved_at = datetime.now(timezone.utc)
            session.commit()
            session.refresh(alert)

            # Convert to DTO BEFORE session closes
            alert_dto = AlertDTO.from_model(alert)

            logger.info("alert_resolved", alert_id=alert_id)
            return alert_dto

    def get_all_alerts(
        self,
        severity: Optional[str] = None,
        strategy_name: Optional[str] = None,
        component: Optional[str] = None,
        resolved: Optional[bool] = None,
        limit: int = 100,
    ) -> list[AlertDTO]:
        """Get all alerts with filters.

        Args:
            severity: Filter by severity (optional).
            strategy_name: Filter by strategy (optional).
            component: Filter by component (optional).
            resolved: Filter by resolved status (optional).
            limit: Maximum number of results.

        Returns:
            List of alert DTOs.
        """
        with self.database.session() as session:
            from sqlalchemy import desc

            query = session.query(AlertModel)

            if severity:
                query = query.filter(AlertModel.severity == severity)
            if strategy_name:
                query = query.filter(AlertModel.strategy_name == strategy_name)
            if component:
                query = query.filter(AlertModel.component == component)
            if resolved is not None:
                query = query.filter(AlertModel.resolved == resolved)

            alerts = query.order_by(desc(AlertModel.created_at)).limit(limit).all()

            # Convert ALL to DTOs BEFORE session closes
            return [AlertDTO.from_model(alert) for alert in alerts]


def get_alert_manager() -> AlertManager:
    """Get or create global alert manager instance.
    
    Returns:
        AlertManager instance.
    """
    global _alert_manager
    if _alert_manager is None:
        from polytrader.data.storage import get_database
        _alert_manager = AlertManager(database=get_database())
    return _alert_manager
