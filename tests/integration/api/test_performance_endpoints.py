"""
Integration tests for performance API endpoints.

Tests the following endpoints:
- GET /api/performance/strategies
- GET /api/performance/strategies/{name}
- GET /api/performance/health
- GET /api/performance/health/{name}
- GET /api/performance/results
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
    with patch("polytrader.api.routes.performance._get_db") as mock:
        mock_db = MagicMock()
        mock_session = MagicMock()
        mock_db.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_db.session.return_value.__exit__ = MagicMock(return_value=False)
        mock.return_value = mock_db
        yield mock_db, mock_session


class TestListStrategyPerformance:
    """Tests for GET /api/performance/strategies endpoint."""

    def test_list_strategy_performance_empty(self, client, mock_database):
        """Test listing strategy performance when none exist."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get_all.return_value = []

        with patch("polytrader.api.routes.performance.StrategyPerformanceRepository", return_value=mock_repo):
            response = client.get("/api/performance/strategies")

        assert response.status_code == 200
        assert response.json() == []

    def test_list_strategy_performance_with_results(self, client, mock_database):
        """Test listing strategy performance with results."""
        mock_db, mock_session = mock_database
        
        # Create mock performance
        mock_perf = MagicMock()
        mock_perf.strategy_name = "agent_01"
        mock_perf.total_signals = 100
        mock_perf.total_trades = 50
        mock_perf.profitable_trades = 30
        mock_perf.total_pnl = Decimal("5000")
        mock_perf.win_rate = Decimal("0.60")
        mock_perf.average_pnl = Decimal("100")
        mock_perf.last_signal_time = datetime.now(timezone.utc)
        mock_perf.last_trade_time = datetime.now(timezone.utc)

        mock_repo = MagicMock()
        mock_repo.get_all.return_value = [mock_perf]

        with patch("polytrader.api.routes.performance.StrategyPerformanceRepository", return_value=mock_repo):
            response = client.get("/api/performance/strategies")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["strategy_name"] == "agent_01"
        assert data[0]["win_rate"] == 0.6

    def test_list_strategy_performance_with_pagination(self, client, mock_database):
        """Test listing strategy performance with custom limit."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get_all.return_value = []

        with patch("polytrader.api.routes.performance.StrategyPerformanceRepository", return_value=mock_repo):
            response = client.get("/api/performance/strategies?limit=50")

        assert response.status_code == 200


class TestGetStrategyPerformance:
    """Tests for GET /api/performance/strategies/{name} endpoint."""

    def test_get_strategy_performance_not_found(self, client, mock_database):
        """Test getting strategy performance that doesn't exist."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get.return_value = None

        with patch("polytrader.api.routes.performance.StrategyPerformanceRepository", return_value=mock_repo):
            response = client.get("/api/performance/strategies/nonexistent")

        assert response.status_code == 404

    def test_get_strategy_performance_success(self, client, mock_database):
        """Test getting strategy performance successfully."""
        mock_db, mock_session = mock_database
        
        # Create mock performance
        mock_perf = MagicMock()
        mock_perf.strategy_name = "agent_01"
        mock_perf.total_signals = 100
        mock_perf.total_trades = 50
        mock_perf.profitable_trades = 30
        mock_perf.total_pnl = Decimal("5000")
        mock_perf.win_rate = Decimal("0.60")
        mock_perf.average_pnl = Decimal("100")
        mock_perf.last_signal_time = datetime.now(timezone.utc)
        mock_perf.last_trade_time = datetime.now(timezone.utc)

        mock_repo = MagicMock()
        mock_repo.get.return_value = mock_perf

        with patch("polytrader.api.routes.performance.StrategyPerformanceRepository", return_value=mock_repo):
            response = client.get("/api/performance/strategies/agent_01")

        assert response.status_code == 200
        data = response.json()
        assert data["total_signals"] == 100
        assert data["win_rate"] == 0.6


