"""
Degradation Manager for graceful degradation under adverse conditions.

Manages system degradation states when external dependencies fail,
allowing the system to continue operating in reduced capacity mode.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class DegradationLevel(Enum):
    """Levels of degradation severity."""

    NORMAL = "normal"  # All systems operational
    MINOR = "minor"  # Non-critical degradation
    MODERATE = "moderate"  # Noticeable impact but functioning
    SEVERE = "severe"  # Significantly degraded
    CRITICAL = "critical"  # Minimal functionality


class ComponentStatus:
    """Status of a system component."""

    def __init__(self, component_name: str):
        """Initialize component status.

        Args:
            component_name: Name of the component.
        """
        self.component_name = component_name
        self.degradation_level = DegradationLevel.NORMAL
        self.degraded_at: Optional[datetime] = None
        self.reason: Optional[str] = None
        self.recovery_attempts = 0
        self.last_recovery_attempt: Optional[datetime] = None


class DegradationManager:
    """Manages graceful degradation of system components.

    When external dependencies fail, components can enter degraded mode
    to continue operating with reduced functionality rather than failing
    completely.

    Example:
        manager = DegradationManager()

        # Enter degraded mode when API fails
        manager.enter_degraded_mode(
            "polymarket_api",
            level=DegradationLevel.MODERATE,
            reason="API timeout (3 consecutive failures)"
        )

        # Check before making API calls
        if manager.is_degraded("polymarket_api"):
            # Use cached data instead
            data = cache.get("market_data")
        else:
            # Normal operation
            data = api.get_market_data()

        # Exit degraded mode when recovered
        manager.exit_degraded_mode("polymarket_api")
    """

    def __init__(self):
        """Initialize degradation manager."""
        self._component_status: dict[str, ComponentStatus] = {}
        self._degradation_callbacks: dict[str, list[callable]] = {}

    def enter_degraded_mode(
        self,
        component: str,
        level: DegradationLevel = DegradationLevel.MODERATE,
        reason: str = "Unspecified",
    ) -> None:
        """Enter degraded mode for a component.

        Args:
            component: Component name (e.g., "polymarket_api", "database").
            level: Degradation severity level.
            reason: Human-readable reason for degradation.
        """
        if component not in self._component_status:
            self._component_status[component] = ComponentStatus(component)

        status = self._component_status[component]
        previous_level = status.degradation_level

        status.degradation_level = level
        status.degraded_at = datetime.now(timezone.utc)
        status.reason = reason

        logger.warning(
            "component_entered_degraded_mode",
            component=component,
            level=level.value,
            previous_level=previous_level.value,
            reason=reason,
        )

        # Trigger degradation callbacks
        if component in self._degradation_callbacks:
            for callback in self._degradation_callbacks[component]:
                try:
                    callback(component, level, reason)
                except Exception as e:
                    logger.error(
                        "degradation_callback_failed",
                        component=component,
                        error=str(e),
                    )

    def exit_degraded_mode(self, component: str) -> None:
        """Exit degraded mode for a component.

        Args:
            component: Component name.
        """
        if component not in self._component_status:
            logger.warning(
                "exit_degraded_mode_component_not_found",
                component=component,
            )
            return

        status = self._component_status[component]
        previous_level = status.degradation_level

        if previous_level == DegradationLevel.NORMAL:
            logger.debug(
                "exit_degraded_mode_already_normal",
                component=component,
            )
            return

        # Calculate degradation duration
        degradation_duration = None
        if status.degraded_at:
            degradation_duration = (
                datetime.now(timezone.utc) - status.degraded_at
            ).total_seconds()

        status.degradation_level = DegradationLevel.NORMAL
        status.degraded_at = None
        status.reason = None

        logger.info(
            "component_exited_degraded_mode",
            component=component,
            previous_level=previous_level.value,
            degradation_duration_seconds=degradation_duration,
            recovery_attempts=status.recovery_attempts,
        )

        # Reset recovery attempts after successful recovery
        status.recovery_attempts = 0
        status.last_recovery_attempt = None

    def is_degraded(self, component: str) -> bool:
        """Check if component is in degraded mode.

        Args:
            component: Component name.

        Returns:
            True if component is degraded, False otherwise.
        """
        if component not in self._component_status:
            return False

        return self._component_status[component].degradation_level != DegradationLevel.NORMAL

    def get_degradation_level(self, component: str) -> DegradationLevel:
        """Get degradation level for component.

        Args:
            component: Component name.

        Returns:
            Degradation level (NORMAL if not in degraded mode).
        """
        if component not in self._component_status:
            return DegradationLevel.NORMAL

        return self._component_status[component].degradation_level

    def get_degradation_reason(self, component: str) -> Optional[str]:
        """Get reason for degradation.

        Args:
            component: Component name.

        Returns:
            Degradation reason or None if not degraded.
        """
        if component not in self._component_status:
            return None

        return self._component_status[component].reason

    def record_recovery_attempt(self, component: str) -> None:
        """Record a recovery attempt for a degraded component.

        Args:
            component: Component name.
        """
        if component not in self._component_status:
            self._component_status[component] = ComponentStatus(component)

        status = self._component_status[component]
        status.recovery_attempts += 1
        status.last_recovery_attempt = datetime.now(timezone.utc)

        logger.info(
            "recovery_attempt_recorded",
            component=component,
            attempt_number=status.recovery_attempts,
        )

    def get_degradation_status(self) -> dict[str, dict]:
        """Get degradation status for all components.

        Returns:
            Dictionary mapping component names to status information.
        """
        status = {}
        for component, component_status in self._component_status.items():
            status[component] = {
                "degradation_level": component_status.degradation_level.value,
                "is_degraded": component_status.degradation_level != DegradationLevel.NORMAL,
                "degraded_at": component_status.degraded_at.isoformat() if component_status.degraded_at else None,
                "reason": component_status.reason,
                "recovery_attempts": component_status.recovery_attempts,
                "last_recovery_attempt": component_status.last_recovery_attempt.isoformat() if component_status.last_recovery_attempt else None,
            }
        return status

    def register_degradation_callback(
        self,
        component: str,
        callback: callable,
    ) -> None:
        """Register a callback to be called when component enters degraded mode.

        Args:
            component: Component name.
            callback: Callable(component: str, level: DegradationLevel, reason: str).
        """
        if component not in self._degradation_callbacks:
            self._degradation_callbacks[component] = []

        self._degradation_callbacks[component].append(callback)

        logger.debug(
            "degradation_callback_registered",
            component=component,
        )

    def get_overall_health_score(self) -> float:
        """Calculate overall system health score.

        Returns:
            Health score from 0.0 (critical) to 1.0 (perfect health).
        """
        if not self._component_status:
            return 1.0

        level_scores = {
            DegradationLevel.NORMAL: 1.0,
            DegradationLevel.MINOR: 0.8,
            DegradationLevel.MODERATE: 0.6,
            DegradationLevel.SEVERE: 0.3,
            DegradationLevel.CRITICAL: 0.1,
        }

        total_score = 0.0
        for status in self._component_status.values():
            total_score += level_scores.get(status.degradation_level, 0.5)

        return total_score / len(self._component_status)


# ============================================================================
# Global Instance
# ============================================================================

_degradation_manager: Optional[DegradationManager] = None


def get_degradation_manager() -> DegradationManager:
    """Get global degradation manager instance.

    Returns:
        DegradationManager singleton.
    """
    global _degradation_manager
    if _degradation_manager is None:
        _degradation_manager = DegradationManager()
    return _degradation_manager
