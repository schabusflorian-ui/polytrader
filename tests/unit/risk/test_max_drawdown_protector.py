"""
Unit tests for Maximum Drawdown Protector.

Tests drawdown monitoring, automatic position closing, emergency halt,
and recovery detection.
"""

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock
from datetime import datetime, timezone

import pytest

from polytrader.risk.polymarket.max_drawdown_protector import (
    MaximumDrawdownProtector,
)
from polytrader.risk.polymarket.drawdown_protection import (
    DrawdownProtection,
    DrawdownStatus,
)
from polytrader.risk.polymarket.drawdown_protection_error import (
    DrawdownProtectionError,
    PositionClosureError,
)
from polytrader.core.models import Account


# ============================================================================
# FIXTURES
# ============================================================================


@pytest.fixture
def drawdown_protection():
    """DrawdownProtection instance for testing."""
    return DrawdownProtection(
        max_drawdown_threshold=0.20,  # 20% max drawdown
        hard_stop_threshold=0.25,  # 25% hard stop
        cooldown_hours=24,
        recovery_threshold=0.15,
        warning_threshold=0.15,
    )


@pytest.fixture
def mock_account_service():
    """Mock account service for testing."""
    mock = MagicMock()
    account = MagicMock(spec=Account)
    account.equity = Decimal("10000")  # Default equity
    mock.get_account.return_value = account
    return mock


@pytest.fixture
def mock_execution_service():
    """Mock execution service for testing."""
    mock = MagicMock()
    mock.execute_order = MagicMock(return_value=None)
    return mock


@pytest.fixture
def mock_database():
    """Mock database for testing."""
    mock = MagicMock()
    session_mock = MagicMock()
    mock.session.return_value.__enter__.return_value = session_mock
    mock.session.return_value.__exit__.return_value = False
    return mock


@pytest.fixture
def drawdown_protector(
    drawdown_protection, mock_account_service, mock_execution_service, mock_database
):
    """Drawdown protector instance for testing."""
    return MaximumDrawdownProtector(
        drawdown_protection=drawdown_protection,
        account_service=mock_account_service,
        execution_service=mock_execution_service,
        database=mock_database,
        require_execution_service=False,  # Allow testing without real service
    )


# ============================================================================
# TEST NORMAL OPERATION (NO DRAWDOWN)
# ============================================================================


class TestNormalOperation:
    """Test normal drawdown monitoring when no breach occurs."""

    def test_no_drawdown(self, drawdown_protector, mock_account_service):
        """No drawdown should allow trading."""
        # Set current equity > peak (no drawdown)
        account = MagicMock(spec=Account)
        account.equity = Decimal("12000")
        mock_account_service.get_account.return_value = account

        # First call to establish peak
        state = drawdown_protector.check_and_protect()

        assert state.status == DrawdownStatus.NORMAL
        assert drawdown_protector.should_allow_trading() is True
        assert drawdown_protector.is_emergency_halt_active() is False

    def test_small_drawdown_below_threshold(
        self, drawdown_protector, mock_account_service, drawdown_protection
    ):
        """Small drawdown below threshold should allow trading."""
        # Establish peak
        drawdown_protection.update_equity(Decimal("10000"))

        # Set current equity to 10% drawdown
        account = MagicMock(spec=Account)
        account.equity = Decimal("9000")
        mock_account_service.get_account.return_value = account

        state = drawdown_protector.check_and_protect()

        assert state.status in [DrawdownStatus.NORMAL, DrawdownStatus.WARNING]
        assert drawdown_protector.should_allow_trading() is True
        assert drawdown_protector.is_emergency_halt_active() is False


# ============================================================================
# TEST DRAWDOWN BREACH
# ============================================================================


class TestDrawdownBreach:
    """Test behavior when drawdown threshold is breached."""

    def test_drawdown_breach_status_check(
        self, drawdown_protector, mock_account_service, drawdown_protection
    ):
        """Drawdown breach should return BREACHED status and block trading.

        Note: This test focuses on status checking. Position closing mechanics
        are tested in integration tests.
        """
        # Establish peak
        drawdown_protection.update_equity(Decimal("10000"))

        # Set current equity to 26% drawdown (breach hard stop)
        account = MagicMock(spec=Account)
        account.equity = Decimal("7400")
        mock_account_service.get_account.return_value = account

        # Get status without triggering position closure
        state = drawdown_protector.get_status()

        # Should be breached
        assert state.status == DrawdownStatus.BREACHED
        assert state.current_drawdown >= 0.25
        assert drawdown_protector.should_allow_trading() is False

    def test_drawdown_breach_with_no_positions(
        self, drawdown_protector, mock_account_service, drawdown_protection, mock_database
    ):
        """Drawdown breach with no positions should not crash."""
        # Establish peak
        drawdown_protection.update_equity(Decimal("10000"))

        # Mock no open positions
        session = mock_database.session.return_value.__enter__.return_value
        position_repo_mock = MagicMock()
        position_repo_mock.get_all_active_positions.return_value = []

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.PositionRepository",
            return_value=position_repo_mock,
        ):
            # Set current equity to 26% drawdown (breach hard stop)
            account = MagicMock(spec=Account)
            account.equity = Decimal("7400")
            mock_account_service.get_account.return_value = account

            state = drawdown_protector.check_and_protect()

            # Should be breached but not crash
            assert state.status == DrawdownStatus.BREACHED
            assert drawdown_protector.should_allow_trading() is False


