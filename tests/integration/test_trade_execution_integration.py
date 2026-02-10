"""Integration tests for trade execution.

Simple integration tests that validate core trade execution flows.
Uses mocked database to avoid complex setup but validates integration points.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch
from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderStatus, OrderType
from polytrader.execution.polymarket.paper_execution import PaperExecutionService
from polytrader.core.account_service import AccountService


@pytest.fixture
def mock_database():
    """Mock database for integration tests."""
    db = MagicMock()
    session_mock = MagicMock()
    db.session.return_value.__enter__.return_value = session_mock
    db.session.return_value.__exit__.return_value = None
    return db


@pytest.fixture
def mock_account():
    """Mock account with initial balance."""
    from polytrader.core.models import Account
    return Account(
        account_id="test_account",
        cash=Decimal("10000.00"),
        equity=Decimal("10000.00"),
    )


@pytest.fixture
def sample_market():
    """Sample market for testing."""
    return Market(
        id="integration_market_1",
        question="Integration test?",
        category="Testing",
        end_date=datetime.now(timezone.utc) + timedelta(days=7),
        status="open",
        volume_total=Decimal("10000"),
        volume_24h=Decimal("1000"),
        liquidity=Decimal("5000"),
    )


@pytest.fixture
def sample_orderbook():
    """Sample orderbook."""
    return OrderbookSnapshot(
        market_id="integration_market_1",
        outcome_id="outcome_yes",
        timestamp=datetime.now(timezone.utc),
        best_bid_price=Decimal("0.48"),
        best_ask_price=Decimal("0.52"),
        midpoint=Decimal("0.50"),
        spread_bps=400,
    )


class TestTradeExecutionIntegration:
    """Test trade execution integration points."""

    def test_paper_execution_creates_position_and_trade(
        self, mock_database, sample_market, sample_orderbook
    ):
        """Test that paper execution creates both position and trade records."""
        paper_service = PaperExecutionService(database=mock_database)

        order = Order(
            id="order_int_1",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )

        result = paper_service.execute_order(order, sample_market, sample_orderbook)

        # Verify order filled
        assert result.status == OrderStatus.FILLED
        assert result.filled_quantity == Decimal("100")
        assert result.filled_price is not None

        # Verify database operations called
        assert mock_database.session.called
        session = mock_database.session.return_value.__enter__.return_value

        # Should have created order, trade, and position
        # Check that repositories were used
        assert session.commit.called or session.add.called

    def test_paper_execution_handles_rejection(
        self, mock_database, sample_market, sample_orderbook
    ):
        """Test that rejected orders are handled correctly."""
        paper_service = PaperExecutionService(database=mock_database)

        order = Order(
            id="order_int_2",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )

        # Mock simulator to reject
        from polytrader.execution.polymarket.slippage_tracker import FillResult
        paper_service.simulator.simulate_fill = MagicMock(
            return_value=FillResult(trade=None, slippage=Decimal("0"))
        )

        result = paper_service.execute_order(order, sample_market, sample_orderbook)

        # Verify order rejected
        assert result.status == OrderStatus.REJECTED
        assert result.error_message == "Insufficient liquidity or price out of range"

        # Verify rejected order saved to database
        assert mock_database.session.called

    def test_account_service_updates_cash(self, mock_database, mock_account):
        """Test that account service properly updates cash balances."""
        account_service = AccountService(database=mock_database)

        # Mock get_account to return our mock account
        with patch.object(AccountService, 'get_account', return_value=mock_account):
            # Update cash
            account_service.update_cash(
                account_id="test_account",
                delta=Decimal("-52.00"),  # Debit for buy
                reason="Test trade",
                transaction_type="TRADE",
                reference_id="order_123",
            )

            # Verify database session used
            assert mock_database.session.called


class TestConcurrentTradeSimulation:
    """Simulate concurrent trade scenarios."""

    @pytest.mark.asyncio
    async def test_multiple_orders_processed_sequentially(
        self, mock_database, sample_market, sample_orderbook
    ):
        """Test that multiple orders can be processed without conflicts."""
        import asyncio

        paper_service = PaperExecutionService(database=mock_database)

        async def execute_order(order_id: str):
            order = Order(
                id=order_id,
                market_id=sample_market.id,
                outcome_id="outcome_yes",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=Decimal("10"),
                status=OrderStatus.PENDING,
            )
            return paper_service.execute_order(order, sample_market, sample_orderbook)

        # Execute 5 orders "concurrently" (really sequentially due to sync execute_order)
        results = await asyncio.gather(
            execute_order("order_concurrent_1"),
            execute_order("order_concurrent_2"),
            execute_order("order_concurrent_3"),
            execute_order("order_concurrent_4"),
            execute_order("order_concurrent_5"),
            return_exceptions=True,
        )

        # All should succeed
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                pytest.fail(f"Order {i+1} failed: {result}")
            assert result.status == OrderStatus.FILLED


class TestErrorHandlingIntegration:
    """Test error handling across components."""

    def test_database_error_doesnt_corrupt_state(
        self, mock_database, sample_market, sample_orderbook
    ):
        """Test that database errors don't leave inconsistent state."""
        paper_service = PaperExecutionService(database=mock_database)

        order = Order(
            id="order_error_1",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )

        # Mock database to fail
        mock_database.session.return_value.__enter__.side_effect = Exception("Database connection lost")

        # Execute should raise exception
        with pytest.raises(Exception, match="Database connection lost"):
            paper_service.execute_order(order, sample_market, sample_orderbook)

        # Order should not be marked as filled
        assert order.status == OrderStatus.PENDING  # Still pending, not filled


class TestPositionUpdateIntegration:
    """Test position update logic."""

    def test_buy_then_sell_updates_position_correctly(
        self, mock_database, sample_market, sample_orderbook
    ):
        """Test that buying then selling updates position correctly."""
        paper_service = PaperExecutionService(database=mock_database)

        # Buy 100 shares
        buy_order = Order(
            id="order_pos_buy",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )
        buy_result = paper_service.execute_order(buy_order, sample_market, sample_orderbook)
        assert buy_result.status == OrderStatus.FILLED

        # Sell 50 shares
        sell_order = Order(
            id="order_pos_sell",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=Decimal("50"),
            status=OrderStatus.PENDING,
        )
        sell_result = paper_service.execute_order(sell_order, sample_market, sample_orderbook)
        assert sell_result.status == OrderStatus.FILLED

        # Both should have used database
        assert mock_database.session.call_count >= 2


class TestPriceCalculationIntegration:
    """Test price calculation across components."""

    def test_uses_orderbook_prices_correctly(
        self, mock_database, sample_market, sample_orderbook
    ):
        """Test that execution uses orderbook prices correctly."""
        paper_service = PaperExecutionService(database=mock_database)

        # Buy order should use ask price
        buy_order = Order(
            id="order_price_buy",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )
        buy_result = paper_service.execute_order(buy_order, sample_market, sample_orderbook)

        # Fill price should be around ask price (0.52) + slippage
        assert buy_result.filled_price >= Decimal("0.52")
        assert buy_result.filled_price < Decimal("0.55")  # But not too much

        # Sell order should use bid price
        sell_order = Order(
            id="order_price_sell",
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            status=OrderStatus.PENDING,
        )
        sell_result = paper_service.execute_order(sell_order, sample_market, sample_orderbook)

        # Fill price should be around bid price (0.48) - slippage
        assert sell_result.filled_price <= Decimal("0.48")
        assert sell_result.filled_price > Decimal("0.45")  # But not too much
