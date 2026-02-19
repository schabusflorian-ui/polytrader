"""
Unit tests for WhaleMonitoringService.

Tests the standalone whale monitoring service functionality.
"""

import pytest
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.analytics.factors.whale_monitoring_service import (
    WhaleMonitoringService,
)


@pytest.fixture
def mock_database():
    """Create mock database."""
    db = MagicMock()
    db.async_session = MagicMock(return_value=AsyncMock())
    return db


@pytest.fixture
def service(mock_database):
    """Create service instance with mocked dependencies."""
    return WhaleMonitoringService(
        database=mock_database,
        tier1_interval_minutes=2,
        tier2_interval_minutes=5,
        tier3_interval_minutes=15,
        alert_threshold_usd=10000.0,
    )


class TestServiceInitialization:
    """Tests for service initialization."""

    def test_init_with_defaults(self, mock_database):
        """Test initialization with default parameters."""
        service = WhaleMonitoringService(database=mock_database)

        assert service.tier1_interval == 2
        assert service.tier2_interval == 5
        assert service.tier3_interval == 15
        assert service.alert_threshold == Decimal("10000")
        assert service.is_running is False
        assert service._whale_activity_tracker is None

    def test_init_with_custom_params(self, mock_database):
        """Test initialization with custom parameters."""
        service = WhaleMonitoringService(
            database=mock_database,
            tier1_interval_minutes=1,
            tier2_interval_minutes=3,
            tier3_interval_minutes=10,
            alert_threshold_usd=50000.0,
        )

        assert service.tier1_interval == 1
        assert service.tier2_interval == 3
        assert service.tier3_interval == 10
        assert service.alert_threshold == Decimal("50000")

    def test_init_stats_structure(self, service):
        """Test that stats are initialized correctly."""
        assert "tier1_runs" in service._stats
        assert "tier2_runs" in service._stats
        assert "tier3_runs" in service._stats
        assert "derivation_runs" in service._stats
        assert "errors" in service._stats
        assert service._stats["tier1_runs"] == 0
        assert service._stats["errors"] == 0


class TestServiceLifecycle:
    """Tests for service start/stop lifecycle."""

    @pytest.mark.asyncio
    async def test_start_service(self, service):
        """Test starting the service."""
        # Mock the tracker initialization
        with patch.object(
            service, "_initialize_tracker", new_callable=AsyncMock
        ) as mock_init:
            await service.start()

            assert service.is_running is True
            assert service._stats["started_at"] is not None
            mock_init.assert_called_once()

            # Verify jobs are scheduled
            jobs = service.scheduler.get_jobs()
            job_ids = [job.id for job in jobs]

            assert "whale_tier1_hot" in job_ids
            assert "whale_tier2_warm" in job_ids
            assert "whale_tier3_cold" in job_ids
            assert "whale_trade_derivation" in job_ids
            assert "whale_tier_demotion" in job_ids
            assert "whale_snapshot_collection" in job_ids
            assert "whale_leaderboard_discovery" in job_ids
            assert "whale_lifecycle_check" in job_ids

            # Clean up
            await service.stop()

    @pytest.mark.asyncio
    async def test_start_already_running(self, service):
        """Test starting service when already running."""
        with patch.object(
            service, "_initialize_tracker", new_callable=AsyncMock
        ):
            await service.start()
            service.is_running = True

            # Second start should be a no-op
            await service.start()

            # Clean up
            await service.stop()

    @pytest.mark.asyncio
    async def test_stop_service(self, service):
        """Test stopping the service."""
        with patch.object(
            service, "_initialize_tracker", new_callable=AsyncMock
        ):
            await service.start()
            assert service.is_running is True

            await service.stop()
            assert service.is_running is False

    @pytest.mark.asyncio
    async def test_stop_when_not_running(self, service):
        """Test stopping service when not running is a no-op."""
        assert service.is_running is False
        await service.stop()  # Should not raise
        assert service.is_running is False


class TestGetStatus:
    """Tests for get_status method."""

    def test_get_status_when_not_running(self, service):
        """Test status when service is not running."""
        status = service.get_status()

        assert status["running"] is False
        assert status["uptime_seconds"] is None
        assert status["jobs_scheduled"] == 0
        assert status["tier1_interval_minutes"] == 2

    @pytest.mark.asyncio
    async def test_get_status_when_running(self, service):
        """Test status when service is running."""
        with patch.object(
            service, "_initialize_tracker", new_callable=AsyncMock
        ):
            await service.start()

            status = service.get_status()

            assert status["running"] is True
            assert status["uptime_seconds"] is not None
            assert status["uptime_seconds"] >= 0
            assert status["jobs_scheduled"] > 0
            assert "next_runs" in status

            await service.stop()


