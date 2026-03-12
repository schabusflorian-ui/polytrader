"""
Risk Policy Management System.

Defines and manages risk policies for the trading system.
Policies specify limits, thresholds, and rules that govern risk-taking behavior.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class LimitType(str, Enum):
    """Type of risk limit."""

    HARD = "hard"
    """Hard limit - cannot be exceeded, blocks action."""

    SOFT = "soft"
    """Soft limit - advisory, logs warning."""

    DYNAMIC = "dynamic"
    """Dynamic limit - adjusts based on market conditions."""


@dataclass
class RiskPolicy:
    """Risk policy definition.

    Defines comprehensive risk limits and thresholds for the trading system.
    All limits are configurable and can be adjusted based on market conditions.
    """

    # Portfolio Limits
    max_portfolio_exposure: Decimal
    """Maximum total portfolio exposure (sum of all position values)."""

    max_drawdown_threshold: float
    """Maximum drawdown threshold (e.g., 0.20 = 20%)."""

    max_leverage: float
    """Maximum leverage (1.0 = no leverage)."""

    # Position Limits
    max_position_size: Decimal
    """Maximum position size per market."""

    max_position_per_market: Decimal
    """Maximum position size per individual market."""

    risk_per_trade: float
    """Risk per trade as fraction (e.g., 0.02 = 2%)."""

    # Category Limits
    max_category_exposure: Decimal
    """Maximum exposure per market category."""

    category_limits: dict[str, Decimal] = field(default_factory=dict)
    """Per-category exposure limits (overrides max_category_exposure)."""

    # Time Limits
    min_time_to_resolution: timedelta = field(default_factory=lambda: timedelta(hours=1))
    """Minimum time to resolution before allowing trade."""

    max_time_decay_risk: float = 0.5
    """Maximum acceptable time decay risk (0.0 to 1.0)."""

    # Liquidity Limits
    min_liquidity_requirement: Decimal = field(default_factory=lambda: Decimal("1000"))
    """Minimum market liquidity required."""

    max_liquidity_utilization: float = 0.1
    """Maximum position size as fraction of liquidity (0.1 = 10%)."""

    # Correlation Limits
    max_correlation_exposure: float = 0.5
    """Maximum exposure to correlated positions (0.0 to 1.0)."""

    correlation_threshold: float = 0.7
    """Correlation threshold for considering positions correlated."""

    # Account Limits
    min_account_equity: Decimal = field(default_factory=lambda: Decimal("1000"))
    """Minimum account equity (hard stop if below)."""

    # Policy Metadata
    policy_id: str = "default"
    """Policy identifier."""

    version: int = 1
    """Policy version number."""

    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """Policy creation timestamp."""

    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """Policy last update timestamp."""

    enabled: bool = True
    """Whether policy is enabled."""

    def validate(self) -> list[str]:
        """Validate policy configuration.

        Returns:
            List of validation errors (empty if valid).
        """
        errors = []

        if self.max_portfolio_exposure <= 0:
            errors.append("max_portfolio_exposure must be > 0")

        if not (0.0 <= self.max_drawdown_threshold <= 1.0):
            errors.append("max_drawdown_threshold must be between 0.0 and 1.0")

        if self.max_leverage < 1.0:
            errors.append("max_leverage must be >= 1.0")

        if self.max_position_size <= 0:
            errors.append("max_position_size must be > 0")

        if not (0.0 <= self.risk_per_trade <= 1.0):
            errors.append("risk_per_trade must be between 0.0 and 1.0")

        if self.max_category_exposure <= 0:
            errors.append("max_category_exposure must be > 0")

        if not (0.0 <= self.max_time_decay_risk <= 1.0):
            errors.append("max_time_decay_risk must be between 0.0 and 1.0")

        if self.min_liquidity_requirement <= 0:
            errors.append("min_liquidity_requirement must be > 0")

        if not (0.0 <= self.max_liquidity_utilization <= 1.0):
            errors.append("max_liquidity_utilization must be between 0.0 and 1.0")

        if not (0.0 <= self.max_correlation_exposure <= 1.0):
            errors.append("max_correlation_exposure must be between 0.0 and 1.0")

        if not (0.0 <= self.correlation_threshold <= 1.0):
            errors.append("correlation_threshold must be between 0.0 and 1.0")

        if self.min_account_equity <= 0:
            errors.append("min_account_equity must be > 0")

        return errors

    def get_category_limit(self, category: str) -> Decimal:
        """Get limit for a specific category.

        Args:
            category: Market category.

        Returns:
            Category limit (uses category_limits if specified, otherwise max_category_exposure).
        """
        return self.category_limits.get(category, self.max_category_exposure)

    def update(self, **kwargs) -> RiskPolicy:
        """Create updated version of policy.

        Args:
            **kwargs: Policy fields to update.

        Returns:
            New RiskPolicy instance with updated fields.
        """
        updated = RiskPolicy(**{**self.__dict__, **kwargs})
        updated.version = self.version + 1
        updated.updated_at = datetime.now(timezone.utc)
        return updated


class RiskPolicyManager:
    """Manages risk policies for the trading system.

    Provides policy creation, validation, versioning, and application.
    """

    def __init__(self, default_policy: Optional[RiskPolicy] = None):
        """Initialize policy manager.

        Args:
            default_policy: Default risk policy (creates from settings if None).
        """
        self._policies: dict[str, RiskPolicy] = {}
        self._active_policy_id: str = "default"

        if default_policy is None:
            default_policy = self._create_default_policy()

        self._policies["default"] = default_policy
        self._active_policy_id = "default"

    def _create_default_policy(self) -> RiskPolicy:
        """Create default policy from settings.

        Returns:
            Default RiskPolicy instance.
        """
        settings = get_settings()
        # max_position_size is optional (None = no absolute cap, Kelly decides).
        # For policy defaults, fall back to 25% of a $50k account = $12,500.
        max_pos = settings.max_position_size or Decimal("12500")

        return RiskPolicy(
            max_portfolio_exposure=max_pos * Decimal("10"),  # 10x max position
            max_drawdown_threshold=float(settings.max_drawdown),
            max_leverage=float(settings.max_leverage),
            max_position_size=max_pos,
            max_position_per_market=max_pos,
            risk_per_trade=float(settings.risk_per_trade),
            max_category_exposure=max_pos * Decimal("5"),  # 5x max position per category
            min_time_to_resolution=timedelta(hours=1),
            min_liquidity_requirement=Decimal("1000"),
            min_account_equity=Decimal("1000"),
        )

    def get_policy(self, policy_id: Optional[str] = None) -> RiskPolicy:
        """Get risk policy.

        Args:
            policy_id: Policy ID (uses active policy if None).

        Returns:
            RiskPolicy instance.

        Raises:
            ValueError: If policy not found.
        """
        policy_id = policy_id or self._active_policy_id

        if policy_id not in self._policies:
            raise ValueError(f"Policy not found: {policy_id}")

        return self._policies[policy_id]

    def set_policy(self, policy: RiskPolicy) -> None:
        """Set or update risk policy.

        Args:
            policy: RiskPolicy instance.

        Raises:
            ValueError: If policy validation fails.
        """
        errors = policy.validate()
        if errors:
            raise ValueError(f"Policy validation failed: {', '.join(errors)}")

        self._policies[policy.policy_id] = policy

        if policy.policy_id == self._active_policy_id or len(self._policies) == 1:
            self._active_policy_id = policy.policy_id

        logger.info(
            "risk_policy_updated",
            policy_id=policy.policy_id,
            version=policy.version,
        )

    def set_active_policy(self, policy_id: str) -> None:
        """Set active risk policy.

        Args:
            policy_id: Policy ID to activate.

        Raises:
            ValueError: If policy not found.
        """
        if policy_id not in self._policies:
            raise ValueError(f"Policy not found: {policy_id}")

        self._active_policy_id = policy_id
        logger.info("active_risk_policy_changed", policy_id=policy_id)

    def get_active_policy(self) -> RiskPolicy:
        """Get active risk policy.

        Returns:
            Active RiskPolicy instance.
        """
        return self.get_policy(self._active_policy_id)

    def list_policies(self) -> list[RiskPolicy]:
        """List all risk policies.

        Returns:
            List of RiskPolicy instances.
        """
        return list(self._policies.values())

    def create_policy_from_settings(self) -> RiskPolicy:
        """Create policy from current settings.

        Returns:
            New RiskPolicy instance.
        """
        return self._create_default_policy()
