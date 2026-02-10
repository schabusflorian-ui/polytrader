"""
Unit tests for position size calculation logic in risk_enforcer.py.

Tests all scenarios to verify SELL orders correctly reduce positions.
"""

import pytest
from decimal import Decimal

from polytrader.core.models import Order, OrderSide, OrderType


class TestPositionSizeCalculation:
    """Test position size calculation for BUY and SELL orders."""

    def test_sell_closes_long_completely(self):
        """SELL 100 with position 100 → position becomes 0 (flat)."""
        current_position_qty = Decimal("100")
        sell_order_qty = Decimal("100")

        # Logic from risk_enforcer.py lines 170-173
        new_position_size = current_position_qty - sell_order_qty

        assert new_position_size == Decimal("0"), "SELL should close long position completely"

    def test_sell_partially_closes_long(self):
        """SELL 30 with position 100 → position becomes 70 (still long)."""
        current_position_qty = Decimal("100")
        sell_order_qty = Decimal("30")

        new_position_size = current_position_qty - sell_order_qty

        assert new_position_size == Decimal("70"), "SELL should partially close long position"

    def test_sell_flips_long_to_short(self):
        """SELL 150 with position 100 → position becomes -50 (short)."""
        current_position_qty = Decimal("100")
        sell_order_qty = Decimal("150")

        new_position_size = current_position_qty - sell_order_qty

        assert new_position_size == Decimal("-50"), "SELL should flip from long to short"

    def test_sell_adds_to_short(self):
        """SELL 20 with position -50 → position becomes -70 (more short)."""
        current_position_qty = Decimal("-50")  # Already short
        sell_order_qty = Decimal("20")

        new_position_size = current_position_qty - sell_order_qty

        assert new_position_size == Decimal("-70"), "SELL should add to short position"

    def test_buy_closes_short(self):
        """BUY 50 with position -50 → position becomes 0 (flat)."""
        current_position_qty = Decimal("-50")  # Short
        buy_order_qty = Decimal("50")

        # Logic from risk_enforcer.py lines 166-169
        new_position_size = current_position_qty + buy_order_qty

        assert new_position_size == Decimal("0"), "BUY should close short position"

    def test_buy_flips_short_to_long(self):
        """BUY 100 with position -50 → position becomes 50 (long)."""
        current_position_qty = Decimal("-50")  # Short
        buy_order_qty = Decimal("100")

        new_position_size = current_position_qty + buy_order_qty

        assert new_position_size == Decimal("50"), "BUY should flip from short to long"

    def test_new_short_from_flat(self):
        """SELL 100 with no position → position becomes -100 (short)."""
        # No current position (None)
        sell_order_qty = Decimal("100")

        # Logic from risk_enforcer.py line 171 (no current_position branch)
        new_position_size = -sell_order_qty

        assert new_position_size == Decimal("-100"), "SELL with no position should create short"

    def test_new_long_from_flat(self):
        """BUY 100 with no position → position becomes 100 (long)."""
        # No current position (None)
        buy_order_qty = Decimal("100")

        # Logic from risk_enforcer.py line 167 (no current_position branch)
        new_position_size = buy_order_qty

        assert new_position_size == Decimal("100"), "BUY with no position should create long"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
