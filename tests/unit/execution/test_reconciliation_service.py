"""
Unit tests for BrokerReconciliationService.

Tests reconciliation logic without requiring real API credentials.
"""

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, Mock, patch

import pytest

from polytrader.execution.reconciliation_service import (
    BrokerReconciliationService,
    PositionMismatch,
    ReconciliationReport,
)


@pytest.fixture
def mock_engine():
    """Mock database engine."""
    engine = Mock()
    conn = Mock()
    engine.connect.return_value.__enter__ = Mock(return_value=conn)
    engine.connect.return_value.__exit__ = Mock(return_value=False)
    return engine


@pytest.fixture
def mock_data_client():
    """Mock DataClient for broker API."""
    client = Mock()
    return client


@pytest.fixture
def reconciliation_service(mock_engine, mock_data_client):
    """BrokerReconciliationService with mocked dependencies."""
    with patch('polytrader.execution.reconciliation_service.get_engine', return_value=mock_engine):
        with patch('polytrader.data.polymarket.DataClient', return_value=mock_data_client):
            service = BrokerReconciliationService(mismatch_threshold_pct=Decimal("0.1"))
            service.data_client = mock_data_client
            return service


class TestReconciliationServiceInitialization:
    """Test service initialization."""

    def test_service_initializes_with_defaults(self):
        """Service should initialize with default threshold."""
        with patch('polytrader.execution.reconciliation_service.get_engine'):
            with patch('polytrader.data.polymarket.DataClient'):
                service = BrokerReconciliationService()
                assert service.mismatch_threshold_pct == Decimal("0.1")
                assert service._last_reconciliation_time is None

    def test_service_initializes_with_custom_threshold(self):
        """Service should accept custom mismatch threshold."""
        with patch('polytrader.execution.reconciliation_service.get_engine'):
            with patch('polytrader.data.polymarket.DataClient'):
                service = BrokerReconciliationService(mismatch_threshold_pct=Decimal("0.5"))
                assert service.mismatch_threshold_pct == Decimal("0.5")

    def test_data_client_initialization_failure_handled(self):
        """Service should handle DataClient initialization failure gracefully."""
        with patch('polytrader.execution.reconciliation_service.get_engine'):
            with patch('polytrader.data.polymarket.DataClient', side_effect=Exception("API error")):
                service = BrokerReconciliationService()
                assert service.data_client is None


