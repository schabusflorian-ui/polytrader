"""
Unit tests for FactorCalculationService.

Tests:
- Factor health check behavior: tier-aware coverage windows (warmup, post_tier2, tier2_overdue).
- _needs_recalculation: OHLCV + TMA dual-source cache invalidation.
- _batch_fetch_tma_freshness: batch query for trader_market_activity freshness.
"""

import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, AsyncMock, patch, MagicMock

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


    @pytest.mark.asyncio
    async def test_health_check_total_uses_recently_calculated_not_all_open(self, service, mock_database):
        """Total should count recently-calculated markets (4h window), not ALL open markets.

        This prevents false-positive low_factor_coverage errors when Tier 2 only
        recalculates ~8K markets with new data out of ~112K total open markets.
        """
        session = mock_database.async_session.return_value.__aenter__.return_value
        now = datetime.now(timezone.utc)

        # Simulate: 8000 recently-calculated, 8000 fresh (all recently-calculated are fresh)
        row = Mock()
        row.total = 8000  # Recently-calculated markets (4h window)
        row.fresh = 8000  # All of them are fresh (2h window)
        row.oldest_score = now - timedelta(hours=1)
        row.newest_score = now - timedelta(minutes=5)
        result_mock = Mock()
        result_mock.fetchone.return_value = row
        session.execute = AsyncMock(return_value=result_mock)

        # Tier 2 completed recently
        service._last_tier2_completion = now - timedelta(minutes=10)

        mock_alert_manager = Mock()
        mock_alert_manager.get_active_alerts.return_value = []

        with patch(
            "polytrader.analytics.factors.factor_calculation_service.logger"
        ) as mock_logger, patch(
            "polytrader.analytics.factors.factor_calculation_service.get_alert_manager",
            return_value=mock_alert_manager,
        ):
            await service._check_factor_health()

        # fresh_pct = 8000/8000 = 1.0 → should be OK, NOT an error
        mock_logger.info.assert_called_once()
        call = mock_logger.info.call_args
        assert call[0][0] == "factor_health_ok"
        assert call[1]["fresh_pct"] == 1.0
        mock_logger.error.assert_not_called()

    @pytest.mark.asyncio
    async def test_health_check_sql_uses_4h_window_for_total(self, service, mock_database):
        """Verify the SQL query uses '4 hours' interval for total denominator."""
        session = mock_database.async_session.return_value.__aenter__.return_value
        result_mock = Mock()
        result_mock.fetchone.return_value = None
        session.execute = AsyncMock(return_value=result_mock)

        with patch(
            "polytrader.analytics.factors.factor_calculation_service.logger"
        ):
            await service._check_factor_health()

        # Check the SQL text passed to session.execute
        call_args = session.execute.call_args
        sql_text = str(call_args[0][0])
        # Total subquery should use 4 hours window (recently-calculated markets)
        assert "4 hours" in sql_text
        # Fresh subquery should use 2 hours window
        assert "2 hours" in sql_text


