"""
Alerts API endpoints for in-app alerting.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from polytrader.api.models import AlertResponse
from polytrader.observability.alerts import get_alert_manager

router = APIRouter()


@router.get("/summary")
async def alerts_summary():
    """Get alerts summary by severity."""
    try:
        manager = get_alert_manager()
        return manager.get_alert_summary()
    except Exception as e:
        # Return empty summary if table doesn't exist or other error
        from polytrader.core.logging import get_logger
        logger = get_logger(__name__)
        logger.warning("alerts_summary_failed", error=str(e))
        return {"total": 0, "by_priority": {}}


@router.get("", response_model=list[AlertResponse])
async def list_alerts(
    severity: Optional[str] = Query(None, description="Filter by severity"),
    strategy_name: Optional[str] = Query(None, description="Filter by strategy"),
    component: Optional[str] = Query(None, description="Filter by component"),
    resolved: Optional[bool] = Query(None, description="Filter by resolved status"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
):
    """List alerts with optional filters."""
    manager = get_alert_manager()
    alerts = manager.get_all_alerts(
        severity=severity,
        strategy_name=strategy_name,
        component=component,
        resolved=resolved,
        limit=limit,
    )

    return [
        AlertResponse(
            id=alert.id,
            severity=alert.severity,
            title=alert.title,
            message=alert.message,
            strategy_name=alert.strategy_name,
            component=alert.component,
            alert_rule=alert.alert_rule,
            metadata=alert.metadata,
            acknowledged=alert.acknowledged,
            acknowledged_at=alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
            resolved=alert.resolved,
            resolved_at=alert.resolved_at.isoformat() if alert.resolved_at else None,
            created_at=alert.created_at.isoformat(),
        )
        for alert in alerts
    ]


@router.get("/active", response_model=list[AlertResponse])
async def get_active_alerts(
    severity: Optional[str] = Query(None, description="Filter by severity"),
    strategy_name: Optional[str] = Query(None, description="Filter by strategy"),
    component: Optional[str] = Query(None, description="Filter by component"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
):
    """Get active (unresolved) alerts."""
    manager = get_alert_manager()
    alerts = manager.get_active_alerts(
        severity=severity,
        strategy_name=strategy_name,
        component=component,
        limit=limit,
    )

    return [
        AlertResponse(
            id=alert.id,
            severity=alert.severity,
            title=alert.title,
            message=alert.message,
            strategy_name=alert.strategy_name,
            component=alert.component,
            alert_rule=alert.alert_rule,
            metadata=alert.metadata,
            acknowledged=alert.acknowledged,
            acknowledged_at=alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
            resolved=alert.resolved,
            resolved_at=alert.resolved_at.isoformat() if alert.resolved_at else None,
            created_at=alert.created_at.isoformat(),
        )
        for alert in alerts
    ]


@router.post("/{alert_id}/acknowledge")
async def acknowledge_alert(alert_id: int):
    """Acknowledge an alert."""
    manager = get_alert_manager()
    alert = manager.acknowledge_alert(alert_id)

    if not alert:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found")

    return {
        "id": alert.id,
        "acknowledged": alert.acknowledged,
        "acknowledged_at": alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
    }


@router.post("/{alert_id}/resolve")
async def resolve_alert(alert_id: int):
    """Resolve an alert."""
    manager = get_alert_manager()
    alert = manager.resolve_alert(alert_id)

    if not alert:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found")

    return {
        "id": alert.id,
        "resolved": alert.resolved,
        "resolved_at": alert.resolved_at.isoformat() if alert.resolved_at else None,
    }
