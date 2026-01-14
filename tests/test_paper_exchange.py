"""Tests for paper trading exchange."""

from decimal import Decimal

import pytest

from polytrader.core import (
    Market,
    MarketStatus,
    OrderSide,
    OrderStatus,
    Quote,
)
from polytrader.exchanges import PaperExchange


@pytest.fixture
def exchange() -> PaperExchange:
    """Create a paper exchange for testing."""
    return PaperExchange(
        initial_balance=Decimal("10000"),
        fee_rate=Decimal("0.001"),
        slippage=Decimal("0.001"),
    )


@pytest.fixture
def sample_market() -> Market:
    """Create a sample market."""
    return Market(
        id="test-market",
        exchange="paper",
        question="Will this test pass?",
        status=MarketStatus.OPEN,
    )


class TestPaperExchange:
    """Tests for PaperExchange."""

    @pytest.mark.asyncio
    async def test_connect(self, exchange: PaperExchange) -> None:
        """Test connecting to exchange."""
        assert not exchange.is_connected
        await exchange.connect()
        assert exchange.is_connected
        await exchange.disconnect()
        assert not exchange.is_connected

    @pytest.mark.asyncio
    async def test_get_balance(self, exchange: PaperExchange) -> None:
        """Test getting balance."""
        await exchange.connect()
        balance = await exchange.get_balance()
        assert balance.total == Decimal("10000")
        assert balance.available == Decimal("10000")

    @pytest.mark.asyncio
    async def test_add_market(
        self, exchange: PaperExchange, sample_market: Market
    ) -> None:
        """Test adding a market."""
        await exchange.connect()
        exchange.add_market(sample_market)

        markets = await exchange.get_markets()
        assert len(markets) == 1
        assert markets[0].id == "test-market"

    @pytest.mark.asyncio
    async def test_get_quote(
        self, exchange: PaperExchange, sample_market: Market
    ) -> None:
        """Test getting a quote."""
        await exchange.connect()
        exchange.add_market(sample_market)

        quote = await exchange.get_quote("test-market")
        assert quote.market_id == "test-market"
        assert quote.bid is not None
        assert quote.ask is not None

    @pytest.mark.asyncio
    async def test_place_buy_order(
        self, exchange: PaperExchange, sample_market: Market
    ) -> None:
        """Test placing a buy order."""
        await exchange.connect()
        exchange.add_market(sample_market)

        order = await exchange.place_order(
            market_id="test-market",
            side=OrderSide.BUY,
            size=Decimal("10"),
        )

        assert order.status == OrderStatus.FILLED
        assert order.filled_size == Decimal("10")
        assert order.average_fill_price is not None

        # Check balance was updated
        balance = await exchange.get_balance()
        assert balance.available < Decimal("10000")

        # Check position was created
        position = await exchange.get_position("test-market")
        assert position.size == Decimal("10")

    @pytest.mark.asyncio
    async def test_place_sell_order(
        self, exchange: PaperExchange, sample_market: Market
    ) -> None:
        """Test placing a sell order after buying."""
        await exchange.connect()
        exchange.add_market(sample_market)

        # First buy
        await exchange.place_order(
            market_id="test-market",
            side=OrderSide.BUY,
            size=Decimal("10"),
        )

        # Then sell
        order = await exchange.place_order(
            market_id="test-market",
            side=OrderSide.SELL,
            size=Decimal("10"),
        )

        assert order.status == OrderStatus.FILLED

        # Check position is flat
        position = await exchange.get_position("test-market")
        assert position.size == Decimal("0")

    @pytest.mark.asyncio
    async def test_insufficient_funds(
        self, exchange: PaperExchange, sample_market: Market
    ) -> None:
        """Test order rejection with insufficient funds."""
        await exchange.connect()
        exchange.add_market(sample_market)

        from polytrader.core import InsufficientFundsError

        with pytest.raises(InsufficientFundsError):
            await exchange.place_order(
                market_id="test-market",
                side=OrderSide.BUY,
                size=Decimal("100000"),  # Way more than balance
            )

    @pytest.mark.asyncio
    async def test_get_trades(
        self, exchange: PaperExchange, sample_market: Market
    ) -> None:
        """Test getting trade history."""
        await exchange.connect()
        exchange.add_market(sample_market)

        await exchange.place_order(
            market_id="test-market",
            side=OrderSide.BUY,
            size=Decimal("10"),
        )

        trades = await exchange.get_trades("test-market")
        assert len(trades) == 1
        assert trades[0].size == Decimal("10")
        assert trades[0].side == OrderSide.BUY

    @pytest.mark.asyncio
    async def test_reset(
        self, exchange: PaperExchange, sample_market: Market
    ) -> None:
        """Test resetting exchange state."""
        await exchange.connect()
        exchange.add_market(sample_market)

        await exchange.place_order(
            market_id="test-market",
            side=OrderSide.BUY,
            size=Decimal("10"),
        )

        exchange.reset(Decimal("5000"))

        balance = await exchange.get_balance()
        assert balance.total == Decimal("5000")

        positions = await exchange.get_positions()
        assert len(positions) == 0