class TestPositionMatching:
    """Test position matching logic."""

    def test_perfect_match_no_mismatches(self, reconciliation_service, mock_engine, mock_data_client):
        """When local and broker positions match exactly, report zero mismatches."""
        # Setup: Local DB has 100 shares
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_1", "outcome_1", Decimal("100")),
        ]

        # Setup: Broker also has 100 shares
        mock_data_client.get_positions.return_value = [
            {
                "market_id": "market_1",
                "outcome_id": "outcome_1",
                "quantity": "100",
            }
        ]

        report = reconciliation_service.reconcile_positions()

        assert report.total_positions == 1
        assert report.mismatch_count == 0
        assert len(report.mismatches) == 0
        assert report.has_critical_mismatch is False

    def test_small_mismatch_below_threshold_ignored(self, reconciliation_service, mock_engine, mock_data_client):
        """Mismatch below 0.1% threshold should not trigger alert."""
        # Setup: Local DB has 100 shares, broker has 100.05 (0.05% diff)
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_1", "outcome_1", Decimal("100")),
        ]

        mock_data_client.get_positions.return_value = [
            {
                "market_id": "market_1",
                "outcome_id": "outcome_1",
                "quantity": "100.05",
            }
        ]

        report = reconciliation_service.reconcile_positions()

        assert report.total_positions == 1
        assert report.mismatch_count == 0
        assert report.has_critical_mismatch is False

    def test_mismatch_above_threshold_detected(self, reconciliation_service, mock_engine, mock_data_client):
        """Mismatch above 0.1% threshold should be detected."""
        # Setup: Local DB has 100 shares, broker has 101 (1% diff)
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_1", "outcome_1", Decimal("100")),
        ]

        mock_data_client.get_positions.return_value = [
            {
                "market_id": "market_1",
                "outcome_id": "outcome_1",
                "quantity": "101",
            }
        ]

        with patch('polytrader.execution.reconciliation_service.get_kill_switch') as mock_kill_switch:
            report = reconciliation_service.reconcile_positions()

            assert report.total_positions == 1
            assert report.mismatch_count == 1
            assert len(report.mismatches) == 1
            assert report.has_critical_mismatch is True

            # Verify mismatch details
            mismatch = report.mismatches[0]
            assert mismatch.market_id == "market_1"
            assert mismatch.outcome_id == "outcome_1"
            assert mismatch.local_quantity == Decimal("100")
            assert mismatch.broker_quantity == Decimal("101")
            assert mismatch.difference == Decimal("1")
            assert mismatch.difference_pct == Decimal("1")

            # Verify kill switch was triggered
            mock_kill_switch.return_value.activate.assert_called_once()

    def test_position_missing_in_broker(self, reconciliation_service, mock_engine, mock_data_client):
        """Position in local DB but not in broker should be flagged."""
        # Setup: Local DB has position
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_1", "outcome_1", Decimal("100")),
        ]

        # Setup: Broker has no positions
        mock_data_client.get_positions.return_value = []

        with patch('polytrader.execution.reconciliation_service.get_kill_switch') as mock_kill_switch:
            report = reconciliation_service.reconcile_positions()

            assert report.mismatch_count == 1
            assert report.has_critical_mismatch is True

            mismatch = report.mismatches[0]
            assert mismatch.local_quantity == Decimal("100")
            assert mismatch.broker_quantity == Decimal("0")
            assert mismatch.difference_pct == Decimal("100")  # 100% mismatch

    def test_position_only_in_broker(self, reconciliation_service, mock_engine, mock_data_client):
        """Position in broker but not in local DB should be flagged."""
        # Setup: Local DB has no positions
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = []

        # Setup: Broker has position
        mock_data_client.get_positions.return_value = [
            {
                "market_id": "market_1",
                "outcome_id": "outcome_1",
                "quantity": "100",
            }
        ]

        with patch('polytrader.execution.reconciliation_service.get_kill_switch') as mock_kill_switch:
            report = reconciliation_service.reconcile_positions()

            assert report.mismatch_count == 1
            assert report.has_critical_mismatch is True

            mismatch = report.mismatches[0]
            assert mismatch.local_quantity == Decimal("0")
            assert mismatch.broker_quantity == Decimal("100")
            assert mismatch.difference_pct == Decimal("100")

    def test_multiple_positions_mixed_results(self, reconciliation_service, mock_engine, mock_data_client):
        """Multiple positions with mix of matches and mismatches."""
        # Setup: 3 positions in local DB
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_1", "outcome_1", Decimal("100")),  # Perfect match
            ("market_2", "outcome_2", Decimal("50")),   # 10% mismatch
            ("market_3", "outcome_3", Decimal("200")),  # Missing in broker
        ]

        # Setup: Broker positions
        mock_data_client.get_positions.return_value = [
            {"market_id": "market_1", "outcome_id": "outcome_1", "quantity": "100"},     # Match
            {"market_id": "market_2", "outcome_id": "outcome_2", "quantity": "55"},      # Mismatch
            {"market_id": "market_4", "outcome_id": "outcome_4", "quantity": "75"},      # Only in broker
        ]

        with patch('polytrader.execution.reconciliation_service.get_kill_switch'):
            report = reconciliation_service.reconcile_positions()

            assert report.total_positions == 3
            assert report.mismatch_count == 3  # market_2 (10%), market_3 (100%), market_4 (100%)
            assert report.has_critical_mismatch is True


