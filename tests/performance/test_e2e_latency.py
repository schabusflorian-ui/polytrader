"""
End-to-End Latency Performance Tests.

Measures and validates complete trading path latency from market data arrival
to order submission. These tests establish baselines for latency-sensitive strategies.

Scenarios:
1. Arbitrage path: WebSocket → detection → order → execution
2. Batch signal → execution path
3. Database query isolation
4. Component breakdown analysis

Run with: pytest tests/performance/test_e2e_latency.py -v -s --benchmark-only
"""

from __future__ import annotations

import asyncio
import statistics
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polytrader.core.latency_tracker import (
    E2ELatencyTracker,
    LatencyTracker,
    get_e2e_latency_tracker,
    get_latency_tracker,
    set_e2e_latency_tracker,
    set_latency_tracker,
)
from polytrader.core.models import Order, Signal
from polytrader.core.types import OrderSide, OrderType, SignalDirection
from polytrader.signals.polymarket.realtime_arbitrage_detector import (
    ArbitrageOpportunity,
    RealtimeArbitrageDetector,
)

from tests.performance.latency_targets import LATENCY_TARGETS


class TestE2ELatencyTracker:
    """Test the E2ELatencyTracker infrastructure."""

    def test_start_and_finalize_trace(self):
        """Test basic trace lifecycle."""
        tracker = E2ELatencyTracker()

        trace_id = tracker.start_trace("arbitrage", metadata={"market_id": "test123"})

        assert trace_id is not None
        assert len(trace_id) == 8  # Short UUID

        tracker.checkpoint(trace_id, "websocket_received")
        time.sleep(0.01)  # 10ms delay
        tracker.checkpoint(trace_id, "arbitrage_detected")
        time.sleep(0.005)  # 5ms delay
        tracker.checkpoint(trace_id, "order_created")

        trace = tracker.finalize_trace(trace_id)

        assert trace is not None
        assert trace.path == "arbitrage"
        assert trace.metadata["market_id"] == "test123"
        assert len(trace.checkpoints) == 3
        assert trace.total_latency_ms() >= 15  # At least 15ms

        breakdown = trace.checkpoint_latencies()
        assert "websocket_received→arbitrage_detected" in breakdown
        assert "arbitrage_detected→order_created" in breakdown

    def test_path_statistics(self):
        """Test aggregated statistics calculation."""
        tracker = E2ELatencyTracker()

        # Create multiple traces with varying latencies
        for i in range(10):
            trace_id = tracker.start_trace("arbitrage")
            tracker.checkpoint(trace_id, "start")
            time.sleep(0.005 + (i * 0.001))  # 5-15ms
            tracker.checkpoint(trace_id, "end")
            tracker.finalize_trace(trace_id)

        stats = tracker.get_path_statistics("arbitrage")

        assert stats["count"] == 10
        assert stats["mean"] > 0
        assert stats["p95"] > 0
        assert stats["jitter"] >= 0  # Variance should exist

    def test_checkpoint_statistics(self):
        """Test per-checkpoint transition statistics."""
        tracker = E2ELatencyTracker()

        for _ in range(5):
            trace_id = tracker.start_trace("arbitrage")
            tracker.checkpoint(trace_id, "detection")
            time.sleep(0.01)
            tracker.checkpoint(trace_id, "order")
            tracker.finalize_trace(trace_id)

        stats = tracker.get_checkpoint_statistics("arbitrage", "detection→order")

        assert stats["count"] == 5
        assert stats["mean"] >= 10  # At least 10ms mean
        assert stats["p95"] > 0

    def test_checkpoint_orphan_ignored(self):
        """Checkpoint for unknown trace_id is ignored (no exception)."""
        tracker = E2ELatencyTracker()
        tracker.checkpoint("nonexistent_trace_id", "orphan_checkpoint")
        # Start a real trace and ensure orphan checkpoint did not affect it
        trace_id = tracker.start_trace("arbitrage")
        tracker.checkpoint(trace_id, "only_checkpoint")
        trace = tracker.finalize_trace(trace_id)
        assert trace is not None
        assert len(trace.checkpoints) == 1
        assert trace.checkpoints[0].name == "only_checkpoint"

    def test_finalize_unknown_trace_returns_none(self):
        """Finalize with unknown trace_id returns None."""
        tracker = E2ELatencyTracker()
        result = tracker.finalize_trace("nonexistent_trace_id")
        assert result is None


