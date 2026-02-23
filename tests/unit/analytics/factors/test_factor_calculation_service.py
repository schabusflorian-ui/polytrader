"""
Unit tests for FactorCalculationService.

Tests factor health check behavior: empty DB, low coverage, and healthy coverage.
"""

import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, AsyncMock, patch

from polytrader.analytics.factors.factor_calculation_service import FactorCalculationService


class TestFactorCalculationServiceHealthCheck:
    """Test _check_factor_health behavior."""

    @pytest.fixture
    def mock_database(self):
        """Create mock database with async_session context manager."""
        db = Mock()
        # async_session() returns a context manager; __aenter__ yields the session
        db.async_session.return_value.__aenter__ = AsyncMock(return_value=AsyncMock())
        db.async_session.return_value.__aexit__ = AsyncMock(return_value=None)
        return db

    @pytest.fixture
    def service(self, mock_database):
        """Create FactorCalculationService with mocked database."""
        return FactorCalculationService(database=mock_database)

    @pytest.mark.asyncio
    async def test_check_factor_health_no_data(self, service, mock_database):
        """When no factor scores exist, should log factor_health_check_no_data and not raise."""
        session = mock_database.async_session.return_value.__aenter__.return_value
        result_mock = Mock()
        result_mock.fetchone.return_value = None  # No row
        session.execute = AsyncMock(return_value=result_mock)

        with patch(
            "polytrader.analytics.factors.factor_calculation_service.logger"
        ) as mock_logger:
            await service._check_factor_health()

        mock_logger.warning.assert_called_once()
        call = mock_logger.warning.call_args
        assert call[0][0] == "factor_health_check_no_data"
        assert "message" in call[1]
        mock_logger.error.assert_not_called()
        mock_logger.info.assert_not_called()

    @pytest.mark.asyncio
    async def test_check_factor_health_no_data_zero_total(self, service, mock_database):
        """When row exists but total is 0, should log factor_health_check_no_data."""
        session = mock_database.async_session.return_value.__aenter__.return_value
        row = Mock()
        row.total = 0
        row.fresh = 0
        result_mock = Mock()
        result_mock.fetchone.return_value = row
        session.execute = AsyncMock(return_value=result_mock)

        with patch(
            "polytrader.analytics.factors.factor_calculation_service.logger"
        ) as mock_logger:
            await service._check_factor_health()

        mock_logger.warning.assert_called_once()
        call = mock_logger.warning.call_args
        assert call[0][0] == "factor_health_check_no_data"

    @pytest.mark.asyncio
    async def test_check_factor_health_low_coverage(self, service, mock_database):
        """When fresh_pct < 0.8, should log low_factor_coverage."""
        session = mock_database.async_session.return_value.__aenter__.return_value
        now = datetime.now(timezone.utc)
        old_ts = now - timedelta(hours=5)
        row = Mock()
        row.total = 10
        row.fresh = 0  # No fresh factors
        row.oldest_score = old_ts
        row.newest_score = old_ts
        result_mock = Mock()
        result_mock.fetchone.return_value = row
        session.execute = AsyncMock(return_value=result_mock)

        with patch(
            "polytrader.analytics.factors.factor_calculation_service.logger"
        ) as mock_logger:
            await service._check_factor_health()

        mock_logger.error.assert_called_once()
        call = mock_logger.error.call_args
        assert call[0][0] == "low_factor_coverage"
        assert call[1]["fresh_pct"] == 0.0
        assert call[1]["total_count"] == 10
        assert call[1]["fresh_count"] == 0
        mock_logger.info.assert_not_called()

    @pytest.mark.asyncio
    async def test_check_factor_health_ok(self, service, mock_database):
        """When fresh_pct >= 0.8, should log factor_health_ok."""
        session = mock_database.async_session.return_value.__aenter__.return_value
        now = datetime.now(timezone.utc)
        recent = now - timedelta(minutes=30)
        row = Mock()
        row.total = 10
        row.fresh = 9  # 90% fresh
        row.oldest_score = recent
        row.newest_score = recent
        result_mock = Mock()
        result_mock.fetchone.return_value = row
        session.execute = AsyncMock(return_value=result_mock)

        with patch(
            "polytrader.analytics.factors.factor_calculation_service.logger"
        ) as mock_logger:
            await service._check_factor_health()

        mock_logger.info.assert_called_once()
        call = mock_logger.info.call_args
        assert call[0][0] == "factor_health_ok"
        assert call[1]["fresh_pct"] == 0.9
        assert call[1]["total_count"] == 10
        assert call[1]["fresh_count"] == 9
        mock_logger.error.assert_not_called()
