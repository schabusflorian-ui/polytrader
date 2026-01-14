"""Tests for risk manager."""

from decimal import Decimal

import pytest

from polytrader.core import (
    Balance,
    Order,
    OrderSide,
    OrderType,
    Position,
    Quote,
    PositionLimitError,
    RiskLimitError,
)
from polytrader.risk import RiskLimits, RiskManager


@pytest.fixture
def risk_manager() -> RiskManager:
    """Create a risk manager for testing."""
    limits = RiskLimits(
        max_position_size=Decimal("100"),
        max_order_size=Decimal("50"),
        min_order_size=Decimal("1"),
        max_positions=5,
        max_concentration=Decimal("0.25"),
    )
    return RiskManager(limits)


@pytest.fixture
def balance() -> Balance:
    """Create a test balance."""
    return Balance(
        total=Decimal("10000"),
        available=Decimal("10000"),
    )


class TestRiskManager:
    """Tests for RiskManager."""

    def test_initialize(self, risk_manager: RiskManager, balance: Balance) -> None:
        """Test initializing risk manager."""
        risk_manager.initialize(balance, [])

        state = risk_manager.state
        assert state.starting_balance == Decimal("10000")
        assert state.current_balance == Decimal("10000")
        assert state.position_count == 0

    def test_validate_valid_order(
        self, risk_manager: RiskManager, balance: Balance
    ) -> None:
        """Test validating a valid order."""
        risk_manager.initialize(balance, [])

        order = Order(
            market_id="test-market",
            exchange="test",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            size=Decimal("10"),
            price=Decimal("0.50"),
        )

        # Should not raise
        risk_manager.validate_order(order, balance)

    def test_reject_oversized_order(
        self, risk_manager: RiskManager, balance: Balance
    ) -> None:
        """Test rejecting order that exceeds size limit."""
        risk_manager.initialize(balance, [])

        order = Order(
            market_id="test-market",
            exchange="test",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            size=Decimal("100"),  # Exceeds max_order_size of 50
            price=Decimal("0.50"),
        )

        with pytest.raises(RiskLimitError, match="exceeds maximum"):
            risk_manager.validate_order(order, balance)

    def test_reject_undersized_order(
        self, risk_manager: RiskManager, balance: Balance
    ) -> None:
        """Test rejecting order below minimum size."""
        risk_manager.initialize(balance, [])

        order = Order(
            market_id="test-market",
            exchange="test",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            size=Decimal("0.5"),  # Below min_order_size of 1
            price=Decimal("0.50"),
        )

        with pytest.raises(RiskLimitError, match="below minimum"):
            risk_manager.validate_order(order, balance)

    def test_reject_position_limit_exceeded(
        self, risk_manager: RiskManager, balance: Balance
    ) -> None:
        """Test rejecting order that would exceed position limit."""
        risk_manager.initialize(balance, [])

        # Existing position
        current_position = Position(
            market_id="test-market",
            exchange="test",
            size=Decimal("80"),
            average_entry_price=Decimal("0.50"),
        )

        order = Order(
            market_id="test-market",
            exchange="test",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            size=Decimal("30"),  # Would bring total to 110, exceeding 100
            price=Decimal("0.50"),
        )

        with pytest.raises(PositionLimitError, match="exceeds"):
            risk_manager.validate_order(order, balance, current_position)

    def test_calculate_position_size(
        self, risk_manager: RiskManager, balance: Balance
    ) -> None:
        """Test position size calculation."""
        risk_manager.initialize(balance, [])

        size = risk_manager.calculate_position_size(
            market_id="test-market",
            signal_strength=Decimal("0.5"),
            price=Decimal("0.50"),
            balance=balance,
        )

        # Should respect limits
        assert size <= risk_manager.limits.max_order_size
        assert size > 0

    def test_drawdown_tracking(
        self, risk_manager: RiskManager, balance: Balance
    ) -> None:
        """Test drawdown tracking."""
        risk_manager.initialize(balance, [])

        # Simulate loss
        new_balance = Balance(
            total=Decimal("9000"),
            available=Decimal("9000"),
        )
        risk_manager.update_balance(new_balance)

        state = risk_manager.state
        assert state.total_drawdown == Decimal("0.1")  # 10% drawdown

    def test_risk_report(
        self, risk_manager: RiskManager, balance: Balance
    ) -> None:
        """Test risk report generation."""
        risk_manager.initialize(balance, [])

        report = risk_manager.get_risk_report()

        assert "balance" in report
        assert "drawdown" in report
        assert "exposure" in report
        assert "positions" in report
        assert report["balance"]["current"] == 10000.0
