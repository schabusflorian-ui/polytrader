"""
Risk Limit Definitions.

Defines different types of risk limits and their enforcement behavior.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Callable, Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class LimitSeverity(str, Enum):
    """Severity level for limit violations."""

    CRITICAL = "critical"
    """Critical - blocks action, hard enforcement."""

    WARNING = "warning"
    """Warning - advisory, logs warning."""

    INFO = "info"
    """Info - informational only."""


@dataclass
class RiskLimit:
    """Risk limit definition.

    Defines a single risk limit with its enforcement behavior.
    """

    name: str
    """Limit name/identifier."""

    limit_type: str
    """Limit type: 'hard', 'soft', or 'dynamic'."""

    severity: LimitSeverity
    """Violation severity level."""

    value: Decimal | float
    """Limit value."""

    description: str = ""
    """Limit description."""

    dynamic_adjuster: Optional[Callable[[], Decimal | float]] = None
    """Optional function to dynamically adjust limit value."""

    def get_current_value(self) -> Decimal | float:
        """Get current limit value (may be dynamic).

        Returns:
            Current limit value.
        """
        if self.limit_type == "dynamic" and self.dynamic_adjuster:
            return self.dynamic_adjuster()
        return self.value

    def check(self, actual_value: Decimal | float) -> tuple[bool, Optional[str]]:
        """Check if value exceeds limit.

        Args:
            actual_value: Value to check.

        Returns:
            Tuple of (within_limit, violation_message).
        """
        current_limit = self.get_current_value()

        if isinstance(actual_value, Decimal) and isinstance(current_limit, float):
            current_limit = Decimal(str(current_limit))
        elif isinstance(actual_value, float) and isinstance(current_limit, Decimal):
            actual_value = float(actual_value)

        if actual_value > current_limit:
            message = (
                f"{self.name}: {actual_value} exceeds limit {current_limit}"
                + (f" ({self.description})" if self.description else "")
            )
            return False, message

        return True, None


class RiskLimitSet:
    """Collection of risk limits for a policy or strategy."""

    def __init__(self):
        """Initialize limit set."""
        self._limits: dict[str, RiskLimit] = {}

    def add_limit(self, limit: RiskLimit) -> None:
        """Add risk limit.

        Args:
            limit: RiskLimit instance.
        """
        self._limits[limit.name] = limit

    def get_limit(self, name: str) -> Optional[RiskLimit]:
        """Get risk limit by name.

        Args:
            name: Limit name.

        Returns:
            RiskLimit instance or None if not found.
        """
        return self._limits.get(name)

    def check_all(self, values: dict[str, Decimal | float]) -> dict[str, tuple[bool, Optional[str]]]:
        """Check all limits against provided values.

        Args:
            values: Dictionary mapping limit names to values.

        Returns:
            Dictionary mapping limit names to (within_limit, violation_message) tuples.
        """
        results = {}

        for name, limit in self._limits.items():
            if name in values:
                results[name] = limit.check(values[name])
            else:
                # Limit not checked (not provided)
                results[name] = (True, None)

        return results

    def get_critical_limits(self) -> list[RiskLimit]:
        """Get all critical limits.

        Returns:
            List of critical RiskLimit instances.
        """
        return [limit for limit in self._limits.values() if limit.severity == LimitSeverity.CRITICAL]

    def get_warning_limits(self) -> list[RiskLimit]:
        """Get all warning limits.

        Returns:
            List of warning RiskLimit instances.
        """
        return [limit for limit in self._limits.values() if limit.severity == LimitSeverity.WARNING]


def create_default_limit_set(policy) -> RiskLimitSet:
    """Create default limit set from policy.

    Args:
        policy: RiskPolicy instance.

    Returns:
        RiskLimitSet with default limits.
    """
    limit_set = RiskLimitSet()

    # Critical limits (hard enforcement)
    limit_set.add_limit(
        RiskLimit(
            name="max_position_size",
            limit_type="hard",
            severity=LimitSeverity.CRITICAL,
            value=policy.max_position_size,
            description="Maximum position size per market",
        )
    )

    limit_set.add_limit(
        RiskLimit(
            name="max_portfolio_exposure",
            limit_type="hard",
            severity=LimitSeverity.CRITICAL,
            value=policy.max_portfolio_exposure,
            description="Maximum total portfolio exposure",
        )
    )

    limit_set.add_limit(
        RiskLimit(
            name="max_drawdown",
            limit_type="hard",
            severity=LimitSeverity.CRITICAL,
            value=policy.max_drawdown_threshold,
            description="Maximum drawdown threshold",
        )
    )

    limit_set.add_limit(
        RiskLimit(
            name="min_account_equity",
            limit_type="hard",
            severity=LimitSeverity.CRITICAL,
            value=policy.min_account_equity,
            description="Minimum account equity",
        )
    )

    # Warning limits (advisory)
    limit_set.add_limit(
        RiskLimit(
            name="max_category_exposure",
            limit_type="soft",
            severity=LimitSeverity.WARNING,
            value=policy.max_category_exposure,
            description="Maximum exposure per category",
        )
    )

    limit_set.add_limit(
        RiskLimit(
            name="max_liquidity_utilization",
            limit_type="soft",
            severity=LimitSeverity.WARNING,
            value=policy.max_liquidity_utilization,
            description="Maximum position size as fraction of liquidity",
        )
    )

    return limit_set
