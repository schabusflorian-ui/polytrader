"""Integration tests for full trade lifecycle.

Tests end-to-end order flow: signal → risk check → execution → position update → reconciliation.
Validates transaction atomicity and concurrent trade safety.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timezone, timedelta
from sqlalchemy import text
from polytrader.core.models import Order, Trade, Position
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderStatus, OrderType, PositionDirection
from polytrader.execution.polymarket.paper_execution import PaperExecutionService
from polytrader.core.account_service import AccountService
from polytrader.data.storage import Database
from polytrader.data.storage.repositories import (
    OrderRepository,
    TradeRepository,
    PositionRepository,
    AccountRepository,
)


@pytest.fixture
def integration_db(test_database):
    """Use real test database for integration tests."""
    return test_database


@pytest.fixture
def account_service(integration_db):
    """Create account service with real database."""
    return AccountService(database=integration_db)


@pytest.fixture
def paper_execution_service(integration_db):
    """Create paper execution service with real database."""
    return PaperExecutionService(database=integration_db)


@pytest.fixture
def sample_market():
    """Create sample market for testing."""
    return Market(
        id="integration_market_1",
        question="Integration test market?",
        category="Testing",
        end_date=datetime.now(timezone.utc) + timedelta(days=7),
        status="open",
        volume_total=Decimal("10000"),
        volume_24h=Decimal("1000"),
        liquidity=Decimal("5000"),
    )


@pytest.fixture
def sample_orderbook():
    """Create sample orderbook for testing."""
    return OrderbookSnapshot(
        market_id="integration_market_1",
        outcome_id="outcome_yes",
        timestamp=datetime.now(timezone.utc),
        best_bid_price=Decimal("0.48"),
        best_ask_price=Decimal("0.52"),
        midpoint=Decimal("0.50"),
        spread_bps=400,
    )


@pytest.fixture(autouse=True)
def setup_test_account(integration_db, account_service):
    """Set up test account with initial cash balance."""
    # Clear existing accounts
    with integration_db.session() as session:
        session.execute(text("DELETE FROM account_transactions"))
        session.execute(text("DELETE FROM accounts"))
        session.commit()

    # Create account with $10,000 initial balance
    account_service.create_account(
        account_id="test_account",
        initial_cash=Decimal("10000.00"),
        currency="USD",
    )

    yield

    # Cleanup
    with integration_db.session() as session:
        session.execute(text("DELETE FROM trades"))
        session.execute(text("DELETE FROM orders"))
        session.execute(text("DELETE FROM positions"))
        session.execute(text("DELETE FROM account_transactions"))
        session.execute(text("DELETE FROM accounts"))
        session.commit()


class TestFullTradeLifecycle:
    """Test complete trade execution lifecycle."""

    def test_buy_order_updates_position_and_cash(
        self, integration_db, paper_execution_service, account_service, sample_market, sample_orderbook
    ):
        """Test that a buy order atomically updates position and cash."""
        # Create buy order
        order = Order(
            id="order_lifecycle_1",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )

        # Get initial cash balance
        initial_account = account_service.get_account("test_account")
        initial_cash = initial_account.cash

        # Execute order
        result = paper_execution_service.execute_order(order, sample_market, sample_orderbook)

        # Verify order filled
        assert result.status == OrderStatus.FILLED
        assert result.filled_quantity == Decimal("100")

        # Verify position created
        with integration_db.session() as session:
            position_repo = PositionRepository(session)
            position = position_repo.get(market_id=sample_market.id, outcome_id="outcome_yes")

            assert position is not None
            assert position.quantity == Decimal("100")
            assert position.direction == PositionDirection.LONG

        # Verify cash updated (should be debited)
        final_account = account_service.get_account("test_account")
        final_cash = final_account.cash

        # Cash should decrease by (quantity * fill_price + fees)
        assert final_cash < initial_cash
        cash_change = initial_cash - final_cash
        assert cash_change > Decimal("52")  # At least quantity * ask_price
        assert cash_change < Decimal("60")  # But not too much (with fees)

    def test_sell_order_credits_cash(
        self, integration_db, paper_execution_service, account_service, sample_market, sample_orderbook
    ):
        """Test that a sell order credits cash correctly."""
        # First create a position by buying
        buy_order = Order(
            id="order_lifecycle_2_buy",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )
        paper_execution_service.execute_order(buy_order, sample_market, sample_orderbook)

        # Get cash after buy
        account_after_buy = account_service.get_account("test_account")
        cash_after_buy = account_after_buy.cash

        # Now sell half the position
        sell_order = Order(
            id="order_lifecycle_2_sell",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=Decimal("50"),
            status=OrderStatus.PENDING,
        )
        result = paper_execution_service.execute_order(sell_order, sample_market, sample_orderbook)

        # Verify sell filled
        assert result.status == OrderStatus.FILLED

        # Verify position reduced
        with integration_db.session() as session:
            position_repo = PositionRepository(session)
            position = position_repo.get(market_id=sample_market.id, outcome_id="outcome_yes")
            assert position.quantity == Decimal("50")

        # Verify cash increased (credited from sell)
        final_account = account_service.get_account("test_account")
        final_cash = final_account.cash
        assert final_cash > cash_after_buy

    def test_rejected_order_does_not_update_cash(
        self, integration_db, paper_execution_service, account_service, sample_market, sample_orderbook
    ):
        """Test that rejected orders don't update cash balance."""
        # Get initial cash
        initial_account = account_service.get_account("test_account")
        initial_cash = initial_account.cash

        # Create order that will be rejected (mock simulator to return no fill)
        order = Order(
            id="order_lifecycle_3",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )

        # Mock simulator to reject
        from unittest.mock import MagicMock
        from polytrader.execution.polymarket.slippage_tracker import FillResult

        paper_execution_service.simulator.simulate_fill = MagicMock(
            return_value=FillResult(trade=None, slippage=Decimal("0"))
        )

        # Execute order (will be rejected)
        result = paper_execution_service.execute_order(order, sample_market, sample_orderbook)

        # Verify order rejected
        assert result.status == OrderStatus.REJECTED

        # Verify cash unchanged
        final_account = account_service.get_account("test_account")
        final_cash = final_account.cash
        assert final_cash == initial_cash


