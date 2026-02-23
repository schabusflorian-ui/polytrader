"""
Integration tests for risk enforcement in order execution flow.
"""

from decimal import Decimal

import pytest

from polytrader.core.exceptions import RiskLimitExceededError
from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.core.types import OrderSide, OrderType
from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer
from polytrader.risk.polymarket.risk_policy import RiskPolicy, RiskPolicyManager

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



class TestRiskEnforcementIntegration:
    """Test risk enforcement integration."""

    def test_risk_enforcer_blocks_oversized_order(self):
        """Test that risk enforcer blocks orders exceeding position limits."""
        # Create restrictive policy
        policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("100"),  # Very restrictive
            max_position_per_market=Decimal("100"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
            min_account_equity=Decimal("100"),
        )

        policy_manager = RiskPolicyManager()
        policy_manager.set_policy(policy)

        enforcer = RiskEnforcer(policy_manager=policy_manager)

        # Create oversized order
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

        # Should be rejected
        assert not result.approved
        assert result.severity == "critical"

    def test_risk_enforcer_allows_normal_order(self):
        """Test that risk enforcer allows normal-sized orders."""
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

        # Create normal order
        order = Order(
            market_id="test_market",
            outcome_id="test_outcome",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("100"),  # Within limits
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

        # Should be approved
        assert result.approved

    def test_risk_enforcer_warns_on_category_exposure(self):
        """Test that risk enforcer warns when category exposure exceeds limit."""
        # Order value = 150 * 0.5 = 75. Set category limit below that so we get a warning.
        policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("1000"),
            max_position_per_market=Decimal("1000"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("50"),  # Below order value 75 so warning triggers
            min_account_equity=Decimal("1000"),
        )

        policy_manager = RiskPolicyManager()
        policy_manager.set_policy(policy)

        enforcer = RiskEnforcer(policy_manager=policy_manager)

        # Create order (value 150 * 0.5 = 75 > category limit 50)
        order = Order(
            market_id="test_market",
            outcome_id="test_outcome",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("150"),
            price=Decimal("0.5"),
        )

        market = Market(
            id="test_market",
            question="Test market?",
            status=MarketStatus.OPEN,
            category="politics",
            liquidity=Decimal("10000"),
        )

        result = enforcer.validate_order(
            order=order,
            market=market,
            current_equity=Decimal("5000"),
        )

        # Should have warnings about category exposure (category_exposure 0 + new_exposure 75 > limit 50)
        assert len(result.warnings) > 0
        assert any("category" in w.lower() for w in result.warnings)
