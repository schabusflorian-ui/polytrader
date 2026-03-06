"""
Drawdown monitoring and circuit breaker.

Tracks portfolio drawdown and trips circuit breaker when limits exceeded.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.safety.config import SafetyConfig

logger = get_logger(__name__)


class DrawdownMonitor:
    """Monitor portfolio drawdown and trip circuit breaker."""

    def __init__(self, config: SafetyConfig):
        """Initialize drawdown monitor.

        Args:
            config: Safety configuration.
        """
        self.config = config

        # Track high water marks
        self.all_time_high: Optional[float] = None
        self.daily_high: Optional[float] = None
        self.weekly_high: Optional[float] = None

        # Track reset times
        self.daily_reset_time: Optional[datetime] = None
        self.weekly_reset_time: Optional[datetime] = None

        # Circuit breaker state
        self.circuit_breaker_tripped = False
        self.circuit_breaker_trip_time: Optional[datetime] = None
        self.circuit_breaker_reason: Optional[str] = None

    def check(
        self,
        current_portfolio_value: float,
    ) -> tuple[bool, str]:
        """Check if portfolio drawdown is within limits.

        Args:
            current_portfolio_value: Current portfolio value (USD).

        Returns:
            (allowed, reason) - True if within limits, False with reason if not.
        """
        now = datetime.now(timezone.utc)

        # Reset daily/weekly highs if needed
        self._reset_periodic_highs(now, current_portfolio_value)

        # Update high water marks
        self._update_highs(current_portfolio_value)

        # Check if circuit breaker is in cooldown
        if self.circuit_breaker_tripped:
            if not self._can_reset_circuit_breaker(now):
                return False, (
                    f"Circuit breaker tripped: {self.circuit_breaker_reason} "
                    f"(cooldown until {self._get_cooldown_end_time().isoformat()})"
                )
            # Cooldown expired — reset circuit breaker AND re-baseline high-water
            # marks to current value.  Without this, stale peaks from before the
            # drawdown event cause an immediate re-trip every cycle.
            self._reset_after_cooldown(current_portfolio_value)

        # Check daily drawdown
        if self.daily_high is not None:
            daily_drawdown = (self.daily_high - current_portfolio_value) / self.daily_high
            if daily_drawdown > self.config.max_daily_drawdown_pct:
                reason = (
                    f"Daily drawdown limit exceeded: {daily_drawdown:.1%} > "
                    f"{self.config.max_daily_drawdown_pct:.1%} "
                    f"(daily high: ${self.daily_high:.2f}, current: ${current_portfolio_value:.2f})"
                )
                self._trip_circuit_breaker(now, reason)
                return False, reason

        # Check weekly drawdown
        if self.weekly_high is not None:
            weekly_drawdown = (self.weekly_high - current_portfolio_value) / self.weekly_high
            if weekly_drawdown > self.config.max_weekly_drawdown_pct:
                reason = (
                    f"Weekly drawdown limit exceeded: {weekly_drawdown:.1%} > "
                    f"{self.config.max_weekly_drawdown_pct:.1%} "
                    f"(weekly high: ${self.weekly_high:.2f}, current: ${current_portfolio_value:.2f})"
                )
                self._trip_circuit_breaker(now, reason)
                return False, reason

        # Check maximum drawdown from all-time high
        if self.all_time_high is not None:
            max_drawdown = (self.all_time_high - current_portfolio_value) / self.all_time_high
            if max_drawdown > self.config.max_drawdown_pct:
                reason = (
                    f"Maximum drawdown limit exceeded: {max_drawdown:.1%} > "
                    f"{self.config.max_drawdown_pct:.1%} "
                    f"(all-time high: ${self.all_time_high:.2f}, current: ${current_portfolio_value:.2f})"
                )
                self._trip_circuit_breaker(now, reason)
                return False, reason

        return True, "Drawdown within limits"

    def _reset_periodic_highs(
        self,
        now: datetime,
        current_value: float,
    ) -> None:
        """Reset daily/weekly highs at rollover times.

        Args:
            now: Current timestamp.
            current_value: Current portfolio value.
        """
        # Reset daily high at midnight UTC
        if self.daily_reset_time is None or now.date() > self.daily_reset_time.date():
            self.daily_high = current_value
            self.daily_reset_time = now
            logger.info(
                "daily_high_reset",
                daily_high=self.daily_high,
                timestamp=now.isoformat(),
            )

        # Reset weekly high on Monday UTC
        if (
            self.weekly_reset_time is None
            or (now - self.weekly_reset_time).days >= 7
            or (now.weekday() == 0 and now.date() > self.weekly_reset_time.date())
        ):
            self.weekly_high = current_value
            self.weekly_reset_time = now
            logger.info(
                "weekly_high_reset",
                weekly_high=self.weekly_high,
                timestamp=now.isoformat(),
            )

    def _update_highs(self, current_value: float) -> None:
        """Update high water marks.

        Args:
            current_value: Current portfolio value.
        """
        # Update all-time high
        if self.all_time_high is None or current_value > self.all_time_high:
            self.all_time_high = current_value
            logger.debug("all_time_high_updated", all_time_high=self.all_time_high)

        # Update daily high
        if self.daily_high is None or current_value > self.daily_high:
            self.daily_high = current_value

        # Update weekly high
        if self.weekly_high is None or current_value > self.weekly_high:
            self.weekly_high = current_value

    def _reset_after_cooldown(self, current_value: float) -> None:
        """Reset circuit breaker and re-baseline high-water marks after cooldown.

        After the cooldown period, we start fresh from the current equity level.
        This prevents stale peaks (from before a bankruptcy reset or drawdown event)
        from permanently blocking all trading.

        Args:
            current_value: Current portfolio value to use as new baseline.
        """
        previous_reason = self.circuit_breaker_reason

        self.circuit_breaker_tripped = False
        self.circuit_breaker_trip_time = None
        self.circuit_breaker_reason = None

        # Re-baseline all high-water marks to current value
        self.all_time_high = current_value
        self.daily_high = current_value
        self.weekly_high = current_value

        logger.info(
            "circuit_breaker_auto_reset_after_cooldown",
            new_baseline=current_value,
            previous_reason=previous_reason,
        )

    def _trip_circuit_breaker(self, now: datetime, reason: str) -> None:
        """Trip circuit breaker.

        Args:
            now: Current timestamp.
            reason: Reason for tripping circuit breaker.
        """
        if not self.circuit_breaker_tripped:
            self.circuit_breaker_tripped = True
            self.circuit_breaker_trip_time = now
            self.circuit_breaker_reason = reason

            logger.critical(
                "circuit_breaker_tripped",
                reason=reason,
                timestamp=now.isoformat(),
            )

    def _can_reset_circuit_breaker(self, now: datetime) -> bool:
        """Check if circuit breaker can be reset.

        Args:
            now: Current timestamp.

        Returns:
            True if cooldown period has passed.
        """
        if not self.circuit_breaker_tripped or self.circuit_breaker_trip_time is None:
            return True

        cooldown_minutes = self.config.circuit_breaker_cooldown_minutes
        elapsed_minutes = (now - self.circuit_breaker_trip_time).total_seconds() / 60

        return elapsed_minutes >= cooldown_minutes

    def _get_cooldown_end_time(self) -> datetime:
        """Get time when circuit breaker cooldown ends.

        Returns:
            Timestamp when cooldown ends.
        """
        if self.circuit_breaker_trip_time is None:
            return datetime.now(timezone.utc)

        return self.circuit_breaker_trip_time + timedelta(
            minutes=self.config.circuit_breaker_cooldown_minutes
        )

    def manually_reset_circuit_breaker(self, authorized_by: str) -> None:
        """Manually reset circuit breaker after cooldown.

        Args:
            authorized_by: Who authorized the reset (username, email, etc.).
        """
        now = datetime.now(timezone.utc)

        if not self.circuit_breaker_tripped:
            logger.warning("circuit_breaker_reset_attempted_when_not_tripped")
            return

        if not self._can_reset_circuit_breaker(now):
            cooldown_end = self._get_cooldown_end_time()
            logger.error(
                "circuit_breaker_reset_attempted_during_cooldown",
                authorized_by=authorized_by,
                cooldown_end=cooldown_end.isoformat(),
            )
            raise ValueError(
                f"Circuit breaker is in cooldown until {cooldown_end.isoformat()}"
            )

        self.circuit_breaker_tripped = False
        self.circuit_breaker_trip_time = None
        previous_reason = self.circuit_breaker_reason
        self.circuit_breaker_reason = None

        logger.warning(
            "circuit_breaker_manually_reset",
            authorized_by=authorized_by,
            previous_reason=previous_reason,
            timestamp=now.isoformat(),
        )

    def get_drawdown_metrics(self, current_value: float) -> dict:
        """Get current drawdown metrics.

        Args:
            current_value: Current portfolio value.

        Returns:
            Dictionary with drawdown metrics.
        """
        metrics = {
            "current_value": current_value,
            "all_time_high": self.all_time_high,
            "daily_high": self.daily_high,
            "weekly_high": self.weekly_high,
            "circuit_breaker_tripped": self.circuit_breaker_tripped,
        }

        if self.all_time_high:
            metrics["drawdown_from_ath_pct"] = (
                (self.all_time_high - current_value) / self.all_time_high
            )

        if self.daily_high:
            metrics["daily_drawdown_pct"] = (
                (self.daily_high - current_value) / self.daily_high
            )

        if self.weekly_high:
            metrics["weekly_drawdown_pct"] = (
                (self.weekly_high - current_value) / self.weekly_high
            )

        return metrics
