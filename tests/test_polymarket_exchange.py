"""Tests for Polymarket exchange (mocked)."""

import pytest
from decimal import Decimal
from unittest.mock import AsyncMock, patch, MagicMock

from polytrader.exchanges import PolymarketExchange
from polytrader.core import OrderSide, OrderType, OrderStatus


@pytest.fixture
def exchange() -> PolymarketExchange:
    """Create Polymarket exchange for testing."""
    return PolymarketExchange(
        api_key="test-key",
        api_secret="test-secret",
        passphrase="test-pass",
    )


class TestPolymarketExchange:
    """Tests for PolymarketExchange."""

    def test_exchange_name(self, exchange: PolymarketExchange) -> None:
        """Test exchange name."""
        assert exchange.name == "polymarket"

    def test_not_connected_initially(self, exchange: PolymarketExchange) -> None:
        """Test exchange is not connected initially."""
        assert not exchange.is_connected

    @pytest.mark.asyncio
    async def test_connect_disconnect(self, exchange: PolymarketExchange) -> None:
        """Test connection lifecycle."""
        assert not exchange.is_connected

        await exchange.connect()
        assert exchange.is_connected
        assert exchange._client is not None

        await exchange.disconnect()
        assert not exchange.is_connected
        assert exchange._client is None

    @pytest.mark.asyncio
    async def test_get_markets(self, exchange: PolymarketExchange) -> None:
        """Test getting markets with mocked response."""
        await exchange.connect()

        mock_response = [
            {
                "condition_id": "market-1",
                "question": "Will it rain tomorrow?",
                "description": "Weather prediction market",
                "closed": False,
                "resolved": False,
            },
            {
                "condition_id": "market-2",
                "question": "Will team A win?",
                "description": "Sports market",
                "closed": True,
                "resolved": False,
            },
        ]

        with patch.object(exchange, "_request", return_value=mock_response):
            markets = await exchange.get_markets()

            assert len(markets) == 2
            assert markets[0].id == "market-1"
            assert markets[0].question == "Will it rain tomorrow?"
            assert markets[1].status.value == "closed"

        await exchange.disconnect()

    @pytest.mark.asyncio
    async def test_get_quote(self, exchange: PolymarketExchange) -> None:
        """Test getting a quote with mocked response."""
        await exchange.connect()

        mock_response = {
            "bids": [{"price": "0.45", "size": "100"}],
            "asks": [{"price": "0.55", "size": "100"}],
        }

        with patch.object(exchange, "_request", return_value=mock_response):
            quote = await exchange.get_quote("market-1")

            assert quote.market_id == "market-1"
            assert quote.bid == Decimal("0.45")
            assert quote.ask == Decimal("0.55")

        await exchange.disconnect()

    @pytest.mark.asyncio
    async def test_get_orderbook(self, exchange: PolymarketExchange) -> None:
        """Test getting order book with mocked response."""
        await exchange.connect()

        mock_response = {
            "bids": [
                {"price": "0.45", "size": "100"},
                {"price": "0.44", "size": "200"},
            ],
            "asks": [
                {"price": "0.55", "size": "100"},
                {"price": "0.56", "size": "200"},
            ],
        }

        with patch.object(exchange, "_request", return_value=mock_response):
            orderbook = await exchange.get_orderbook("market-1", depth=5)

            assert orderbook.market_id == "market-1"
            assert len(orderbook.bids) == 2
            assert len(orderbook.asks) == 2
            assert orderbook.best_bid == Decimal("0.45")
            assert orderbook.best_ask == Decimal("0.55")

        await exchange.disconnect()

    @pytest.mark.asyncio
    async def test_place_order(self, exchange: PolymarketExchange) -> None:
        """Test placing an order with mocked response."""
        await exchange.connect()

        mock_response = {
            "id": "order-123",
            "status": "FILLED",
            "filled_size": "10",
            "avg_price": "0.50",
        }

        with patch.object(exchange, "_request", return_value=mock_response):
            order = await exchange.place_order(
                market_id="market-1",
                side=OrderSide.BUY,
                size=Decimal("10"),
                price=Decimal("0.50"),
            )

            assert order.exchange_order_id == "order-123"
            assert order.status == OrderStatus.FILLED
            assert order.filled_size == Decimal("10")

        await exchange.disconnect()

    @pytest.mark.asyncio
    async def test_cancel_order(self, exchange: PolymarketExchange) -> None:
        """Test cancelling an order with mocked response."""
        await exchange.connect()

        mock_response = {
            "id": "order-123",
            "token_id": "market-1",
            "side": "BUY",
            "size": "10",
            "price": "0.50",
            "status": "CANCELLED",
        }

        with patch.object(exchange, "_request", return_value=mock_response):
            order = await exchange.cancel_order("order-123")

            assert order.status == OrderStatus.CANCELLED

        await exchange.disconnect()

    @pytest.mark.asyncio
    async def test_get_balance(self, exchange: PolymarketExchange) -> None:
        """Test getting balance with mocked response."""
        await exchange.connect()

        mock_response = {
            "total": "10000",
            "available": "8000",
            "reserved": "2000",
        }

        with patch.object(exchange, "_request", return_value=mock_response):
            balance = await exchange.get_balance()

            assert balance.total == Decimal("10000")
            assert balance.available == Decimal("8000")
            assert balance.reserved == Decimal("2000")

        await exchange.disconnect()

    @pytest.mark.asyncio
    async def test_get_positions(self, exchange: PolymarketExchange) -> None:
        """Test getting positions with mocked response."""
        await exchange.connect()

        mock_response = [
            {
                "asset_id": "market-1",
                "size": "100",
                "avg_price": "0.50",
                "realized_pnl": "10",
            },
        ]

        with patch.object(exchange, "_request", return_value=mock_response):
            positions = await exchange.get_positions()

            assert len(positions) == 1
            assert positions[0].market_id == "market-1"
            assert positions[0].size == Decimal("100")

        await exchange.disconnect()

    @pytest.mark.asyncio
    async def test_get_trades(self, exchange: PolymarketExchange) -> None:
        """Test getting trades with mocked response."""
        await exchange.connect()

        mock_response = [
            {
                "id": "trade-1",
                "token_id": "market-1",
                "side": "BUY",
                "size": "10",
                "price": "0.50",
                "fee": "0.005",
                "timestamp": "2024-01-01T12:00:00Z",
            },
        ]

        with patch.object(exchange, "_request", return_value=mock_response):
            trades = await exchange.get_trades("market-1")

            assert len(trades) == 1
            assert trades[0].size == Decimal("10")
            assert trades[0].price == Decimal("0.50")

        await exchange.disconnect()

    def test_headers_generation(self, exchange: PolymarketExchange) -> None:
        """Test authentication headers generation."""
        headers = exchange._get_headers("GET", "/test", "")

        assert "POLY_API_KEY" in headers
        assert "POLY_SIGNATURE" in headers
        assert "POLY_TIMESTAMP" in headers
        assert "POLY_PASSPHRASE" in headers
        assert headers["POLY_API_KEY"] == "test-key"

    def test_headers_empty_without_credentials(self) -> None:
        """Test that headers are empty without credentials."""
        exchange = PolymarketExchange()
        headers = exchange._get_headers("GET", "/test", "")
        assert headers == {}
