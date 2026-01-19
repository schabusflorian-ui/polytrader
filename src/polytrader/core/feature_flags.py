"""
Feature Flags System.

Enables safe feature rollouts, A/B testing, and kill switches
without code changes.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class FeatureFlagStatus(str, Enum):
    """Feature flag status."""

    DISABLED = "disabled"
    """Feature is disabled for all users."""

    ENABLED = "enabled"
    """Feature is enabled for all users."""

    ROLLOUT = "rollout"
    """Feature is in gradual rollout (percentage-based)."""

    AB_TEST = "ab_test"
    """Feature is in A/B test mode."""


@dataclass
class FeatureFlag:
    """Feature flag configuration."""

    name: str
    """Feature flag name."""

    status: FeatureFlagStatus
    """Current status."""

    rollout_percentage: float
    """Rollout percentage [0.0, 1.0] (for ROLLOUT status)."""

    ab_test_variant: Optional[str]
    """A/B test variant name (for AB_TEST status)."""

    enabled_for_users: set[str]
    """Set of user IDs explicitly enabled."""

    disabled_for_users: set[str]
    """Set of user IDs explicitly disabled."""

    metadata: dict
    """Additional metadata."""


class FeatureFlagManager:
    """Manages feature flags with rollout and A/B testing support.
    
    Supports:
    - Enable/disable features
    - Gradual rollouts (percentage-based)
    - A/B testing
    - User-specific overrides
    - Kill switches
    """

    def __init__(self):
        """Initialize feature flag manager."""
        self._flags: dict[str, FeatureFlag] = {}
        self._default_status = FeatureFlagStatus.DISABLED

    def register_flag(
        self,
        name: str,
        status: FeatureFlagStatus = FeatureFlagStatus.DISABLED,
        rollout_percentage: float = 0.0,
        ab_test_variant: Optional[str] = None,
        enabled_for_users: Optional[set[str]] = None,
        disabled_for_users: Optional[set[str]] = None,
        metadata: Optional[dict] = None,
    ) -> FeatureFlag:
        """Register a feature flag.
        
        Args:
            name: Feature flag name.
            status: Initial status.
            rollout_percentage: Rollout percentage [0.0, 1.0] (for ROLLOUT).
            ab_test_variant: A/B test variant name (for AB_TEST).
            enabled_for_users: Set of user IDs explicitly enabled.
            disabled_for_users: Set of user IDs explicitly disabled.
            metadata: Additional metadata.
        
        Returns:
            Registered FeatureFlag.
        """
        flag = FeatureFlag(
            name=name,
            status=status,
            rollout_percentage=max(0.0, min(1.0, rollout_percentage)),
            ab_test_variant=ab_test_variant,
            enabled_for_users=enabled_for_users or set(),
            disabled_for_users=disabled_for_users or set(),
            metadata=metadata or {},
        )

        self._flags[name] = flag
        logger.info("feature_flag_registered", flag_name=name, status=status.value)

        return flag

    def is_enabled(
        self,
        flag_name: str,
        user_id: Optional[str] = None,
        context: Optional[dict] = None,
    ) -> bool:
        """Check if a feature flag is enabled.
        
        Args:
            flag_name: Feature flag name.
            user_id: Optional user ID for user-specific logic.
            context: Optional context for A/B testing.
        
        Returns:
            True if feature is enabled, False otherwise.
        """
        flag = self._flags.get(flag_name)

        # If flag not registered, use default (disabled)
        if not flag:
            logger.debug("feature_flag_not_found", flag_name=flag_name, using_default=False)
            return False

        # Check user-specific overrides first
        if user_id:
            if user_id in flag.disabled_for_users:
                return False
            if user_id in flag.enabled_for_users:
                return True

        # Check status
        if flag.status == FeatureFlagStatus.DISABLED:
            return False
        if flag.status == FeatureFlagStatus.ENABLED:
            return True

        # Rollout: percentage-based enablement
        if flag.status == FeatureFlagStatus.ROLLOUT:
            return self._check_rollout(flag, user_id, context)

        # A/B test: variant-based enablement
        if flag.status == FeatureFlagStatus.AB_TEST:
            return self._check_ab_test(flag, user_id, context)

        return False

    def _check_rollout(
        self,
        flag: FeatureFlag,
        user_id: Optional[str],
        context: Optional[dict],
    ) -> bool:
        """Check if user is in rollout percentage.
        
        Args:
            flag: Feature flag.
            user_id: Optional user ID.
            context: Optional context.
        
        Returns:
            True if user is in rollout.
        """
        if flag.rollout_percentage >= 1.0:
            return True
        if flag.rollout_percentage <= 0.0:
            return False

        # Use consistent hashing for stable assignment
        if user_id:
            hash_value = int(hashlib.md5(f"{flag.name}:{user_id}".encode()).hexdigest(), 16)
            threshold = flag.rollout_percentage * (2**32)
            return hash_value < threshold
        else:
            # Random for non-user requests
            return random.random() < flag.rollout_percentage

    def _check_ab_test(
        self,
        flag: FeatureFlag,
        user_id: Optional[str],
        context: Optional[dict],
    ) -> bool:
        """Check if user is in A/B test variant.
        
        Args:
            flag: Feature flag.
            user_id: Optional user ID.
            context: Optional context.
        
        Returns:
            True if user is in test variant.
        """
        if not flag.ab_test_variant:
            return False

        # For A/B testing, we typically enable for 50% of users
        # This is simplified - in practice would support multiple variants
        if user_id:
            hash_value = int(hashlib.md5(f"{flag.name}:{user_id}".encode()).hexdigest(), 16)
            # 50% split for A/B test
            return hash_value % 2 == 0
        else:
            return random.random() < 0.5

    def update_flag(
        self,
        flag_name: str,
        status: Optional[FeatureFlagStatus] = None,
        rollout_percentage: Optional[float] = None,
        ab_test_variant: Optional[str] = None,
    ) -> bool:
        """Update feature flag configuration.
        
        Args:
            flag_name: Feature flag name.
            status: New status (None to keep current).
            rollout_percentage: New rollout percentage (None to keep current).
            ab_test_variant: New A/B test variant (None to keep current).
        
        Returns:
            True if flag was updated, False if not found.
        """
        flag = self._flags.get(flag_name)
        if not flag:
            logger.warning("feature_flag_not_found_for_update", flag_name=flag_name)
            return False

        if status is not None:
            flag.status = status
        if rollout_percentage is not None:
            flag.rollout_percentage = max(0.0, min(1.0, rollout_percentage))
        if ab_test_variant is not None:
            flag.ab_test_variant = ab_test_variant

        logger.info(
            "feature_flag_updated",
            flag_name=flag_name,
            status=flag.status.value,
            rollout_percentage=flag.rollout_percentage,
        )

        return True

    def enable_for_user(self, flag_name: str, user_id: str) -> bool:
        """Enable feature flag for specific user.
        
        Args:
            flag_name: Feature flag name.
            user_id: User ID.
        
        Returns:
            True if flag was updated, False if not found.
        """
        flag = self._flags.get(flag_name)
        if not flag:
            return False

        flag.enabled_for_users.add(user_id)
        flag.disabled_for_users.discard(user_id)

        logger.debug("feature_flag_enabled_for_user", flag_name=flag_name, user_id=user_id)
        return True

    def disable_for_user(self, flag_name: str, user_id: str) -> bool:
        """Disable feature flag for specific user.
        
        Args:
            flag_name: Feature flag name.
            user_id: User ID.
        
        Returns:
            True if flag was updated, False if not found.
        """
        flag = self._flags.get(flag_name)
        if not flag:
            return False

        flag.disabled_for_users.add(user_id)
        flag.enabled_for_users.discard(user_id)

        logger.debug("feature_flag_disabled_for_user", flag_name=flag_name, user_id=user_id)
        return True

    def get_flag(self, flag_name: str) -> Optional[FeatureFlag]:
        """Get feature flag configuration.
        
        Args:
            flag_name: Feature flag name.
        
        Returns:
            FeatureFlag or None if not found.
        """
        return self._flags.get(flag_name)

    def list_flags(self) -> list[FeatureFlag]:
        """List all registered feature flags.
        
        Returns:
            List of all feature flags.
        """
        return list(self._flags.values())

    def kill_switch(self, flag_name: str) -> bool:
        """Emergency kill switch - immediately disable feature.
        
        Args:
            flag_name: Feature flag name.
        
        Returns:
            True if flag was killed, False if not found.
        """
        flag = self._flags.get(flag_name)
        if not flag:
            return False

        flag.status = FeatureFlagStatus.DISABLED
        flag.rollout_percentage = 0.0

        logger.critical("feature_flag_killed", flag_name=flag_name)
        return True


# Global feature flag manager instance
_global_manager: Optional["FeatureFlagManager"] = None


def get_feature_flag_manager() -> "FeatureFlagManager":
    """Get global feature flag manager instance.
    
    Returns:
        Global FeatureFlagManager instance.
    """
    global _global_manager
    if _global_manager is None:
        _global_manager = FeatureFlagManager()
    return _global_manager


def set_feature_flag_manager(manager: "FeatureFlagManager") -> None:
    """Set global feature flag manager instance.
    
    Args:
        manager: FeatureFlagManager instance to use.
    """
    global _global_manager
    _global_manager = manager


def is_feature_enabled(
    flag_name: str,
    user_id: Optional[str] = None,
    context: Optional[dict] = None,
) -> bool:
    """Convenience function to check if feature is enabled.
    
    Args:
        flag_name: Feature flag name.
        user_id: Optional user ID.
        context: Optional context.
    
    Returns:
        True if feature is enabled.
    """
    return get_feature_flag_manager().is_enabled(flag_name, user_id, context)
