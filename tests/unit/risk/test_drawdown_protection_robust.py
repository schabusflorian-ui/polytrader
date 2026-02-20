"""
Unit tests for robust drawdown protection.

Tests the production-safe implementation that ensures positions
are ALWAYS closeable during drawdown breaches.
"""

import pytest
from decimal import Decimal
from unittest.mock import Mock, MagicMock, patch

from polytrader.core.models import Account
from polytrader.risk.polymarket.drawdown_protection import DrawdownProtection
from polytrader.risk.polymarket.max_drawdown_protector import MaximumDrawdownProtector
from polytrader.risk.polymarket.drawdown_protection_error import (
    DrawdownProtectionError,
    PositionClosureError,
)


class TestDrawdownProtectionRobust:
    """Test robust drawdown protection implementation."""

    def test_requires_execution_service_by_default(self):
        """Test that execution_service is REQUIRED by default (fail fast)."""
        mock_database = Mock()

        # Should raise DrawdownProtectionError when execution_service is None
        with pytest.raises(DrawdownProtectionError) as exc_info:
            MaximumDrawdownProtector(
                execution_service=None,  # Missing execution service!
                database=mock_database,
            )

        # Verify error message is informative
        error_msg = str(exc_info.value)
        assert "execution_service is REQUIRED" in error_msg
        assert "catastrophic losses" in error_msg

    def test_allows_none_execution_service_when_explicitly_disabled(self):
        """Test that execution_service can be None if require_execution_service=False."""
        mock_database = Mock()

        # Should NOT raise when require_execution_service=False
        protector = MaximumDrawdownProtector(
            execution_service=None,
            database=mock_database,
            require_execution_service=False,  # Explicitly allow None
        )

        assert protector.execution_service is None

    def test_raises_on_closure_attempt_without_execution_service(self):
        """Test that attempting closure without execution_service raises exception."""
        mock_account_service = Mock()
        mock_database = MagicMock()  # MagicMock supports context managers better

        # Create breached account
        breached_account = Account(
            account_id="test",
            cash=Decimal("7000"),
            equity=Decimal("7000"),  # 30% drawdown
            unrealized_pnl=Decimal("0"),
        )
        mock_account_service.get_account.return_value = breached_account

        # Create protector WITHOUT execution service (testing mode)
        drawdown_protection = DrawdownProtection(hard_stop_threshold=0.25)
        protector = MaximumDrawdownProtector(
            drawdown_protection=drawdown_protection,
            account_service=mock_account_service,
            execution_service=None,
            database=mock_database,
            require_execution_service=False,  # Allow None for testing
        )

        # Set peak equity to trigger breach
        protector.drawdown_protection._peak_equity = Decimal("10000")

        # Attempting to close positions should raise DrawdownProtectionError
        with patch('polytrader.risk.polymarket.max_drawdown_protector.SystemStateRepository'):
            with pytest.raises(DrawdownProtectionError) as exc_info:
                protector.check_and_protect()

            error_msg = str(exc_info.value)
            assert "execution_service is None" in error_msg
            assert "cannot close positions" in error_msg

    def test_emergency_halt_activated_on_closure_failure(self):
        """Test that emergency halt is activated when position closure fails."""
        mock_account_service = Mock()
        mock_database = MagicMock()  # MagicMock supports context managers better

        # Create breached account
        breached_account = Account(
            account_id="test",
            cash=Decimal("7000"),
            equity=Decimal("7000"),
            unrealized_pnl=Decimal("0"),
        )
        mock_account_service.get_account.return_value = breached_account

        # Create protector without execution service
        drawdown_protection = DrawdownProtection(hard_stop_threshold=0.25)
        protector = MaximumDrawdownProtector(
            drawdown_protection=drawdown_protection,
            account_service=mock_account_service,
            execution_service=None,
            database=mock_database,
            require_execution_service=False,
        )

        # Set peak equity
        protector.drawdown_protection._peak_equity = Decimal("10000")

        # Mock database to track halt state (Bug #3 - database persistence)
        halt_state = {"emergency_halt": False}

        def mock_get_bool(key, default=False):
            return halt_state.get(key, default)

        def mock_set_bool(key, value, **kwargs):
            halt_state[key] = value

        with patch('polytrader.risk.polymarket.max_drawdown_protector.SystemStateRepository') as mock_repo_class:
            mock_repo = Mock()
            mock_repo_class.return_value = mock_repo
            mock_repo.get_bool.side_effect = mock_get_bool
            mock_repo.set_bool.side_effect = mock_set_bool

            # Verify emergency halt is not active initially
            assert protector.is_emergency_halt_active() is False

            # Trigger closure failure
            try:
                protector.check_and_protect()
            except DrawdownProtectionError:
                pass  # Expected

            # Verify emergency halt is now active (set in database)
            assert protector.is_emergency_halt_active() is True

    def test_emergency_halt_blocks_trading(self):
        """Test that emergency halt blocks all trading."""
        mock_account_service = Mock()
        mock_database = MagicMock()  # MagicMock supports context managers better

        # Create protector
        protector = MaximumDrawdownProtector(
            account_service=mock_account_service,
            execution_service=None,
            database=mock_database,
            require_execution_service=False,
        )

        # Initially trading should be allowed (no drawdown)
        account = Account(
            account_id="test",
            cash=Decimal("10000"),
            equity=Decimal("10000"),
            unrealized_pnl=Decimal("0"),
        )
        mock_account_service.get_account.return_value = account
        assert protector.should_allow_trading() is True

        # Mock the SystemStateRepository to return halt=True
        # Note: Bug #3 fix - emergency halt now reads from database, not in-memory
        with patch('polytrader.risk.polymarket.max_drawdown_protector.SystemStateRepository') as mock_repo_class:
            mock_repo = Mock()
            mock_repo_class.return_value = mock_repo
            mock_repo.get_bool.return_value = True

            # Trading should now be blocked
            assert protector.should_allow_trading() is False

    def test_clear_emergency_halt(self):
        """Test that emergency halt can be cleared manually."""
        mock_account_service = Mock()
        mock_database = MagicMock()  # MagicMock supports context managers better

        protector = MaximumDrawdownProtector(
            account_service=mock_account_service,
            execution_service=None,
            database=mock_database,
            require_execution_service=False,
        )

        # Note: Bug #3 fix - emergency halt now reads from database, not in-memory
        with patch('polytrader.risk.polymarket.max_drawdown_protector.SystemStateRepository') as mock_repo_class:
            mock_repo = Mock()
            mock_repo_class.return_value = mock_repo

            # Simulate halt active in database
            mock_repo.get_bool.return_value = True
            assert protector.is_emergency_halt_active() is True

            # Clear emergency halt
            mock_repo.get_bool.return_value = False
            assert protector.is_emergency_halt_active() is False

    def test_successful_initialization_with_execution_service(self):
        """Test that initialization succeeds when execution_service is provided."""
        mock_execution_service = Mock()
        mock_database = MagicMock()  # MagicMock for context manager support

        # Should succeed
        protector = MaximumDrawdownProtector(
            execution_service=mock_execution_service,
            database=mock_database,
        )

        assert protector.execution_service is mock_execution_service

        # Mock the SystemStateRepository to return False (no halt)
        # Note: Bug #3 fix - emergency halt now reads from database with fail-safe behavior
        with patch('polytrader.risk.polymarket.max_drawdown_protector.SystemStateRepository') as mock_repo_class:
            mock_repo = Mock()
            mock_repo_class.return_value = mock_repo
            mock_repo.get_bool.return_value = False

            assert protector.is_emergency_halt_active() is False

    def test_production_configuration_is_safe(self):
        """Test that production configuration enforces safety by default."""
        mock_database = Mock()

        # Production configuration (default) should REQUIRE execution_service
        with pytest.raises(DrawdownProtectionError):
            MaximumDrawdownProtector(
                execution_service=None,
                database=mock_database,
                # require_execution_service=True is the default
            )

        # Verify error message guides users correctly
        try:
            MaximumDrawdownProtector(
                execution_service=None,
                database=mock_database,
            )
        except DrawdownProtectionError as e:
            assert "testing" in str(e).lower()
            assert "require_execution_service=False" in str(e)


class TestPositionClosureError:
    """Test PositionClosureError exception."""

    def test_position_closure_error_basic(self):
        """Test basic PositionClosureError creation."""
        error = PositionClosureError(
            "Failed to close positions",
            total_positions=5,
            closed_successfully=2,
            failed_positions=[(1, "error1"), (2, "error2"), (3, "error3")],
        )

        assert error.total_positions == 5
        assert error.closed_successfully == 2
        assert error.failed_count == 3
        assert len(error.failed_positions) == 3

    def test_position_closure_error_string_representation(self):
        """Test PositionClosureError string representation."""
        error = PositionClosureError(
            "Test error",
            total_positions=10,
            closed_successfully=7,
            failed_positions=[(1, "err1"), (2, "err2"), (3, "err3")],
        )

        error_str = str(error)
        assert "Test error" in error_str
        assert "Total positions: 10" in error_str
        assert "Closed successfully: 7" in error_str
        assert "Failed: 3" in error_str

    def test_position_closure_error_minimal(self):
        """Test PositionClosureError with minimal information."""
        error = PositionClosureError("Simple error")

        assert error.total_positions == 0
        assert error.closed_successfully == 0
        assert error.failed_count == 0
        assert error.failed_positions == []
