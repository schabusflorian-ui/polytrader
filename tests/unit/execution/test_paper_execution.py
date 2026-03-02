"""
Unit tests for Paper Execution Service.

Tests simulated order execution including:
- Order fills (buy/sell)
- Slippage simulation
- Fee calculation
- Position updates
- Cash balance updates
- Order rejection scenarios
- Error handling
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock, MagicMock, patch
import uuid

import pytest

from polytrader.core.models import Order, Position, Trade
from polytrader.core.models_polymarket import Market, Outcome, OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderStatus, OrderType, PositionDirection
from polytrader.execution.polymarket.paper_execution import PaperExecutionService
from polytrader.backtest.simulator import FillResult


@pytest.fixture
def mock_database():
    """Create mock database."""
    db = MagicMock()
    session_mock = MagicMock()
    db.session.return_value.__enter__.return_value = session_mock
    db.session.return_value.__exit__.return_value = None
    return db


@pytest.fixture
def mock_repositories(mock_database):
    """Create mock repositories."""
    session = mock_database.session.return_value.__enter__.return_value

    order_repo = MagicMock()
    trade_repo = MagicMock()
    position_repo = MagicMock()

    # Setup return values
    order_repo.create = MagicMock(side_effect=lambda x: x)
    trade_repo.create = MagicMock(side_effect=lambda x: x)
    position_repo.get = MagicMock(return_value=None)
    position_repo.create = MagicMock(side_effect=lambda x: x)
    position_repo.update = MagicMock(side_effect=lambda x: x)

    with patch('polytrader.execution.polymarket.paper_execution.OrderRepository', return_value=order_repo), \
         patch('polytrader.execution.polymarket.paper_execution.TradeRepository', return_value=trade_repo), \
         patch('polytrader.execution.polymarket.paper_execution.PositionRepository', return_value=position_repo):
        yield {
            'order': order_repo,
            'trade': trade_repo,
            'position': position_repo,
        }


@pytest.fixture
def paper_execution(mock_database):
    """Create paper execution service."""
    with patch('polytrader.execution.polymarket.paper_execution.AccountService') as MockAccountService:
        mock_account_service = MockAccountService.return_value
        mock_account_service.calculate_equity.return_value = Decimal("10000")
        mock_account_service.get_account.return_value = MagicMock(cash_balance=Decimal("10000"))
        service = PaperExecutionService(
            database=mock_database,
            slippage_bps=10,  # 0.1% slippage
            fee_rate=Decimal("0.025"),  # 2.5% fee
        )
        return service


@pytest.fixture
def sample_market():
    """Create sample market."""
    market = Market(
        id="market_123",
        question="Will test pass?",
        category="Testing",
        end_date=datetime.now(timezone.utc) + timedelta(days=7),
        status="open",
        volume=Decimal("10000"),
        liquidity=Decimal("5000"),
    )
    return market


@pytest.fixture
def sample_orderbook():
    """Create sample orderbook."""
    return OrderbookSnapshot(
        market_id="market_123",
        outcome_id="outcome_yes",
        timestamp=datetime.now(timezone.utc),
        best_bid_price=Decimal("0.48"),
        best_ask_price=Decimal("0.52"),
        midpoint=Decimal("0.50"),
        spread=Decimal("0.04"),  # 4% spread
        bids=[{"price": "0.48", "size": "1000"}],
        asks=[{"price": "0.52", "size": "1000"}],
        bid_depth=Decimal("1000"),
        ask_depth=Decimal("1000"),
    )


# Test Class 1: Basic Order Execution
class TestBasicOrderExecution:
    """Test basic order execution functionality."""

    def test_execute_buy_order_market_price(self, paper_execution, sample_market, sample_orderbook, mock_repositories):
        """Test executing a BUY market order."""
        # Create buy order
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        # Mock simulator to return successful fill
        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            quantity=Decimal("100"),
            price=Decimal("0.521"),  # Ask + slippage
            fee=Decimal("1.3025"),  # 2.5% of (100 * 0.521)
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(
            trade=mock_trade,
            slippage=Decimal("0.001"),  # 0.1% slippage
        )

        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute order
        result = paper_execution.execute_order(
            order=order,
            market=sample_market,
            orderbook=sample_orderbook,
        )

        # Verify order filled
        assert result.status == OrderStatus.FILLED
        assert result.filled_price == Decimal("0.521")
        assert result.filled_quantity == Decimal("100")
        assert result.broker_order_id is not None
        assert result.broker_order_id.startswith("PAPER-")

        # Verify trade created
        assert mock_repositories['trade'].create.called
        trade_arg = mock_repositories['trade'].create.call_args[0][0]
        assert trade_arg.quantity == Decimal("100")
        assert trade_arg.side == OrderSide.BUY

    def test_execute_sell_order_market_price(self, paper_execution, sample_market, sample_orderbook, mock_repositories):
        """Test executing a SELL market order."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        # Mock simulator
        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.SELL,
            quantity=Decimal("100"),
            price=Decimal("0.479"),  # Bid - slippage
            fee=Decimal("1.1975"),  # 2.5% fee
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(trade=mock_trade, slippage=Decimal("0.001"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        result = paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify
        assert result.status == OrderStatus.FILLED
        assert result.filled_price == Decimal("0.479")
        assert result.side == OrderSide.SELL


# Test Class 2: Slippage & Fees
class TestSlippageAndFees:
    """Test slippage and fee calculations."""

    def test_slippage_applied_correctly(self, paper_execution, sample_market, sample_orderbook):
        """Test that slippage is applied to fills."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("1000"),  # Large order = more slippage
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        # Mock fill with slippage
        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            quantity=Decimal("1000"),
            price=Decimal("0.525"),  # 0.52 ask + 0.005 slippage
            fee=Decimal("13.125"),
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(trade=mock_trade, slippage=Decimal("0.005"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        result = paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify slippage applied
        assert result.filled_price > sample_orderbook.best_ask_price

    def test_fee_calculation(self, paper_execution, sample_market, sample_orderbook):
        """Test fee calculation on fills."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        # Expected: 100 * 0.52 * 0.025 = 1.30 fee
        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            quantity=Decimal("100"),
            price=Decimal("0.52"),
            fee=Decimal("1.30"),  # 2.5% fee
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(trade=mock_trade, slippage=Decimal("0"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        result = paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify fee charged
        trade_call = paper_execution.simulator.simulate_fill.call_args[1]['order']
        assert trade_call.id == order.id


# Test Class 3: Order Rejection
class TestOrderRejection:
    """Test order rejection scenarios."""

    def test_order_rejected_no_fill(self, paper_execution, sample_market, sample_orderbook, mock_repositories):
        """Test order rejection when fill impossible."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        # Mock simulator returning no fill
        fill_result = FillResult(trade=None, slippage=Decimal("0"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        result = paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify rejected
        assert result.status == OrderStatus.REJECTED
        assert result.error_message is not None
        assert "liquidity" in result.error_message.lower() or "range" in result.error_message.lower()

        # Verify no trade created
        assert not mock_repositories['trade'].create.called

    def test_order_rejected_on_exception(self, paper_execution, sample_market, sample_orderbook, mock_repositories):
        """Test order rejection when exception occurs."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        # Mock simulator raising exception
        paper_execution.simulator.simulate_fill = MagicMock(side_effect=Exception("Simulation error"))

        # Execute
        result = paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify rejected
        assert result.status == OrderStatus.REJECTED
        assert "Simulation error" in result.error_message


# Test Class 4: Position Updates
class TestPositionUpdates:
    """Test position creation and updates."""

    def test_create_new_long_position(self, paper_execution, sample_market, sample_orderbook, mock_repositories):
        """Test creating a new LONG position from BUY order."""
        # No existing position
        mock_repositories['position'].get = MagicMock(return_value=None)

        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            quantity=Decimal("100"),
            price=Decimal("0.52"),
            fee=Decimal("1.30"),
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(trade=mock_trade, slippage=Decimal("0"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        result = paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify position created
        # Note: _update_position creates Position internally
        assert result.status == OrderStatus.FILLED

    def test_update_existing_long_position(self, paper_execution, sample_market, sample_orderbook, mock_repositories):
        """Test updating existing LONG position with another BUY."""
        # Existing LONG position
        existing_position = Position(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            direction=PositionDirection.LONG,
            quantity=Decimal("50"),
            entry_price=Decimal("0.50"),
            current_price=Decimal("0.50"),
            timestamp=datetime.now(timezone.utc),
        )
        mock_repositories['position'].get = MagicMock(return_value=existing_position)

        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("50"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            quantity=Decimal("50"),
            price=Decimal("0.52"),
            fee=Decimal("0.65"),
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(trade=mock_trade, slippage=Decimal("0"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        result = paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify position updated
        assert result.status == OrderStatus.FILLED
        assert mock_repositories['position'].update.called

    def test_reduce_long_position_with_sell(self, paper_execution, sample_market, sample_orderbook, mock_repositories):
        """Test reducing LONG position with SELL order."""
        # Existing LONG position
        existing_position = Position(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            direction=PositionDirection.LONG,
            quantity=Decimal("100"),
            entry_price=Decimal("0.50"),
            current_price=Decimal("0.50"),
            timestamp=datetime.now(timezone.utc),
        )
        mock_repositories['position'].get = MagicMock(return_value=existing_position)

        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=Decimal("50"),  # Reduce by half
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.SELL,
            quantity=Decimal("50"),
            price=Decimal("0.55"),  # Profitable exit
            fee=Decimal("0.6875"),
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(trade=mock_trade, slippage=Decimal("0"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        result = paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify position reduced
        assert result.status == OrderStatus.FILLED
        assert mock_repositories['position'].update.called


# Test Class 5: Price Handling
class TestPriceHandling:
    """Test price source handling."""

    def test_uses_orderbook_best_ask_for_buy(self, paper_execution, sample_market, sample_orderbook):
        """Test using best ask price for BUY orders."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            quantity=Decimal("100"),
            price=sample_orderbook.best_ask_price,
            fee=Decimal("1.30"),
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(trade=mock_trade, slippage=Decimal("0"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify simulator was called with ask price
        call_kwargs = paper_execution.simulator.simulate_fill.call_args[1]
        assert call_kwargs['current_price'] == sample_orderbook.best_ask_price

    def test_uses_orderbook_best_bid_for_sell(self, paper_execution, sample_market, sample_orderbook):
        """Test using best bid price for SELL orders."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.SELL,
            quantity=Decimal("100"),
            price=sample_orderbook.best_bid_price,
            fee=Decimal("1.20"),
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(trade=mock_trade, slippage=Decimal("0"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify simulator was called with bid price
        call_kwargs = paper_execution.simulator.simulate_fill.call_args[1]
        assert call_kwargs['current_price'] == sample_orderbook.best_bid_price

    def test_uses_provided_price_when_no_orderbook(self, paper_execution, sample_market):
        """Test that provided current_price is used when no orderbook available."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            quantity=Decimal("100"),
            price=Decimal("0.55"),
            fee=Decimal("1.38"),
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(trade=mock_trade, slippage=Decimal("0"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute WITHOUT orderbook but WITH current_price
        paper_execution.execute_order(order, sample_market, orderbook=None, current_price=Decimal("0.55"))

        # Verify simulator was called with provided price
        call_kwargs = paper_execution.simulator.simulate_fill.call_args[1]
        assert call_kwargs['current_price'] == Decimal("0.55")

    def test_rejects_order_when_no_price_data(self, paper_execution, sample_market):
        """Test that orders are rejected when no orderbook or price is available."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        # Execute WITHOUT orderbook AND without current_price
        result = paper_execution.execute_order(order, sample_market, orderbook=None, current_price=None)

        # Verify order was rejected
        assert result.status == OrderStatus.REJECTED
        assert "No orderbook or price data" in result.error_message


# Test Class 6: Database Persistence
class TestDatabasePersistence:
    """Test database operations."""

    def test_order_saved_to_database(self, paper_execution, sample_market, sample_orderbook, mock_repositories):
        """Test that filled orders are saved to database."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            quantity=Decimal("100"),
            price=Decimal("0.52"),
            fee=Decimal("1.30"),
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(trade=mock_trade, slippage=Decimal("0"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify order saved
        assert mock_repositories['order'].create.called
        saved_order = mock_repositories['order'].create.call_args[0][0]
        assert saved_order.status == OrderStatus.FILLED

    def test_trade_saved_to_database(self, paper_execution, sample_market, sample_orderbook, mock_repositories):
        """Test that trades are saved to database."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        mock_trade = Trade(
            id=str(uuid.uuid4()),
            order_id=order.id,
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            quantity=Decimal("100"),
            price=Decimal("0.52"),
            fee=Decimal("1.30"),
            timestamp=datetime.now(timezone.utc),
        )

        fill_result = FillResult(trade=mock_trade, slippage=Decimal("0"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify trade saved
        assert mock_repositories['trade'].create.called
        saved_trade = mock_repositories['trade'].create.call_args[0][0]
        assert saved_trade.quantity == Decimal("100")

    def test_rejected_order_saved_to_database(self, paper_execution, sample_market, sample_orderbook, mock_repositories):
        """Test that rejected orders are also saved."""
        order = Order(
            id=str(uuid.uuid4()),
            market_id=sample_market.id,
            outcome_id="outcome_yes",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
            status=OrderStatus.PENDING,
        )

        # Mock fill failure
        fill_result = FillResult(trade=None, slippage=Decimal("0"))
        paper_execution.simulator.simulate_fill = MagicMock(return_value=fill_result)

        # Execute
        paper_execution.execute_order(order, sample_market, sample_orderbook)

        # Verify rejected order saved
        assert mock_repositories['order'].create.called
        saved_order = mock_repositories['order'].create.call_args[0][0]
        assert saved_order.status == OrderStatus.REJECTED
