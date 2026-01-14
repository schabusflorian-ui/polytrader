"""Tests for data repository."""

import pytest
from decimal import Decimal
from datetime import datetime, UTC
from uuid import uuid4

from polytrader.data import SQLiteRepository
from polytrader.core import (
    Market,
    MarketStatus,
    Quote,
    Order,
    OrderSide,
    OrderType,
    OrderStatus,
    Trade,
    Position,
)


@pytest.fixture
async def repository():
    """Create in-memory repository for testing."""
    repo = SQLiteRepository(":memory:")
    await repo.connect()
    await repo.initialize()
    yield repo
    await repo.disconnect()


class TestSQLiteRepository:
    """Tests for SQLiteRepository."""

    @pytest.mark.asyncio
    async def test_connect_disconnect(self) -> None:
        """Test connecting and disconnecting."""
        repo = SQLiteRepository(":memory:")
        await repo.connect()
        assert repo._conn is not None
        await repo.disconnect()
        assert repo._conn is None

    @pytest.mark.asyncio
    async def test_save_and_get_market(self, repository: SQLiteRepository) -> None:
        """Test saving and retrieving a market."""
        market = Market(
            id="test-market",
            exchange="test",
            question="Will it work?",
            description="Test description",
            status=MarketStatus.OPEN,
        )

        await repository.save_market(market)
        retrieved = await repository.get_market("test-market")

        assert retrieved is not None
        assert retrieved.id == market.id
        assert retrieved.exchange == market.exchange
        assert retrieved.question == market.question
        assert retrieved.status == market.status

    @pytest.mark.asyncio
    async def test_get_nonexistent_market(self, repository: SQLiteRepository) -> None:
        """Test getting a market that doesn't exist."""
        retrieved = await repository.get_market("nonexistent")
        assert retrieved is None

    @pytest.mark.asyncio
    async def test_get_markets_with_filters(
        self, repository: SQLiteRepository
    ) -> None:
        """Test getting markets with filters."""
        market1 = Market(
            id="market-1", exchange="exchange-a", question="Q1", status=MarketStatus.OPEN
        )
        market2 = Market(
            id="market-2", exchange="exchange-a", question="Q2", status=MarketStatus.CLOSED
        )
        market3 = Market(
            id="market-3", exchange="exchange-b", question="Q3", status=MarketStatus.OPEN
        )

        await repository.save_market(market1)
        await repository.save_market(market2)
        await repository.save_market(market3)

        # Filter by exchange
        markets = await repository.get_markets(exchange="exchange-a")
        assert len(markets) == 2

        # Filter by status
        markets = await repository.get_markets(status=MarketStatus.OPEN)
        assert len(markets) == 2

        # Filter by both
        markets = await repository.get_markets(
            exchange="exchange-a", status=MarketStatus.OPEN
        )
        assert len(markets) == 1
        assert markets[0].id == "market-1"

    @pytest.mark.asyncio
    async def test_save_and_get_quotes(self, repository: SQLiteRepository) -> None:
        """Test saving and retrieving quotes."""
        # Save market first
        market = Market(
            id="test-market", exchange="test", question="?", status=MarketStatus.OPEN
        )
        await repository.save_market(market)

        # Save quotes
        quote1 = Quote(
            market_id="test-market",
            timestamp=datetime(2024, 1, 1, 12, 0, tzinfo=UTC),
            bid=Decimal("0.49"),
            ask=Decimal("0.51"),
            last=Decimal("0.50"),
        )
        quote2 = Quote(
            market_id="test-market",
            timestamp=datetime(2024, 1, 1, 13, 0, tzinfo=UTC),
            bid=Decimal("0.52"),
            ask=Decimal("0.54"),
            last=Decimal("0.53"),
        )

        await repository.save_quote(quote1)
        await repository.save_quote(quote2)

        # Get quotes
        quotes = await repository.get_quotes("test-market")
        assert len(quotes) == 2
        # Should be sorted by timestamp DESC
        assert quotes[0].last == Decimal("0.53")

    @pytest.mark.asyncio
    async def test_get_latest_quote(self, repository: SQLiteRepository) -> None:
        """Test getting the latest quote."""
        market = Market(
            id="test-market", exchange="test", question="?", status=MarketStatus.OPEN
        )
        await repository.save_market(market)

        quote1 = Quote(
            market_id="test-market",
            timestamp=datetime(2024, 1, 1, 12, 0, tzinfo=UTC),
            bid=Decimal("0.49"),
            ask=Decimal("0.51"),
        )
        quote2 = Quote(
            market_id="test-market",
            timestamp=datetime(2024, 1, 1, 13, 0, tzinfo=UTC),
            bid=Decimal("0.52"),
            ask=Decimal("0.54"),
        )

        await repository.save_quote(quote1)
        await repository.save_quote(quote2)

        latest = await repository.get_latest_quote("test-market")
        assert latest is not None
        assert latest.bid == Decimal("0.52")

    @pytest.mark.asyncio
    async def test_save_and_get_order(self, repository: SQLiteRepository) -> None:
        """Test saving and retrieving orders."""
        order_id = uuid4()
        order = Order(
            id=order_id,
            market_id="test-market",
            exchange="test",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            size=Decimal("10"),
            price=Decimal("0.50"),
            status=OrderStatus.OPEN,
        )

        await repository.save_order(order)
        retrieved = await repository.get_order(order_id)

        assert retrieved is not None
        assert retrieved.id == order_id
        assert retrieved.side == OrderSide.BUY
        assert retrieved.size == Decimal("10")

    @pytest.mark.asyncio
    async def test_get_orders_with_filters(
        self, repository: SQLiteRepository
    ) -> None:
        """Test getting orders with filters."""
        order1 = Order(
            market_id="market-1",
            exchange="test",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            size=Decimal("10"),
            status=OrderStatus.FILLED,
        )
        order2 = Order(
            market_id="market-1",
            exchange="test",
            side=OrderSide.SELL,
            order_type=OrderType.LIMIT,
            size=Decimal("5"),
            price=Decimal("0.60"),
            status=OrderStatus.OPEN,
        )

        await repository.save_order(order1)
        await repository.save_order(order2)

        # Filter by market
        orders = await repository.get_orders(market_id="market-1")
        assert len(orders) == 2

        # Filter by status
        orders = await repository.get_orders(status=OrderStatus.OPEN)
        assert len(orders) == 1
        assert orders[0].side == OrderSide.SELL

    @pytest.mark.asyncio
    async def test_save_and_get_trade(self, repository: SQLiteRepository) -> None:
        """Test saving and retrieving trades."""
        trade = Trade(
            order_id=uuid4(),
            market_id="test-market",
            exchange="test",
            side=OrderSide.BUY,
            size=Decimal("10"),
            price=Decimal("0.50"),
            fee=Decimal("0.005"),
        )

        await repository.save_trade(trade)
        trades = await repository.get_trades("test-market")

        assert len(trades) == 1
        assert trades[0].size == Decimal("10")
        assert trades[0].fee == Decimal("0.005")

    @pytest.mark.asyncio
    async def test_save_and_get_position(self, repository: SQLiteRepository) -> None:
        """Test saving and retrieving positions."""
        position = Position(
            market_id="test-market",
            exchange="test",
            size=Decimal("100"),
            average_entry_price=Decimal("0.50"),
            realized_pnl=Decimal("10"),
        )

        await repository.save_position(position)
        retrieved = await repository.get_position("test-market", "test")

        assert retrieved is not None
        assert retrieved.size == Decimal("100")
        assert retrieved.average_entry_price == Decimal("0.50")

    @pytest.mark.asyncio
    async def test_get_positions_filters_flat(
        self, repository: SQLiteRepository
    ) -> None:
        """Test that get_positions filters out flat positions."""
        position1 = Position(
            market_id="market-1",
            exchange="test",
            size=Decimal("100"),
        )
        position2 = Position(
            market_id="market-2",
            exchange="test",
            size=Decimal("0"),  # Flat
        )

        await repository.save_position(position1)
        await repository.save_position(position2)

        positions = await repository.get_positions()
        assert len(positions) == 1
        assert positions[0].market_id == "market-1"
