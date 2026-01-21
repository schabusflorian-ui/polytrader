"""
Risk Limit Enforcer.

Enforces risk limits system-wide, blocking trades that violate critical limits
and providing warnings for advisory limits.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.core.exceptions import RiskLimitExceededError
from polytrader.core.logging import get_logger
from polytrader.core.models import Order, Position
from polytrader.core.models_polymarket import Market
from polytrader.data.storage import Database, PositionRepository, get_database
from polytrader.risk.polymarket.risk_policy import RiskPolicy, RiskPolicyManager
from polytrader.risk.polymarket.risk_limits import LimitSeverity, RiskLimitSet, create_default_limit_set

logger = get_logger(__name__)


@dataclass
class RiskValidationResult:
    """Result of risk validation."""

    approved: bool
    """Whether order is approved."""

    reason: str = ""
    """Reason for approval/rejection."""

    severity: str = "info"
    """Severity level: 'critical', 'warning', or 'info'."""

    warnings: list[str] = None
    """List of warnings (non-blocking)."""

    adjusted_quantity: Optional[Decimal] = None
    """Adjusted quantity if order was modified."""

    def __post_init__(self):
        """Initialize warnings list."""
        if self.warnings is None:
            self.warnings = []


class RiskEnforcer:
    """Enforces risk limits system-wide.

    Validates orders before execution and blocks violations of critical limits.
    Provides warnings for advisory limits.
    """

    def __init__(
        self,
        policy_manager: Optional[RiskPolicyManager] = None,
        database: Optional[Database] = None,
        risk_manager: Optional["PolymarketRiskManager"] = None,
        use_dynamic_limits: bool = True,
    ):
        """Initialize risk enforcer.

        Args:
            policy_manager: Risk policy manager (creates default if None).
            database: Database instance (uses global if None).
            risk_manager: Existing risk manager (for compatibility).
            use_dynamic_limits: Whether to use regime-aware dynamic limits (default: True).
        """
        self.policy_manager = policy_manager or RiskPolicyManager()
        self.database = database or get_database()
        self.risk_manager = risk_manager
        self.use_dynamic_limits = use_dynamic_limits
        
        # Initialize dynamic limit adjuster if enabled
        self.dynamic_limit_adjuster = None
        if use_dynamic_limits:
            from polytrader.risk.polymarket.dynamic_limits import DynamicLimitAdjuster
            self.dynamic_limit_adjuster = DynamicLimitAdjuster(policy_manager=self.policy_manager)

    def validate_order(
        self,
        order: Order,
        market: Market,
        current_equity: Optional[Decimal] = None,
        account_id: str = "default",
    ) -> RiskValidationResult:
        """Validate order against risk limits.

        Args:
            order: Order to validate.
            market: Market being traded.
            current_equity: Current account equity.
            account_id: Account identifier.

        Returns:
            RiskValidationResult with approval status and details.
        """
        # Get base policy
        base_policy = self.policy_manager.get_active_policy()
        
        # Apply dynamic limits if enabled
        policy = base_policy
        if self.use_dynamic_limits and self.dynamic_limit_adjuster:
            # Estimate current volatility (simplified - would use market data)
            # For now, use default (no volatility data available)
            try:
                policy = self.dynamic_limit_adjuster.get_adjusted_limits(
                    base_policy=base_policy,
                    volatility=None,  # Auto-detect
                )
                if policy.policy_id != base_policy.policy_id:
                    logger.info(
                        "risk_limits_adjusted_for_regime",
                        regime=policy.policy_id.split("_")[-1] if "_" in policy.policy_id else "unknown",
                    )
            except Exception as e:
                logger.warning("failed_to_apply_dynamic_limits", error=str(e))
                policy = base_policy
        
        limit_set = create_default_limit_set(policy)

        # Get current positions for exposure calculation
        with self.database.session() as session:
            position_repo = PositionRepository(session)
            current_position = position_repo.get(
                market_id=order.market_id,
                outcome_id=order.outcome_id,
            )

        # Calculate new position size
        new_position_size = order.quantity
        if current_position:
            new_position_size = current_position.quantity + order.quantity

        # Check critical limits (hard enforcement)
        critical_violations = []
        warnings = []

        # 1. Check maximum position size
        if new_position_size > policy.max_position_size:
            critical_violations.append(
                f"Position size ({new_position_size}) exceeds maximum ({policy.max_position_size})"
            )

        # 2. Check portfolio exposure
        total_exposure = self._calculate_portfolio_exposure(account_id)
        new_exposure = self._calculate_order_exposure(order, market)
        if total_exposure + new_exposure > policy.max_portfolio_exposure:
            critical_violations.append(
                f"Portfolio exposure ({total_exposure + new_exposure}) exceeds limit ({policy.max_portfolio_exposure})"
            )

        # 3. Check account equity minimum
        if current_equity is not None and current_equity < policy.min_account_equity:
            critical_violations.append(
                f"Account equity ({current_equity}) below minimum ({policy.min_account_equity})"
            )

        # 4. Check drawdown (if equity provided)
        if current_equity is not None and self.risk_manager:
            try:
                drawdown_state = self.risk_manager.drawdown_protection.update_equity(current_equity)
                if not self.risk_manager.drawdown_protection.should_allow_new_positions(drawdown_state):
                    critical_violations.append(
                        f"Drawdown protection active: {drawdown_state.status.value}. "
                        f"Current drawdown: {drawdown_state.current_drawdown:.2%}"
                    )
            except Exception as e:
                logger.warning("drawdown_check_failed", error=str(e))

        # Check advisory limits (warnings)
        # 1. Category exposure
        if market.category:
            category_exposure = self._calculate_category_exposure(market.category, account_id)
            category_limit = policy.get_category_limit(market.category)
            if category_exposure + new_exposure > category_limit:
                warnings.append(
                    f"Category exposure ({category_exposure + new_exposure}) exceeds limit ({category_limit})"
                )

        # 2. Liquidity utilization
        if market.liquidity > 0:
            liquidity_utilization = float(new_exposure / market.liquidity)
            if liquidity_utilization > policy.max_liquidity_utilization:
                warnings.append(
                    f"Liquidity utilization ({liquidity_utilization:.2%}) exceeds limit ({policy.max_liquidity_utilization:.2%})"
                )

        # 3. Time decay risk
        time_to_close = market.time_until_close()
        if time_to_close is not None:
            hours_to_close = time_to_close.total_seconds() / 3600
            min_hours = policy.min_time_to_resolution.total_seconds() / 3600
            if hours_to_close < min_hours:
                warnings.append(
                    f"Market closes in {hours_to_close:.1f} hours (minimum: {min_hours:.1f} hours)"
                )

        # Return result
        if critical_violations:
            return RiskValidationResult(
                approved=False,
                reason="; ".join(critical_violations),
                severity="critical",
                warnings=warnings,
            )

        return RiskValidationResult(
            approved=True,
            reason="Order passes all risk checks",
            severity="info" if not warnings else "warning",
            warnings=warnings,
        )

    def _calculate_portfolio_exposure(self, account_id: str) -> Decimal:
        """Calculate total portfolio exposure.

        Args:
            account_id: Account identifier.

        Returns:
            Total portfolio exposure.
        """
        with self.database.session() as session:
            position_repo = PositionRepository(session)
            positions = position_repo.get_all_active_positions()

            total = Decimal("0")
            for position in positions:
                # Use current price if available, otherwise entry price
                price = position.current_price if position.current_price else (
                    position.entry_price if position.entry_price else Decimal("0")
                )
                position_value = abs(position.quantity * price)
                total += position_value

            return total

    def _calculate_order_exposure(self, order: Order, market: Market) -> Decimal:
        """Calculate exposure for an order.

        Args:
            order: Order to calculate exposure for.
            market: Market being traded.

        Returns:
            Order exposure.
        """
        # For prediction markets, exposure = order quantity * price
        price = order.price if order.price else (
            market.current_price if market.current_price else Decimal("0.5")
        )
        return order.quantity * price

    def _calculate_category_exposure(self, category: str, account_id: str) -> Decimal:
        """Calculate total exposure for a category.

        Args:
            category: Market category.
            account_id: Account identifier.

        Returns:
            Total category exposure.
        """
        with self.database.session() as session:
            from polytrader.data.storage.models import PositionModel, MarketModel

            positions = (
                session.query(PositionModel)
                .join(MarketModel, PositionModel.market_id == MarketModel.id)
                .filter(MarketModel.category == category)
                .all()
            )

            total = Decimal("0")
            for pos in positions:
                price = pos.current_price if pos.current_price else (
                    pos.entry_price if pos.entry_price else Decimal("0")
                )
                position_value = abs(pos.quantity * price)
                total += position_value

            return total

    def check_position_limits(
        self,
        market_id: str,
        outcome_id: str,
        new_position_size: Decimal,
    ) -> bool:
        """Check if new position would exceed limits.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            new_position_size: Proposed position size.

        Returns:
            True if within limits.

        Raises:
            RiskLimitExceededError: If position exceeds limits.
        """
        policy = self.policy_manager.get_active_policy()

        if new_position_size > policy.max_position_size:
            raise RiskLimitExceededError(
                f"Position size ({new_position_size}) exceeds maximum ({policy.max_position_size})"
            )

        return True

    def check_exposure_limits(
        self,
        new_exposure: Decimal,
        account_id: str = "default",
    ) -> bool:
        """Check if new exposure would exceed portfolio limits.

        Args:
            new_exposure: Proposed new exposure.
            account_id: Account identifier.

        Returns:
            True if within limits.

        Raises:
            RiskLimitExceededError: If exposure exceeds limits.
        """
        policy = self.policy_manager.get_active_policy()
        current_exposure = self._calculate_portfolio_exposure(account_id)

        if current_exposure + new_exposure > policy.max_portfolio_exposure:
            raise RiskLimitExceededError(
                f"Portfolio exposure ({current_exposure + new_exposure}) exceeds limit ({policy.max_portfolio_exposure})"
            )

        return True
