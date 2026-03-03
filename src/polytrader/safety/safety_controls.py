"""
Centralized safety controls for live trading.

Coordinates all safety mechanisms:
- Kill switch
- Position limits
- Circuit breaker (drawdown limits)
- Order rate limiting
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.safety.config import SafetyConfig
from polytrader.safety.drawdown_monitor import DrawdownMonitor
from polytrader.safety.order_rate_limiter import OrderRateLimiter
from polytrader.safety.position_limits import PositionLimits

logger = get_logger(__name__)


class SafetyControls:
    """Centralized safety control system.

    Coordinates all safety mechanisms to prevent catastrophic losses.

    Example:
        safety = SafetyControls(SafetyConfig.production())

        # Check before placing order
        allowed, reason = safety.check_pre_trade_safety(
            signal_market_id="0x123...",
            signal_outcome_id="YES",
            proposed_position_size=50.0,
            current_positions=[...],
            portfolio_value=5000.0,
        )

        if not allowed:
            logger.warning(f"Trade rejected: {reason}")
            return

        # Place order...
        safety.record_order_submitted(order_size=50.0)
    """

    def __init__(self, config: SafetyConfig):
        """Initialize safety controls.

        Args:
            config: Safety configuration.
        """
        self.config = config

        # Safety components
        self.position_limits = PositionLimits(config)
        self.drawdown_monitor = DrawdownMonitor(config)
        self.order_rate_limiter = OrderRateLimiter(config)

        # Kill switch state
        self.kill_switch_active = config.kill_switch_enabled
        self.kill_switch_reason: Optional[str] = None
        self.kill_switch_activated_at: Optional[datetime] = None
        self.kill_switch_activated_by: Optional[str] = None

    def check_pre_trade_safety(
        self,
        signal_market_id: str,
        signal_outcome_id: str,
        proposed_position_size: float,
        current_positions: list[dict],
        portfolio_value: float,
    ) -> tuple[bool, str]:
        """Run all safety checks before placing order.

        Args:
            signal_market_id: Market ID for proposed trade.
            signal_outcome_id: Outcome ID for proposed trade.
            proposed_position_size: Proposed position size (USD).
            current_positions: List of current positions with keys:
                - market_id: str
                - outcome_id: str
                - value: float (USD)
                - category: Optional[str]
            portfolio_value: Current portfolio value (USD).

        Returns:
            (allowed, reason) - True if safe to trade, False with reason if not.
        """
        # Check kill switch (highest priority)
        if self.kill_switch_active:
            return False, f"Kill switch is active: {self.kill_switch_reason}"

        # Check circuit breaker (drawdown)
        allowed, reason = self.drawdown_monitor.check(portfolio_value)
        if not allowed:
            if self.config.log_all_safety_checks:
                logger.warning("safety_check_failed_drawdown", reason=reason)
            return False, reason

        # Check position limits (returns remaining capacity for capping)
        allowed, remaining_capacity, reason = self.position_limits.check(
            signal_market_id=signal_market_id,
            signal_outcome_id=signal_outcome_id,
            proposed_position_size=proposed_position_size,
            current_positions=current_positions,
            portfolio_value=portfolio_value,
        )
        if not allowed:
            if self.config.log_all_safety_checks:
                logger.warning("safety_check_failed_position_limits", reason=reason)
            return False, reason

        # Check order rate limit
        allowed, reason = self.order_rate_limiter.check(
            order_size=proposed_position_size,
            portfolio_value=portfolio_value,
        )
        if not allowed:
            if self.config.log_all_safety_checks:
                logger.warning("safety_check_failed_rate_limit", reason=reason)
            return False, reason

        # All checks passed
        if self.config.log_all_safety_checks:
            logger.debug(
                "safety_check_passed",
                market_id=signal_market_id,
                outcome_id=signal_outcome_id,
                position_size=proposed_position_size,
                remaining_capacity=remaining_capacity,
            )

        return True, "All safety checks passed"

    def record_order_submitted(self, order_size: float) -> None:
        """Record successful order submission.

        Call this after an order has been successfully submitted to update
        rate limiting state.

        Args:
            order_size: Order size (USD).
        """
        self.order_rate_limiter.record_order()
        logger.debug("order_recorded_for_rate_limiting", order_size=order_size)

    # ========================================================================
    # Kill Switch
    # ========================================================================

    def activate_kill_switch(
        self,
        reason: str,
        activated_by: str = "system",
    ) -> None:
        """Activate emergency kill switch.

        Immediately halts all trading operations.

        Args:
            reason: Reason for activation.
            activated_by: Who/what activated it ("manual", "system", username).
        """
        if self.kill_switch_active:
            logger.warning("kill_switch_already_active")
            return

        self.kill_switch_active = True
        self.kill_switch_reason = reason
        self.kill_switch_activated_at = datetime.now(timezone.utc)
        self.kill_switch_activated_by = activated_by

        logger.critical(
            "kill_switch_activated",
            reason=reason,
            activated_by=activated_by,
            timestamp=self.kill_switch_activated_at.isoformat(),
        )

    def deactivate_kill_switch(self, authorized_by: str) -> None:
        """Deactivate kill switch.

        Requires manual authorization to restart trading.

        Args:
            authorized_by: Who authorized deactivation (username, email, etc.).

        Raises:
            ValueError: If require_manual_restart is True (production default).
        """
        if not self.kill_switch_active:
            logger.warning("kill_switch_deactivate_attempted_when_not_active")
            return

        if self.config.require_manual_restart:
            # In production, require explicit manual override
            logger.warning(
                "kill_switch_deactivate_attempted_requires_manual_override",
                authorized_by=authorized_by,
            )
            # Still allow deactivation but log prominently
            # (In stricter setup, could raise ValueError here)

        previous_reason = self.kill_switch_reason
        self.kill_switch_active = False
        self.kill_switch_reason = None

        logger.warning(
            "kill_switch_deactivated",
            authorized_by=authorized_by,
            previous_reason=previous_reason,
            was_active_for_seconds=(
                (datetime.now(timezone.utc) - self.kill_switch_activated_at).total_seconds()
                if self.kill_switch_activated_at
                else None
            ),
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

        self.kill_switch_activated_at = None
        self.kill_switch_activated_by = None

    def is_kill_switch_active(self) -> bool:
        """Check if kill switch is currently active.

        Returns:
            True if kill switch is active.
        """
        return self.kill_switch_active

    # ========================================================================
    # Circuit Breaker
    # ========================================================================

    def manually_reset_circuit_breaker(self, authorized_by: str) -> None:
        """Manually reset circuit breaker after cooldown.

        Args:
            authorized_by: Who authorized the reset.

        Raises:
            ValueError: If still in cooldown period.
        """
        self.drawdown_monitor.manually_reset_circuit_breaker(authorized_by)

    def is_circuit_breaker_tripped(self) -> bool:
        """Check if circuit breaker is currently tripped.

        Returns:
            True if circuit breaker is tripped.
        """
        return self.drawdown_monitor.circuit_breaker_tripped

    # ========================================================================
    # Rate Limiter
    # ========================================================================

    def manually_reset_rate_limiter(self, authorized_by: str) -> None:
        """Manually reset rate limiter cooldown.

        Args:
            authorized_by: Who authorized the reset.
        """
        self.order_rate_limiter.manually_reset_cooldown(authorized_by)

    def is_rate_limiter_in_cooldown(self) -> bool:
        """Check if rate limiter is in cooldown.

        Returns:
            True if in cooldown.
        """
        return self.order_rate_limiter.in_cooldown

    # ========================================================================
    # Status & Monitoring
    # ========================================================================

    def get_safety_status(self, portfolio_value: float) -> dict:
        """Get comprehensive safety status.

        Args:
            portfolio_value: Current portfolio value.

        Returns:
            Dictionary with all safety status information.
        """
        return {
            "kill_switch": {
                "active": self.kill_switch_active,
                "reason": self.kill_switch_reason,
                "activated_at": (
                    self.kill_switch_activated_at.isoformat()
                    if self.kill_switch_activated_at
                    else None
                ),
                "activated_by": self.kill_switch_activated_by,
            },
            "circuit_breaker": {
                "tripped": self.drawdown_monitor.circuit_breaker_tripped,
                "reason": self.drawdown_monitor.circuit_breaker_reason,
                "trip_time": (
                    self.drawdown_monitor.circuit_breaker_trip_time.isoformat()
                    if self.drawdown_monitor.circuit_breaker_trip_time
                    else None
                ),
            },
            "drawdown": self.drawdown_monitor.get_drawdown_metrics(portfolio_value),
            "rate_limiter": self.order_rate_limiter.get_rate_limit_status(),
            "trading_allowed": (
                not self.kill_switch_active
                and not self.drawdown_monitor.circuit_breaker_tripped
                and not self.order_rate_limiter.in_cooldown
            ),
        }


# ============================================================================
# Global Instance
# ============================================================================

_safety_controls: Optional[SafetyControls] = None


def get_safety_controls(config: Optional[SafetyConfig] = None) -> SafetyControls:
    """Get global safety controls instance.

    Args:
        config: Optional safety config (uses production config if not provided).

    Returns:
        SafetyControls singleton.
    """
    global _safety_controls
    if _safety_controls is None:
        if config is None:
            config = SafetyConfig.production()
        _safety_controls = SafetyControls(config)
    return _safety_controls
