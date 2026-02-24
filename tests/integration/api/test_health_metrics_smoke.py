"""
Smoke tests for API health and metrics routes.

Ensures /health/live, /health/ready, and /api/metrics are exercised so
api/routes/health and api/routes/metrics get coverage in the default test run.
Uses mocks where needed so tests do not require a live DB or external services.
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch

from polytrader.api.main import app


@pytest.fixture
def client():
    """Test client for the API."""
    return TestClient(app)


class TestHealthLive:
    """Smoke tests for GET /health/live (liveness probe)."""

    def test_health_live_returns_200_when_db_ok(self, client):
        """Liveness returns 200 and alive=True when DB ping succeeds."""
        mock_conn = MagicMock()
        mock_conn.execute.return_value.fetchone.return_value = (1,)
        mock_ctx = MagicMock()
        mock_ctx.__enter__.return_value = mock_conn
        mock_ctx.__exit__.return_value = False
        mock_engine = MagicMock()
        mock_engine.connect.return_value = mock_ctx
        mock_db = MagicMock()
        mock_db.engine = mock_engine

        with patch("polytrader.api.routes.health.get_database", return_value=mock_db):
            response = client.get("/health/live")

        assert response.status_code == 200
        assert response.json() == {"alive": True}

    def test_health_live_returns_503_when_db_fails(self, client):
        """Liveness returns 503 when DB raises."""
        with patch("polytrader.api.routes.health.get_database", side_effect=RuntimeError("connection failed")):
            response = client.get("/health/live")

        assert response.status_code == 503
        data = response.json()
        assert data.get("alive") is False
        assert "error" in data


class TestHealthReady:
    """Smoke tests for GET /health/ready (readiness probe)."""

    def test_health_ready_returns_200_when_ready(self, client):
        """Readiness returns 200 when pool and DB are healthy."""
        mock_conn = MagicMock()
        mock_conn.execute.return_value.fetchone.return_value = (1,)
        mock_ctx = MagicMock()
        mock_ctx.__enter__.return_value = mock_conn
        mock_ctx.__exit__.return_value = False
        mock_engine = MagicMock()
        mock_engine.connect.return_value = mock_ctx
        mock_db = MagicMock()
        mock_db.engine = mock_engine
        mock_db.get_pool_status.return_value = {"utilization": 0.5, "active": 1, "pool_size": 5}

        with patch("polytrader.api.routes.health.get_database", return_value=mock_db):
            response = client.get("/health/ready")

        assert response.status_code == 200
        assert response.json() == {"ready": True, "utilization": 0.5}

    def test_health_ready_returns_503_when_db_fails(self, client):
        """Readiness returns 503 when DB raises."""
        mock_db = MagicMock()
        mock_db.get_pool_status.return_value = {"utilization": 0.5}
        mock_db.engine.connect.side_effect = RuntimeError("connection failed")

        with patch("polytrader.api.routes.health.get_database", return_value=mock_db):
            response = client.get("/health/ready")

        assert response.status_code == 503
        assert response.json().get("ready") is False


class TestMetrics:
    """Smoke tests for GET /api/metrics (Prometheus metrics)."""

    def test_metrics_returns_200_and_text(self, client):
        """Metrics endpoint returns 200 and text body."""
        response = client.get("/api/metrics")

        assert response.status_code == 200
        assert "text/plain" in response.headers.get("content-type", "")
        # May be empty or contain polytrader_ prefix lines
        body = response.text
        assert isinstance(body, str)
