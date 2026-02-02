"""
Unit tests for AccountService.

Tests account management, cash updates, equity calculations, and error handling.

NOTE: These tests require a PostgreSQL database with the 'polytrader_test' role.
They are skipped if the database connection fails.
"""

from __future__ import annotations

from decimal import Decimal
import os

import pytest

from polytrader.core.account_service import AccountService
from polytrader.core.exceptions import DataNotFoundError
from polytrader.core.models import Account
from polytrader.core.types import OrderSide
from polytrader.data.storage import Database, get_database


def _can_connect_to_test_db() -> bool:
    """Check if we can connect to the test database."""
    try:
        from polytrader.core.config import get_settings
        settings = get_settings()
        test_url = settings.database_url.replace("polytrader", "polytrader_test")
        db = Database(test_url, echo=False)
        # Try to connect
        with db.session() as session:
            session.execute("SELECT 1")
        return True
    except Exception:
        return False


# Skip all tests in this module if test database is unavailable
pytestmark = pytest.mark.skipif(
    not _can_connect_to_test_db(),
    reason="PostgreSQL test database (polytrader_test role) not available"
)


@pytest.fixture
def test_database():
    """Create test database using PostgreSQL."""
    from polytrader.data.storage import Database
    from polytrader.core.config import get_settings

    settings = get_settings()
    db = Database(settings.database_url.replace("polytrader", "polytrader_test"), echo=False)
    db.create_tables()
    yield db
    db.drop_tables()


@pytest.fixture
def account_service(test_database):
    """Create account service with test database."""
    return AccountService(database=test_database)