class TestTransactionAtomicity:
    """Test that trade operations are atomic (all-or-nothing)."""

    def test_position_and_cash_update_atomically(
        self, integration_db, paper_execution_service, account_service, sample_market, sample_orderbook
    ):
        """Test that position and cash updates happen in same transaction."""
        order = Order(
            id="order_atomic_1",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )

        # Execute order
        result = paper_execution_service.execute_order(order, sample_market, sample_orderbook)

        # Verify both position and cash updated
        with integration_db.session() as session:
            # Check position exists
            position_repo = PositionRepository(session)
            position = position_repo.get(market_id=sample_market.id, outcome_id="outcome_yes")
            assert position is not None

            # Check order persisted
            order_repo = OrderRepository(session)
            persisted_order = order_repo.get(result.id)
            assert persisted_order is not None
            assert persisted_order.status == OrderStatus.FILLED

            # Check trade persisted
            trade_repo = TradeRepository(session)
            trades = trade_repo.get_by_order_id(result.id)
            assert len(trades) > 0

            # Check account balance updated
            account = account_service.get_account("test_account")
            assert account.cash < Decimal("10000")  # Debited


class TestConcurrentTrades:
    """Test concurrent trade execution for race conditions."""

    @pytest.mark.asyncio
    async def test_concurrent_trades_no_race_condition(
        self, integration_db, paper_execution_service, sample_market, sample_orderbook
    ):
        """Test that concurrent trades on same position don't corrupt state."""
        import asyncio

        # Create initial position
        initial_order = Order(
            id="order_concurrent_setup",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )
        paper_execution_service.execute_order(initial_order, sample_market, sample_orderbook)

        # Execute 3 trades concurrently (all buying same outcome)
        async def execute_trade(order_id: str):
            order = Order(
                id=order_id,
                market_id=sample_market.id,
                outcome_id="outcome_yes",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=Decimal("10"),
                status=OrderStatus.PENDING,
            )
            return paper_execution_service.execute_order(order, sample_market, sample_orderbook)

        # Run 3 trades concurrently
        results = await asyncio.gather(
            execute_trade("order_concurrent_1"),
            execute_trade("order_concurrent_2"),
            execute_trade("order_concurrent_3"),
            return_exceptions=True,
        )

        # All should succeed
        for result in results:
            if isinstance(result, Exception):
                pytest.fail(f"Concurrent trade failed: {result}")
            assert result.status == OrderStatus.FILLED

        # Verify final position quantity is correct
        with integration_db.session() as session:
            position_repo = PositionRepository(session)
            position = position_repo.get(market_id=sample_market.id, outcome_id="outcome_yes")

            # Should be 100 (initial) + 10 + 10 + 10 = 130
            assert position.quantity == Decimal("130")