# ============================================================================
# TEST EMERGENCY HALT
# ============================================================================


class TestEmergencyHalt:
    """Test emergency halt mechanism for catastrophic failures."""

    def test_emergency_halt_blocks_trading(self, drawdown_protector):
        """Emergency halt should block all trading."""
        # Mock the emergency halt getter to return True
        with patch.object(drawdown_protector, '_get_emergency_halt', return_value=True):
            assert drawdown_protector.should_allow_trading() is False
            assert drawdown_protector.is_emergency_halt_active() is True

    def test_clear_emergency_halt(self, drawdown_protector):
        """Manual clearing of emergency halt should work."""
        # Mock emergency halt as active, then clear it
        with patch.object(drawdown_protector, '_get_emergency_halt', return_value=True):
            # First verify it's active
            assert drawdown_protector.is_emergency_halt_active() is True

        # After clearing, mock it as inactive
        with patch.object(drawdown_protector, '_set_emergency_halt') as mock_set:
            with patch.object(drawdown_protector, '_get_emergency_halt', return_value=False):
                drawdown_protector.clear_emergency_halt()
                # Verify clear was called
                mock_set.assert_called_once_with(False, reason="Manual emergency halt clear")
                assert drawdown_protector.is_emergency_halt_active() is False


# ============================================================================
# TEST RECOVERY
# ============================================================================


class TestRecovery:
    """Test recovery detection and flag reset."""

    def test_recovery_resets_flags(
        self, drawdown_protector, mock_account_service, drawdown_protection, mock_database
    ):
        """Recovery from drawdown should allow trading after cooldown."""
        # Establish peak
        drawdown_protection.update_equity(Decimal("10000"))

        # Mock no positions
        session = mock_database.session.return_value.__enter__.return_value
        position_repo_mock = MagicMock()
        position_repo_mock.get_all_active_positions.return_value = []

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.PositionRepository",
            return_value=position_repo_mock,
        ):
            # First, trigger drawdown (26% - breach hard stop)
            account = MagicMock(spec=Account)
            account.equity = Decimal("7400")
            mock_account_service.get_account.return_value = account

            state = drawdown_protector.check_and_protect()
            assert state.status == DrawdownStatus.BREACHED
            assert drawdown_protector.should_allow_trading() is False

            # Now recover (10% drawdown - below 15% recovery threshold)
            # But will be in cooldown for 24 hours
            account.equity = Decimal("9000")
            state = drawdown_protector.check_and_protect()

            # After recovery, still in cooldown or recovered depending on time
            # For this test, we expect cooldown since time hasn't passed
            assert state.status in [DrawdownStatus.COOLDOWN, DrawdownStatus.RECOVERED]


# ============================================================================
# TEST VALIDATION
# ============================================================================


class TestValidation:
    """Test validation of inputs and configuration."""

    def test_missing_execution_service_raises_error(self, drawdown_protection):
        """Missing execution service should raise validation error."""
        with pytest.raises(DrawdownProtectionError) as exc_info:
            MaximumDrawdownProtector(
                drawdown_protection=drawdown_protection,
                execution_service=None,
                require_execution_service=True,  # This should trigger error
            )

        assert "execution_service is REQUIRED" in str(exc_info.value)


# ============================================================================
# TEST RESET
# ============================================================================


class TestReset:
    """Test state reset functionality."""

    def test_reset_clears_state(
        self, drawdown_protector, mock_account_service, drawdown_protection, mock_database
    ):
        """Reset should clear all protector state."""
        # Establish peak
        drawdown_protection.update_equity(Decimal("10000"))

        # Mock no positions
        session = mock_database.session.return_value.__enter__.return_value
        position_repo_mock = MagicMock()
        position_repo_mock.get_all_active_positions.return_value = []

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.PositionRepository",
            return_value=position_repo_mock,
        ):
            # Trigger drawdown
            account = MagicMock(spec=Account)
            account.equity = Decimal("7900")
            mock_account_service.get_account.return_value = account

            drawdown_protector.check_and_protect()
            assert drawdown_protector.should_allow_trading() is False

            # Reset
            drawdown_protector.reset()

            # Should allow trading after reset
            assert drawdown_protector.should_allow_trading() is True
            assert drawdown_protector.is_emergency_halt_active() is False


