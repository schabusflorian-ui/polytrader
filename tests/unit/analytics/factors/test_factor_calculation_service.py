"""
Unit tests for FactorCalculationService.

Tests factor health check behavior: tier-aware coverage windows (warmup, post_tier2, tier2_overdue).
"""

import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, AsyncMock, patch

from polytrader.analytics.factors.factor_calculation_service import FactorCalculationService


class TestFactorCalculationServiceHealthCheck:
    """Test _check_factor_health behavior with tier-aware coverage expectations."""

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
    async def test_check_factor_health_low_coverage_post_tier2(self, service, mock_database):
        """When fresh_pct < 0.8 after Tier 2 completed recently, should log low_factor_coverage."""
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

        # Simulate Tier 2 completed recently (10 min ago)
        service._last_tier2_completion = now - timedelta(minutes=10)

        # Mock alert_manager to avoid DB session issues
        mock_alert_manager = Mock()
        mock_alert_manager.get_active_alerts.return_value = []

        with patch(
            "polytrader.analytics.factors.factor_calculation_service.logger"
        ) as mock_logger, patch(
            "polytrader.analytics.factors.factor_calculation_service.get_alert_manager",
            return_value=mock_alert_manager,
        ):
            await service._check_factor_health()

        mock_logger.error.assert_called_once()
        call = mock_logger.error.call_args
        assert call[0][0] == "low_factor_coverage"
        assert call[1]["fresh_pct"] == 0.0
        assert call[1]["total_count"] == 10
        assert call[1]["fresh_count"] == 0
        assert call[1]["coverage_window"] == "post_tier2"
        mock_logger.info.assert_not_called()
        # Verify alert was created
        mock_alert_manager.create_alert.assert_called_once()

    @pytest.mark.asyncio
    async def test_check_factor_health_ok_post_tier2(self, service, mock_database):
        """When fresh_pct >= 0.8 after Tier 2 completed, should log factor_health_ok."""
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

        # Simulate Tier 2 completed recently (30 min ago)
        service._last_tier2_completion = now - timedelta(minutes=30)

        # Mock alert_manager to avoid DB session issues
        mock_alert_manager = Mock()
        mock_alert_manager.get_active_alerts.return_value = []

        with patch(
            "polytrader.analytics.factors.factor_calculation_service.logger"
        ) as mock_logger, patch(
            "polytrader.analytics.factors.factor_calculation_service.get_alert_manager",
            return_value=mock_alert_manager,
        ):
            await service._check_factor_health()

        mock_logger.info.assert_called_once()
        call = mock_logger.info.call_args
        assert call[0][0] == "factor_health_ok"
        assert call[1]["fresh_pct"] == 0.9
        assert call[1]["total_count"] == 10
        assert call[1]["fresh_count"] == 9
        assert call[1]["coverage_window"] == "post_tier2"
        mock_logger.error.assert_not_called()

    @pytest.mark.asyncio
    async def test_check_factor_health_warmup_low_coverage(self, service, mock_database):
        """During warmup (no Tier 2 yet), very low coverage should log INFO not ERROR."""
        session = mock_database.async_session.return_value.__aenter__.return_value
        now = datetime.now(timezone.utc)
        recent = now - timedelta(minutes=10)
        row = Mock()
        row.total = 100000  # 100k in-scope markets
        row.fresh = 0  # No fresh factors at all (below 0.001 threshold)
        row.oldest_score = recent
        row.newest_score = recent
        result_mock = Mock()
        result_mock.fetchone.return_value = row
        session.execute = AsyncMock(return_value=result_mock)

        # No Tier 2 has completed yet (warmup)
        service._last_tier2_completion = None

        with patch(
            "polytrader.analytics.factors.factor_calculation_service.logger"
        ) as mock_logger:
            await service._check_factor_health()

        # Should log INFO (factor_coverage_warmup), NOT ERROR
        mock_logger.info.assert_called_once()
        call = mock_logger.info.call_args
        assert call[0][0] == "factor_coverage_warmup"
        assert call[1]["fresh_pct"] == 0.0
        assert call[1]["total_count"] == 100000
        assert "Waiting for first Tier 2 completion" in call[1]["message"]
        mock_logger.error.assert_not_called()

    @pytest.mark.asyncio
    async def test_check_factor_health_tier2_overdue(self, service, mock_database):
        """When Tier 2 is overdue (>75 min), low coverage should log ERROR and create alert."""
        session = mock_database.async_session.return_value.__aenter__.return_value
        now = datetime.now(timezone.utc)
        old_ts = now - timedelta(hours=2)
        row = Mock()
        row.total = 1000
        row.fresh = 100  # Only 10% fresh
        row.oldest_score = old_ts
        row.newest_score = old_ts
        result_mock = Mock()
        result_mock.fetchone.return_value = row
        session.execute = AsyncMock(return_value=result_mock)

        # Tier 2 completed 90 min ago (overdue, should have run again)
        service._last_tier2_completion = now - timedelta(minutes=90)

        # Mock alert_manager to avoid DB session issues
        mock_alert_manager = Mock()
        mock_alert_manager.get_active_alerts.return_value = []

        with patch(
            "polytrader.analytics.factors.factor_calculation_service.logger"
        ) as mock_logger, patch(
            "polytrader.analytics.factors.factor_calculation_service.get_alert_manager",
            return_value=mock_alert_manager,
        ):
            await service._check_factor_health()

        mock_logger.error.assert_called_once()
        call = mock_logger.error.call_args
        assert call[0][0] == "low_factor_coverage"
        assert call[1]["coverage_window"] == "tier2_overdue"
        assert call[1]["minutes_since_tier2"] == 90.0
        assert "Tier 2 overdue" in call[1]["action"]
        mock_logger.info.assert_not_called()
        # Verify alert was created with critical severity
        mock_alert_manager.create_alert.assert_called_once()
        alert_call = mock_alert_manager.create_alert.call_args
        assert alert_call[1]["severity"] == "critical"
        assert alert_call[1]["alert_rule"] == "tier2_overdue"

    @pytest.mark.asyncio
    async def test_check_factor_health_warmup_sufficient_coverage(self, service, mock_database):
        """During warmup with sufficient coverage, should log factor_health_ok."""
        session = mock_database.async_session.return_value.__aenter__.return_value
        now = datetime.now(timezone.utc)
        recent = now - timedelta(minutes=5)
        row = Mock()
        row.total = 100
        row.fresh = 90  # 90% fresh (unlikely in warmup, but tests the threshold)
        row.oldest_score = recent
        row.newest_score = recent
        result_mock = Mock()
        result_mock.fetchone.return_value = row
        session.execute = AsyncMock(return_value=result_mock)

        # No Tier 2 has completed yet
        service._last_tier2_completion = None

        # Mock alert_manager to avoid DB session issues
        mock_alert_manager = Mock()
        mock_alert_manager.get_active_alerts.return_value = []

        with patch(
            "polytrader.analytics.factors.factor_calculation_service.logger"
        ) as mock_logger, patch(
            "polytrader.analytics.factors.factor_calculation_service.get_alert_manager",
            return_value=mock_alert_manager,
        ):
            await service._check_factor_health()

        # Should log factor_health_ok (coverage > 0.001 threshold for warmup)
        mock_logger.info.assert_called_once()
        call = mock_logger.info.call_args
        assert call[0][0] == "factor_health_ok"
        assert call[1]["coverage_window"] == "warmup"
        mock_logger.error.assert_not_called()