class TestListStrategyHealth:
    """Tests for GET /api/performance/health endpoint."""

    def test_list_strategy_health_empty(self, client, mock_database):
        """Test listing strategy health when none exist."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get_all.return_value = []

        with patch("polytrader.api.routes.performance.StrategyHealthRepository", return_value=mock_repo):
            response = client.get("/api/performance/health")

        assert response.status_code == 200
        assert response.json() == []

    def test_list_strategy_health_with_results(self, client, mock_database):
        """Test listing strategy health with results."""
        mock_db, mock_session = mock_database
        
        # Create mock health
        mock_health = MagicMock()
        mock_health.strategy_name = "agent_01"
        mock_health.status = "healthy"
        mock_health.total_executions = 1000
        mock_health.error_count = 5
        mock_health.success_count = 995
        mock_health.average_latency_ms = Decimal("50.5")
        mock_health.last_error_time = None
        mock_health.last_success_time = datetime.now(timezone.utc)
        mock_health.circuit_breaker_opened_at = None

        mock_repo = MagicMock()
        mock_repo.get_all.return_value = [mock_health]

        with patch("polytrader.api.routes.performance.StrategyHealthRepository", return_value=mock_repo):
            response = client.get("/api/performance/health")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["strategy_name"] == "agent_01"
        assert data[0]["status"] == "healthy"


class TestGetStrategyHealth:
    """Tests for GET /api/performance/health/{name} endpoint."""

    def test_get_strategy_health_not_found(self, client, mock_database):
        """Test getting strategy health that doesn't exist."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get.return_value = None

        with patch("polytrader.api.routes.performance.StrategyHealthRepository", return_value=mock_repo):
            response = client.get("/api/performance/health/nonexistent")

        assert response.status_code == 404

    def test_get_strategy_health_success(self, client, mock_database):
        """Test getting strategy health successfully."""
        mock_db, mock_session = mock_database
        
        # Create mock health
        mock_health = MagicMock()
        mock_health.strategy_name = "agent_01"
        mock_health.status = "healthy"
        mock_health.total_executions = 1000
        mock_health.error_count = 5
        mock_health.success_count = 995
        mock_health.average_latency_ms = Decimal("50.5")
        mock_health.last_error_time = None
        mock_health.last_success_time = datetime.now(timezone.utc)
        mock_health.circuit_breaker_opened_at = None

        mock_repo = MagicMock()
        mock_repo.get.return_value = mock_health

        with patch("polytrader.api.routes.performance.StrategyHealthRepository", return_value=mock_repo):
            response = client.get("/api/performance/health/agent_01")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["success_count"] == 995


class TestListStrategyResults:
    """Tests for GET /api/performance/results endpoint."""

    def test_list_strategy_results_empty(self, client, mock_database):
        """Test listing strategy results when none exist."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get_recent.return_value = []

        with patch("polytrader.api.routes.performance.StrategyResultRepository", return_value=mock_repo):
            response = client.get("/api/performance/results")

        assert response.status_code == 200
        assert response.json() == []

    def test_list_strategy_results_with_filters(self, client, mock_database):
        """Test listing strategy results with filters."""
        mock_db, mock_session = mock_database
        mock_repo = MagicMock()
        mock_repo.get_recent.return_value = []

        with patch("polytrader.api.routes.performance.StrategyResultRepository", return_value=mock_repo):
            response = client.get(
                "/api/performance/results?strategy_name=agent_01&market_id=test-market&limit=50"
            )

        assert response.status_code == 200

    def test_list_strategy_results_with_results(self, client, mock_database):
        """Test listing strategy results with results."""
        mock_db, mock_session = mock_database
        
        # Create mock result
        mock_result = MagicMock()
        mock_result.id = 1
        mock_result.strategy_name = "agent_01"
        mock_result.market_id = "test-market"
        mock_result.outcome_id = "outcome-1"
        mock_result.signals_generated = 1
        mock_result.confidence = Decimal("0.75")
        mock_result.market_conditions = {"volatility": "low"}
        mock_result.metadata = {}
        mock_result.execution_latency_ms = Decimal("25.5")
        mock_result.timestamp = datetime.now(timezone.utc)

        mock_repo = MagicMock()
        mock_repo.get_recent.return_value = [mock_result]

        with patch("polytrader.api.routes.performance.StrategyResultRepository", return_value=mock_repo):
            response = client.get("/api/performance/results")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["strategy_name"] == "agent_01"
        assert data[0]["confidence"] == 0.75
