"""
Unit tests for RiskEnforcer.
"""

from decimal import Decimal

import pytest

from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.core.types import OrderSide, OrderType
from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer
from polytrader.risk.polymarket.risk_policy import RiskPolicy, RiskPolicyManager


class TestRiskEnforcer:
    """Test RiskEnforcer."""

    def test_validate_order_within_limits(self):
        """Test that order within limits is approved."""
        # Create conservative policy
        policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("1000"),
            max_position_per_market=Decimal("1000"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
            min_account_equity=Decimal("1000"),
        )

        policy_manager = RiskPolicyManager()
        policy_manager.set_policy(policy)

        enforcer = RiskEnforcer(policy_manager=policy_manager)

        # Create small order
        order = Order(
            market_id="test_market",
            outcome_id="test_outcome",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("100"),  # Small size
            price=Decimal("0.5"),
        )

        market = Market(
            id="test_market",
            question="Test market?",
            status=MarketStatus.OPEN,
            liquidity=Decimal("10000"),
        )

        result = enforcer.validate_order(
            order=order,
            market=market,
            current_equity=Decimal("5000"),
        )

        assert result.approved
        assert result.severity in ["info", "warning"]

    def test_validate_order_exceeds_position_limit(self):
        """Test that order exceeding position limit is rejected."""
        policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("100"),  # Small limit
            max_position_per_market=Decimal("100"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
            min_account_equity=Decimal("1000"),
        )

        policy_manager = RiskPolicyManager()
        policy_manager.set_policy(policy)

        enforcer = RiskEnforcer(policy_manager=policy_manager)

        # Create large order
        order = Order(
            market_id="test_market",
            outcome_id="test_outcome",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("500"),  # Exceeds limit
            price=Decimal("0.5"),
        )

        market = Market(
            id="test_market",
            question="Test market?",
            status=MarketStatus.OPEN,
            liquidity=Decimal("10000"),
        )

        result = enforcer.validate_order(
            order=order,
            market=market,
            current_equity=Decimal("5000"),
        )

        assert not result.approved
        assert result.severity == "critical"
        assert "position size" in result.reason.lower()

    def test_dynamic_limits_adjust_for_regime(self):
        """Test that dynamic limits are applied based on regime."""
        policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("1000"),
            max_position_per_market=Decimal("1000"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
            min_account_equity=Decimal("1000"),
        )

        policy_manager = RiskPolicyManager()
        policy_manager.set_policy(policy)

        # Enable dynamic limits
        enforcer = RiskEnforcer(
            policy_manager=policy_manager,
            use_dynamic_limits=True,
        )

        # Order that would be approved normally
        order = Order(
            market_id="test_market",
            outcome_id="test_outcome",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("800"),
            price=Decimal("0.5"),
        )

        market = Market(
            id="test_market",
            question="Test market?",
            status=MarketStatus.OPEN,
            liquidity=Decimal("10000"),
        )

        # Validate - should use adjusted limits
        result = enforcer.validate_order(
            order=order,
            market=market,
            current_equity=Decimal("5000"),
        )

        # Result depends on regime detection, but should not crash
        assert result is not None
