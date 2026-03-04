"""
Unified Risk Validator.

Consolidates all risk validation into a single entry point, combining:
- PolymarketRiskManager: Market-specific checks (time decay, liquidity, position limits)
- RiskEnforcer: Policy-based checks (portfolio exposure, dynamic limits)

This eliminates redundant validation calls and provides a clear validation chain:
    Signal → Position Sizing → Unified Risk Validation → Order Creation → Execution

Usage:
    validator = UnifiedRiskValidator(risk_manager, risk_enforcer)
    result = validator.validate_order(order, market, account_equity)
    if result.approved:
        # Proceed with order
    else:
        logger.warning("Order rejected", reason=result.reason)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from polytrader.core.exceptions import RiskLimitExceededError
from polytrader.core.logging import get_logger
from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market
from polytrader.data.storage import Database, get_database

if TYPE_CHECKING:
    from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
    from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer

logger = get_logger(__name__)


@dataclass
class UnifiedValidationResult:
    """Result of unified risk validation."""

    approved: bool
    """Whether order is approved for execution."""

    reason: str = ""
    """Main reason for approval/rejection."""

    severity: str = "info"
    """Severity level: 'critical', 'warning', or 'info'."""

    warnings: list[str] = field(default_factory=list)
    """List of non-blocking warnings."""

    critical_violations: list[str] = field(default_factory=list)
    """List of critical violations that blocked the order."""

    adjusted_quantity: Optional[Decimal] = None
    """Adjusted quantity if order was modified (e.g., for drawdown protection)."""

    validation_details: dict = field(default_factory=dict)
    """Detailed validation results by category."""

    def __post_init__(self):
        """Ensure lists are initialized."""
        if self.warnings is None:
            self.warnings = []
        if self.critical_violations is None:
            self.critical_violations = []


class UnifiedRiskValidator:
    """Unified risk validation service.

    Consolidates all risk checks into a single entry point with clear priorities:
    1. Critical checks (block order): Position size, exposure, equity, drawdown
    2. Market checks: Time decay, liquidity
    3. Advisory checks (warnings): Category exposure, liquidity utilization

    This replaces direct calls to both RiskManager.validate_order() and
    RiskEnforcer.validate_order(), providing a single source of truth.
    """

    def __init__(
        self,
        risk_manager: Optional["PolymarketRiskManager"] = None,
        risk_enforcer: Optional["RiskEnforcer"] = None,
        database: Optional[Database] = None,
    ):
        """Initialize unified risk validator.

        Args:
            risk_manager: Polymarket risk manager for market-specific checks.
                Creates default if None.
            risk_enforcer: Risk enforcer for policy-based checks.
                Creates default if None.
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()
        
        # Lazy initialization to avoid circular imports
        self._risk_manager = risk_manager
        self._risk_enforcer = risk_enforcer

    @property
    def risk_manager(self) -> "PolymarketRiskManager":
        """Get or create risk manager."""
        if self._risk_manager is None:
            from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
            self._risk_manager = PolymarketRiskManager(database=self.database)
        return self._risk_manager

    @property
    def risk_enforcer(self) -> "RiskEnforcer":
        """Get or create risk enforcer."""
        if self._risk_enforcer is None:
            from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer
            self._risk_enforcer = RiskEnforcer(
                database=self.database,
                risk_manager=self.risk_manager,
            )
        return self._risk_enforcer

    def validate_order(
        self,
        order: Order,
        market: Market,
        current_equity: Optional[Decimal] = None,
        account_id: str = "default",
        skip_time_decay: bool = False,
        skip_liquidity: bool = False,
    ) -> UnifiedValidationResult:
        """Validate order against all risk rules.

        This is the single entry point for all risk validation. It combines:
        - Policy-based checks from RiskEnforcer (position size, exposure, drawdown)
        - Market-specific checks from RiskManager (time decay, liquidity)

        Args:
            order: Order to validate.
            market: Market being traded.
            current_equity: Current account equity (for drawdown check).
            account_id: Account identifier.
            skip_time_decay: Skip time decay check (for testing).
            skip_liquidity: Skip liquidity check (for testing).

        Returns:
            UnifiedValidationResult with comprehensive validation status.
        """
        critical_violations: list[str] = []
        warnings: list[str] = []
        validation_details: dict = {}
        adjusted_quantity = None

        # 1. Policy-based checks via RiskEnforcer
        try:
            enforcer_result = self.risk_enforcer.validate_order(
                order=order,
                market=market,
                current_equity=current_equity,
                account_id=account_id,
            )
            
            validation_details["policy_check"] = {
                "approved": enforcer_result.approved,
                "severity": enforcer_result.severity,
            }

            if not enforcer_result.approved:
                critical_violations.append(enforcer_result.reason)

            if enforcer_result.warnings:
                warnings.extend(enforcer_result.warnings)

            if enforcer_result.adjusted_quantity is not None:
                adjusted_quantity = enforcer_result.adjusted_quantity

        except Exception as e:
            logger.error("risk_enforcer_validation_failed", error=str(e))
            critical_violations.append(f"Policy validation failed: {str(e)}")
            validation_details["policy_check"] = {"error": str(e)}

        # 2. Market-specific checks via RiskManager
        # Only run if we haven't already failed critical checks
        # (optimization: skip expensive DB queries if order is already rejected)
        
        if not critical_violations:
            # Time decay check
            if not skip_time_decay:
                try:
                    self.risk_manager.check_time_decay_risk(market)
                    validation_details["time_decay"] = {"passed": True}
                except RiskLimitExceededError as e:
                    warnings.append(str(e))
                    validation_details["time_decay"] = {"warning": str(e)}
                except Exception as e:
                    logger.warning("time_decay_check_failed", error=str(e))
                    validation_details["time_decay"] = {"error": str(e)}

            # Liquidity check
            if not skip_liquidity:
                try:
                    self.risk_manager.check_liquidity_risk(market, order.quantity, entry_price=order.price)
                    validation_details["liquidity"] = {"passed": True}
                except RiskLimitExceededError as e:
                    # Liquidity issues are critical - can't execute order
                    critical_violations.append(str(e))
                    validation_details["liquidity"] = {"violation": str(e)}
                except Exception as e:
                    logger.warning("liquidity_check_failed", error=str(e))
                    validation_details["liquidity"] = {"error": str(e)}

        # Build result
        approved = len(critical_violations) == 0
        severity = "info"
        if critical_violations:
            severity = "critical"
        elif warnings:
            severity = "warning"

        reason = ""
        if critical_violations:
            reason = "; ".join(critical_violations)
        elif warnings:
            reason = f"Approved with warnings: {'; '.join(warnings)}"
        else:
            reason = "Order passes all risk checks"

        result = UnifiedValidationResult(
            approved=approved,
            reason=reason,
            severity=severity,
            warnings=warnings,
            critical_violations=critical_violations,
            adjusted_quantity=adjusted_quantity,
            validation_details=validation_details,
        )

        # Log result
        log_level = "info" if approved else "warning"
        log_method = getattr(logger, log_level)
        log_method(
            "unified_risk_validation_complete",
            order_id=order.id,
            market_id=market.id,
            approved=approved,
            severity=severity,
            critical_count=len(critical_violations),
            warning_count=len(warnings),
        )

        return result

    def validate_order_or_raise(
        self,
        order: Order,
        market: Market,
        current_equity: Optional[Decimal] = None,
        account_id: str = "default",
    ) -> bool:
        """Validate order and raise exception if rejected.

        This is a convenience method for code that expects exceptions
        (backward compatibility with PolymarketRiskManager.validate_order).

        Args:
            order: Order to validate.
            market: Market being traded.
            current_equity: Current account equity.
            account_id: Account identifier.

        Returns:
            True if order is approved.

        Raises:
            RiskLimitExceededError: If order fails risk checks.
        """
        result = self.validate_order(
            order=order,
            market=market,
            current_equity=current_equity,
            account_id=account_id,
        )

        if not result.approved:
            raise RiskLimitExceededError(result.reason)

        # Apply adjusted quantity if any
        if result.adjusted_quantity is not None:
            order.quantity = result.adjusted_quantity
            logger.info(
                "order_quantity_adjusted_by_risk",
                order_id=order.id,
                new_quantity=str(result.adjusted_quantity),
            )

        return True


# Global instance (lazy-loaded)
_unified_validator: Optional[UnifiedRiskValidator] = None


def get_unified_risk_validator() -> UnifiedRiskValidator:
    """Get or create the global unified risk validator.

    Returns:
        UnifiedRiskValidator instance.
    """
    global _unified_validator
    if _unified_validator is None:
        _unified_validator = UnifiedRiskValidator()
    return _unified_validator