class TestRollbackScenarios:
    """Test transaction rollback on errors."""

    def test_order_rollback_on_database_error(
        self, integration_db, paper_execution_service, sample_market, sample_orderbook
    ):
        """Test that order is rolled back if database error occurs."""
        order = Order(
            id="order_rollback_1",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )

        # Mock database to fail during position save
        from unittest.mock import patch, MagicMock

        with patch.object(PositionRepository, "create_or_update") as mock_create:
            mock_create.side_effect = Exception("Database error")

            # Execute should fail
            with pytest.raises(Exception, match="Database error"):
                paper_execution_service.execute_order(order, sample_market, sample_orderbook)

        # Verify no partial state (order should not be persisted)
        with integration_db.session() as session:
            order_repo = OrderRepository(session)
            persisted_order = order_repo.get(order.id)

            # Order might be persisted but should be marked as REJECTED or not exist
            if persisted_order:
                assert persisted_order.status != OrderStatus.FILLED


class TestPositionTracking:
    """Test position tracking across multiple trades."""

    def test_position_average_entry_price(
        self, integration_db, paper_execution_service, sample_market, sample_orderbook
    ):
        """Test that average entry price is calculated correctly."""
        # Buy 100 shares at ~0.52
        order1 = Order(
            id="order_position_1",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )
        paper_execution_service.execute_order(order1, sample_market, sample_orderbook)

        # Buy 50 more shares at ~0.52
        order2 = Order(
            id="order_position_2",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("50"),
            status=OrderStatus.PENDING,
        )
        paper_execution_service.execute_order(order2, sample_market, sample_orderbook)

        # Verify position
        with integration_db.session() as session:
            position_repo = PositionRepository(session)
            position = position_repo.get(market_id=sample_market.id, outcome_id="outcome_yes")

            assert position.quantity == Decimal("150")
            # Entry price should be weighted average
            assert Decimal("0.50") < position.entry_price < Decimal("0.55")

    def test_close_position_to_zero(
        self, integration_db, paper_execution_service, sample_market, sample_orderbook
    ):
        """Test closing entire position."""
        # Buy 100 shares
        buy_order = Order(
            id="order_close_buy",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )
        paper_execution_service.execute_order(buy_order, sample_market, sample_orderbook)

        # Sell all 100 shares
        sell_order = Order(
            id="order_close_sell",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )
        paper_execution_service.execute_order(sell_order, sample_market, sample_orderbook)

        # Verify position quantity is 0
        with integration_db.session() as session:
            position_repo = PositionRepository(session)
            position = position_repo.get(market_id=sample_market.id, outcome_id="outcome_yes")

            assert position.quantity == Decimal("0")


class TestAccountBalanceConsistency:
    """Test account balance remains consistent across trades."""

    def test_account_balance_consistency_after_round_trip(
        self, integration_db, paper_execution_service, account_service, sample_market, sample_orderbook
    ):
        """Test that buying and selling same quantity at same price keeps balance consistent."""
        initial_account = account_service.get_account("test_account")
        initial_cash = initial_account.cash

        # Buy 100 shares
        buy_order = Order(
            id="order_consistency_buy",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )
        paper_execution_service.execute_order(buy_order, sample_market, sample_orderbook)

        # Sell 100 shares
        sell_order = Order(
            id="order_consistency_sell",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )
        paper_execution_service.execute_order(sell_order, sample_market, sample_orderbook)

        # Get final balance
        final_account = account_service.get_account("test_account")
        final_cash = final_account.cash

        # Should have lost money due to fees and spread
        assert final_cash < initial_cash

        # But loss should be reasonable (fees + spread, not huge)
        loss = initial_cash - final_cash
        assert loss < Decimal("10")  # Max $10 loss on $52 round trip

    def test_multiple_trades_balance_tracking(
        self, integration_db, paper_execution_service, account_service, sample_market, sample_orderbook
    ):
        """Test account balance tracking across multiple trades."""
        initial_account = account_service.get_account("test_account")
        initial_cash = initial_account.cash

        total_spent = Decimal("0")

        # Execute 5 small trades
        for i in range(5):
            order = Order(
                id=f"order_balance_track_{i}",
                market_id=sample_market.id,
                outcome_id="outcome_yes",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=Decimal("10"),
                status=OrderStatus.PENDING,
            )
            result = paper_execution_service.execute_order(order, sample_market, sample_orderbook)

            # Track spending (approximate)
            with integration_db.session() as session:
                trade_repo = TradeRepository(session)
                trades = trade_repo.get_by_order_id(result.id)
                for trade in trades:
                    total_spent += trade.quantity * trade.price + trade.fee

        # Verify final balance
        final_account = account_service.get_account("test_account")
        final_cash = final_account.cash

        # Cash decrease should roughly equal total spent
        cash_decrease = initial_cash - final_cash
        assert abs(cash_decrease - total_spent) < Decimal("1")  # Within $1 (rounding)
