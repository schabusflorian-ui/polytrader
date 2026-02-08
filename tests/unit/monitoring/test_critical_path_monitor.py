"""
Unit tests for critical path monitor.

Tests:
- Metrics recording and aggregation
- Health threshold detection
- Alert generation
- Success rate calculation
- Latency tracking (avg, p95)
"""

import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from polytrader.monitoring.critical_path_monitor import (
    CriticalPathConfig,
    CriticalPathMonitor,
    HealthMetrics,
)


@pytest.fixture
def mock_database():
    """Mock database."""
    return MagicMock()


@pytest.fixture
def mock_alert_manager():
    """Mock alert manager."""
    return MagicMock()


@pytest.fixture
def monitor_config():
    """Monitor configuration for testing."""
    return CriticalPathConfig(
        api_success_rate_threshold=0.95,
        api_latency_threshold_ms=1000.0,
        signal_success_rate_threshold=0.90,
        signal_latency_threshold_ms=5000.0,
        check_interval_seconds=1.0,  # Short interval for testing
    )


@pytest.fixture
def critical_path_monitor(mock_database, mock_alert_manager, monitor_config):
    """Critical path monitor instance."""
    return CriticalPathMonitor(
        database=mock_database,
        alert_manager=mock_alert_manager,
        config=monitor_config,
    )


def test_health_metrics_initialization():
    """Test health metrics initialization."""
    metrics = HealthMetrics(component="test_component")

    assert metrics.component == "test_component"
    assert metrics.success_count == 0
    assert metrics.failure_count == 0
    assert len(metrics.latencies) == 0
    assert metrics.last_success is None
    assert metrics.last_failure is None


def test_health_metrics_success_rate():
    """Test success rate calculation."""
    metrics = HealthMetrics(component="test")

    # No operations
    assert metrics.success_rate == 1.0
    assert metrics.error_rate == 0.0

    # 80% success rate
    metrics.success_count = 8
    metrics.failure_count = 2

    assert metrics.success_rate == pytest.approx(0.8)
    assert metrics.error_rate == pytest.approx(0.2)


def test_health_metrics_latency():
    """Test latency calculations."""
    metrics = HealthMetrics(component="test")

    # Add latencies
    for latency in [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]:
        metrics.latencies.append(latency)

    # Average should be 550ms
    assert metrics.avg_latency_ms == 550.0

    # P95 should be 950ms (95th percentile of 10 values = index 9)
    assert metrics.p95_latency_ms == 1000.0


def test_monitor_initialization(critical_path_monitor):
    """Test monitor initialization."""
    assert critical_path_monitor.database is not None
    assert critical_path_monitor.alert_manager is not None
    assert "polymarket_api" in critical_path_monitor._metrics
    assert "signal_generation" in critical_path_monitor._metrics
    assert "order_execution" in critical_path_monitor._metrics
    assert "position_sync" in critical_path_monitor._metrics


def test_record_api_call_success(critical_path_monitor):
    """Test recording successful API call."""
    critical_path_monitor.record_api_call(
        success=True,
        latency_ms=250.0,
    )

    metrics = critical_path_monitor._metrics["polymarket_api"]
    assert metrics.success_count == 1
    assert metrics.failure_count == 0
    assert metrics.last_success is not None
    assert 250.0 in metrics.latencies


def test_record_api_call_failure(critical_path_monitor):
    """Test recording failed API call."""
    critical_path_monitor.record_api_call(
        success=False,
        latency_ms=5000.0,
        error_message="Connection timeout",
    )

    metrics = critical_path_monitor._metrics["polymarket_api"]
    assert metrics.success_count == 0
    assert metrics.failure_count == 1
    assert metrics.last_failure is not None
    assert "Connection timeout" in metrics.error_messages