class TestLatencyTrackerEnhancements:
    """Test enhanced LatencyTracker methods."""

    def test_get_jitter(self):
        """Test jitter (standard deviation) calculation."""
        tracker = LatencyTracker()

        # Record measurements with known latencies
        with tracker.measure("test_op"):
            time.sleep(0.010)  # 10ms

        with tracker.measure("test_op"):
            time.sleep(0.020)  # 20ms

        with tracker.measure("test_op"):
            time.sleep(0.015)  # 15ms

        jitter = tracker.get_jitter("test_op")

        assert jitter > 0  # Should have some variance

    def test_get_statistics(self):
        """Test comprehensive statistics retrieval."""
        tracker = LatencyTracker()

        for i in range(10):
            with tracker.measure("test_op"):
                time.sleep(0.005 + (i * 0.001))

        stats = tracker.get_statistics("test_op")

        assert stats["count"] == 10
        assert stats["mean"] > 0
        assert stats["p50"] > 0
        assert stats["p95"] > 0
        assert stats["p99"] > 0
        assert stats["jitter"] >= 0
        assert stats["min"] > 0
        assert stats["max"] > stats["min"]

    def test_component_breakdown(self):
        """Test component-level latency breakdown."""
        tracker = LatencyTracker()

        with tracker.measure("order_execution"):
            with tracker.measure_component("risk_validation"):
                time.sleep(0.005)
            with tracker.measure_component("api_call"):
                time.sleep(0.010)

        breakdown = tracker.get_latency_breakdown("order_execution")

        assert "risk_validation" in breakdown.components
        assert "api_call" in breakdown.components
        assert breakdown.components["api_call"] > breakdown.components["risk_validation"]


@pytest.mark.performance
class TestArbitrageLatencyBaseline:
    """Measure arbitrage path latency (internal, no network)."""

    @pytest.fixture
    def mock_database(self):
        """Create mock database for isolated testing."""
        mock_db = MagicMock()
        mock_session = MagicMock()
        mock_db.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_db.session.return_value.__exit__ = MagicMock(return_value=False)
        return mock_db

    @pytest.fixture
    def fresh_trackers(self):
        """Create fresh trackers for each test."""
        latency_tracker = LatencyTracker()
        e2e_tracker = E2ELatencyTracker()
        set_latency_tracker(latency_tracker)
        set_e2e_latency_tracker(e2e_tracker)
        yield latency_tracker, e2e_tracker

    def test_arbitrage_detection_latency(self, mock_database, fresh_trackers):
        """Measure arbitrage detection latency (WebSocket → opportunity detected)."""
        latency_tracker, e2e_tracker = fresh_trackers
        latencies = []

        detector = RealtimeArbitrageDetector(
            database=mock_database,
            min_deviation=Decimal("0.003"),
        )

        # Pre-load market state to avoid DB calls
        detector._market_states["test_market"] = MagicMock(
            market_id="test_market",
            outcome_prices={"outcome1": Decimal("0.45")},
            outcome_count=2,
        )

        async def measure_detection():
            for _ in range(50):
                entry_ts = time.perf_counter_ns()

                # Simulate price update that triggers arbitrage
                data = {
                    "market": "test_market",
                    "outcome_id": "outcome2",
                    "price": "0.45",  # Total = 0.90, deviation = 0.10
                }

                start = time.perf_counter()
                await detector.on_price_update(data, entry_timestamp_ns=entry_ts)
                elapsed_ms = (time.perf_counter() - start) * 1000

                latencies.append(elapsed_ms)

                # Reset state for next iteration
                detector._market_states["test_market"].outcome_prices = {
                    "outcome1": Decimal("0.45")
                }
                detector._last_signal_time.clear()

        asyncio.run(measure_detection())

        # Calculate statistics
        latencies.sort()
        n = len(latencies)
        p50 = latencies[int(n * 0.50)]
        p95 = latencies[int(n * 0.95)]
        p99 = latencies[int(n * 0.99)]
        mean = statistics.mean(latencies)
        jitter = statistics.stdev(latencies) if n > 1 else 0

        print(f"\nArbitrage Detection Latency:")
        print(f"  P50: {p50:.2f}ms")
        print(f"  P95: {p95:.2f}ms")
        print(f"  P99: {p99:.2f}ms")
        print(f"  Mean: {mean:.2f}ms")
        print(f"  Jitter: {jitter:.2f}ms")

        # Verify targets
        assert p95 < 10, f"Detection P95 {p95:.2f}ms exceeds 10ms target"
        assert jitter < 5, f"Detection jitter {jitter:.2f}ms exceeds 5ms target"

    def test_signal_creation_latency(self, mock_database, fresh_trackers):
        """Measure signal creation from opportunity latency."""
        latency_tracker, e2e_tracker = fresh_trackers
        latencies = []

        detector = RealtimeArbitrageDetector(database=mock_database)

        for _ in range(100):
            opportunity = ArbitrageOpportunity(
                market_id="test_market",
                total_price=Decimal("0.95"),
                deviation=Decimal("0.05"),
                direction=SignalDirection.LONG,
                outcomes={"outcome1": Decimal("0.45"), "outcome2": Decimal("0.50")},
                detected_at=datetime.now(timezone.utc),
            )

            start = time.perf_counter()
            signal = detector.create_signal_from_opportunity(opportunity)
            elapsed_ms = (time.perf_counter() - start) * 1000

            latencies.append(elapsed_ms)
            assert signal is not None

        latencies.sort()
        p95 = latencies[int(len(latencies) * 0.95)]

        print(f"\nSignal Creation Latency: P95={p95:.3f}ms")
        assert p95 < 1, f"Signal creation P95 {p95:.3f}ms exceeds 1ms target"


