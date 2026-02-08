"""
Audit trail logging for compliance and debugging.

Logs all trading decisions, safety events, and system events with full context
for compliance audits and debugging.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class AuditLogger:
    """Structured audit trail logging.

    Provides comprehensive logging of all trading decisions, safety events,
    and system events for compliance and debugging.

    Example:
        audit = AuditLogger()

        # Log signal generation
        audit.log_signal_generated(
            signal_id="signal_123",
            market_id="0x123...",
            strategy="momentum",
            direction="BUY",
            strength=0.7,
            confidence=0.8,
        )

        # Log trade decision
        audit.log_trade_decision(
            signal_id="signal_123",
            decision="execute",
            reason="All safety checks passed",
            safety_checks={"kill_switch": True, "position_limits": True, ...},
            compliance_checks={"resolution_status": True, "liquidity": True, ...},
        )
    """

    def __init__(self):
        """Initialize audit logger."""
        pass

    # ========================================================================
    # Signal Generation Audit
    # ========================================================================

    def log_signal_generated(
        self,
        signal_id: str,
        market_id: str,
        outcome_id: str,
        strategy: str,
        direction: str,
        strength: float,
        confidence: float,
        timestamp: Optional[datetime] = None,
        **kwargs: Any,
    ) -> None:
        """Log signal generation.

        Args:
            signal_id: Unique signal identifier.
            market_id: Market ID.
            outcome_id: Outcome ID.
            strategy: Strategy name that generated signal.
            direction: Signal direction (BUY/SELL/NEUTRAL).
            strength: Signal strength [0, 1].
            confidence: Signal confidence [0, 1].
            timestamp: Signal timestamp (defaults to now).
            **kwargs: Additional context.
        """
        if timestamp is None:
            timestamp = datetime.now(timezone.utc)

        logger.info(
            "signal_generated",
            signal_id=signal_id,
            market_id=market_id,
            outcome_id=outcome_id,
            strategy=strategy,
            direction=direction,
            strength=strength,
            confidence=confidence,
            timestamp=timestamp.isoformat(),
            **kwargs,
        )

    # ========================================================================
    # Trade Decision Audit
    # ========================================================================

    def log_trade_decision(
        self,
        signal_id: str,
        market_id: str,
        decision: str,  # "execute" | "reject"
        reason: str,
        safety_checks: dict[str, bool],
        compliance_checks: dict[str, bool],
        **kwargs: Any,
    ) -> None:
        """Log trade decision with full context.

        Args:
            signal_id: Signal ID that triggered decision.
            market_id: Market ID.
            decision: "execute" or "reject".
            reason: Human-readable reason for decision.
            safety_checks: Dict of safety check results (check_name -> passed).
            compliance_checks: Dict of compliance check results (check_name -> passed).
            **kwargs: Additional context.
        """
        logger.info(
            "trade_decision",
            signal_id=signal_id,
            market_id=market_id,
            decision=decision,
            reason=reason,
            safety_checks=safety_checks,
            compliance_checks=compliance_checks,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    # ========================================================================
    # Order Execution Audit
    # ========================================================================

    def log_order_submitted(
        self,
        order_id: str,
        market_id: str,
        outcome_id: str,
        side: str,  # "BUY" | "SELL"
        quantity: float,
        price: float,
        position_size: float,
        kelly_fraction: Optional[float] = None,
        **kwargs: Any,
    ) -> None:
        """Log order submission.

        Args:
            order_id: Order ID.
            market_id: Market ID.
            outcome_id: Outcome ID.
            side: "BUY" or "SELL".
            quantity: Order quantity (shares).
            price: Order price.
            position_size: Position size (USD).
            kelly_fraction: Kelly fraction used for sizing.
            **kwargs: Additional context.
        """
        logger.info(
            "order_submitted",
            order_id=order_id,
            market_id=market_id,
            outcome_id=outcome_id,
            side=side,
            quantity=quantity,
            price=price,
            position_size=position_size,
            kelly_fraction=kelly_fraction,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    def log_order_filled(
        self,
        order_id: str,
        market_id: str,
        fill_price: float,
        fill_quantity: float,
        fill_timestamp: datetime,
        **kwargs: Any,
    ) -> None:
        """Log order fill.

        Args:
            order_id: Order ID.
            market_id: Market ID.
            fill_price: Actual fill price.
            fill_quantity: Actual fill quantity.
            fill_timestamp: Fill timestamp.
            **kwargs: Additional context.
        """
        logger.info(
            "order_filled",
            order_id=order_id,
            market_id=market_id,
            fill_price=fill_price,
            fill_quantity=fill_quantity,
            fill_timestamp=fill_timestamp.isoformat(),
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    def log_order_failed(
        self,
        order_id: str,
        market_id: str,
        error: str,
        **kwargs: Any,
    ) -> None:
        """Log order failure.

        Args:
            order_id: Order ID.
            market_id: Market ID.
            error: Error message.
            **kwargs: Additional context.
        """
        logger.error(
            "order_failed",
            order_id=order_id,
            market_id=market_id,
            error=error,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    # ========================================================================
    # Safety Event Audit
    # ========================================================================

    def log_safety_violation(
        self,
        violation_type: str,  # "position_limit" | "rate_limit" | "drawdown" | etc.
        details: dict[str, Any],
        **kwargs: Any,
    ) -> None:
        """Log safety control violation.

        Args:
            violation_type: Type of violation.
            details: Violation details.
            **kwargs: Additional context.
        """
        logger.warning(
            "safety_violation",
            violation_type=violation_type,
            details=details,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    def log_kill_switch_activation(
        self,
        reason: str,
        triggered_by: str,  # "manual" | "automated" | username
        **kwargs: Any,
    ) -> None:
        """Log kill switch activation (CRITICAL).

        Args:
            reason: Reason for activation.
            triggered_by: Who/what triggered it.
            **kwargs: Additional context.
        """
        logger.critical(
            "kill_switch_activated",
            reason=reason,
            triggered_by=triggered_by,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    def log_kill_switch_deactivation(
        self,
        authorized_by: str,
        previous_reason: str,
        **kwargs: Any,
    ) -> None:
        """Log kill switch deactivation.

        Args:
            authorized_by: Who authorized deactivation.
            previous_reason: Previous activation reason.
            **kwargs: Additional context.
        """
        logger.warning(
            "kill_switch_deactivated",
            authorized_by=authorized_by,
            previous_reason=previous_reason,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    def log_circuit_breaker_tripped(
        self,
        reason: str,
        drawdown_metrics: dict[str, Any],
        **kwargs: Any,
    ) -> None:
        """Log circuit breaker trip.

        Args:
            reason: Reason for trip (which drawdown limit exceeded).
            drawdown_metrics: Current drawdown metrics.
            **kwargs: Additional context.
        """
        logger.critical(
            "circuit_breaker_tripped",
            reason=reason,
            drawdown_metrics=drawdown_metrics,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    def log_circuit_breaker_reset(
        self,
        authorized_by: str,
        previous_reason: str,
        **kwargs: Any,
    ) -> None:
        """Log circuit breaker manual reset.

        Args:
            authorized_by: Who authorized reset.
            previous_reason: Previous trip reason.
            **kwargs: Additional context.
        """
        logger.warning(
            "circuit_breaker_reset",
            authorized_by=authorized_by,
            previous_reason=previous_reason,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    # ========================================================================
    # Compliance Audit
    # ========================================================================

    def log_compliance_violation(
        self,
        market_id: str,
        violation_type: str,  # "resolution_status" | "liquidity" | "time_to_close" | etc.
        details: dict[str, Any],
        **kwargs: Any,
    ) -> None:
        """Log compliance check violation.

        Args:
            market_id: Market ID.
            violation_type: Type of violation.
            details: Violation details.
            **kwargs: Additional context.
        """
        logger.warning(
            "compliance_violation",
            market_id=market_id,
            violation_type=violation_type,
            details=details,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    # ========================================================================
    # System Event Audit
    # ========================================================================

    def log_degradation_event(
        self,
        component: str,
        event_type: str,  # "entered" | "exited"
        level: Optional[str] = None,  # "MODERATE" | "SEVERE" | etc.
        reason: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Log degradation mode event.

        Args:
            component: Component name (e.g., "polymarket_api").
            event_type: "entered" or "exited".
            level: Degradation level (for "entered" events).
            reason: Reason for degradation (for "entered" events).
            **kwargs: Additional context.
        """
        logger.warning(
            f"degradation_{event_type}",
            component=component,
            level=level,
            reason=reason,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    def log_api_failure(
        self,
        api_name: str,
        endpoint: str,
        error: str,
        fallback_used: bool = False,
        **kwargs: Any,
    ) -> None:
        """Log API failure.

        Args:
            api_name: API name (e.g., "polymarket_gamma").
            endpoint: API endpoint.
            error: Error message.
            fallback_used: Whether fallback was used.
            **kwargs: Additional context.
        """
        logger.error(
            "api_failure",
            api_name=api_name,
            endpoint=endpoint,
            error=error,
            fallback_used=fallback_used,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    def log_validation_failure(
        self,
        validation_type: str,  # "price" | "timestamp" | "market_data" | etc.
        field_name: str,
        invalid_value: Any,
        error: str,
        **kwargs: Any,
    ) -> None:
        """Log data validation failure.

        Args:
            validation_type: Type of validation that failed.
            field_name: Field name that failed validation.
            invalid_value: Invalid value (converted to string).
            error: Error message.
            **kwargs: Additional context.
        """
        logger.warning(
            "validation_failure",
            validation_type=validation_type,
            field_name=field_name,
            invalid_value=str(invalid_value),
            error=error,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    # ========================================================================
    # Configuration Audit
    # ========================================================================

    def log_configuration_change(
        self,
        config_key: str,
        old_value: Any,
        new_value: Any,
        changed_by: str,
        **kwargs: Any,
    ) -> None:
        """Log configuration change.

        Args:
            config_key: Configuration key that changed.
            old_value: Old value.
            new_value: New value.
            changed_by: Who made the change.
            **kwargs: Additional context.
        """
        logger.info(
            "configuration_change",
            config_key=config_key,
            old_value=str(old_value),
            new_value=str(new_value),
            changed_by=changed_by,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )

    def log_manual_intervention(
        self,
        intervention_type: str,  # "kill_switch" | "circuit_breaker_reset" | etc.
        authorized_by: str,
        reason: str,
        **kwargs: Any,
    ) -> None:
        """Log manual operator intervention.

        Args:
            intervention_type: Type of intervention.
            authorized_by: Who authorized it.
            reason: Reason for intervention.
            **kwargs: Additional context.
        """
        logger.warning(
            "manual_intervention",
            intervention_type=intervention_type,
            authorized_by=authorized_by,
            reason=reason,
            timestamp=datetime.now(timezone.utc).isoformat(),
            **kwargs,
        )


# ============================================================================
# Global Instance
# ============================================================================

_audit_logger: Optional[AuditLogger] = None


def get_audit_logger() -> AuditLogger:
    """Get global audit logger instance.

    Returns:
        AuditLogger singleton.
    """
    global _audit_logger
    if _audit_logger is None:
        _audit_logger = AuditLogger()
    return _audit_logger
