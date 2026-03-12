"""
Risk Limit Enforcer.

Enforces risk limits system-wide, blocking trades that violate critical limits
and providing warnings for advisory limits.

Integrates:
- Position concentration monitoring (HHI-based)
- Squeeze detection (short/long squeeze conditions)
- Liquidity utilization limits
- Dynamic regime-aware limits
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, TYPE_CHECKING

from polytrader.core.exceptions import RiskLimitExceededError
from polytrader.core.logging import get_logger
from polytrader.core.models import Order, Position
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide
from polytrader.data.storage import Database, PositionRepository, get_database
from polytrader.risk.polymarket.risk_policy import RiskPolicy, RiskPolicyManager
from polytrader.risk.polymarket.risk_limits import LimitSeverity, RiskLimitSet, create_default_limit_set

if TYPE_CHECKING:
    from polytrader.analytics.microstructure.squeeze_detector import SqueezeDetector, SqueezeSignal
    from polytrader.risk.polymarket.position_concentration import PositionConcentrationMonitor, ConcentrationMetrics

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
        dynamic_limit_failsafe_applied = False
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
                # Enhanced logging with full context for debugging
                logger.error(
                    "failed_to_apply_dynamic_limits",
                    error_type=type(e).__name__,
                    error_message=str(e),
                    base_policy_id=base_policy.policy_id,
                    volatility_input="auto-detect",
                    max_position_size_original=str(base_policy.max_position_size),
                    max_position_size_fallback=str(base_policy.max_position_size * Decimal("0.5")),
                    max_portfolio_exposure_original=str(base_policy.max_portfolio_exposure),
                    max_portfolio_exposure_fallback=str(base_policy.max_portfolio_exposure * Decimal("0.5")),
                    order_market_id=order.market_id,
                    order_outcome_id=order.outcome_id,
                    exc_info=True,
                )
                # During stress/crisis conditions, failing to apply dynamic limits is dangerous
                # Use conservative fallback: assume we're in stress regime (50% of limits)
                from polytrader.risk.polymarket.risk_policy import RiskPolicy
                policy = RiskPolicy(
                    policy_id=f"{base_policy.policy_id}_failsafe",
                    max_position_size=base_policy.max_position_size * Decimal("0.5"),
                    max_portfolio_exposure=base_policy.max_portfolio_exposure * Decimal("0.5"),
                    max_single_trade_risk=base_policy.max_single_trade_risk,
                    max_liquidity_utilization=base_policy.max_liquidity_utilization,
                    min_time_to_resolution=base_policy.min_time_to_resolution,
                    min_account_equity=base_policy.min_account_equity,
                    category_limits=base_policy.category_limits,
                )
                dynamic_limit_failsafe_applied = True
        
        limit_set = create_default_limit_set(policy)
        
        # Initialize warnings list early to capture failsafe warning
        warnings = []
        if dynamic_limit_failsafe_applied:
            warnings.append(
                "Dynamic limit calculation failed - using 50% conservative limits as failsafe"
            )

        # Get current positions for exposure calculation
        # NOTE: Access all PositionModel attributes INSIDE the session context.
        # SQLAlchemy expires instances on session close, causing DetachedInstanceError
        # if attributes are accessed afterward.
        with self.database.session() as session:
            position_repo = PositionRepository(session)
            current_position = position_repo.get(
                market_id=order.market_id,
                outcome_id=order.outcome_id,
            )
            current_quantity = current_position.quantity if current_position else None

        # Calculate new position size (accounting for order side)
        if order.side == OrderSide.BUY:
            new_position_size = order.quantity
            if current_quantity is not None:
                new_position_size = current_quantity + order.quantity
        else:  # SELL
            new_position_size = -order.quantity  # Short position
            if current_quantity is not None:
                new_position_size = current_quantity - order.quantity

        # Check critical limits (hard enforcement)
        critical_violations = []
        # Note: warnings list was initialized earlier to capture failsafe warning

        # 1. Check maximum position size (absolute value for both long and short)
        if abs(new_position_size) > policy.max_position_size:
            critical_violations.append(
                f"Position size ({abs(new_position_size)}) exceeds maximum ({policy.max_position_size})"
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
                logger.error("drawdown_check_failed", error=str(e), exc_info=True)
                critical_violations.append(
                    f"Drawdown check failed unexpectedly: {e}. Order blocked for safety."
                )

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
        if market.liquidity and market.liquidity > 0:
            liquidity_utilization = float(new_exposure / market.liquidity)
            
            # Hard limit at 2x the soft limit - critical violation
            hard_liquidity_limit = policy.max_liquidity_utilization * 2.0
            if liquidity_utilization > hard_liquidity_limit:
                critical_violations.append(
                    f"Liquidity utilization ({liquidity_utilization:.1%}) exceeds hard limit ({hard_liquidity_limit:.1%})"
                )
            elif liquidity_utilization > policy.max_liquidity_utilization:
                # Soft limit - warning only
                warnings.append(
                    f"Liquidity utilization ({liquidity_utilization:.2%}) exceeds soft limit ({policy.max_liquidity_utilization:.2%})"
                )

        # 3. Time decay risk
        time_to_close = market.time_until_close()
        if time_to_close is not None:
            hours_to_close = time_to_close / 3600  # time_to_close is already seconds (float)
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
                price = position.current_price if position.current_price is not None else (
                    position.entry_price if position.entry_price is not None else Decimal("0")
                )
                quantity = position.quantity if position.quantity is not None else Decimal("0")
                position_value = abs(quantity * price)
                total += position_value

            return total

    def _get_market_price(self, market: Market, outcome_id: Optional[str] = None) -> Decimal:
        """Get current price for a market outcome.

        Args:
            market: Market to get price from.
            outcome_id: Specific outcome ID to get price for (optional).

        Returns:
            Current outcome price, or 0.5 (50%) as fallback.
        """
        if not market.outcomes:
            return Decimal("0.5")  # Default to 50% if no outcomes

        if outcome_id:
            # Find specific outcome by ID
            for outcome in market.outcomes:
                if outcome.id == outcome_id:
                    return outcome.price

        # For binary markets, return YES outcome price
        for outcome in market.outcomes:
            if outcome.name.upper() == "YES":
                return outcome.price

        # Fallback to first outcome price
        return market.outcomes[0].price if market.outcomes else Decimal("0.5")

    def _calculate_order_exposure(self, order: Order, market: Market) -> Decimal:
        """Calculate exposure change for an order.

        BUY orders increase exposure, SELL orders decrease exposure.

        Args:
            order: Order to calculate exposure for.
            market: Market being traded.

        Returns:
            Order exposure change (positive for BUY, negative for SELL).
        """
        # For prediction markets, exposure = order quantity * price
        # Use order price if available, otherwise get from market outcomes
        price = order.price if order.price else self._get_market_price(market, order.outcome_id)
        exposure = order.quantity * price

        # SELL orders reduce exposure (negative delta)
        if order.side == OrderSide.SELL:
            return -exposure
        return exposure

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
                price = pos.current_price if pos.current_price is not None else (
                    pos.entry_price if pos.entry_price is not None else Decimal("0")
                )
                quantity = pos.quantity if pos.quantity is not None else Decimal("0")
                position_value = abs(quantity * price)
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

    async def validate_order_async(
        self,
        order: Order,
        market: Market,
        current_equity: Optional[Decimal] = None,
        account_id: str = "default",
        check_squeeze: bool = True,
        check_concentration: bool = True,
    ) -> RiskValidationResult:
        """Validate order with async checks for squeeze and concentration.

        This is the preferred validation method as it includes:
        - All checks from validate_order()
        - Squeeze detection (blocks trades against active squeezes)
        - Position concentration checks (blocks trades in extremely concentrated markets)
        - Hard liquidity utilization limits

        Args:
            order: Order to validate.
            market: Market being traded.
            current_equity: Current account equity.
            account_id: Account identifier.
            check_squeeze: Whether to check for squeeze conditions.
            check_concentration: Whether to check position concentration.

        Returns:
            RiskValidationResult with approval status and details.
        """
        # First run the synchronous validation
        base_result = self.validate_order(order, market, current_equity, account_id)
        
        # If already rejected, return early
        if not base_result.approved:
            return base_result
        
        # Initialize additional violations and warnings
        critical_violations = []
        warnings = list(base_result.warnings)  # Copy existing warnings
        
        # Get async database session
        async with self.database.async_session() as session:
            # Check position concentration
            if check_concentration:
                concentration_result = await self._check_concentration_risk(
                    session, order, market
                )
                if concentration_result.get("critical"):
                    critical_violations.append(concentration_result["critical"])
                if concentration_result.get("warning"):
                    warnings.append(concentration_result["warning"])
            
            # Check for active squeeze
            if check_squeeze:
                squeeze_result = await self._check_squeeze_conditions(
                    session, order, market
                )
                if squeeze_result.get("critical"):
                    critical_violations.append(squeeze_result["critical"])
                if squeeze_result.get("warning"):
                    warnings.append(squeeze_result["warning"])
        
        # Check hard liquidity limit (2x the soft limit = hard block)
        policy = self.policy_manager.get_active_policy()
        if market.liquidity and market.liquidity > 0:
            order_value = order.quantity * (order.price or self._get_market_price(market, order.outcome_id))
            liquidity_utilization = float(order_value / market.liquidity)
            hard_liquidity_limit = policy.max_liquidity_utilization * 2.0
            
            if liquidity_utilization > hard_liquidity_limit:
                critical_violations.append(
                    f"Liquidity utilization ({liquidity_utilization:.1%}) exceeds hard limit ({hard_liquidity_limit:.1%})"
                )
        
        # Return result with all checks
        if critical_violations:
            return RiskValidationResult(
                approved=False,
                reason="; ".join(critical_violations),
                severity="critical",
                warnings=warnings,
            )
        
        return RiskValidationResult(
            approved=True,
            reason="Order passes all risk checks including squeeze and concentration",
            severity="info" if not warnings else "warning",
            warnings=warnings,
        )

    async def _check_concentration_risk(
        self,
        session,
        order: Order,
        market: Market,
    ) -> dict:
        """Check position concentration risk.

        Args:
            session: Async database session.
            order: Order to validate.
            market: Market being traded.

        Returns:
            Dict with 'critical' and/or 'warning' keys if issues found.
        """
        result = {}
        
        try:
            from polytrader.risk.polymarket.position_concentration import (
                PositionConcentrationMonitor,
            )
            
            monitor = PositionConcentrationMonitor(session)
            metrics = await monitor.calculate_concentration_risk(
                market_id=market.id,
                outcome_id=order.outcome_id,
            )
            
            # Check if market should be avoided
            should_avoid, reason = monitor.should_avoid_market(metrics)
            
            if should_avoid:
                # CRITICAL: Both HIGH and EXTREME concentration are hard blocks
                # HIGH (HHI > 0.40) means a few players control 40%+ of the market
                # This creates significant adverse selection and manipulation risk
                # The warning-only approach allowed dangerous concentration buildups
                if metrics.concentration_level in ("EXTREME", "HIGH"):
                    result["critical"] = f"Market blocked due to {metrics.concentration_level.lower()} concentration: {reason}"
                else:
                    # MEDIUM or LOW concentration with should_avoid=True
                    # This would be unusual but handle defensively
                    result["warning"] = f"Concentration risk: {reason}"
            
            # Additional check: if our position would make us a top holder
            order_value = float(order.quantity * (order.price or Decimal("0.5")))
            total_size = metrics.yes_total_size + metrics.no_total_size
            
            if total_size > 0:
                our_share = order_value / total_size
                if our_share > 0.20:  # Would become >20% of market
                    result["warning"] = result.get("warning", "") + f"; Order would create {our_share:.0%} concentration"
            
            logger.debug(
                "concentration_check_completed",
                market_id=market.id,
                concentration_level=metrics.concentration_level,
                hhi_yes=metrics.hhi_yes,
                hhi_no=metrics.hhi_no,
                should_avoid=should_avoid,
            )
            
        except Exception as e:
            # Log but don't block on concentration check failure
            logger.warning(
                "concentration_check_failed",
                market_id=market.id,
                error=str(e),
            )
            result["warning"] = f"Concentration check failed: {e}"
        
        return result

    async def _check_squeeze_conditions(
        self,
        session,
        order: Order,
        market: Market,
    ) -> dict:
        """Check for active squeeze conditions.

        Args:
            session: Async database session.
            order: Order to validate.
            market: Market being traded.

        Returns:
            Dict with 'critical' and/or 'warning' keys if issues found.
        """
        result = {}
        
        try:
            from polytrader.analytics.microstructure.squeeze_detector import (
                SqueezeDetector,
            )
            
            detector = SqueezeDetector(session)
            squeeze_signal = await detector.detect_squeeze(
                market_id=market.id,
                outcome_id=order.outcome_id,
            )
            
            if squeeze_signal:
                # Determine if order is against the squeeze
                # SHORT squeeze = price going UP = bad for SELL orders on YES / BUY orders on NO
                # LONG squeeze = price going DOWN = bad for BUY orders on YES / SELL orders on NO
                is_against_squeeze = False
                
                if squeeze_signal.squeeze_type == "SHORT":
                    # Short squeeze = NO holders being squeezed, price rising
                    # Dangerous to: SELL YES (you'll get squeezed out), BUY NO (you're the target)
                    if order.side == OrderSide.SELL:
                        is_against_squeeze = True
                else:  # LONG squeeze
                    # Long squeeze = YES holders being squeezed, price falling
                    # Dangerous to: BUY YES (you're the target), SELL NO (you'll get squeezed out)
                    if order.side == OrderSide.BUY:
                        is_against_squeeze = True
                
                # High intensity squeeze against your direction = block
                if is_against_squeeze and squeeze_signal.intensity > 0.5:
                    result["critical"] = (
                        f"Active {squeeze_signal.squeeze_type} squeeze detected "
                        f"(intensity: {squeeze_signal.intensity:.0%}). "
                        f"Order direction opposes squeeze - blocked for safety."
                    )
                elif squeeze_signal.intensity > 0.3:
                    # Moderate squeeze = warning only
                    result["warning"] = (
                        f"Active {squeeze_signal.squeeze_type} squeeze detected "
                        f"(intensity: {squeeze_signal.intensity:.0%}). "
                        f"Expected move: {squeeze_signal.estimated_move:+.1%}"
                    )
                
                logger.warning(
                    "squeeze_detected_during_validation",
                    market_id=market.id,
                    squeeze_type=squeeze_signal.squeeze_type,
                    intensity=squeeze_signal.intensity,
                    is_against_squeeze=is_against_squeeze,
                    order_side=order.side.value if hasattr(order.side, 'value') else str(order.side),
                )
            
        except Exception as e:
            # Log but don't block on squeeze check failure
            logger.warning(
                "squeeze_check_failed",
                market_id=market.id,
                error=str(e),
            )
            # Don't add warning for failed squeeze check - not critical
        
        return result