class TestBrokerAPIFieldMapping:
    """Test handling of different field name variations from broker API."""

    def test_market_id_field_variations(self, reconciliation_service, mock_engine, mock_data_client):
        """Service should handle different market_id field names."""
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_1", "outcome_1", Decimal("100")),
        ]

        # Test with "market" instead of "market_id"
        mock_data_client.get_positions.return_value = [
            {
                "market": "market_1",
                "outcome_id": "outcome_1",
                "quantity": "100",
            }
        ]

        report = reconciliation_service.reconcile_positions()
        assert report.mismatch_count == 0

    def test_outcome_id_field_variations(self, reconciliation_service, mock_engine, mock_data_client):
        """Service should handle different outcome_id field names."""
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_1", "outcome_1", Decimal("100")),
        ]

        # Test with "asset_id" instead of "outcome_id"
        mock_data_client.get_positions.return_value = [
            {
                "market_id": "market_1",
                "asset_id": "outcome_1",
                "quantity": "100",
            }
        ]

        report = reconciliation_service.reconcile_positions()
        assert report.mismatch_count == 0

    def test_quantity_field_variations(self, reconciliation_service, mock_engine, mock_data_client):
        """Service should handle different quantity field names."""
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_1", "outcome_1", Decimal("100")),
        ]

        # Test with "size" instead of "quantity"
        mock_data_client.get_positions.return_value = [
            {
                "market_id": "market_1",
                "outcome_id": "outcome_1",
                "size": "100",
            }
        ]

        report = reconciliation_service.reconcile_positions()
        assert report.mismatch_count == 0

    def test_invalid_position_missing_fields_skipped(self, reconciliation_service, mock_engine, mock_data_client):
        """Positions missing required fields should be skipped with warning."""
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = []

        # Broker returns position with missing outcome_id
        mock_data_client.get_positions.return_value = [
            {
                "market_id": "market_1",
                "quantity": "100",
                # missing outcome_id
            }
        ]

        report = reconciliation_service.reconcile_positions()

        # Should not crash, should skip invalid position
        assert report.mismatch_count == 0  # Skipped, not counted as mismatch


class TestErrorHandling:
    """Test error handling and fail-safe behavior."""

    def test_broker_api_failure_returns_safe_report(self, reconciliation_service, mock_engine, mock_data_client):
        """When broker API fails, should return fail-safe report without triggering kill switch."""
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_1", "outcome_1", Decimal("100")),
        ]

        # Broker API fails
        mock_data_client.get_positions.side_effect = Exception("API connection failed")

        report = reconciliation_service.reconcile_positions()

        # Should NOT trigger kill switch on error
        assert report.total_positions == 0
        assert report.mismatch_count == 0
        assert report.has_critical_mismatch is False

    def test_database_query_failure_returns_safe_report(self, reconciliation_service, mock_engine, mock_data_client):
        """When database query fails, should return fail-safe report."""
        # Database query fails
        mock_engine.connect.return_value.__enter__.return_value.execute.side_effect = Exception("DB error")

        report = reconciliation_service.reconcile_positions()

        assert report.total_positions == 0
        assert report.has_critical_mismatch is False

    def test_data_client_not_initialized_raises_error(self, reconciliation_service, mock_engine):
        """When DataClient is None, _get_broker_positions should raise BrokerConnectionError."""
        from polytrader.core.exceptions import BrokerConnectionError

        reconciliation_service.data_client = None

        with pytest.raises(BrokerConnectionError, match="DataClient not initialized"):
            reconciliation_service._get_broker_positions()


