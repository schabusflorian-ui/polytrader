"""
Order rate limiting.

Prevents runaway order submission by enforcing:
- Orders per minute limit
- Orders per hour limit
- Maximum order size
- Cooldown after rapid fire
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.safety.config import SafetyConfig

logger = get_logger(__name__)


class OrderRateLimiter:
    """Enforce order rate limits."""

    def __init__(self, config: SafetyConfig):
        """Initialize order rate limiter.

        Args:
            config: Safety configuration.
        """
        self.config = config

        # Track recent orders (timestamps)
        self.orders_last_minute: deque[datetime] = deque()
        self.orders_last_hour: deque[datetime] = deque()

        # Cooldown state
        self.in_cooldown = False
        self.cooldown_end_time: Optional[datetime] = None
        self.cooldown_reason: Optional[str] = None

    def check(
        self,
        order_size: Optional[float] = None,
        portfolio_value: Optional[float] = None,
    ) -> tuple[bool, str]:
        """Check if order can be submitted within rate limits.

        Args:
            order_size: Optional order size (USD) to check against max size.
            portfolio_value: Optional portfolio value for percentage-based limit.

        Returns:
            (allowed, reason) - True if within limits, False with reason if not.
        """
        now = datetime.now(timezone.utc)

        # Check if in cooldown
        if self.in_cooldown:
            if not self._cooldown_expired(now):
                return False, (
                    f"Rate limiter in cooldown: {self.cooldown_reason} "
                    f"(ends at {self.cooldown_end_time.isoformat()})"
                )
            else:
                self._exit_cooldown()

        # Check order size limit (percentage-based)
        if order_size is not None and portfolio_value and portfolio_value > 0:
            max_order = portfolio_value * self.config.max_order_size_pct
            if order_size > max_order:
                return False, (
                    f"Order size ${order_size:.2f} exceeds maximum "
                    f"${max_order:.2f} ({self.config.max_order_size_pct:.0%} of portfolio)"
                )

        # Clean old orders from tracking
        self._clean_old_orders(now)

        # Check orders per minute
        if len(self.orders_last_minute) >= self.config.max_orders_per_minute:
            reason = (
                f"Orders per minute limit exceeded: "
                f"{len(self.orders_last_minute)} >= {self.config.max_orders_per_minute}"
            )
            self._enter_cooldown(now, reason)
            return False, reason

        # Check orders per hour
        if len(self.orders_last_hour) >= self.config.max_orders_per_hour:
            reason = (
                f"Orders per hour limit exceeded: "
                f"{len(self.orders_last_hour)} >= {self.config.max_orders_per_hour}"
            )
            self._enter_cooldown(now, reason)
            return False, reason

        return True, "Rate limits satisfied"

    def record_order(self) -> None:
        """Record an order submission.

        Call this after successfully submitting an order to update rate limiting state.
        """
        now = datetime.now(timezone.utc)
        self.orders_last_minute.append(now)
        self.orders_last_hour.append(now)

        logger.debug(
            "order_recorded",
            orders_last_minute=len(self.orders_last_minute),
            orders_last_hour=len(self.orders_last_hour),
        )

    def _clean_old_orders(self, now: datetime) -> None:
        """Remove old orders from tracking windows.

        Args:
            now: Current timestamp.
        """
        # Remove orders older than 1 minute
        cutoff_minute = now - timedelta(minutes=1)
        while self.orders_last_minute and self.orders_last_minute[0] < cutoff_minute:
            self.orders_last_minute.popleft()

        # Remove orders older than 1 hour
        cutoff_hour = now - timedelta(hours=1)
        while self.orders_last_hour and self.orders_last_hour[0] < cutoff_hour:
            self.orders_last_hour.popleft()

    def _enter_cooldown(self, now: datetime, reason: str) -> None:
        """Enter cooldown period.

        Args:
            now: Current timestamp.
            reason: Reason for cooldown.
        """
        if not self.in_cooldown:
            self.in_cooldown = True
            self.cooldown_end_time = now + timedelta(
                minutes=self.config.rate_limit_cooldown_minutes
            )
            self.cooldown_reason = reason

            logger.warning(
                "rate_limiter_cooldown_entered",
                reason=reason,
                cooldown_end_time=self.cooldown_end_time.isoformat(),
            )

    def _exit_cooldown(self) -> None:
        """Exit cooldown period."""
        if self.in_cooldown:
            logger.info(
                "rate_limiter_cooldown_exited",
                previous_reason=self.cooldown_reason,
            )
            self.in_cooldown = False
            self.cooldown_end_time = None
            self.cooldown_reason = None

    def _cooldown_expired(self, now: datetime) -> bool:
        """Check if cooldown period has expired.

        Args:
            now: Current timestamp.

        Returns:
            True if cooldown has expired.
        """
        if not self.in_cooldown or self.cooldown_end_time is None:
            return True

        return now >= self.cooldown_end_time

    def manually_reset_cooldown(self, authorized_by: str) -> None:
        """Manually reset cooldown.

        Args:
            authorized_by: Who authorized the reset (username, email, etc.).
        """
        if not self.in_cooldown:
            logger.warning("cooldown_reset_attempted_when_not_in_cooldown")
            return

        previous_reason = self.cooldown_reason
        self._exit_cooldown()

        logger.warning(
            "rate_limiter_cooldown_manually_reset",
            authorized_by=authorized_by,
            previous_reason=previous_reason,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    def get_rate_limit_status(self) -> dict:
        """Get current rate limiting status.

        Returns:
            Dictionary with rate limit status.
        """
        now = datetime.now(timezone.utc)
        self._clean_old_orders(now)

        return {
            "orders_last_minute": len(self.orders_last_minute),
            "max_orders_per_minute": self.config.max_orders_per_minute,
            "orders_last_hour": len(self.orders_last_hour),
            "max_orders_per_hour": self.config.max_orders_per_hour,
            "in_cooldown": self.in_cooldown,
            "cooldown_end_time": (
                self.cooldown_end_time.isoformat() if self.cooldown_end_time else None
            ),
            "cooldown_reason": self.cooldown_reason,
        }
