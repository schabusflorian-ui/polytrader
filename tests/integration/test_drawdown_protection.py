"""
Integration tests for drawdown protection.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timedelta

from polytrader.risk.polymarket.drawdown_protection import (
    DrawdownProtection,
    DrawdownStatus,
)

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db


class TestDrawdownProtection:
    """Test drawdown protection functionality."""

    def test_normal_operation(self):
        """Test normal operation when drawdown is low."""
        protection = DrawdownProtection(
            max_drawdown_threshold=0.20,
            hard_stop_threshold=0.25,
        )
        
        # Start with $10,000
        state = protection.update_equity(Decimal("10000"))
        assert state.status == DrawdownStatus.NORMAL
        assert state.current_drawdown == 0.0
        assert protection.should_allow_new_positions(state)
        assert not protection.should_close_positions(state)
        assert protection.get_position_size_multiplier(state) == 1.0

    def test_warning_state(self):
        """Test warning state when approaching threshold."""
        protection = DrawdownProtection(
            max_drawdown_threshold=0.20,
            warning_threshold=0.15,
        )
        
        # Set peak equity
        protection.update_equity(Decimal("10000"))
        
        # Drop to 16% drawdown (between warning and max)
        state = protection.update_equity(Decimal("8400"))
        assert state.status == DrawdownStatus.WARNING
        assert 0.15 <= state.current_drawdown < 0.20
        assert protection.should_allow_new_positions(state)  # Still allow but reduce
        assert protection.should_reduce_positions(state)
        assert protection.get_position_size_multiplier(state) < 1.0

    def test_breach_and_cooldown(self):
        """Test breach of hard stop and cooldown period."""
        protection = DrawdownProtection(
            max_drawdown_threshold=0.20,
            hard_stop_threshold=0.25,
            cooldown_hours=1,  # Short cooldown for testing
        )
        
        # Set peak equity
        protection.update_equity(Decimal("10000"))
        
        # Breach hard stop (26% drawdown)
        state = protection.update_equity(Decimal("7400"))
        assert state.status == DrawdownStatus.BREACHED
        assert state.current_drawdown >= 0.25
        assert not protection.should_allow_new_positions(state)
        assert protection.should_close_positions(state)
        assert protection.get_position_size_multiplier(state) == 0.0
        assert state.positions_closed

    def test_recovery(self):
        """Test recovery from drawdown."""
        protection = DrawdownProtection(
            max_drawdown_threshold=0.20,
            hard_stop_threshold=0.25,
            recovery_threshold=0.15,
            cooldown_hours=1,
        )
        
        # Set peak and breach
        protection.update_equity(Decimal("10000"))
        protection.update_equity(Decimal("7400"))  # Breach
        
        # Recover to 10% drawdown (below recovery threshold)
        state = protection.update_equity(Decimal("9000"))
        # Note: Recovery happens after cooldown expires
        # For this test, we'll manually check recovery logic
        
        # If we set a new peak, breach should reset
        protection.update_equity(Decimal("11000"))  # New peak
        state = protection.update_equity(Decimal("10000"))
        assert state.status == DrawdownStatus.NORMAL or state.status == DrawdownStatus.RECOVERED

    def test_position_size_reduction(self):
        """Test position size reduction during drawdown."""
        protection = DrawdownProtection(
            max_drawdown_threshold=0.20,
            warning_threshold=0.15,
        )
        
        protection.update_equity(Decimal("10000"))
        
        # At 10% drawdown (below warning)
        state = protection.update_equity(Decimal("9000"))
        multiplier = protection.get_position_size_multiplier(state)
        assert multiplier == 1.0  # No reduction
        
        # At 17% drawdown (between warning and max)
        state = protection.update_equity(Decimal("8300"))
        multiplier = protection.get_position_size_multiplier(state)
        assert 0.0 < multiplier < 1.0  # Reduced but not zero
        
        # At 25% drawdown (above max)
        state = protection.update_equity(Decimal("7500"))
        multiplier = protection.get_position_size_multiplier(state)
        assert multiplier == 0.0  # No new positions

    def test_peak_equity_tracking(self):
        """Test that peak equity is tracked correctly."""
        protection = DrawdownProtection()
        
        # Start low
        state = protection.update_equity(Decimal("5000"))
        assert state.peak_equity == Decimal("5000")
        assert state.current_drawdown == 0.0
        
        # Increase equity
        state = protection.update_equity(Decimal("8000"))
        assert state.peak_equity == Decimal("8000")
        assert state.current_drawdown == 0.0
        
        # Drop from peak
        state = protection.update_equity(Decimal("7000"))
        assert state.peak_equity == Decimal("8000")
        assert state.current_drawdown > 0.0
        
        # New peak
        state = protection.update_equity(Decimal("9000"))
        assert state.peak_equity == Decimal("9000")
        assert state.current_drawdown == 0.0