class TestTierMonitoring:
    """Tests for tier monitoring methods."""

    @pytest.mark.asyncio
    async def test_monitor_tier1_no_whales(self, service, mock_database):
        """Test tier 1 monitoring when no hot whales exist."""
        mock_tracker = AsyncMock()
        mock_tracker.get_whales_by_tier.return_value = []

        service._whale_activity_tracker = mock_tracker
        await service._monitor_tier1_hot()

        # Returns early when no whales - counter not incremented
        assert service._stats["tier1_runs"] == 0
        assert service._stats["errors"] == 0  # No errors either

    @pytest.mark.asyncio
    async def test_monitor_tier1_with_whales(self, service, mock_database):
        """Test tier 1 monitoring with hot whales."""
        mock_tracker = AsyncMock()
        mock_tracker.get_whales_by_tier.return_value = [
            "0x1234567890abcdef",
            "0xabcdef1234567890",
        ]
        mock_tracker.record_activity = AsyncMock()

        mock_monitor = AsyncMock()
        mock_monitor.monitor_whale.return_value = []  # No changes

        mock_session_context = AsyncMock()
        mock_session = AsyncMock()
        mock_session_context.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session_context.__aexit__ = AsyncMock(return_value=None)
        mock_database.async_session.return_value = mock_session_context

        service._whale_activity_tracker = mock_tracker

        with patch(
            "polytrader.analytics.factors.whale_position_monitor.WhalePositionMonitor",
            return_value=mock_monitor,
        ):
            await service._monitor_tier1_hot()

            assert service._stats["tier1_runs"] == 1

    @pytest.mark.asyncio
    async def test_monitor_tier_error_handling(self, service):
        """Test that errors in tier monitoring are caught and logged."""
        service._whale_activity_tracker = None

        with patch.object(
            service, "_get_whale_activity_tracker", new_callable=AsyncMock
        ) as mock_get:
            mock_get.side_effect = Exception("Database connection failed")

            await service._monitor_tier1_hot()

            # Error counter should increment
            assert service._stats["errors"] == 1


class TestTradeDerivation:
    """Tests for trade derivation."""

    @pytest.mark.asyncio
    async def test_derive_trades_no_events(self, service, mock_database):
        """Test trade derivation when no events detected."""
        mock_deriver = AsyncMock()
        mock_deriver.derive_all_trades.return_value = {
            "events_detected": 0,
            "whales_processed": 5,
            "trades_opened": 0,
            "trades_closed": 0,
        }

        mock_session_context = AsyncMock()
        mock_session = AsyncMock()
        mock_session_context.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session_context.__aexit__ = AsyncMock(return_value=None)
        mock_database.async_session.return_value = mock_session_context

        with patch(
            "polytrader.analytics.factors.whale_trade_deriver.WhaleTradeDeriver",
            return_value=mock_deriver,
        ):
            await service._derive_whale_trades()

            assert service._stats["derivation_runs"] == 1
            mock_deriver.sync_all_downstream.assert_not_called()

    @pytest.mark.asyncio
    async def test_derive_trades_with_events(self, service, mock_database):
        """Test trade derivation when events are detected."""
        mock_deriver = AsyncMock()
        mock_deriver.derive_all_trades.return_value = {
            "events_detected": 10,
            "whales_processed": 5,
            "trades_opened": 6,
            "trades_closed": 4,
        }

        mock_session_context = AsyncMock()
        mock_session = AsyncMock()
        mock_session_context.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session_context.__aexit__ = AsyncMock(return_value=None)
        mock_database.async_session.return_value = mock_session_context

        with patch(
            "polytrader.analytics.factors.whale_trade_deriver.WhaleTradeDeriver",
            return_value=mock_deriver,
        ):
            await service._derive_whale_trades()

            assert service._stats["derivation_runs"] == 1
            mock_deriver.sync_all_downstream.assert_called_once()


class TestLifecycleCheck:
    """Tests for lifecycle check."""

    @pytest.mark.asyncio
    async def test_lifecycle_check_runs(self, service, mock_database):
        """Test that lifecycle check runs and aggregates results."""
        mock_result = MagicMock()
        mock_result.action_taken = "validated"

        mock_manager = AsyncMock()
        mock_manager.run_lifecycle_check.return_value = [mock_result]

        mock_session_context = AsyncMock()
        mock_session = AsyncMock()
        mock_session_context.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session_context.__aexit__ = AsyncMock(return_value=None)
        mock_database.async_session.return_value = mock_session_context

        with patch(
            "polytrader.analytics.factors.whale_lifecycle_manager.WhaleLifecycleManager",
            return_value=mock_manager,
        ):
            await service._run_lifecycle_check()

            assert service._stats["lifecycle_runs"] == 1


class TestSnapshotCollection:
    """Tests for snapshot collection."""

    @pytest.mark.asyncio
    async def test_collect_snapshots(self, service, mock_database):
        """Test snapshot collection runs."""
        mock_monitor = AsyncMock()
        mock_monitor.save_historical_snapshots.return_value = {
            "whales_processed": 10,
            "total_positions_saved": 50,
            "errors": 0,
        }

        mock_session_context = AsyncMock()
        mock_session = AsyncMock()
        mock_session_context.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session_context.__aexit__ = AsyncMock(return_value=None)
        mock_database.async_session.return_value = mock_session_context

        with patch(
            "polytrader.analytics.factors.whale_position_monitor.WhalePositionMonitor",
            return_value=mock_monitor,
        ), patch(
            "polytrader.data.polymarket.data_client.DataClient",
            return_value=MagicMock(),
        ):
            await service._collect_whale_snapshots()

            assert service._stats["snapshot_runs"] == 1


class TestLeaderboardDiscovery:
    """Tests for leaderboard discovery."""

    @pytest.mark.asyncio
    async def test_discover_from_leaderboard(self, service, mock_database):
        """Test leaderboard discovery runs."""
        mock_discovery = AsyncMock()
        mock_discovery.run_scheduled_discovery.return_value = {
            "7d_discovered": 2,
            "30d_discovered": 3,
            "all_time_discovered": 1,
            "profiles_updated": 5,
            "errors": [],
        }

        mock_session_context = AsyncMock()
        mock_session = AsyncMock()
        mock_session_context.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session_context.__aexit__ = AsyncMock(return_value=None)
        mock_database.async_session.return_value = mock_session_context

        with patch(
            "polytrader.analytics.factors.whale_discovery.WhaleDiscovery",
            return_value=mock_discovery,
        ), patch(
            "polytrader.data.polymarket.data_client.DataClient",
            return_value=MagicMock(),
        ):
            await service._discover_from_leaderboard()

            mock_discovery.run_scheduled_discovery.assert_called_once()
