"""Integration tests for critical bug fixes.

Tests for the 3 confirmed critical bugs from production readiness audit:
1. Enhanced validation fails silently (execution_service.py:843-857) - FIXED
2. Division by zero in Kelly (kelly/engine.py:579, 1050) - ALREADY GUARDED
3. Emergency halt not persistent (max_drawdown_protector.py:79) - ALREADY PERSISTENT

Each test verifies the fix is working correctly.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch, AsyncMock

from polytrader.core.models import Order, Account
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide, OrderStatus, OrderType
from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.max_drawdown_protector import MaximumDrawdownProtector
from polytrader.data.storage.repositories import SystemStateRepository


class TestEnhancedValidationFailure:
    """Test Bug #1 Fix: Enhanced validation must BLOCK orders on failure."""

    def test_enhanced_validation_exception_blocks_order(self):
        """Test that enhanced validation failure blocks order (approved=False).

        Bug: Previously returned approved=True on validation failure.
        Fix: Now returns approved=False with critical severity.
        """
        # Setup
        mock_database = MagicMock()
        session_mock = MagicMock()
        mock_database.session.return_value.__enter__.return_value = session_mock
        mock_database.session.return_value.__exit__.return_value = None

        execution_service = PolymarketExecutionService(
            database=mock_database,
            account_service=MagicMock(),
        )

        # Create test order
        order = Order(
            id="test_order_1",
            market_id="market_1",
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )

        # Create test market
        market = Market(
            id="market_1",
            question="Test market?",
            category="Testing",
            end_date=datetime.now(timezone.utc) + timedelta(days=7),
            status="open",
            volume=Decimal("10000"),
            liquidity=Decimal("5000"),
        )

        # Mock risk enforcer to throw exception in enhanced validation
        with patch.object(
            execution_service,
            '_validate_order_risk',
            side_effect=Exception("Enhanced validation system error")
        ):
            # Attempt to execute order
            from polytrader.risk.polymarket.risk_enforcer import RiskLimitExceededError

            with pytest.raises(RiskLimitExceededError) as exc_info:
                execution_service.execute_order(order, market)

            # Verify error message indicates enhanced validation failure
            assert "Enhanced validation failed" in str(exc_info.value)

            # Verify order was NOT executed (still pending)
            assert order.status == OrderStatus.PENDING

            print("✅ Bug #1 Fix Verified: Enhanced validation failure blocks order")

    def test_enhanced_validation_success_allows_order(self):
        """Test that successful enhanced validation allows order through."""
        # Setup
        mock_database = MagicMock()
        session_mock = MagicMock()
        mock_database.session.return_value.__enter__.return_value = session_mock
        mock_database.session.return_value.__exit__.return_value = None

        execution_service = PolymarketExecutionService(
            database=mock_database,
            account_service=MagicMock(),
        )

        order = Order(
            id="test_order_2",
            market_id="market_1",
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )

        market = Market(
            id="market_1",
            question="Test market?",
            category="Testing",
            end_date=datetime.now(timezone.utc) + timedelta(days=7),
            status="open",
            volume=Decimal("10000"),
            liquidity=Decimal("5000"),
        )

        # Mock successful validation
        from polytrader.risk.polymarket.risk_enforcer import RiskValidationResult

        with patch.object(
            execution_service,
            '_validate_order_risk',
            return_value=RiskValidationResult(
                approved=True,
                reason="Order passes all risk checks",
                warnings=[],
                severity="info",
            )
        ):
            # Mock paper execution to prevent actual trade
            with patch.object(
                execution_service,
                'paper_execution_service',
                MagicMock()
            ) as mock_paper:
                mock_paper.execute_order.return_value = order

                # Execute should succeed
                result = execution_service.execute_order(order, market)

                # Verify execution was attempted
                assert mock_paper.execute_order.called

                print("✅ Enhanced validation allows valid orders")


