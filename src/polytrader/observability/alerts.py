"""
Alert management system for in-app notifications.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from polytrader.data.storage import Database

from polytrader.data.storage.models import AlertModel
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

_alert_manager: Optional["AlertManager"] = None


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
    ) -> AlertModel:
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
            Created alert model.
        """
        with self.database.session() as session:
            alert = AlertModel(
                severity=severity,
                title=title,
                message=message,
                strategy_name=strategy_name,
                component=component,
                alert_rule=alert_rule,
                metadata=metadata,
            )
            session.add(alert)
            session.commit()
            session.refresh(alert)

            logger.info(
                "alert_created",
                alert_id=alert.id,
                severity=severity,
                title=title,
                strategy_name=strategy_name,
            )

            return alert

    def get_active_alerts(
        self,
        severity: Optional[str] = None,
        strategy_name: Optional[str] = None,
        component: Optional[str] = None,
        alert_rule: Optional[str] = None,
        limit: int = 100,
    ) -> list[AlertModel]:
        """Get active (unresolved) alerts.
        
        Args:
            severity: Filter by severity (optional).
            strategy_name: Filter by strategy (optional).
            component: Filter by component (optional).
            alert_rule: Filter by alert rule (optional).
            limit: Maximum number of results.
        
        Returns:
            List of active alerts.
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

            return query.order_by(desc(AlertModel.created_at)).limit(limit).all()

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

    def acknowledge_alert(self, alert_id: int) -> Optional[AlertModel]:
        """Acknowledge an alert.
        
        Args:
            alert_id: Alert ID.
        
        Returns:
            Updated alert model or None if not found.
        """
        with self.database.session() as session:
            alert = session.query(AlertModel).filter(AlertModel.id == alert_id).first()
            if not alert:
                return None

            alert.acknowledged = True
            alert.acknowledged_at = datetime.utcnow()
            session.commit()
            session.refresh(alert)

            logger.info("alert_acknowledged", alert_id=alert_id)
            return alert

    def resolve_alert(self, alert_id: int) -> Optional[AlertModel]:
        """Resolve an alert.
        
        Args:
            alert_id: Alert ID.
        
        Returns:
            Updated alert model or None if not found.
        """
        with self.database.session() as session:
            alert = session.query(AlertModel).filter(AlertModel.id == alert_id).first()
            if not alert:
                return None

            alert.resolved = True
            alert.resolved_at = datetime.utcnow()
            session.commit()
            session.refresh(alert)

            logger.info("alert_resolved", alert_id=alert_id)
            return alert

    def get_all_alerts(
        self,
        severity: Optional[str] = None,
        strategy_name: Optional[str] = None,
        component: Optional[str] = None,
        resolved: Optional[bool] = None,
        limit: int = 100,
    ) -> list[AlertModel]:
        """Get all alerts with filters.
        
        Args:
            severity: Filter by severity (optional).
            strategy_name: Filter by strategy (optional).
            component: Filter by component (optional).
            resolved: Filter by resolved status (optional).
            limit: Maximum number of results.
        
        Returns:
            List of alerts.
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

            return query.order_by(desc(AlertModel.created_at)).limit(limit).all()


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
