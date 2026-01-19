"""
Prometheus Alertmanager webhook receiver for creating in-app alerts.
"""

from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel

from polytrader.observability.alerts import get_alert_manager

router = APIRouter()


class PrometheusAlert(BaseModel):
    """Prometheus alert model."""

    status: str  # firing, resolved
    labels: dict
    annotations: dict
    startsAt: str
    endsAt: Optional[str] = None
    generatorURL: Optional[str] = None


class PrometheusWebhookPayload(BaseModel):
    """Prometheus webhook payload."""

    version: str
    groupKey: str
    status: str
    receiver: str
    groupLabels: dict
    commonLabels: dict
    commonAnnotations: dict
    externalURL: str
    alerts: list[PrometheusAlert]


@router.post("/webhook")
async def prometheus_webhook(payload: PrometheusWebhookPayload):
    """Receive alerts from Prometheus Alertmanager.
    
    This endpoint receives webhook notifications from Prometheus when alerts fire or resolve.
    It creates in-app alerts for display in the frontend.
    """
    manager = get_alert_manager()

    for alert in payload.alerts:
        if alert.status == "firing":
            # Create alert
            severity = alert.labels.get("severity", "warning")
            title = alert.annotations.get("summary", alert.labels.get("alertname", "Unknown Alert"))
            message = alert.annotations.get("description", title)
            strategy_name = alert.labels.get("strategy")
            component = alert.labels.get("component")
            alert_rule = alert.labels.get("alertname")

            manager.create_alert(
                severity=severity,
                title=title,
                message=message,
                strategy_name=strategy_name,
                component=component,
                alert_rule=alert_rule,
                metadata={
                    "prometheus_labels": alert.labels,
                    "prometheus_annotations": alert.annotations,
                    "generator_url": alert.generatorURL,
                },
            )
        elif alert.status == "resolved":
            # Try to resolve existing alert by matching alert_rule and labels
            # This is a simplified approach - in production, you might want to store
            # a mapping between Prometheus alert fingerprints and our alert IDs
            alert_rule = alert.labels.get("alertname")
            strategy_name = alert.labels.get("strategy")
            if alert_rule:
                # Find and resolve matching active alerts
                active_alerts = manager.get_active_alerts(
                    alert_rule=alert_rule,
                    strategy_name=strategy_name,
                    limit=10,
                )
                for active_alert in active_alerts:
                    if active_alert.alert_rule == alert_rule:
                        manager.resolve_alert(active_alert.id)

    return {"status": "ok", "processed": len(payload.alerts)}


@router.post("/webhook/test")
async def test_webhook():
    """Test endpoint to create a test alert."""
    manager = get_alert_manager()

    manager.create_alert(
        severity="info",
        title="Test Alert",
        message="This is a test alert to verify the alerting system is working.",
        component="system",
        alert_rule="test",
    )

    return {"status": "ok", "message": "Test alert created"}
