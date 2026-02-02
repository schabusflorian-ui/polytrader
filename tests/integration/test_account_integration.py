"""
Integration tests for account system.

Tests account updates during trade execution, resolution settlement, and reconciliation.
"""

from __future__ import annotations

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db


from decimal import Decimal

import pytest

from polytrader.core.account_reconciliation import AccountReconciliationService
from polytrader.core.account_service import AccountService
from polytrader.core.models import Order, Trade
from polytrader.core.types import OrderSide, OrderStatus
from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
from polytrader.execution.polymarket.paper_execution import PaperExecutionService


@pytest.fixture
def test_database():
    """Create test database."""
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


@pytest.fixture
def paper_execution_service(test_database):
    """Create paper execution service with test database."""
    return PaperExecutionService(database=test_database)


class TestAccountIntegration:
    """Integration tests for account system."""

    def test_trade_execution_updates_account(self, account_service, paper_execution_service, test_database):
        """Test that trade execution updates account cash."""
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
        from datetime import datetime

        # Initialize account
        account_service.initialize_account("test", Decimal("10000"))
        initial_account = account_service.get_account("test")
        assert initial_account.cash == Decimal("10000")

        # Create test market
        market = Market(
            id="test-market",
            question="Test market",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )

        # Create order
        order = Order(
            id="test-order",
            market_id="test-market",
            outcome_id="test-outcome",
            side=OrderSide.BUY,
            quantity=Decimal("100"),
            price=Decimal("0.50"),
        )

        # Execute order (paper trading)
        executed_order = paper_execution_service.execute_order(order, market, current_price=Decimal("0.50"))

        # Verify account was updated
        updated_account = account_service.get_account("test")
        assert updated_account.cash < initial_account.cash  # Cash decreased

        # Verify transaction was logged
        transactions = account_service.get_transaction_history("test", limit=10)
        assert len(transactions) > 0
        assert transactions[0]["transaction_type"] == "TRADE"
        assert transactions[0]["reference_id"] in [executed_order.id, "test-order"]

    def test_multiple_trades_maintain_balance(self, account_service, paper_execution_service, test_database):
        """Test multiple trades maintain correct balance."""
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType

        # Initialize account
        account_service.initialize_account("test", Decimal("10000"))
        initial_cash = Decimal("10000")

        # Create test market
        market = Market(
            id="test-market",
            question="Test market",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )

        # Execute multiple trades
        trades = []
        for i in range(5):
            order = Order(
                id=f"order-{i}",
                market_id="test-market",
                outcome_id="test-outcome",
                side=OrderSide.BUY,
                quantity=Decimal("10"),
                price=Decimal("0.50"),
            )
            executed = paper_execution_service.execute_order(order, market, current_price=Decimal("0.50"))
            if executed.status == OrderStatus.FILLED:
                trades.append(executed)

        # Calculate expected balance
        # Each trade: 10 * 0.50 + fee (2.5% = 0.125) = 5.125
        # 5 trades = 25.625
        expected_cash = initial_cash - (Decimal("5.125") * len(trades))

        # Verify final balance
        final_account = account_service.get_account("test")
        assert abs(final_account.cash - expected_cash) < Decimal("0.01")  # Allow small rounding

    def test_resolution_updates_account(self, account_service, test_database):
        """Test that market resolution updates account."""
        from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository, PositionRepository
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
        from polytrader.data.storage.models import PositionModel

        # Initialize account
        account_service.initialize_account("test", Decimal("10000"))
        initial_account = account_service.get_account("test")

        # Create market and outcome
        with test_database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            position_repo = PositionRepository(session)

            market = Market(
                id="test-market",
                question="Test market",
                status=MarketStatus.RESOLVED,
                market_type=MarketType.BINARY,
                resolved_outcome_id="outcome-yes",
            )
            market_repo.create(market)

            outcome_yes = Outcome(
                id="outcome-yes",
                market_id="test-market",
                name="Yes",
                price=Decimal("0.50"),
                is_winning=True,
            )
            outcome_repo.create(outcome_yes)

            # Create position
            position = PositionModel(
                market_id="test-market",
                outcome_id="outcome-yes",
                quantity=Decimal("100"),
                outcome_token_quantity=Decimal("100"),
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.50"),
            )
            session.add(position)
            session.commit()

        # Simulate resolution
        from polytrader.execution.polymarket.resolution_monitor import ResolutionMonitor

        resolution_monitor = ResolutionMonitor(database=test_database)
        resolution_monitor.check_market_resolution("test-market")

        # Verify account was updated
        updated_account = account_service.get_account("test")
        assert updated_account.cash > initial_account.cash  # Cash increased from resolution

        # Verify transaction was logged
        transactions = account_service.get_transaction_history("test", limit=10)
        resolution_transactions = [t for t in transactions if t["transaction_type"] == "RESOLUTION"]
        assert len(resolution_transactions) > 0

    def test_reconciliation_passes_with_correct_balance(self, account_service, paper_execution_service, test_database):
        """Test reconciliation passes when balance is correct."""
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType

        # Initialize account
        account_service.initialize_account("test", Decimal("10000"))

        # Execute a trade
        market = Market(
            id="test-market",
            question="Test market",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )

        order = Order(
            id="test-order",
            market_id="test-market",
            outcome_id="test-outcome",
            side=OrderSide.BUY,
            quantity=Decimal("100"),
            price=Decimal("0.50"),
        )

        paper_execution_service.execute_order(order, market, current_price=Decimal("0.50"))

        # Reconcile
        reconciliation_service = AccountReconciliationService(database=test_database)
        report = reconciliation_service.reconcile_account("test")

        # Should be balanced (or very close due to rounding)
        assert report.is_balanced or abs(report.balance_discrepancy) < Decimal("0.10")

    def test_transaction_history_tracking(self, account_service, paper_execution_service, test_database):
        """Test that all transactions are tracked in history."""
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType

        # Initialize account
        account_service.initialize_account("test", Decimal("10000"))

        # Execute multiple trades
        market = Market(
            id="test-market",
            question="Test market",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )

        for i in range(3):
            order = Order(
                id=f"order-{i}",
                market_id="test-market",
                outcome_id="test-outcome",
                side=OrderSide.BUY,
                quantity=Decimal("10"),
                price=Decimal("0.50"),
            )
            paper_execution_service.execute_order(order, market, current_price=Decimal("0.50"))

        # Get transaction history
        transactions = account_service.get_transaction_history("test", limit=100)

        # Should have at least 3 trade transactions
        trade_transactions = [t for t in transactions if t["transaction_type"] == "TRADE"]
        assert len(trade_transactions) >= 3

        # Verify transaction details
        for transaction in trade_transactions:
            assert transaction["account_id"] == "test"
            assert transaction["balance_before"] is not None
            assert transaction["balance_after"] is not None
            assert transaction["amount"] < 0  # Negative for BUY orders
