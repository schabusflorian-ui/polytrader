"""
Risk Event System.

Handles risk-related events (violations, breaches, warnings, etc.).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class RiskEventType(str, Enum):
    """Risk event type."""

    LIMIT_VIOLATION = "limit_violation"
    """Critical limit exceeded."""

    DRAWDOWN_BREACH = "drawdown_breach"
    """Drawdown threshold breached."""

    EXPOSURE_WARNING = "exposure_warning"
    """Exposure approaching limit."""

    COMPLIANCE_FAILURE = "compliance_failure"
    """Policy violation detected."""

    POLICY_UPDATE = "policy_update"
    """Risk policy changed."""


@dataclass
class RiskEvent:
    """Risk event."""

    event_type: RiskEventType
    """Event type."""

    timestamp: datetime
    """Event timestamp."""

    severity: str
    """Severity: 'critical', 'warning', 'info'."""

    message: str
    """Event message."""

    account_id: str = "default"
    """Account identifier."""

    position_id: Optional[str] = None
    """Position ID if event relates to a position."""

    market_id: Optional[str] = None
    """Market ID if event relates to a market."""

    limit_exceeded: Optional[str] = None
    """Name of limit that was exceeded."""

    actual_value: Optional[Decimal | float] = None
    """Actual value that triggered event."""

    limit_value: Optional[Decimal | float] = None
    """Limit value."""

    metadata: Optional[dict] = None
    """Additional event metadata."""

    def __post_init__(self):
        """Initialize metadata if None."""
        if self.metadata is None:
            self.metadata = {}


class RiskEventHandler:
    """Handles risk events.

    Processes risk events and can trigger actions (alerts, logging, etc.).
    """

    def __init__(self):
        """Initialize event handler."""
        self._listeners: list[callable] = []

    def register_listener(self, callback: callable) -> None:
        """Register event listener.

        Args:
            callback: Callback function that receives RiskEvent.
        """
        self._listeners.append(callback)

    def emit(self, event: RiskEvent) -> None:
        """Emit risk event.

        Args:
            event: RiskEvent instance.
        """
        # Log event
        log_level = "critical" if event.severity == "critical" else "warning" if event.severity == "warning" else "info"
        getattr(logger, log_level)(
            "risk_event",
            event_type=event.event_type.value,
            severity=event.severity,
            message=event.message,
            account_id=event.account_id,
            position_id=event.position_id,
            market_id=event.market_id,
            limit_exceeded=event.limit_exceeded,
            actual_value=str(event.actual_value) if event.actual_value else None,
            limit_value=str(event.limit_value) if event.limit_value else None,
        )

        # Notify listeners
        for listener in self._listeners:
            try:
                listener(event)
            except Exception as e:
                logger.error("risk_event_listener_error", error=str(e), listener=str(listener))

    def emit_limit_violation(
        self,
        limit_name: str,
        actual_value: Decimal | float,
        limit_value: Decimal | float,
        account_id: str = "default",
        position_id: Optional[str] = None,
        market_id: Optional[str] = None,
        severity: str = "critical",
    ) -> None:
        """Emit limit violation event.

        Args:
            limit_name: Name of limit that was violated.
            actual_value: Actual value.
            limit_value: Limit value.
            account_id: Account identifier.
            position_id: Position ID (optional).
            market_id: Market ID (optional).
            severity: Event severity.
        """
        event = RiskEvent(
            event_type=RiskEventType.LIMIT_VIOLATION,
            timestamp=datetime.now(timezone.utc),
            severity=severity,
            message=f"{limit_name} limit violated: {actual_value} > {limit_value}",
            account_id=account_id,
            position_id=position_id,
            market_id=market_id,
            limit_exceeded=limit_name,
            actual_value=actual_value,
            limit_value=limit_value,
        )
        self.emit(event)

    def emit_drawdown_breach(
        self,
        current_drawdown: float,
        threshold: float,
        account_id: str = "default",
    ) -> None:
        """Emit drawdown breach event.

        Args:
            current_drawdown: Current drawdown.
            threshold: Drawdown threshold.
            account_id: Account identifier.
        """
        event = RiskEvent(
            event_type=RiskEventType.DRAWDOWN_BREACH,
            timestamp=datetime.now(timezone.utc),
            severity="critical",
            message=f"Drawdown threshold breached: {current_drawdown:.2%} > {threshold:.2%}",
            account_id=account_id,
            actual_value=current_drawdown,
            limit_value=threshold,
        )
        self.emit(event)

    def emit_exposure_warning(
        self,
        exposure_type: str,
        current_exposure: Decimal,
        limit: Decimal,
        utilization: float,
        account_id: str = "default",
    ) -> None:
        """Emit exposure warning event.

        Args:
            exposure_type: Type of exposure (e.g., 'portfolio', 'category').
            current_exposure: Current exposure.
            limit: Exposure limit.
            utilization: Utilization percentage.
            account_id: Account identifier.
        """
        event = RiskEvent(
            event_type=RiskEventType.EXPOSURE_WARNING,
            timestamp=datetime.now(timezone.utc),
            severity="warning",
            message=f"{exposure_type} exposure at {utilization:.1%} of limit",
            account_id=account_id,
            actual_value=current_exposure,
            limit_value=limit,
            metadata={"exposure_type": exposure_type, "utilization": utilization},
        )
        self.emit(event)

    def emit_compliance_failure(
        self,
        description: str,
        account_id: str = "default",
        position_id: Optional[str] = None,
        market_id: Optional[str] = None,
    ) -> None:
        """Emit compliance failure event.

        Args:
            description: Failure description.
            account_id: Account identifier.
            position_id: Position ID (optional).
            market_id: Market ID (optional).
        """
        event = RiskEvent(
            event_type=RiskEventType.COMPLIANCE_FAILURE,
            timestamp=datetime.now(timezone.utc),
            severity="warning",
            message=description,
            account_id=account_id,
            position_id=position_id,
            market_id=market_id,
        )
        self.emit(event)

    def emit_policy_update(
        self,
        policy_id: str,
        version: int,
        account_id: str = "default",
    ) -> None:
        """Emit policy update event.

        Args:
            policy_id: Policy ID.
            version: Policy version.
            account_id: Account identifier.
        """
        event = RiskEvent(
            event_type=RiskEventType.POLICY_UPDATE,
            timestamp=datetime.now(timezone.utc),
            severity="info",
            message=f"Risk policy updated: {policy_id} v{version}",
            account_id=account_id,
            metadata={"policy_id": policy_id, "version": version},
        )
        self.emit(event)


# Global event handler instance
_global_event_handler: Optional[RiskEventHandler] = None


def get_risk_event_handler() -> RiskEventHandler:
    """Get global risk event handler.

    Returns:
        Global RiskEventHandler instance.
    """
    global _global_event_handler
    if _global_event_handler is None:
        _global_event_handler = RiskEventHandler()
    return _global_event_handler