class TestAccountService:
    """Test AccountService."""

    def test_get_account_exists(self, account_service):
        """Test getting existing account."""
        # Initialize account
        account_service.initialize_account("test-account", Decimal("10000"))

        # Get account
        account = account_service.get_account("test-account")

        assert account.account_id == "test-account"
        assert account.cash == Decimal("10000")
        assert account.equity == Decimal("10000")

    def test_get_account_not_found(self, account_service):
        """Test getting non-existent account raises error."""
        with pytest.raises(DataNotFoundError):
            account_service.get_account("non-existent")

    def test_initialize_account_new(self, account_service):
        """Test initializing new account."""
        account = account_service.initialize_account("new-account", Decimal("5000"))

        assert account.account_id == "new-account"
        assert account.cash == Decimal("5000")
        assert account.equity == Decimal("5000")

    def test_initialize_account_existing(self, account_service):
        """Test initializing existing account returns it."""
        # Initialize first time
        account1 = account_service.initialize_account("existing", Decimal("10000"))

        # Initialize again (should return existing)
        account2 = account_service.initialize_account("existing", Decimal("20000"))

        assert account2.account_id == "existing"
        assert account2.cash == Decimal("10000")  # Should not change
        assert account1.account_id == account2.account_id

    def test_update_cash_buy_order(self, account_service):
        """Test cash debit on BUY order."""
        # Initialize account
        account_service.initialize_account("test", Decimal("10000"))

        # BUY: 100 shares @ $0.50 + $2.50 fee = $52.50
        trade_cost = Decimal("52.50")
        account = account_service.update_cash("test", -trade_cost, reason="BUY order")

        assert account.cash == Decimal("9947.50")
        assert account.equity == Decimal("9947.50")  # No positions yet

    def test_update_cash_sell_order(self, account_service):
        """Test cash credit on SELL order."""
        # Initialize account
        account_service.initialize_account("test", Decimal("10000"))

        # SELL: 100 shares @ $0.50 - $2.50 fee = $47.50
        trade_proceeds = Decimal("47.50")
        account = account_service.update_cash("test", trade_proceeds, reason="SELL order")

        assert account.cash == Decimal("10047.50")
        assert account.equity == Decimal("10047.50")

    def test_update_cash_negative_balance(self, account_service):
        """Test handling negative cash balance (should warn but allow)."""
        # Initialize account
        account_service.initialize_account("test", Decimal("100"))

        # Try to debit more than available
        account = account_service.update_cash("test", Decimal("-200"), reason="Large trade")

        # Should allow negative (margin/error case)
        assert account.cash == Decimal("-100")

    def test_calculate_equity_no_positions(self, account_service):
        """Test equity calculation with no positions."""
        account_service.initialize_account("test", Decimal("10000"))

        equity = account_service.calculate_equity("test")

        assert equity == Decimal("10000")  # Equity = cash when no positions

    def test_calculate_equity_with_positions(self, account_service, test_database):
        """Test equity calculation with positions."""
        from polytrader.data.storage.repositories import PositionRepository
        from polytrader.data.storage.models import PositionModel

        # Initialize account
        account_service.initialize_account("test", Decimal("10000"))

        # Create position manually
        with test_database.session() as session:
            position_repo = PositionRepository(session)
            position = PositionModel(
                market_id="market-1",
                outcome_id="outcome-1",
                quantity=Decimal("100"),
                outcome_token_quantity=Decimal("100"),
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.60"),
            )
            session.add(position)
            session.commit()

        # Calculate equity
        equity = account_service.calculate_equity("test")

        # Cash: $10,000, Position: 100 * $0.60 = $60
        assert equity == Decimal("10060")

    def test_calculate_equity_multiple_positions(self, account_service, test_database):
        """Test equity with multiple positions."""
        from polytrader.data.storage.repositories import PositionRepository
        from polytrader.data.storage.models import PositionModel

        # Initialize account
        account_service.initialize_account("test", Decimal("10000"))

        # Create multiple positions
        with test_database.session() as session:
            position_repo = PositionRepository(session)

            position1 = PositionModel(
                market_id="market-1",
                outcome_id="outcome-1",
                quantity=Decimal("100"),
                outcome_token_quantity=Decimal("100"),
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.60"),
            )
            position2 = PositionModel(
                market_id="market-2",
                outcome_id="outcome-2",
                quantity=Decimal("200"),
                outcome_token_quantity=Decimal("200"),
                entry_price=Decimal("0.40"),
                current_price=Decimal("0.45"),
            )
            session.add(position1)
            session.add(position2)
            session.commit()

        # Calculate equity
        equity = account_service.calculate_equity("test")

        # Cash: $10,000
        # Position 1: 100 * $0.60 = $60
        # Position 2: 200 * $0.45 = $90
        # Total: $10,150
        assert equity == Decimal("10150")

    def test_get_buying_power(self, account_service):
        """Test buying power calculation."""
        account_service.initialize_account("test", Decimal("10000"))

        buying_power = account_service.get_buying_power("test")

        # Buying power = cash + margin_available
        # Default: $10,000 + $0 = $10,000
        assert buying_power == Decimal("10000")

    def test_update_equity(self, account_service):
        """Test updating equity directly."""
        account_service.initialize_account("test", Decimal("10000"))

        account = account_service.update_equity("test", Decimal("11000"))

        assert account.equity == Decimal("11000")

    def test_calculate_equity_missing_position_price(self, account_service, test_database):
        """Test equity calculation when position price is None."""
        from polytrader.data.storage.repositories import PositionRepository
        from polytrader.data.storage.models import PositionModel

        account_service.initialize_account("test", Decimal("10000"))

        # Create position without current_price
        with test_database.session() as session:
            position = PositionModel(
                market_id="market-1",
                outcome_id="outcome-1",
                quantity=Decimal("100"),
                outcome_token_quantity=Decimal("100"),
                entry_price=Decimal("0.50"),
                current_price=None,  # Missing price
            )
            session.add(position)
            session.commit()

        # Should handle gracefully (skip position with no price)
        equity = account_service.calculate_equity("test")
        assert equity == Decimal("10000")  # Just cash

    def test_calculate_equity_missing_quantity(self, account_service, test_database):
        """Test equity calculation when position quantity is None."""
        from polytrader.data.storage.repositories import PositionRepository
        from polytrader.data.storage.models import PositionModel

        account_service.initialize_account("test", Decimal("10000"))

        # Create position without quantity
        with test_database.session() as session:
            position = PositionModel(
                market_id="market-1",
                outcome_id="outcome-1",
                quantity=Decimal("100"),
                outcome_token_quantity=None,  # Missing quantity
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.60"),
            )
            session.add(position)
            session.commit()

        # Should handle gracefully
        equity = account_service.calculate_equity("test")
        assert equity == Decimal("10000")  # Just cash

    def test_multiple_cash_updates(self, account_service):
        """Test multiple sequential cash updates."""
        account_service.initialize_account("test", Decimal("10000"))

        # Update 1: Debit $100
        account1 = account_service.update_cash("test", Decimal("-100"), reason="Trade 1")
        assert account1.cash == Decimal("9900")

        # Update 2: Credit $50
        account2 = account_service.update_cash("test", Decimal("50"), reason="Trade 2")
        assert account2.cash == Decimal("9950")

        # Update 3: Debit $25
        account3 = account_service.update_cash("test", Decimal("-25"), reason="Trade 3")
        assert account3.cash == Decimal("9925")

    def test_equity_recalculation_after_cash_update(self, account_service):
        """Test that equity is recalculated after cash update."""
        account_service.initialize_account("test", Decimal("10000"))

        # Update cash
        account = account_service.update_cash("test", Decimal("-100"), reason="Test")

        # Equity should be recalculated
        assert account.equity == Decimal("9900")  # Updated cash (no positions)