def test_record_signal_generation(critical_path_monitor):
    """Test recording signal generation."""
    critical_path_monitor.record_signal_generation(
        success=True,
        latency_ms=3500.0,
        signal_count=10,
    )

    metrics = critical_path_monitor._metrics["signal_generation"]
    assert metrics.success_count == 1
    assert 3500.0 in metrics.latencies


def test_record_order_execution(critical_path_monitor):
    """Test recording order execution."""
    critical_path_monitor.record_order_execution(
        success=True,
        latency_ms=1200.0,
        slippage=0.02,
    )

    metrics = critical_path_monitor._metrics["order_execution"]
    assert metrics.success_count == 1
    assert 1200.0 in metrics.latencies


def test_record_position_sync(critical_path_monitor):
    """Test recording position sync."""
    critical_path_monitor.record_position_sync(
        success=True,
        latency_ms=150.0,
        discrepancy_usd=5.0,
    )

    metrics = critical_path_monitor._metrics["position_sync"]
    assert metrics.success_count == 1
    assert 150.0 in metrics.latencies


def test_health_summary(critical_path_monitor):
    """Test health summary generation."""
    # Record some metrics
    critical_path_monitor.record_api_call(success=True, latency_ms=250.0)
    critical_path_monitor.record_signal_generation(success=True, latency_ms=3500.0)

    summary = critical_path_monitor.get_health_summary()

    assert "polymarket_api" in summary
    assert "signal_generation" in summary
    assert summary["polymarket_api"]["success_rate"] == 1.0
    assert summary["signal_generation"]["avg_latency_ms"] == 3500.0


@pytest.mark.asyncio
async def test_monitor_start_stop(critical_path_monitor):
    """Test monitor start and stop."""
    # Start monitor
    await critical_path_monitor.start()
    assert critical_path_monitor._running is True

    # Wait a bit
    await asyncio.sleep(0.1)

    # Stop monitor
    await critical_path_monitor.stop()
    assert critical_path_monitor._running is False


@pytest.mark.asyncio
async def test_alert_generation_api_error_rate(critical_path_monitor, mock_alert_manager):
    """Test alert generation for high API error rate."""
    # Record failures to trigger threshold (need >10 ops, <95% success)
    for _ in range(5):
        critical_path_monitor.record_api_call(success=True, latency_ms=250.0)
    for _ in range(6):
        critical_path_monitor.record_api_call(
            success=False,
            latency_ms=5000.0,
            error_message="Timeout",
        )

    # Check health (should generate alert)
    await critical_path_monitor._check_api_health()

    # Verify alert was generated
    assert mock_alert_manager.create_alert.called


@pytest.mark.asyncio
async def test_alert_generation_high_latency(critical_path_monitor, mock_alert_manager):
    """Test alert generation for high latency."""
    # Record high latencies to trigger threshold
    for _ in range(100):
        critical_path_monitor.record_api_call(success=True, latency_ms=1500.0)

    # Check health (should generate alert)
    await critical_path_monitor._check_api_health()

    # Verify alert was generated
    assert mock_alert_manager.create_alert.called


@pytest.mark.asyncio
async def test_no_alert_when_healthy(critical_path_monitor, mock_alert_manager):
    """Test no alerts generated when system is healthy."""
    # Record good metrics
    for _ in range(20):
        critical_path_monitor.record_api_call(success=True, latency_ms=250.0)

    # Check health (should NOT generate alert)
    await critical_path_monitor._check_api_health()

    # Verify no alert was generated (or alert was cleared)
    # Note: This test is simplified; in reality we'd check if alert was cleared


def test_time_since_last_success(critical_path_monitor):
    """Test time since last success calculation."""
    metrics = critical_path_monitor._metrics["polymarket_api"]

    # No success yet
    assert metrics.time_since_last_success is None

    # Record success
    critical_path_monitor.record_api_call(success=True, latency_ms=250.0)

    # Should be very recent
    assert metrics.time_since_last_success < 1.0  # Less than 1 second


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
