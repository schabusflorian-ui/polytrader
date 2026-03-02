"""
Integration tests for latency tracking.
"""

import pytest
import time
from polytrader.core.latency_tracker import LatencyTracker, get_latency_tracker


class TestLatencyTracker:
    """Test latency tracking functionality."""

    def test_basic_measurement(self):
        """Test basic latency measurement."""
        tracker = LatencyTracker()
        
        with tracker.measure("test_operation"):
            time.sleep(0.01)  # 10ms
        
        measurements = tracker.get_recent_measurements("test_operation")
        assert len(measurements) == 1
        assert measurements[0].latency_ms >= 10.0
        assert measurements[0].operation_name == "test_operation"

    def test_component_breakdown(self):
        """Test component-level latency breakdown."""
        tracker = LatencyTracker()
        
        with tracker.measure("parent_operation"):
            with tracker.measure_component("component_a"):
                time.sleep(0.005)  # 5ms
            with tracker.measure_component("component_b"):
                time.sleep(0.003)  # 3ms
        
        # Should have 3 measurements: parent + 2 components
        all_measurements = tracker.get_recent_measurements()
        assert len(all_measurements) == 3
        
        # Check component measurements
        component_a = [m for m in all_measurements if m.component == "component_a"]
        assert len(component_a) == 1
        assert component_a[0].latency_ms >= 5.0

    def test_average_latency(self):
        """Test average latency calculation."""
        tracker = LatencyTracker()
        
        # Record multiple measurements
        for _ in range(5):
            with tracker.measure("test_op"):
                time.sleep(0.01)
        
        avg = tracker.get_average_latency("test_op")
        assert avg >= 10.0
        assert avg < 20.0  # Should be reasonable

    def test_percentile_latency(self):
        """Test percentile latency calculation."""
        tracker = LatencyTracker()
        
        # Record measurements with varying latencies
        latencies = [0.001, 0.002, 0.003, 0.004, 0.005, 0.006, 0.007, 0.008, 0.009, 0.010]
        for latency in latencies:
            with tracker.measure("test_op"):
                time.sleep(latency)
        
        p95 = tracker.get_p95_latency("test_op")
        p99 = tracker.get_p99_latency("test_op")
        
        assert p95 >= 9.0  # Should be around 9-10ms
        assert p99 >= 9.0  # Should be around 9-10ms
        assert p99 >= p95

    def test_latency_breakdown(self):
        """Test latency breakdown by component."""
        tracker = LatencyTracker()
        
        with tracker.measure("operation"):
            with tracker.measure_component("load_data"):
                time.sleep(0.005)
            with tracker.measure_component("process"):
                time.sleep(0.003)
        
        breakdown = tracker.get_latency_breakdown("operation")
        assert breakdown.operation_name == "operation"
        assert "load_data" in breakdown.components
        assert "process" in breakdown.components
        assert breakdown.total_latency_ms >= 8.0

    def test_latency_budget(self):
        """Test latency budget checking."""
        tracker = LatencyTracker()
        
        # Record fast operation
        with tracker.measure("fast_op"):
            time.sleep(0.001)
        
        within_budget, p95 = tracker.check_latency_budget("fast_op", budget_ms=100.0)
        assert within_budget
        assert p95 < 100.0
        
        # Record slow operation
        with tracker.measure("slow_op"):
            time.sleep(0.2)  # 200ms
        
        within_budget, p95 = tracker.check_latency_budget("slow_op", budget_ms=100.0)
        assert not within_budget
        assert p95 >= 100.0

    def test_global_tracker(self):
        """Test global tracker instance."""
        tracker1 = get_latency_tracker()
        tracker2 = get_latency_tracker()

        # Should be the same instance
        assert tracker1 is tracker2

        # Record measurement
        with tracker1.measure("global_test"):
            time.sleep(0.01)

        # Should be visible in tracker2
        measurements = tracker2.get_recent_measurements("global_test")
        assert len(measurements) > 0

    def test_db_orderbook_get_latest_threshold(self):
        """db_orderbook_get_latest should use 5000ms threshold, not default 1000ms."""
        assert "db_orderbook_get_latest" in LatencyTracker.OPERATION_WARNING_THRESHOLDS
        assert LatencyTracker.OPERATION_WARNING_THRESHOLDS["db_orderbook_get_latest"] == 5000.0

    def test_existing_thresholds_unchanged(self):
        """Existing latency thresholds should remain unchanged."""
        thresholds = LatencyTracker.OPERATION_WARNING_THRESHOLDS
        assert thresholds["tier1_single_market"] == 5000.0
        assert thresholds["tier2_single_market"] == 5000.0
        assert thresholds["websocket_db_update"] == 500.0