class TestKellyDivisionByZero:
    """Test Bug #2 Fix: Kelly engine guards against division by zero."""

    def test_zero_entry_price_returns_zero_position(self):
        """Test that entry_price=0 returns zero position size.

        Bug: Could cause division by zero at line 579.
        Fix: Guard at line 580-596 checks price and returns zero position.
        """
        # Setup Kelly engine
        from polytrader.risk.polymarket.kelly.config import KellyConfig

        config = KellyConfig()
        engine = KellyBetSizingEngine(
            config=config,
            database=MagicMock(),
        )

        # Create request with effective_entry_price = 0
        from polytrader.risk.polymarket.kelly.models import BetSizingRequest

        request = BetSizingRequest(
            market=MagicMock(id="market_1", category="Sports"),
            win_probability=0.6,
            edge=0.1,
            effective_entry_price=Decimal("0"),  # Zero price - should trigger guard
            account_equity=Decimal("10000"),
            confidence=0.8,
        )

        # Calculate position size
        result = engine.calculate_position_size(request)

        # Verify zero position returned
        assert result.shares == Decimal("0"), "Should return zero shares for zero price"
        assert result.capital == Decimal("0"), "Should return zero capital for zero price"
        assert "invalid_entry_price" in result.warnings or result.metadata.get("reason") == "invalid_entry_price"

        print("✅ Bug #2 Fix Verified: Zero entry price returns zero position")

    def test_tiny_entry_price_returns_zero_position(self):
        """Test that entry_price < 0.01 returns zero position.

        Guard at line 580 checks: effective_entry_price < Decimal("0.01")
        """
        from polytrader.risk.polymarket.kelly.config import KellyConfig
        from polytrader.risk.polymarket.kelly.models import BetSizingRequest

        config = KellyConfig()
        engine = KellyBetSizingEngine(config=config, database=MagicMock())

        request = BetSizingRequest(
            market=MagicMock(id="market_1", category="Sports"),
            win_probability=0.6,
            edge=0.1,
            effective_entry_price=Decimal("0.005"),  # Too small - should trigger guard
            account_equity=Decimal("10000"),
            confidence=0.8,
        )

        result = engine.calculate_position_size(request)

        assert result.shares == Decimal("0"), "Should return zero shares for tiny price"
        assert "invalid_entry_price" in result.warnings or result.metadata.get("reason") == "invalid_entry_price"

        print("✅ Bug #2 Fix Verified: Tiny entry price returns zero position")

    def test_expected_payoff_guards_against_invalid_prices(self):
        """Test that _calculate_expected_payoff guards against price <= 0 and price >= 1.

        Bug: Line 1077 could cause division by zero: win_payoff = (1.0 - price) / price
        Fix: Guard at line 1069-1075 checks price bounds and returns 0.0.
        """
        from polytrader.risk.polymarket.kelly.config import KellyConfig

        config = KellyConfig()
        engine = KellyBetSizingEngine(config=config, database=MagicMock())

        # Test price = 0
        payoff_zero = engine._calculate_expected_payoff(Decimal("0"), win_probability=0.6)
        assert payoff_zero == 0.0, "Should return 0.0 for price=0"

        # Test price < 0
        payoff_negative = engine._calculate_expected_payoff(Decimal("-0.1"), win_probability=0.6)
        assert payoff_negative == 0.0, "Should return 0.0 for negative price"

        # Test price = 1
        payoff_one = engine._calculate_expected_payoff(Decimal("1.0"), win_probability=0.6)
        assert payoff_one == 0.0, "Should return 0.0 for price=1"

        # Test price > 1
        payoff_above_one = engine._calculate_expected_payoff(Decimal("1.5"), win_probability=0.6)
        assert payoff_above_one == 0.0, "Should return 0.0 for price>1"

        # Test valid price (should work)
        payoff_valid = engine._calculate_expected_payoff(Decimal("0.5"), win_probability=0.6)
        assert payoff_valid != 0.0, "Should return non-zero for valid price"

        print("✅ Bug #2 Fix Verified: Expected payoff guards against invalid prices")


