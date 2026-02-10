"""
Integration tests for drawdown protection position closure.

Critical validation: positions are actually closed when drawdown threshold is breached.
"""

import pytest
from decimal import Decimal
from unittest.mock import Mock, MagicMock, patch, call

from polytrader.core.models import Account
from polytrader.core.types import OrderSide, OrderType
from polytrader.data.storage.models import PositionModel
from polytrader.risk.polymarket.drawdown_protection import DrawdownProtection, DrawdownStatus
from polytrader.risk.polymarket.max_drawdown_protector import MaximumDrawdownProtector


class TestDrawdownProtectionPositionClosure:
    """Test that drawdown protection actually closes positions when triggered."""

    def test_positions_closed_on_breach(self):
        """Test that positions are closed when drawdown threshold is breached."""
        # Setup mocks
        mock_account_service = Mock()
        mock_execution_service = Mock()
        mock_database = Mock()

        # Create account with high initial equity
        initial_account = Account(
            account_id="test",
            cash=Decimal("10000"),
            equity=Decimal("10000"),
            unrealized_pnl=Decimal("0"),
        )

        # After drawdown, equity drops significantly
        breached_account = Account(
            account_id="test",
            cash=Decimal("7000"),
            equity=Decimal("7000"),  # 30% drawdown
            unrealized_pnl=Decimal("0"),
        )

        mock_account_service.get_account.side_effect = [initial_account, breached_account]

        # Create mock positions
        mock_position_repo = Mock()
        mock_positions = [
            PositionModel(
                id=1,
                market_id="market1",
                outcome_id="outcome1",
                quantity=Decimal("100"),
                current_price=Decimal("0.50"),
            ),
            PositionModel(
                id=2,
                market_id="market2",
                outcome_id="outcome2",
                quantity=Decimal("200"),
                current_price=Decimal("0.45"),
            ),
        ]
        mock_position_repo.get_all_active_positions.return_value = mock_positions

        # Mock market repository
        mock_market_repo = Mock()
        mock_market = Mock()
        mock_market.id = "market1"
        mock_market_repo.get.return_value = mock_market

        # Mock session
        mock_session = MagicMock()
        mock_session.__enter__.return_value = mock_session
        mock_session.__exit__.return_value = None
        mock_database.session.return_value = mock_session

        # Mock repository creation - these will be called with (session)
        with patch('polytrader.data.storage.PositionRepository', return_value=mock_position_repo) as MockPosRepo, \
             patch('polytrader.data.storage.repositories.MarketRepository', return_value=mock_market_repo) as MockMarketRepo:

            # Create protector with 25% hard stop threshold
            drawdown_protection = DrawdownProtection(hard_stop_threshold=0.25)
            protector = MaximumDrawdownProtector(
                drawdown_protection=drawdown_protection,
                account_service=mock_account_service,
                execution_service=mock_execution_service,
                database=mock_database,
                account_id="test",
            )

            # First check - establish baseline
            state1 = protector.check_and_protect()
            assert state1.status == DrawdownStatus.NORMAL
            assert mock_execution_service.execute_order.call_count == 0

            # Second check - trigger breach (30% drawdown > 25% threshold)
            state2 = protector.check_and_protect()

            # Verify breach was detected
            assert state2.status == DrawdownStatus.BREACHED
            assert state2.current_drawdown >= 0.25

            # Verify positions were closed
            # Should have 2 close orders (one per position)
            assert mock_execution_service.execute_order.call_count == 2

            # Verify close orders have correct parameters
            calls = mock_execution_service.execute_order.call_args_list
            assert len(calls) == 2

            # Check first close order
            order1, market1 = calls[0][0]
            assert order1.market_id == "market1"
            assert order1.outcome_id == "outcome1"
            assert order1.side == OrderSide.SELL  # Closing long position
            assert order1.order_type == OrderType.MARKET
            assert order1.quantity == Decimal("100")

    def test_no_closure_without_execution_service(self):
        """Test that positions are NOT closed if execution service is missing."""
        # Setup mocks
        mock_account_service = Mock()
        mock_database = Mock()

        # Create breached account (30% drawdown)
        breached_account = Account(
            account_id="test",
            cash=Decimal("7000"),
            equity=Decimal("7000"),
            unrealized_pnl=Decimal("0"),
        )
        mock_account_service.get_account.return_value = breached_account

        # Create protector WITHOUT execution service
        drawdown_protection = DrawdownProtection(hard_stop_threshold=0.25)
        protector = MaximumDrawdownProtector(
            drawdown_protection=drawdown_protection,
            account_service=mock_account_service,
            execution_service=None,  # No execution service!
            database=mock_database,
            account_id="test",
        )

        # Trigger with initial high equity
        protector.drawdown_protection._peak_equity = Decimal("10000")

        # Check and protect
        state = protector.check_and_protect()

        # Verify breach detected but positions NOT closed (silent failure)
        assert state.status == DrawdownStatus.BREACHED
        # This is the bug: status is BREACHED but positions can't be closed

    def test_positions_not_closed_below_threshold(self):
        """Test that positions are NOT closed when drawdown is below threshold."""
        # Setup mocks
        mock_account_service = Mock()
        mock_execution_service = Mock()
        mock_database = Mock()

        # Create account with minor drawdown (10%)
        initial_account = Account(
            account_id="test",
            cash=Decimal("10000"),
            equity=Decimal("10000"),
            unrealized_pnl=Decimal("0"),
        )

        minor_drawdown_account = Account(
            account_id="test",
            cash=Decimal("9000"),
            equity=Decimal("9000"),  # 10% drawdown
            unrealized_pnl=Decimal("0"),
        )

        mock_account_service.get_account.side_effect = [initial_account, minor_drawdown_account]

        mock_session = MagicMock()
        mock_session.__enter__.return_value = mock_session
        mock_session.__exit__.return_value = None
        mock_database.session.return_value = mock_session

        # Create protector with 25% hard stop threshold
        drawdown_protection = DrawdownProtection(hard_stop_threshold=0.25)
        protector = MaximumDrawdownProtector(
            drawdown_protection=drawdown_protection,
            account_service=mock_account_service,
            execution_service=mock_execution_service,
            database=mock_database,
            account_id="test",
        )

        # First check - establish baseline
        state1 = protector.check_and_protect()

        # Second check - minor drawdown
        state2 = protector.check_and_protect()

        # Verify no breach
        assert state2.status in [DrawdownStatus.NORMAL, DrawdownStatus.WARNING]
        assert state2.current_drawdown < 0.25

        # Verify no position closure
        assert mock_execution_service.execute_order.call_count == 0

    def test_idempotent_closure(self):
        """Test that positions are only closed once, not repeatedly."""
        # Setup mocks
        mock_account_service = Mock()
        mock_execution_service = Mock()
        mock_database = Mock()

        # Breached account
        breached_account = Account(
            account_id="test",
            cash=Decimal("7000"),
            equity=Decimal("7000"),  # 30% drawdown
            unrealized_pnl=Decimal("0"),
        )
        mock_account_service.get_account.return_value = breached_account

        # Create mock positions
        mock_position_repo = Mock()
        mock_positions = [
            PositionModel(
                id=1,
                market_id="market1",
                outcome_id="outcome1",
                quantity=Decimal("100"),
                current_price=Decimal("0.50"),
            ),
        ]
        mock_position_repo.get_all_active_positions.return_value = mock_positions

        # Mock market repository
        mock_market_repo = Mock()
        mock_market = Mock()
        mock_market.id = "market1"
        mock_market_repo.get.return_value = mock_market

        # Mock session
        mock_session = MagicMock()
        mock_session.__enter__.return_value = mock_session
        mock_session.__exit__.return_value = None
        mock_database.session.return_value = mock_session

        with patch('polytrader.data.storage.PositionRepository', return_value=mock_position_repo) as MockPosRepo, \
             patch('polytrader.data.storage.repositories.MarketRepository', return_value=mock_market_repo) as MockMarketRepo:


            # Create protector
            drawdown_protection = DrawdownProtection(hard_stop_threshold=0.25)
            protector = MaximumDrawdownProtector(
                drawdown_protection=drawdown_protection,
                account_service=mock_account_service,
                execution_service=mock_execution_service,
                database=mock_database,
                account_id="test",
            )

            # Set peak equity
            protector.drawdown_protection._peak_equity = Decimal("10000")

            # First check - should close positions
            state1 = protector.check_and_protect()
            assert state1.status == DrawdownStatus.BREACHED
            assert mock_execution_service.execute_order.call_count == 1

            # Second check - should NOT close positions again
            state2 = protector.check_and_protect()
            assert state2.status == DrawdownStatus.BREACHED
            # Still only 1 call (idempotent)
            assert mock_execution_service.execute_order.call_count == 1

    def test_error_handling_continues_closure(self):
        """Test that errors closing one position don't stop closure of others."""
        # Setup mocks
        mock_account_service = Mock()
        mock_execution_service = Mock()
        mock_database = Mock()

        # Breached account
        breached_account = Account(
            account_id="test",
            cash=Decimal("7000"),
            equity=Decimal("7000"),
            unrealized_pnl=Decimal("0"),
        )
        mock_account_service.get_account.return_value = breached_account

        # Create mock positions
        mock_position_repo = Mock()
        mock_positions = [
            PositionModel(
                id=1,
                market_id="market1",
                outcome_id="outcome1",
                quantity=Decimal("100"),
                current_price=Decimal("0.50"),
            ),
            PositionModel(
                id=2,
                market_id="market2",
                outcome_id="outcome2",
                quantity=Decimal("200"),
                current_price=Decimal("0.45"),
            ),
        ]
        mock_position_repo.get_all_active_positions.return_value = mock_positions

        # Mock market repository
        mock_market_repo = Mock()
        mock_market = Mock()
        mock_market.id = "market1"
        mock_market_repo.get.return_value = mock_market

        # First position fails, second succeeds
        mock_execution_service.execute_order.side_effect = [
            Exception("Network error"),  # First position fails
            None,  # Second position succeeds
        ]

        # Mock session
        mock_session = MagicMock()
        mock_session.__enter__.return_value = mock_session
        mock_session.__exit__.return_value = None
        mock_database.session.return_value = mock_session

        with patch('polytrader.data.storage.PositionRepository', return_value=mock_position_repo) as MockPosRepo, \
             patch('polytrader.data.storage.repositories.MarketRepository', return_value=mock_market_repo) as MockMarketRepo:


            # Create protector
            drawdown_protection = DrawdownProtection(hard_stop_threshold=0.25)
            protector = MaximumDrawdownProtector(
                drawdown_protection=drawdown_protection,
                account_service=mock_account_service,
                execution_service=mock_execution_service,
                database=mock_database,
                account_id="test",
            )

            # Set peak equity
            protector.drawdown_protection._peak_equity = Decimal("10000")

            # Trigger breach
            state = protector.check_and_protect()

            # Verify breach detected
            assert state.status == DrawdownStatus.BREACHED

            # Verify both positions were attempted (error didn't stop iteration)
            assert mock_execution_service.execute_order.call_count == 2

    def test_lifecycle_manager_integration(self):
        """Test that lifecycle manager is notified of stop-loss trigger."""
        # Setup mocks
        mock_account_service = Mock()
        mock_execution_service = Mock()
        mock_database = Mock()
        mock_lifecycle_manager = Mock()

        # Breached account
        breached_account = Account(
            account_id="test",
            cash=Decimal("7000"),
            equity=Decimal("7000"),
            unrealized_pnl=Decimal("0"),
        )
        mock_account_service.get_account.return_value = breached_account

        # Create mock position
        mock_position_repo = Mock()
        mock_position = PositionModel(
            id=1,
            market_id="market1",
            outcome_id="outcome1",
            quantity=Decimal("100"),
            current_price=Decimal("0.50"),
        )
        mock_position_repo.get_all_active_positions.return_value = [mock_position]

        # Mock market repository
        mock_market_repo = Mock()
        mock_market = Mock()
        mock_market.id = "market1"
        mock_market_repo.get.return_value = mock_market

        # Mock session
        mock_session = MagicMock()
        mock_session.__enter__.return_value = mock_session
        mock_session.__exit__.return_value = None
        mock_database.session.return_value = mock_session

        with patch('polytrader.data.storage.PositionRepository', return_value=mock_position_repo) as MockPosRepo, \
             patch('polytrader.data.storage.repositories.MarketRepository', return_value=mock_market_repo) as MockMarketRepo:


            # Create protector with lifecycle manager
            drawdown_protection = DrawdownProtection(hard_stop_threshold=0.25)
            protector = MaximumDrawdownProtector(
                drawdown_protection=drawdown_protection,
                account_service=mock_account_service,
                execution_service=mock_execution_service,
                database=mock_database,
                account_id="test",
                lifecycle_manager=mock_lifecycle_manager,
            )

            # Set peak equity
            protector.drawdown_protection._peak_equity = Decimal("10000")

            # Trigger breach
            protector.check_and_protect()

            # Verify lifecycle manager was called
            mock_lifecycle_manager.trigger_stop_loss.assert_called_once()
            call_args = mock_lifecycle_manager.trigger_stop_loss.call_args
            position_id = call_args[0][0]
            assert position_id == "market1_outcome1"
