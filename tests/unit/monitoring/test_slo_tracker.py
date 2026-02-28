"""
Unit tests for SLO tracker.

Tests:
- SLO definition and configuration
- SLO status calculation
- Error budget tracking
- Compliance checking
- Report generation
- Violation detection
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from polytrader.monitoring.slo_tracker import (
    SLO,
    SLOStatus,
    SLOTracker,
)


@pytest.fixture
def mock_database():
    """Mock database."""
    db = MagicMock()

    # Mock session context manager
    session_mock = MagicMock()
    db.session.return_value.__enter__.return_value = session_mock
    db.session.return_value.__exit__.return_value = None

    return db


@pytest.fixture
def slo_tracker(mock_database):
    """SLO tracker instance."""
    return SLOTracker(database=mock_database)


def test_slo_initialization():
    """Test SLO initialization."""
    slo = SLO(
        name="test_slo",
        description="Test SLO",
        target=0.995,
        measurement_window_hours=720,
    )

    assert slo.name == "test_slo"
    assert slo.description == "Test SLO"
    assert slo.target == pytest.approx(0.995)
    assert slo.error_budget == pytest.approx(0.005)


def test_slo_status_compliant():
    """Test SLO status when compliant."""
    slo = SLO(
        name="test_slo",
        description="Test SLO",
        target=0.995,
    )

    status = SLOStatus(
        slo=slo,
        current_value=0.997,  # Above target
        total_operations=1000,
        successful_operations=997,
        measurement_period_start=datetime.now(timezone.utc) - timedelta(days=30),
        measurement_period_end=datetime.now(timezone.utc),
    )

    assert status.is_compliant is True
    assert status.compliance_pct == pytest.approx(99.7)
    assert status.error_budget_remaining == pytest.approx(0.4)  # 40% remaining (0.003/0.005 = 60% consumed)


def test_slo_status_non_compliant():
    """Test SLO status when non-compliant."""
    slo = SLO(
        name="test_slo",
        description="Test SLO",
        target=0.995,
    )

    status = SLOStatus(
        slo=slo,
        current_value=0.990,  # Below target
        total_operations=1000,
        successful_operations=990,
        measurement_period_start=datetime.now(timezone.utc) - timedelta(days=30),
        measurement_period_end=datetime.now(timezone.utc),
    )

    assert status.is_compliant is False
    assert status.compliance_pct == pytest.approx(99.0)
    assert status.error_budget_consumed_pct == pytest.approx(200.0)  # 200% consumed (exceeded budget by 2x)


def test_slo_status_error_budget():
    """Test error budget calculations."""
    slo = SLO(
        name="test_slo",
        description="Test SLO",
        target=0.99,  # 99% target, 1% error budget
    )

    # Half error budget consumed (99.5% actual vs 99% target)
    status = SLOStatus(
        slo=slo,
        current_value=0.995,
        total_operations=1000,
        successful_operations=995,
        measurement_period_start=datetime.now(timezone.utc) - timedelta(days=30),
        measurement_period_end=datetime.now(timezone.utc),
    )

    assert 40 < status.error_budget_consumed_pct < 60  # ~50% consumed


def test_tracker_initialization(slo_tracker):
    """Test SLO tracker initialization."""
    assert "signal_generation_availability" in slo_tracker.slos
    assert "order_execution_success" in slo_tracker.slos
    assert "position_sync_accuracy" in slo_tracker.slos
    assert "api_response_time" in slo_tracker.slos


def test_tracker_get_slo_status(slo_tracker, mock_database):
    """Test getting SLO status."""
    # Mock database query results
    mock_result = MagicMock()
    mock_result.__getitem__ = lambda self, idx: 1000 if idx == 0 else 997

    session_mock = mock_database.session.return_value.__enter__.return_value
    session_mock.execute.return_value.fetchone.return_value = mock_result

    status = slo_tracker.get_slo_status("signal_generation_availability")

    assert status is not None
    assert status.slo.name == "signal_generation_availability"


def test_tracker_get_all_slo_statuses(slo_tracker):
    """Test getting all SLO statuses."""
    with patch.object(slo_tracker, "get_slo_status") as mock_get_status:
        mock_status = MagicMock()
        mock_get_status.return_value = mock_status

        statuses = slo_tracker.get_all_slo_statuses()

        assert len(statuses) == 4
        assert "signal_generation_availability" in statuses
        assert "order_execution_success" in statuses


def test_tracker_generate_slo_report(slo_tracker):
    """Test SLO report generation."""
    with patch.object(slo_tracker, "get_all_slo_statuses") as mock_get_statuses:
        # Mock compliant SLO
        slo = SLO(name="test_slo", description="Test", target=0.995)
        status = SLOStatus(
            slo=slo,
            current_value=0.997,
            total_operations=1000,
            successful_operations=997,
            measurement_period_start=datetime.now(timezone.utc) - timedelta(days=30),
            measurement_period_end=datetime.now(timezone.utc),
        )
        mock_get_statuses.return_value = {"test_slo": status}

        report = slo_tracker.generate_slo_report()

        assert "generated_at" in report
        assert "slos" in report
        assert "summary" in report
        assert report["summary"]["total_slos"] == 1
        assert report["summary"]["compliant_slos"] == 1
        assert report["summary"]["violated_slos"] == 0


def test_tracker_check_slo_violations(slo_tracker):
    """Test SLO violation detection."""
    with patch.object(slo_tracker, "get_all_slo_statuses") as mock_get_statuses:
        # Mock violated SLO
        slo = SLO(name="test_slo", description="Test", target=0.995)
        violated_status = SLOStatus(
            slo=slo,
            current_value=0.990,  # Below target
            total_operations=1000,
            successful_operations=990,
            measurement_period_start=datetime.now(timezone.utc) - timedelta(days=30),
            measurement_period_end=datetime.now(timezone.utc),
        )

        # Mock compliant SLO
        compliant_status = SLOStatus(
            slo=slo,
            current_value=0.997,
            total_operations=1000,
            successful_operations=997,
            measurement_period_start=datetime.now(timezone.utc) - timedelta(days=30),
            measurement_period_end=datetime.now(timezone.utc),
        )

        mock_get_statuses.return_value = {
            "violated": violated_status,
            "compliant": compliant_status,
        }

        violations = slo_tracker.check_slo_violations()

        assert len(violations) == 1
        assert violations[0]["slo_name"] == "violated"
        assert violations[0]["gap"] > 0


def test_specific_slo_targets(slo_tracker):
    """Test that specific SLO targets are set correctly."""
    # Signal generation: 99.5%
    slo = slo_tracker.slos["signal_generation_availability"]
    assert slo.target == 0.995

    # Order execution: 98%
    slo = slo_tracker.slos["order_execution_success"]
    assert slo.target == 0.98

    # Position sync: 99.9%
    slo = slo_tracker.slos["position_sync_accuracy"]
    assert slo.target == 0.999

    # API response time: 95%
    slo = slo_tracker.slos["api_response_time"]
    assert slo.target == 0.95


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