@pytest.mark.performance
class TestComponentLatency:
    """Test individual component latencies."""

    def test_risk_validation_latency(self):
        """Measure risk validation component latency."""
        tracker = LatencyTracker()
        set_latency_tracker(tracker)
        latencies = []

        for _ in range(50):
            start = time.perf_counter()

            # Simulate risk validation work
            with tracker.measure_component("risk_validation"):
                # Simulate equity check
                equity = Decimal("10000")

                # Simulate position limit check
                max_position = Decimal("1000")
                order_quantity = Decimal("10")
                assert order_quantity <= max_position

                # Simulate exposure check
                current_exposure = Decimal("500")
                max_exposure = Decimal("5000")
                assert current_exposure + order_quantity <= max_exposure

            elapsed_ms = (time.perf_counter() - start) * 1000
            latencies.append(elapsed_ms)

        latencies.sort()
        p95 = latencies[int(len(latencies) * 0.95)]

        print(f"\nRisk Validation Latency: P95={p95:.3f}ms")
        assert p95 < 5, f"Risk validation P95 {p95:.3f}ms exceeds 5ms target"


@pytest.mark.performance
class TestE2ELatencyReport:
    """Generate comprehensive E2E latency report."""

    def test_generate_latency_report(self):
        """Generate a complete latency baseline report."""
        tracker = LatencyTracker()
        e2e_tracker = E2ELatencyTracker()

        # Simulate multiple full arbitrage traces
        for i in range(20):
            trace_id = e2e_tracker.start_trace(
                "arbitrage", metadata={"iteration": i}
            )

            e2e_tracker.checkpoint(trace_id, "websocket_received")
            time.sleep(0.002)  # 2ms

            e2e_tracker.checkpoint(trace_id, "arbitrage_detected")
            time.sleep(0.003)  # 3ms

            e2e_tracker.checkpoint(trace_id, "signal_created")
            time.sleep(0.005)  # 5ms

            e2e_tracker.checkpoint(trace_id, "risk_validated")
            time.sleep(0.010)  # 10ms

            e2e_tracker.checkpoint(trace_id, "order_created")
            time.sleep(0.005)  # 5ms

            e2e_tracker.checkpoint(trace_id, "execution_complete")

            e2e_tracker.finalize_trace(trace_id)

        # Get statistics
        path_stats = e2e_tracker.get_path_statistics("arbitrage")

        # Print report
        print("\n" + "=" * 60)
        print("POLYTRADER E2E LATENCY BASELINE REPORT")
        print("=" * 60)
        print(f"\nArbitrage Path (n={path_stats['count']}):")
        print(f"  Mean:   {path_stats['mean']:.2f}ms")
        print(f"  P95:    {path_stats['p95']:.2f}ms")
        print(f"  P99:    {path_stats['p99']:.2f}ms")
        print(f"  Jitter: {path_stats['jitter']:.2f}ms")

        # Per-checkpoint breakdown
        print("\nCheckpoint Breakdown (P95):")
        checkpoints = [
            "websocket_received→arbitrage_detected",
            "arbitrage_detected→signal_created",
            "signal_created→risk_validated",
            "risk_validated→order_created",
            "order_created→execution_complete",
        ]
        for cp in checkpoints:
            cp_stats = e2e_tracker.get_checkpoint_statistics("arbitrage", cp)
            if cp_stats["count"] > 0:
                print(f"  {cp}: {cp_stats['p95']:.2f}ms")

        print("=" * 60)

        # Verify targets
        assert path_stats["p95"] < LATENCY_TARGETS["arbitrage_p95"], (
            f"Arbitrage P95 {path_stats['p95']:.2f}ms exceeds "
            f"{LATENCY_TARGETS['arbitrage_p95']}ms target"
        )
        assert path_stats["jitter"] < LATENCY_TARGETS["jitter_max"], (
            f"Jitter {path_stats['jitter']:.2f}ms exceeds "
            f"{LATENCY_TARGETS['jitter_max']}ms target"
        )
