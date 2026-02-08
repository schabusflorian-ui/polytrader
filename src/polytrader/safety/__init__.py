"""
Safety controls and compliance checks for live trading.

This module provides critical safety mechanisms to prevent catastrophic losses:
- Kill switch: Emergency stop for all trading
- Position limits: Prevent overexposure
- Circuit breaker: Halt trading on excessive drawdown
- Order rate limiting: Prevent runaway orders
- Compliance checks: Validate market eligibility
- Audit logging: Comprehensive audit trail for compliance

Example:
    from polytrader.safety import get_safety_controls, get_compliance_checker, get_audit_logger

    safety = get_safety_controls()
    compliance = get_compliance_checker()
    audit = get_audit_logger()

    # Check compliance
    allowed, reason = compliance.check_market_eligibility(market, outcome_id)
    if not allowed:
        audit.log_compliance_violation(market["id"], "eligibility", {"reason": reason})
        return

    # Check safety
    allowed, reason = safety.check_pre_trade_safety(
        signal_market_id=signal.market_id,
        signal_outcome_id=signal.outcome_id,
        proposed_position_size=50.0,
        current_positions=positions,
        portfolio_value=portfolio_value,
    )

    if not allowed:
        audit.log_trade_decision(signal.id, signal.market_id, "reject", reason, {}, {})
        return

    # Place order...
    audit.log_order_submitted(order.id, order.market_id, ...)
"""

from polytrader.safety.audit_logger import AuditLogger, get_audit_logger
from polytrader.safety.compliance_checks import (
    ComplianceChecker,
    get_compliance_checker,
)
from polytrader.safety.config import SafetyConfig
from polytrader.safety.safety_controls import SafetyControls, get_safety_controls

__all__ = [
    "SafetyConfig",
    "SafetyControls",
    "get_safety_controls",
    "ComplianceChecker",
    "get_compliance_checker",
    "AuditLogger",
    "get_audit_logger",
]