class TestNeedsRecalculation:
    """Test _needs_recalculation() with OHLCV + TMA dual-source cache invalidation."""

    @pytest.fixture
    def mock_database(self):
        db = Mock()
        db.async_session.return_value.__aenter__ = AsyncMock(return_value=AsyncMock())
        db.async_session.return_value.__aexit__ = AsyncMock(return_value=None)
        return db

    @pytest.fixture
    def service(self, mock_database):
        svc = FactorCalculationService(database=mock_database)
        svc._enable_incremental_updates = True
        return svc

    def _mock_session(self, last_factor_calc, last_ohlcv_update):
        """Create a mock session that returns the given timestamps for factor + OHLCV queries."""
        session = AsyncMock()

        # _needs_recalculation does two queries: last factor calc, then last OHLCV
        factor_result = Mock()
        factor_result.scalar_one_or_none.return_value = last_factor_calc

        ohlcv_result = Mock()
        ohlcv_result.scalar_one_or_none.return_value = last_ohlcv_update

        session.execute = AsyncMock(side_effect=[factor_result, ohlcv_result])
        return session

    @pytest.mark.asyncio
    async def test_no_ohlcv_but_tma_changed(self, service):
        """Market with NO OHLCV but fresh TMA data should recalculate."""
        now = datetime.now(timezone.utc)
        last_calc = now - timedelta(hours=2)
        tma_time = now - timedelta(minutes=30)  # TMA updated after last calc

        session = self._mock_session(
            last_factor_calc=last_calc,
            last_ohlcv_update=None,  # No OHLCV
        )
        tma_freshness = {"market_123": tma_time}

        result = await service._needs_recalculation(
            "market_123", "outcome_1", session, tma_freshness=tma_freshness
        )
        assert result is True

    @pytest.mark.asyncio
    async def test_no_ohlcv_no_tma(self, service):
        """Market with NO OHLCV and NO TMA should NOT recalculate."""
        now = datetime.now(timezone.utc)
        last_calc = now - timedelta(hours=2)

        session = self._mock_session(
            last_factor_calc=last_calc,
            last_ohlcv_update=None,
        )
        tma_freshness = {}  # No TMA for this market

        result = await service._needs_recalculation(
            "market_123", "outcome_1", session, tma_freshness=tma_freshness
        )
        assert result is False

    @pytest.mark.asyncio
    async def test_ohlcv_fresh_tma_stale(self, service):
        """Market with fresh OHLCV but stale TMA should recalculate (OHLCV triggers)."""
        now = datetime.now(timezone.utc)
        last_calc = now - timedelta(hours=2)
        ohlcv_time = now - timedelta(minutes=30)  # Fresh
        tma_time = now - timedelta(hours=3)  # Stale (before last calc)

        session = self._mock_session(
            last_factor_calc=last_calc,
            last_ohlcv_update=ohlcv_time,
        )
        tma_freshness = {"market_123": tma_time}

        result = await service._needs_recalculation(
            "market_123", "outcome_1", session, tma_freshness=tma_freshness
        )
        assert result is True

    @pytest.mark.asyncio
    async def test_both_stale(self, service):
        """Market with both OHLCV and TMA older than last calc should NOT recalculate."""
        now = datetime.now(timezone.utc)
        last_calc = now - timedelta(hours=1)
        ohlcv_time = now - timedelta(hours=2)  # Stale
        tma_time = now - timedelta(hours=3)  # Stale

        session = self._mock_session(
            last_factor_calc=last_calc,
            last_ohlcv_update=ohlcv_time,
        )
        tma_freshness = {"market_123": tma_time}

        result = await service._needs_recalculation(
            "market_123", "outcome_1", session, tma_freshness=tma_freshness
        )
        assert result is False

    @pytest.mark.asyncio
    async def test_tma_freshness_none_backward_compat(self, service):
        """When tma_freshness is None (not provided), TMA check is skipped — backward compatible."""
        now = datetime.now(timezone.utc)
        last_calc = now - timedelta(hours=1)

        session = self._mock_session(
            last_factor_calc=last_calc,
            last_ohlcv_update=None,  # No OHLCV
        )

        # tma_freshness=None (default) — old callers don't pass it
        result = await service._needs_recalculation(
            "market_123", "outcome_1", session, tma_freshness=None
        )
        assert result is False  # No OHLCV, no TMA check → skip

    @pytest.mark.asyncio
    async def test_no_previous_calc_always_recalculates(self, service):
        """Market with no previous factor calculation should always recalculate."""
        session = AsyncMock()
        factor_result = Mock()
        factor_result.scalar_one_or_none.return_value = None  # No previous calc
        session.execute = AsyncMock(return_value=factor_result)

        result = await service._needs_recalculation(
            "market_123", "outcome_1", session, tma_freshness={}
        )
        assert result is True

    @pytest.mark.asyncio
    async def test_incremental_disabled_always_recalculates(self, service):
        """When incremental updates are disabled, should always return True."""
        service._enable_incremental_updates = False
        session = AsyncMock()

        result = await service._needs_recalculation(
            "market_123", "outcome_1", session, tma_freshness={}
        )
        assert result is True
        # Should not have queried the DB at all
        session.execute.assert_not_called()


class TestBatchFetchTmaFreshness:
    """Test _batch_fetch_tma_freshness() batch query."""

    @pytest.fixture
    def mock_database(self):
        db = Mock()
        db.async_session.return_value.__aenter__ = AsyncMock(return_value=AsyncMock())
        db.async_session.return_value.__aexit__ = AsyncMock(return_value=None)
        return db

    @pytest.fixture
    def service(self, mock_database):
        return FactorCalculationService(database=mock_database)

    @pytest.mark.asyncio
    async def test_batch_fetch_empty_input(self, service):
        """Empty market_ids list should return empty dict without querying."""
        session = AsyncMock()
        result = await service._batch_fetch_tma_freshness([], session)
        assert result == {}
        session.execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_batch_fetch_returns_timestamps(self, service):
        """Should return market_id -> timestamp mapping from query results."""
        now = datetime.now(timezone.utc)
        session = AsyncMock()

        row1 = Mock()
        row1.market_id = "market_1"
        row1.latest_activity = now - timedelta(hours=1)
        row2 = Mock()
        row2.market_id = "market_2"
        row2.latest_activity = now - timedelta(hours=2)

        query_result = Mock()
        query_result.fetchall.return_value = [row1, row2]
        session.execute = AsyncMock(return_value=query_result)

        result = await service._batch_fetch_tma_freshness(
            ["market_1", "market_2", "market_3"], session
        )

        assert len(result) == 2
        assert result["market_1"] == row1.latest_activity
        assert result["market_2"] == row2.latest_activity
        assert "market_3" not in result  # No TMA data

    @pytest.mark.asyncio
    async def test_batch_fetch_error_returns_empty(self, service):
        """On DB error, should return empty dict (graceful degradation)."""
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=Exception("DB connection lost"))

        result = await service._batch_fetch_tma_freshness(
            ["market_1", "market_2"], session
        )
        assert result == {}

    @pytest.mark.asyncio
    async def test_batch_fetch_filters_none_timestamps(self, service):
        """Rows with None latest_activity should be excluded."""
        session = AsyncMock()

        row1 = Mock()
        row1.market_id = "market_1"
        row1.latest_activity = datetime.now(timezone.utc)
        row2 = Mock()
        row2.market_id = "market_2"
        row2.latest_activity = None  # Should be filtered out

        query_result = Mock()
        query_result.fetchall.return_value = [row1, row2]
        session.execute = AsyncMock(return_value=query_result)

        result = await service._batch_fetch_tma_freshness(
            ["market_1", "market_2"], session
        )

        assert len(result) == 1
        assert "market_1" in result
        assert "market_2" not in result
