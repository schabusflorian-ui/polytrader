"""
Integration tests for accounts API endpoints.

Tests the following endpoints:
- GET /api/accounts
- GET /api/accounts/{account_id}
- POST /api/accounts
- PUT /api/accounts/{account_id}
- POST /api/accounts/{account_id}/update-cash
- POST /api/accounts/{account_id}/update-equity
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
from decimal import Decimal
from datetime import datetime, timezone

from polytrader.api.main import app


@pytest.fixture
def client():
    """Create a test client for the API."""
    return TestClient(app)


@pytest.fixture
def mock_database():
    """Create a mock database for testing."""
    with patch("polytrader.api.routes.accounts._get_db") as mock:
        mock_db = MagicMock()
        mock_session = MagicMock()
        mock_db.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_db.session.return_value.__exit__ = MagicMock(return_value=False)
        mock.return_value = mock_db
        yield mock_db, mock_session


class TestListAccounts:
    """Tests for GET /api/accounts endpoint."""

    def test_list_accounts_empty(self, client, mock_database):
        """Test listing accounts when none exist."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/accounts")

        assert response.status_code == 200
        assert response.json() == []

    def test_list_accounts_with_results(self, client, mock_database):
        """Test listing accounts with results."""
        mock_db, mock_session = mock_database
        
        # Create mock account
        mock_account = MagicMock()
        mock_account.account_id = "default"
        mock_account.equity = Decimal("10000")
        mock_account.cash = Decimal("10000")
        mock_account.margin_used = Decimal("0")
        mock_account.margin_available = Decimal("10000")
        mock_account.unrealized_pnl = Decimal("0")
        mock_account.realized_pnl = Decimal("0")
        mock_account.updated_at = datetime.now(timezone.utc)

        mock_session.query.return_value.limit.return_value.all.return_value = [mock_account]

        response = client.get("/api/accounts")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["account_id"] == "default"
        assert data[0]["equity"] == 10000.0

    def test_list_accounts_with_pagination(self, client, mock_database):
        """Test listing accounts with custom limit."""
        mock_db, mock_session = mock_database
        mock_session.query.return_value.limit.return_value.all.return_value = []

        response = client.get("/api/accounts?limit=50")

        assert response.status_code == 200