class TestEmergencyHaltPersistence:
    """Test Bug #3 Fix: Emergency halt is now persistent in database."""

    def test_emergency_halt_persists_to_database(self):
        """Test that emergency halt state is stored in database via SystemStateRepository.

        Bug: Previously stored in-memory only (self._emergency_halt = False).
        Fix: Now uses SystemStateRepository to persist to database (line 345-349).
        """
        # Setup
        mock_database = MagicMock()
        session_mock = MagicMock()
        mock_database.session.return_value.__enter__.return_value = session_mock
        mock_database.session.return_value.__exit__.return_value = None

        # Mock SystemStateRepository
        mock_repo = MagicMock(spec=SystemStateRepository)

        with patch('polytrader.risk.polymarket.max_drawdown_protector.SystemStateRepository', return_value=mock_repo):
            protector = MaximumDrawdownProtector(
                database=mock_database,
                account_service=MagicMock(),
                execution_service=MagicMock(),
                require_execution_service=False,  # For testing
            )

            # Trigger emergency halt
            protector._set_emergency_halt(True, reason="Test emergency halt")

            # Verify SystemStateRepository.set_bool was called
            mock_repo.set_bool.assert_called_once()
            call_args = mock_repo.set_bool.call_args

            # Verify parameters: key="emergency_halt", value=True
            assert call_args[0][0] == "emergency_halt", "Should set emergency_halt key"
            assert call_args[0][1] is True, "Should set value to True"

            print("✅ Bug #3 Fix Verified: Emergency halt persists to database")

    def test_emergency_halt_reads_from_database(self):
        """Test that emergency halt state is read from database on check.

        Fix: _get_emergency_halt() reads from SystemStateRepository (line 326-328).
        """
        # Setup
        mock_database = MagicMock()
        session_mock = MagicMock()
        mock_database.session.return_value.__enter__.return_value = session_mock
        mock_database.session.return_value.__exit__.return_value = None

        # Mock SystemStateRepository to return halt=True
        mock_repo = MagicMock(spec=SystemStateRepository)
        mock_repo.get_bool.return_value = True  # Simulate halt active in DB

        with patch('polytrader.risk.polymarket.max_drawdown_protector.SystemStateRepository', return_value=mock_repo):
            protector = MaximumDrawdownProtector(
                database=mock_database,
                account_service=MagicMock(),
                execution_service=MagicMock(),
                require_execution_service=False,
            )

            # Check emergency halt
            is_halted = protector._get_emergency_halt()

            # Verify read from database
            mock_repo.get_bool.assert_called_once_with("emergency_halt", default=False)
            assert is_halted is True, "Should return True when halt active in DB"

            print("✅ Bug #3 Fix Verified: Emergency halt reads from database")

    def test_emergency_halt_survives_restart(self):
        """Test that emergency halt state persists across service restarts.

        Simulates:
        1. Service running, halt triggered
        2. Service restarts (new instance created)
        3. New instance reads halt state from database
        """
        # Setup database mock (shared across instances)
        mock_database = MagicMock()
        session_mock = MagicMock()
        mock_database.session.return_value.__enter__.return_value = session_mock
        mock_database.session.return_value.__exit__.return_value = None

        # Mock repository with persistent state
        halt_state = {"emergency_halt": False}  # Simulated database

        def mock_get_bool(key, default=False):
            return halt_state.get(key, default)

        def mock_set_bool(key, value, **kwargs):
            halt_state[key] = value

        mock_repo = MagicMock(spec=SystemStateRepository)
        mock_repo.get_bool.side_effect = mock_get_bool
        mock_repo.set_bool.side_effect = mock_set_bool

        with patch('polytrader.risk.polymarket.max_drawdown_protector.SystemStateRepository', return_value=mock_repo):
            # Instance 1: Trigger halt
            protector_1 = MaximumDrawdownProtector(
                database=mock_database,
                account_service=MagicMock(),
                execution_service=MagicMock(),
                require_execution_service=False,
            )

            protector_1._set_emergency_halt(True, reason="Drawdown breach")
            assert halt_state["emergency_halt"] is True, "Halt should be set in DB"

            # Simulate restart: Create new instance
            protector_2 = MaximumDrawdownProtector(
                database=mock_database,
                account_service=MagicMock(),
                execution_service=MagicMock(),
                require_execution_service=False,
            )

            # New instance reads halt state from database
            is_halted = protector_2._get_emergency_halt()
            assert is_halted is True, "New instance should read halt=True from DB"

            # Verify trading blocked
            can_trade = protector_2.should_allow_trading()
            assert can_trade is False, "Trading should be blocked after restart"

            print("✅ Bug #3 Fix Verified: Emergency halt survives restart")


if __name__ == "__main__":
    # Run tests
    print("\n" + "="*80)
    print("CRITICAL BUG FIX VALIDATION TESTS")
    print("="*80 + "\n")

    # Test Bug #1: Enhanced Validation
    print("Testing Bug #1: Enhanced Validation Failure Handling")
    print("-" * 80)
    test1 = TestEnhancedValidationFailure()
    test1.test_enhanced_validation_exception_blocks_order()
    test1.test_enhanced_validation_success_allows_order()

    # Test Bug #2: Kelly Division by Zero
    print("\nTesting Bug #2: Kelly Division by Zero Protection")
    print("-" * 80)
    test2 = TestKellyDivisionByZero()
    test2.test_zero_entry_price_returns_zero_position()
    test2.test_tiny_entry_price_returns_zero_position()
    test2.test_expected_payoff_guards_against_invalid_prices()

    # Test Bug #3: Emergency Halt Persistence
    print("\nTesting Bug #3: Emergency Halt Persistence")
    print("-" * 80)
    test3 = TestEmergencyHaltPersistence()
    test3.test_emergency_halt_persists_to_database()
    test3.test_emergency_halt_reads_from_database()
    test3.test_emergency_halt_survives_restart()

    print("\n" + "="*80)
    print("ALL CRITICAL BUG FIXES VALIDATED ✅")
    print("="*80)