class TestTimezoneHandling:
    """Test timezone-aware datetime handling."""

    def test_check_time_is_timezone_aware(self, reconciliation_service, mock_engine, mock_data_client):
        """Reconciliation check_time should be timezone-aware UTC."""
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = []
        mock_data_client.get_positions.return_value = []

        report = reconciliation_service.reconcile_positions()

        assert report.check_time.tzinfo is not None
        assert report.check_time.tzinfo == timezone.utc

    def test_last_reconciliation_time_updated(self, reconciliation_service, mock_engine, mock_data_client):
        """_last_reconciliation_time should be updated after each check."""
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = []
        mock_data_client.get_positions.return_value = []

        assert reconciliation_service._last_reconciliation_time is None

        report = reconciliation_service.reconcile_positions()

        assert reconciliation_service._last_reconciliation_time is not None
        assert reconciliation_service._last_reconciliation_time == report.check_time


class TestKillSwitchActivation:
    """Test kill switch activation logic."""

    def test_kill_switch_activated_on_single_mismatch(self, reconciliation_service, mock_engine, mock_data_client):
        """Kill switch should activate on ANY mismatch above threshold."""
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_1", "outcome_1", Decimal("100")),
        ]

        mock_data_client.get_positions.return_value = [
            {"market_id": "market_1", "outcome_id": "outcome_1", "quantity": "105"},  # 5% mismatch
        ]

        with patch('polytrader.execution.reconciliation_service.get_kill_switch') as mock_kill_switch:
            mock_kill_switch_instance = Mock()
            mock_kill_switch.return_value = mock_kill_switch_instance

            report = reconciliation_service.reconcile_positions()

            # Verify kill switch was activated
            mock_kill_switch_instance.activate.assert_called_once()
            call_args = mock_kill_switch_instance.activate.call_args

            # Verify activation reason includes count
            assert "1 position(s) differ" in call_args.kwargs['reason']

            # Verify trigger type
            from polytrader.orchestration.kill_switch import KillSwitchTrigger
            assert call_args.kwargs['triggered_by'] == KillSwitchTrigger.RECONCILIATION

    def test_kill_switch_includes_mismatch_details(self, reconciliation_service, mock_engine, mock_data_client):
        """Kill switch activation should include mismatch details in reason."""
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_abc", "outcome_xyz", Decimal("100")),
        ]

        mock_data_client.get_positions.return_value = [
            {"market_id": "market_abc", "outcome_id": "outcome_xyz", "quantity": "110"},
        ]

        with patch('polytrader.execution.reconciliation_service.get_kill_switch') as mock_kill_switch:
            mock_kill_switch_instance = Mock()
            mock_kill_switch.return_value = mock_kill_switch_instance

            reconciliation_service.reconcile_positions()

            reason = mock_kill_switch_instance.activate.call_args.kwargs['reason']

            # Should include key details: count, quantities, and percentage
            assert "1 position(s) differ" in reason  # Mismatch count
            assert "local=" in reason  # Local quantity
            assert "broker=" in reason  # Broker quantity
            assert "%" in reason  # Percentage diff
            assert "100" in reason  # Local quantity value
            assert "110" in reason  # Broker quantity value

    def test_no_kill_switch_on_perfect_match(self, reconciliation_service, mock_engine, mock_data_client):
        """Kill switch should NOT activate when positions match perfectly."""
        mock_engine.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [
            ("market_1", "outcome_1", Decimal("100")),
        ]

        mock_data_client.get_positions.return_value = [
            {"market_id": "market_1", "outcome_id": "outcome_1", "quantity": "100"},
        ]

        with patch('polytrader.execution.reconciliation_service.get_kill_switch') as mock_kill_switch:
            reconciliation_service.reconcile_positions()

            # Kill switch should NOT be called
            mock_kill_switch.return_value.activate.assert_not_called()


class TestReconciliationMonitorLoop:
    """Test background reconciliation monitor loop."""

    @pytest.mark.asyncio
    async def test_monitor_loop_imports_correctly(self):
        """Monitor loop should be importable."""
        from polytrader.execution.reconciliation_service import reconciliation_monitor_loop
        assert callable(reconciliation_monitor_loop)
