"""
Integration tests for data API endpoints.

Tests the following endpoints:
- GET /api/data/markets
- GET /api/data/markets/{market_id}
- GET /api/data/signals
- GET /api/data/orders
- GET /api/data/trades
- GET /api/data/positions
- GET /api/data/positions/{position_id}
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
from decimal import Decimal
from datetime import datetime, timezone

# Import the FastAPI app
from polytrader.api.main import app


@pytest.fixture
def client():
    """Create a test client for the API."""
    return TestClient(app)


@pytest.fixture
def mock_database():
    """Create a mock database for testing."""
    with patch("polytrader.api.routes.data._get_db") as mock:
        mock_db = MagicMock()
        mock_session = MagicMock()
        mock_db.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_db.session.return_value.__exit__ = MagicMock(return_value=False)
        mock.return_value = mock_db
        yield mock_db, mock_session


class TestListMarkets:
    """Tests for GET /api/data/markets endpoint."""

    def test_list_markets_empty(self, client, mock_database):
        """Test listing markets when none exist."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = []
        mock_session.query.return_value.order_by.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/data/markets")

        assert response.status_code == 200
        assert response.json() == []

    def test_list_markets_with_results(self, client, mock_database):
        """Test listing markets with results."""
        mock_db, mock_session = mock_database
        
        # Create mock market
        mock_market = MagicMock()
        mock_market.id = "test-market-1"
        mock_market.slug = "test-market"
        mock_market.question = "Test Question?"
        mock_market.description = "Test description"
        mock_market.category = "politics"
        mock_market.status = "open"
        mock_market.market_type = "binary"
        mock_market.start_date = None
        mock_market.end_date = None
        mock_market.resolution_date = None
        mock_market.resolved_outcome_id = None
        mock_market.volume_total = Decimal("100000")
        mock_market.volume_24h = Decimal("5000")
        mock_market.liquidity = Decimal("50000")

        mock_session.query.return_value.order_by.return_value.limit.return_value.all.return_value = [mock_market]

        response = client.get("/api/data/markets")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["id"] == "test-market-1"
        assert data[0]["question"] == "Test Question?"

    def test_list_markets_with_status_filter(self, client, mock_database):
        """Test listing markets with status filter."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/data/markets?status=open")

        assert response.status_code == 200

    def test_list_markets_with_category_filter(self, client, mock_database):
        """Test listing markets with category filter."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/data/markets?category=politics")

        assert response.status_code == 200

    def test_list_markets_with_limit(self, client, mock_database):
        """Test listing markets with custom limit."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.order_by.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/data/markets?limit=50")

        assert response.status_code == 200

    def test_list_markets_invalid_limit(self, client):
        """Test listing markets with invalid limit (too high)."""
        response = client.get("/api/data/markets?limit=5000")

        assert response.status_code == 422  # Validation error


class TestGetMarket:
    """Tests for GET /api/data/markets/{market_id} endpoint."""

    def test_get_market_not_found(self, client, mock_database):
        """Test getting a market that doesn't exist."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get.return_value = None
        
        with patch("polytrader.api.routes.data.MarketRepository", return_value=mock_repo):
            response = client.get("/api/data/markets/nonexistent")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_get_market_success(self, client, mock_database):
        """Test getting a market successfully."""
        mock_db, mock_session = mock_database
        
        # Create mock market
        mock_market = MagicMock()
        mock_market.id = "test-market-1"
        mock_market.slug = "test-market"
        mock_market.question = "Test Question?"
        mock_market.description = "Test description"
        mock_market.category = "politics"
        mock_market.status = "open"
        mock_market.market_type = "binary"
        mock_market.start_date = None
        mock_market.end_date = None
        mock_market.resolution_date = None
        mock_market.resolved_outcome_id = None
        mock_market.volume_total = Decimal("100000")
        mock_market.volume_24h = Decimal("5000")
        mock_market.liquidity = Decimal("50000")

        mock_repo = MagicMock()
        mock_repo.get.return_value = mock_market

        with patch("polytrader.api.routes.data.MarketRepository", return_value=mock_repo):
            response = client.get("/api/data/markets/test-market-1")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == "test-market-1"
        assert data["question"] == "Test Question?"


class TestListPositions:
    """Tests for GET /api/data/positions endpoint."""

    def test_list_positions_empty(self, client, mock_database):
        """Test listing positions when none exist."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/data/positions")

        assert response.status_code == 200
        assert response.json() == []

    def test_list_positions_with_pagination(self, client, mock_database):
        """Test listing positions with custom limit."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/data/positions?limit=50")

        assert response.status_code == 200

    def test_list_positions_with_results(self, client, mock_database):
        """Test listing positions with results."""
        mock_db, mock_session = mock_database
        
        # Create mock position
        mock_position = MagicMock()
        mock_position.id = "pos-1"
        mock_position.market_id = "market-1"
        mock_position.outcome_id = "outcome-1"
        mock_position.quantity = Decimal("100")
        mock_position.entry_price = Decimal("0.50")
        mock_position.current_price = Decimal("0.55")
        mock_position.unrealized_pnl = Decimal("5")
        mock_position.realized_pnl = Decimal("0")
        mock_position.created_at = datetime.now(timezone.utc)
        mock_position.updated_at = datetime.now(timezone.utc)

        mock_session.query.return_value.limit.return_value.all.return_value = [mock_position]

        response = client.get("/api/data/positions")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["id"] == "pos-1"


class TestListSignals:
    """Tests for GET /api/data/signals endpoint."""

    def test_list_signals_empty(self, client, mock_database):
        """Test listing signals when none exist."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get_recent.return_value = []

        with patch("polytrader.api.routes.data.SignalRepository", return_value=mock_repo):
            response = client.get("/api/data/signals")

        assert response.status_code == 200
        assert response.json() == []

    def test_list_signals_with_market_filter(self, client, mock_database):
        """Test listing signals with market filter."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get_recent.return_value = []

        with patch("polytrader.api.routes.data.SignalRepository", return_value=mock_repo):
            response = client.get("/api/data/signals?market_id=test-market")

        assert response.status_code == 200


class TestListOrders:
    """Tests for GET /api/data/orders endpoint."""

    def test_list_orders_empty(self, client, mock_database):
        """Test listing orders when none exist."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.order_by.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/data/orders")

        assert response.status_code == 200
        assert response.json() == []

    def test_list_orders_with_status_filter(self, client, mock_database):
        """Test listing orders with status filter."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/data/orders?status=filled")

        assert response.status_code == 200


class TestListTrades:
    """Tests for GET /api/data/trades endpoint."""

    def test_list_trades_empty(self, client, mock_database):
        """Test listing trades when none exist."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.order_by.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/data/trades")

        assert response.status_code == 200
        assert response.json() == []

    def test_list_trades_with_market_filter(self, client, mock_database):
        """Test listing trades with market filter."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/data/trades?market_id=test-market")

        assert response.status_code == 200
