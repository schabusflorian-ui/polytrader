"""
Tests for gas fee modeling in backtesting.
"""

import pytest
from decimal import Decimal

from polytrader.backtest.simulator import Simulator


def test_simulator_with_gas_fees():
    """Test simulator includes gas fees in fee calculation."""
    simulator = Simulator(
        fee_rate=Decimal("0.025"),
        enable_fees=True,
        gas_fee_per_trade=Decimal("0.05"),
    )

    trade_value = Decimal("100")
    total_fee = simulator.calculate_fee(trade_value)

    # Should include trading fee (2.5% of 100 = 2.5) + gas fee (0.05)
    expected_fee = Decimal("2.5") + Decimal("0.05")
    assert total_fee == expected_fee


def test_simulator_without_gas_fees():
    """Test simulator without gas fees."""
    simulator = Simulator(
        fee_rate=Decimal("0.025"),
        enable_fees=True,
        gas_fee_per_trade=Decimal("0"),
    )

    trade_value = Decimal("100")
    total_fee = simulator.calculate_fee(trade_value)

    # Should only include trading fee
    assert total_fee == Decimal("2.5")


def test_simulator_fees_disabled():
    """Test simulator with fees disabled."""
    simulator = Simulator(
        enable_fees=False,
        gas_fee_per_trade=Decimal("0.05"),
    )

    trade_value = Decimal("100")
    total_fee = simulator.calculate_fee(trade_value)

    # Should only include gas fee (fees disabled but gas still applies)
    assert total_fee == Decimal("0.05")
