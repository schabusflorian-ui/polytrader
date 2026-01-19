"""
Intelligence Alert Engine - Generates alerts for significant events.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.intelligence.models import MarketIntelligence, TradingOpportunity
from polytrader.observability.alerts import AlertManager, get_alert_manager
from polytrader.orchestration.events import EventBus, EventType


# Define alert severity and types locally since they may not be exported from alerts module
class AlertSeverity:
    """Alert severity levels."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertType:
    """Alert types."""
    OPPORTUNITY = "opportunity"
    MARKET_QUALITY = "market_quality"
    ANOMALY = "anomaly"


logger = get_logger(__name__)


class IntelligenceAlertEngine:
    """Generates alerts for intelligence events."""

    def __init__(
        self,
        alert_manager: Optional[AlertManager] = None,
        event_bus: Optional[EventBus] = None,
    ):
        """Initialize alert engine.

        Args:
            alert_manager: Alert manager instance.
            event_bus: Event bus for subscribing to intelligence events.
        """
        self.alert_manager = alert_manager or get_alert_manager()
        self.event_bus = event_bus

        # Track alert statistics
        self._stats = {
            "alerts_generated": 0,
            "opportunity_alerts": 0,
            "quality_change_alerts": 0,
            "anomaly_alerts": 0,
        }

        # Subscribe to intelligence events
        if self.event_bus:
            self.event_bus.subscribe(
                EventType.OPPORTUNITY_DETECTED,
                self._handle_opportunity_event,
                async_handler=True,
            )
            self.event_bus.subscribe(
                EventType.MARKET_QUALITY_CHANGED,
                self._handle_quality_change_event,
                async_handler=True,
            )
            self.event_bus.subscribe(
                EventType.ANOMALY_DETECTED,
                self._handle_anomaly_event,
                async_handler=True,
            )

        logger.info("intelligence_alert_engine_initialized")

    async def _handle_opportunity_event(self, event) -> None:
        """Handle opportunity detected event.

        Args:
            event: Event data.
        """
        try:
            market_id = event.data.get("market_id")
            opportunity_type = event.data.get("opportunity_type")
            confidence = event.data.get("confidence", 0.0)
            expected_edge = event.data.get("expected_edge", 0.0)

            # Generate alert for high-confidence opportunities
            if confidence > 0.7:
                self.alert_manager.create_alert(
                    severity=AlertSeverity.HIGH if confidence > 0.85 else AlertSeverity.MEDIUM,
                    alert_type=AlertType.OPPORTUNITY,
                    message=f"High-confidence {opportunity_type} opportunity detected",
                    metadata={
                        "market_id": market_id,
                        "opportunity_type": opportunity_type,
                        "confidence": confidence,
                        "expected_edge": expected_edge,
                    },
                )

                self._stats["opportunity_alerts"] += 1
                self._stats["alerts_generated"] += 1

                logger.info(
                    "opportunity_alert_generated",
                    market_id=market_id,
                    opportunity_type=opportunity_type,
                    confidence=confidence,
                )

        except Exception as e:
            logger.error("opportunity_alert_failed", error=str(e), exc_info=True)

    async def _handle_quality_change_event(self, event) -> None:
        """Handle market quality changed event.

        Args:
            event: Event data.
        """
        try:
            market_id = event.data.get("market_id")
            old_score = event.data.get("old_quality_score", 0.0)
            new_score = event.data.get("new_quality_score", 0.0)

            # Alert on significant quality degradation
            if old_score > 0.7 and new_score < 0.5:
                self.alert_manager.create_alert(
                    severity=AlertSeverity.WARNING,
                    alert_type=AlertType.MARKET_QUALITY,
                    message=f"Market quality degraded significantly",
                    metadata={
                        "market_id": market_id,
                        "old_score": old_score,
                        "new_score": new_score,
                        "change": new_score - old_score,
                    },
                )

                self._stats["quality_change_alerts"] += 1
                self._stats["alerts_generated"] += 1

        except Exception as e:
            logger.error("quality_change_alert_failed", error=str(e), exc_info=True)

    async def _handle_anomaly_event(self, event) -> None:
        """Handle anomaly detected event.

        Args:
            event: Event data.
        """
        try:
            market_id = event.data.get("market_id")
            anomaly_type = event.data.get("anomaly_type")
            severity = event.data.get("severity", "medium")

            alert_severity = {
                "high": AlertSeverity.HIGH,
                "medium": AlertSeverity.MEDIUM,
                "low": AlertSeverity.LOW,
            }.get(severity, AlertSeverity.MEDIUM)

            self.alert_manager.create_alert(
                severity=alert_severity,
                alert_type=AlertType.ANOMALY,
                message=f"Market anomaly detected: {anomaly_type}",
                metadata={
                    "market_id": market_id,
                    "anomaly_type": anomaly_type,
                },
            )

            self._stats["anomaly_alerts"] += 1
            self._stats["alerts_generated"] += 1

        except Exception as e:
            logger.error("anomaly_alert_failed", error=str(e), exc_info=True)

    def generate_opportunity_alert(
        self, opportunity: TradingOpportunity
    ) -> None:
        """Generate alert for a trading opportunity.

        Args:
            opportunity: Trading opportunity.
        """
        try:
            if opportunity.confidence > 0.7:
                self.alert_manager.create_alert(
                    severity=AlertSeverity.HIGH if opportunity.confidence > 0.85 else AlertSeverity.MEDIUM,
                    alert_type=AlertType.OPPORTUNITY,
                    message=f"{opportunity.type.value.title()} opportunity: {opportunity.market_id}",
                    metadata={
                        "market_id": opportunity.market_id,
                        "outcome_id": opportunity.outcome_id,
                        "opportunity_type": opportunity.type.value,
                        "confidence": opportunity.confidence,
                        "expected_edge": opportunity.expected_edge,
                        "recommended_side": opportunity.recommended_side,
                    },
                )

                self._stats["opportunity_alerts"] += 1
                self._stats["alerts_generated"] += 1

        except Exception as e:
            logger.error("opportunity_alert_generation_failed", error=str(e), exc_info=True)

    def get_stats(self) -> dict:
        """Get alert engine statistics.

        Returns:
            Dictionary with statistics.
        """
        return self._stats.copy()
