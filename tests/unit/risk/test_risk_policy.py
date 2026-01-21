"""
Unit tests for RiskPolicy and RiskPolicyManager.
"""

from decimal import Decimal
from datetime import timedelta

import pytest

from polytrader.risk.polymarket.risk_policy import RiskPolicy, RiskPolicyManager


class TestRiskPolicy:
    """Test RiskPolicy dataclass."""

    def test_create_risk_policy(self):
        """Test creating a risk policy."""
        policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("1000"),
            max_position_per_market=Decimal("1000"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
        )

        assert policy.max_portfolio_exposure == Decimal("10000")
        assert policy.max_drawdown_threshold == 0.2
        assert policy.max_leverage == 2.0

    def test_policy_validation_success(self):
        """Test that valid policy passes validation."""
        policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("1000"),
            max_position_per_market=Decimal("1000"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
        )

        errors = policy.validate()
        assert len(errors) == 0

    def test_policy_validation_fails_on_invalid_drawdown(self):
        """Test that invalid drawdown threshold fails validation."""
        policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=1.5,  # Invalid: > 1.0
            max_leverage=2.0,
            max_position_size=Decimal("1000"),
            max_position_per_market=Decimal("1000"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
        )

        errors = policy.validate()
        assert len(errors) > 0
        assert any("max_drawdown_threshold" in error for error in errors)

    def test_get_category_limit_uses_default(self):
        """Test that get_category_limit returns default if category not specified."""
        policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("1000"),
            max_position_per_market=Decimal("1000"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
        )

        assert policy.get_category_limit("politics") == Decimal("5000")

    def test_get_category_limit_uses_specific(self):
        """Test that get_category_limit returns category-specific limit."""
        policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("1000"),
            max_position_per_market=Decimal("1000"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
            category_limits={"politics": Decimal("3000")},
        )

        assert policy.get_category_limit("politics") == Decimal("3000")
        assert policy.get_category_limit("sports") == Decimal("5000")


class TestRiskPolicyManager:
    """Test RiskPolicyManager."""

    def test_get_default_policy(self):
        """Test getting default policy."""
        manager = RiskPolicyManager()
        policy = manager.get_active_policy()

        assert policy.policy_id == "default"
        assert policy.enabled

    def test_set_custom_policy(self):
        """Test setting custom policy."""
        manager = RiskPolicyManager()

        custom_policy = RiskPolicy(
            max_portfolio_exposure=Decimal("20000"),
            max_drawdown_threshold=0.15,
            max_leverage=3.0,
            max_position_size=Decimal("2000"),
            max_position_per_market=Decimal("2000"),
            risk_per_trade=0.03,
            max_category_exposure=Decimal("10000"),
            policy_id="aggressive",
        )

        manager.set_policy(custom_policy)
        assert manager.get_policy("aggressive") == custom_policy

    def test_set_active_policy(self):
        """Test changing active policy."""
        manager = RiskPolicyManager()

        custom_policy = RiskPolicy(
            max_portfolio_exposure=Decimal("20000"),
            max_drawdown_threshold=0.15,
            max_leverage=3.0,
            max_position_size=Decimal("2000"),
            max_position_per_market=Decimal("2000"),
            risk_per_trade=0.03,
            max_category_exposure=Decimal("10000"),
            policy_id="aggressive",
        )

        manager.set_policy(custom_policy)
        manager.set_active_policy("aggressive")

        assert manager.get_active_policy().policy_id == "aggressive"

    def test_list_policies(self):
        """Test listing all policies."""
        manager = RiskPolicyManager()
        policies = manager.list_policies()

        assert len(policies) >= 1  # At least default policy
        assert any(p.policy_id == "default" for p in policies)