class TestGetAccount:
    """Tests for GET /api/accounts/{account_id} endpoint."""

    def test_get_account_not_found(self, client, mock_database):
        """Test getting an account that doesn't exist."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get.return_value = None
        
        with patch("polytrader.api.routes.accounts.AccountRepository", return_value=mock_repo):
            response = client.get("/api/accounts/nonexistent")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_get_account_success(self, client, mock_database):
        """Test getting an account successfully."""
        mock_db, mock_session = mock_database
        
        # Create mock account
        mock_account = MagicMock()
        mock_account.account_id = "default"
        mock_account.equity = Decimal("10000")
        mock_account.cash = Decimal("10000")
        mock_account.margin_used = Decimal("0")
        mock_account.margin_available = Decimal("10000")
        mock_account.unrealized_pnl = Decimal("0")
        mock_account.realized_pnl = Decimal("0")
        mock_account.updated_at = datetime.now(timezone.utc)

        mock_repo = MagicMock()
        mock_repo.get.return_value = mock_account

        with patch("polytrader.api.routes.accounts.AccountRepository", return_value=mock_repo):
            response = client.get("/api/accounts/default")

        assert response.status_code == 200
        data = response.json()
        assert data["account_id"] == "default"
        assert data["equity"] == 10000.0


class TestCreateAccount:
    """Tests for POST /api/accounts endpoint."""

    def test_create_account_success(self, client, mock_database):
        """Test creating an account successfully."""
        mock_db, mock_session = mock_database
        
        # Create mock account to be returned
        mock_account = MagicMock()
        mock_account.account_id = "test-account"
        mock_account.equity = Decimal("5000")
        mock_account.cash = Decimal("5000")
        mock_account.margin_used = Decimal("0")
        mock_account.margin_available = Decimal("5000")
        mock_account.unrealized_pnl = Decimal("0")
        mock_account.realized_pnl = Decimal("0")
        mock_account.updated_at = datetime.now(timezone.utc)

        mock_repo = MagicMock()
        mock_repo.get_or_create.return_value = mock_account

        with patch("polytrader.api.routes.accounts.AccountRepository", return_value=mock_repo):
            response = client.post(
                "/api/accounts",
                json={"account_id": "test-account", "initial_cash": "5000"}
            )

        assert response.status_code == 200
        data = response.json()
        assert data["account_id"] == "test-account"
        assert data["cash"] == 5000.0

    def test_create_account_invalid_request(self, client):
        """Test creating an account with invalid request."""
        response = client.post(
            "/api/accounts",
            json={"account_id": "test"}  # Missing initial_cash
        )

        assert response.status_code == 422  # Validation error


class TestUpdateAccount:
    """Tests for PUT /api/accounts/{account_id} endpoint."""

    def test_update_account_not_found(self, client, mock_database):
        """Test updating an account that doesn't exist."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get.return_value = None
        
        with patch("polytrader.api.routes.accounts.AccountRepository", return_value=mock_repo):
            response = client.put(
                "/api/accounts/nonexistent",
                json={"equity": "15000"}
            )

        assert response.status_code == 404

    def test_update_account_success(self, client, mock_database):
        """Test updating an account successfully."""
        mock_db, mock_session = mock_database
        
        # Create mock existing account
        mock_existing = MagicMock()
        mock_existing.equity = Decimal("10000")
        mock_existing.cash = Decimal("10000")
        mock_existing.margin_used = Decimal("0")
        mock_existing.margin_available = Decimal("10000")
        mock_existing.unrealized_pnl = Decimal("0")
        mock_existing.realized_pnl = Decimal("0")

        # Create mock updated account
        mock_updated = MagicMock()
        mock_updated.account_id = "default"
        mock_updated.equity = Decimal("15000")
        mock_updated.cash = Decimal("10000")
        mock_updated.margin_used = Decimal("0")
        mock_updated.margin_available = Decimal("15000")
        mock_updated.unrealized_pnl = Decimal("0")
        mock_updated.realized_pnl = Decimal("0")
        mock_updated.updated_at = datetime.now(timezone.utc)

        mock_repo = MagicMock()
        mock_repo.get.return_value = mock_existing
        mock_repo.update.return_value = mock_updated

        with patch("polytrader.api.routes.accounts.AccountRepository", return_value=mock_repo):
            response = client.put(
                "/api/accounts/default",
                json={"equity": "15000"}
            )

        assert response.status_code == 200
        data = response.json()
        assert data["equity"] == 15000.0


class TestUpdateCash:
    """Tests for POST /api/accounts/{account_id}/update-cash endpoint."""

    def test_update_cash_success(self, client, mock_database):
        """Test updating cash successfully."""
        mock_db, mock_session = mock_database
        
        # Create mock updated account
        mock_updated = MagicMock()
        mock_updated.account_id = "default"
        mock_updated.equity = Decimal("11000")
        mock_updated.cash = Decimal("11000")
        mock_updated.margin_used = Decimal("0")
        mock_updated.margin_available = Decimal("11000")
        mock_updated.unrealized_pnl = Decimal("0")
        mock_updated.realized_pnl = Decimal("0")
        mock_updated.updated_at = datetime.now(timezone.utc)

        mock_repo = MagicMock()
        mock_repo.update_cash.return_value = mock_updated

        with patch("polytrader.api.routes.accounts.AccountRepository", return_value=mock_repo):
            response = client.post(
                "/api/accounts/default/update-cash",
                json={"delta": "1000"}
            )

        assert response.status_code == 200
        data = response.json()
        assert data["cash"] == 11000.0


class TestUpdateEquity:
    """Tests for POST /api/accounts/{account_id}/update-equity endpoint."""

    def test_update_equity_success(self, client, mock_database):
        """Test updating equity successfully."""
        mock_db, mock_session = mock_database
        
        # Create mock updated account
        mock_updated = MagicMock()
        mock_updated.account_id = "default"
        mock_updated.equity = Decimal("12000")
        mock_updated.cash = Decimal("10000")
        mock_updated.margin_used = Decimal("0")
        mock_updated.margin_available = Decimal("12000")
        mock_updated.unrealized_pnl = Decimal("2000")
        mock_updated.realized_pnl = Decimal("0")
        mock_updated.updated_at = datetime.now(timezone.utc)

        mock_repo = MagicMock()
        mock_repo.update_equity.return_value = mock_updated

        with patch("polytrader.api.routes.accounts.AccountRepository", return_value=mock_repo):
            response = client.post(
                "/api/accounts/default/update-equity",
                json={"equity": "12000"}
            )

        assert response.status_code == 200
        data = response.json()
        assert data["equity"] == 12000.0