# ============================================================================
# TEST DRAWDOWN PROTECTION DIRECTLY
# ============================================================================


class TestDrawdownProtectionDirect:
    """Test DrawdownProtection class directly."""

    def test_no_drawdown(self, drawdown_protection):
        """No drawdown should return NORMAL status."""
        state = drawdown_protection.update_equity(Decimal("10000"))
        assert state.status == DrawdownStatus.NORMAL
        assert state.current_drawdown == 0.0

    def test_small_drawdown_warning(self, drawdown_protection):
        """Small drawdown should trigger WARNING."""
        drawdown_protection.update_equity(Decimal("10000"))  # Set peak
        state = drawdown_protection.update_equity(Decimal("8700"))  # 13% drawdown

        # Depending on warning threshold (15%), this might be WARNING or NORMAL
        assert state.status in [DrawdownStatus.NORMAL, DrawdownStatus.WARNING]
        assert 0.10 < state.current_drawdown < 0.15

    def test_drawdown_breach(self, drawdown_protection):
        """Drawdown breach should trigger BREACHED."""
        drawdown_protection.update_equity(Decimal("10000"))  # Set peak
        state = drawdown_protection.update_equity(Decimal("7400"))  # 26% drawdown

        assert state.status == DrawdownStatus.BREACHED
        assert state.current_drawdown >= 0.25  # hard_stop_threshold

    def test_exactly_at_threshold(self, drawdown_protection):
        """Drawdown exactly at hard stop should trigger breach."""
        drawdown_protection.update_equity(Decimal("10000"))  # Set peak
        state = drawdown_protection.update_equity(Decimal("7500"))  # Exactly 25%

        assert state.status == DrawdownStatus.BREACHED
        assert abs(state.current_drawdown - 0.25) < 0.001

    def test_recovery_after_breach(self, drawdown_protection):
        """Recovery after breach enters cooldown period."""
        drawdown_protection.update_equity(Decimal("10000"))  # Set peak
        drawdown_protection.update_equity(Decimal("7400"))  # 26% breach

        # Recover to 10% drawdown (below recovery threshold of 15%)
        state = drawdown_protection.update_equity(Decimal("9000"))

        # After breach, should be in cooldown (24 hours)
        # At 10% drawdown (below 15% recovery threshold), but still in cooldown period
        assert state.status in [
            DrawdownStatus.RECOVERED,  # If cooldown expired
            DrawdownStatus.COOLDOWN,  # If still in cooldown
        ]

    def test_peak_equity_tracking(self, drawdown_protection):
        """Peak equity should be tracked correctly."""
        state1 = drawdown_protection.update_equity(Decimal("10000"))
        assert state1.peak_equity == Decimal("10000")

        state2 = drawdown_protection.update_equity(Decimal("12000"))
        assert state2.peak_equity == Decimal("12000")

        state3 = drawdown_protection.update_equity(Decimal("11000"))
        assert state3.peak_equity == Decimal("12000")  # Peak doesn't decrease

    def test_zero_peak_equity(self, drawdown_protection):
        """Zero peak equity should be handled."""
        state = drawdown_protection.update_equity(Decimal("0"))
        assert state.peak_equity == Decimal("0")
        assert state.current_drawdown == 0.0

    def test_negative_equity(self, drawdown_protection):
        """Negative equity should be handled (margin debt scenario)."""
        drawdown_protection.update_equity(Decimal("10000"))  # Set peak
        state = drawdown_protection.update_equity(Decimal("-1000"))

        # 110% drawdown (beyond any threshold)
        assert state.current_drawdown > 1.0
        assert state.status == DrawdownStatus.BREACHED


# ============================================================================
# TEST SHOULD_ALLOW_TRADING
# ============================================================================


class TestShouldAllowTrading:
    """Test should_allow_trading logic."""

    def test_normal_allows_trading(self, drawdown_protector):
        """Normal state should allow trading."""
        assert drawdown_protector.should_allow_trading() is True

    def test_emergency_halt_blocks_trading(self, drawdown_protector):
        """Emergency halt should block trading."""
        # Mock the emergency halt getter to return True
        with patch.object(drawdown_protector, '_get_emergency_halt', return_value=True):
            assert drawdown_protector.should_allow_trading() is False

    def test_breached_status_blocks_trading(
        self, drawdown_protector, mock_account_service, drawdown_protection
    ):
        """BREACHED status should block trading."""
        # Establish peak and trigger breach
        drawdown_protection.update_equity(Decimal("10000"))

        # Set current equity to 26% drawdown (breach)
        account = MagicMock(spec=Account)
        account.equity = Decimal("7400")
        mock_account_service.get_account.return_value = account

        assert drawdown_protector.should_allow_trading() is False
