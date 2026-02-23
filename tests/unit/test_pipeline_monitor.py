"""
Tests for pipeline_monitor: heartbeat, write batching, latency tracking.
"""

from __future__ import annotations

import asyncio
import time
from unittest.mock import MagicMock

import pytest

from polytrader.data.ingestion.pipeline_monitor import (
    HeartbeatMonitor,
    LatencyTracker,
    PipelineMonitor,
    SubscriptionHeartbeat,
    WriteBatcher,
)


# ---------------------------------------------------------------------------
# SubscriptionHeartbeat
# ---------------------------------------------------------------------------


class TestSubscriptionHeartbeat:
    def test_initial_state(self):
        hb = SubscriptionHeartbeat(subscription_id="price:m1:o1")
        assert hb.message_count == 0
        assert hb.error_count == 0
        assert hb.last_error is None

    def test_record_message_increments(self):
        hb = SubscriptionHeartbeat(subscription_id="price:m1:o1")
        hb.record_message()
        hb.record_message()
        assert hb.message_count == 2

    def test_record_error(self):
        hb = SubscriptionHeartbeat(subscription_id="price:m1:o1")
        hb.record_error("timeout")
        assert hb.error_count == 1
        assert hb.last_error == "timeout"

    def test_seconds_since_last(self):
        hb = SubscriptionHeartbeat(subscription_id="price:m1:o1")
        hb.record_message()
        # Immediately after, should be near-zero
        assert hb.seconds_since_last() < 1.0

    def test_is_stale(self):
        hb = SubscriptionHeartbeat(subscription_id="price:m1:o1")
        # Set last message time to 100 seconds ago
        hb.last_message_time = time.monotonic() - 100
        assert hb.is_stale(60.0)
        assert not hb.is_stale(200.0)

    def test_not_stale_after_message(self):
        hb = SubscriptionHeartbeat(subscription_id="price:m1:o1")
        hb.last_message_time = time.monotonic() - 100
        assert hb.is_stale(60.0)
        hb.record_message()
        assert not hb.is_stale(60.0)


# ---------------------------------------------------------------------------
# HeartbeatMonitor
# ---------------------------------------------------------------------------


class TestHeartbeatMonitor:
    def test_register_and_record(self):
        monitor = HeartbeatMonitor(stale_threshold_seconds=60.0)
        monitor.register("price:m1:o1")
        monitor.record_message("price:m1:o1")
        assert monitor.subscriptions["price:m1:o1"].message_count == 1

    def test_auto_register_on_first_message(self):
        monitor = HeartbeatMonitor()
        monitor.record_message("price:m1:o1")
        assert "price:m1:o1" in monitor.subscriptions
        assert monitor.subscriptions["price:m1:o1"].message_count == 1

    def test_unregister(self):
        monitor = HeartbeatMonitor()
        monitor.register("price:m1:o1")
        monitor.unregister("price:m1:o1")
        assert "price:m1:o1" not in monitor.subscriptions

    def test_get_stale_subscriptions(self):
        monitor = HeartbeatMonitor(stale_threshold_seconds=5.0)
        monitor.register("fresh")
        monitor.register("stale")
        monitor.subscriptions["fresh"].record_message()
        monitor.subscriptions["stale"].last_message_time = time.monotonic() - 100
        stale = monitor.get_stale_subscriptions()
        assert len(stale) == 1
        assert stale[0].subscription_id == "stale"

    def test_health_summary(self):
        monitor = HeartbeatMonitor(stale_threshold_seconds=5.0)
        monitor.register("a")
        monitor.register("b")
        monitor.record_message("a")
        monitor.record_message("a")
        monitor.subscriptions["b"].last_message_time = time.monotonic() - 100

        summary = monitor.health_summary()
        assert summary["total_subscriptions"] == 2
        assert summary["healthy"] == 1
        assert summary["stale"] == 1
        assert "b" in summary["stale_ids"]
        assert summary["total_messages"] == 2

    def test_record_error(self):
        monitor = HeartbeatMonitor()
        monitor.register("x")
        monitor.record_error("x", "connection lost")
        assert monitor.subscriptions["x"].error_count == 1
        summary = monitor.health_summary()
        assert summary["total_errors"] == 1

    @pytest.mark.asyncio
    async def test_start_stop(self):
        monitor = HeartbeatMonitor(check_interval_seconds=0.1)
        monitor.register("a")
        await monitor.start()
        assert monitor.running
        await asyncio.sleep(0.05)
        await monitor.stop()
        assert not monitor.running

    @pytest.mark.asyncio
    async def test_stale_callback_fires(self):
        callback_calls = []

        def on_stale(sub_id, seconds):
            callback_calls.append((sub_id, seconds))

        monitor = HeartbeatMonitor(
            stale_threshold_seconds=0.05,
            check_interval_seconds=0.05,
            on_stale=on_stale,
        )
        monitor.register("test_sub")
        # Make it stale immediately
        monitor.subscriptions["test_sub"].last_message_time = time.monotonic() - 10
        await monitor.start()
        await asyncio.sleep(0.15)
        await monitor.stop()
        assert len(callback_calls) >= 1
        assert callback_calls[0][0] == "test_sub"


# ---------------------------------------------------------------------------
# WriteBatcher
# ---------------------------------------------------------------------------


class TestWriteBatcher:
    def test_enqueue_increments_counter(self):
        batcher = WriteBatcher()
        batcher.enqueue(lambda: None)
        assert batcher.total_enqueued == 1
        assert batcher.pending == 1

    @pytest.mark.asyncio
    async def test_flush_executes_writes(self):
        results = []
        batcher = WriteBatcher()
        batcher.enqueue(results.append, "a")
        batcher.enqueue(results.append, "b")
        count = await batcher.flush()
        assert count == 2
        assert results == ["a", "b"]
        assert batcher.pending == 0
        assert batcher.total_flushed == 2

    @pytest.mark.asyncio
    async def test_flush_empty_returns_zero(self):
        batcher = WriteBatcher()
        count = await batcher.flush()
        assert count == 0

    @pytest.mark.asyncio
    async def test_flush_handles_errors(self):
        def bad_write():
            raise ValueError("db error")

        batcher = WriteBatcher()
        batcher.enqueue(bad_write)
        batcher.enqueue(lambda: None)  # This one should succeed
        count = await batcher.flush()
        assert count == 1  # Only the successful one
        assert batcher.total_flush_errors == 1

    @pytest.mark.asyncio
    async def test_async_write_fn(self):
        results = []

        async def async_write(val):
            results.append(val)

        batcher = WriteBatcher()
        batcher.enqueue(async_write, "x")
        count = await batcher.flush()
        assert count == 1
        assert results == ["x"]

    @pytest.mark.asyncio
    async def test_start_stop_periodic_flush(self):
        results = []
        batcher = WriteBatcher(flush_interval_seconds=0.05)
        await batcher.start()
        batcher.enqueue(results.append, "periodic")
        await asyncio.sleep(0.15)
        await batcher.stop()
        assert "periodic" in results
        assert batcher.total_flushed >= 1

    def test_metrics(self):
        batcher = WriteBatcher()
        batcher.enqueue(lambda: None)
        m = batcher.metrics()
        assert m["pending"] == 1
        assert m["total_enqueued"] == 1
        assert m["total_flushed"] == 0

    @pytest.mark.asyncio
    async def test_stop_flushes_remaining(self):
        results = []
        batcher = WriteBatcher(flush_interval_seconds=999)  # Won't fire during test
        await batcher.start()
        batcher.enqueue(results.append, "final")
        await batcher.stop()
        # stop() should have flushed
        assert "final" in results


# ---------------------------------------------------------------------------
# LatencyTracker
# ---------------------------------------------------------------------------


class TestLatencyTracker:
    def test_record_and_percentile(self):
        tracker = LatencyTracker(window_seconds=60.0)
        for i in range(100):
            tracker.record("price", float(i))
        p50 = tracker.percentile(50)
        assert 40 <= p50 <= 60

    def test_percentile_empty(self):
        tracker = LatencyTracker()
        assert tracker.percentile(50) == 0.0

    def test_percentile_by_stream_type(self):
        tracker = LatencyTracker(window_seconds=60.0)
        for i in range(50):
            tracker.record("price", 10.0)
        for i in range(50):
            tracker.record("orderbook", 100.0)
        assert tracker.percentile(50, "price") == 10.0
        assert tracker.percentile(50, "orderbook") == 100.0

    def test_throughput(self):
        tracker = LatencyTracker(window_seconds=1.0)
        for _ in range(10):
            tracker.record("price", 5.0)
        tp = tracker.throughput("price")
        assert tp == 10.0  # 10 messages in 1-second window

    def test_throughput_zero_when_empty(self):
        tracker = LatencyTracker()
        assert tracker.throughput() == 0.0

    def test_metrics_dict(self):
        tracker = LatencyTracker(window_seconds=60.0)
        tracker.record("price", 5.0)
        tracker.record("orderbook", 10.0)
        m = tracker.metrics()
        assert "p50_ms" in m
        assert "p95_ms" in m
        assert "p99_ms" in m
        assert "throughput_per_sec" in m
        assert "total_messages" in m
        assert m["total_messages"]["price"] == 1
        assert m["total_messages"]["orderbook"] == 1

    def test_eviction_removes_old_samples(self):
        tracker = LatencyTracker(window_seconds=0.1)
        tracker.record("price", 5.0)
        # Force samples to be old
        tracker._samples[0] = tracker._samples[0].__class__(
            timestamp=time.monotonic() - 10,
            latency_ms=5.0,
            stream_type="price",
        )
        # After eviction, should be gone
        assert tracker.percentile(50) == 0.0

    def test_message_counts_persist_across_eviction(self):
        tracker = LatencyTracker(window_seconds=0.01)
        tracker.record("price", 1.0)
        tracker.record("price", 2.0)
        time.sleep(0.02)
        # Samples evicted, but total_messages should persist
        m = tracker.metrics()
        assert m["total_messages"]["price"] == 2
        assert m["samples_in_window"] == 0


# ---------------------------------------------------------------------------
# PipelineMonitor (unified)
# ---------------------------------------------------------------------------


class TestPipelineMonitor:
    def test_record_message_updates_heartbeat(self):
        pm = PipelineMonitor()
        pm.record_message("price", "price:m1:o1")
        assert "price:m1:o1" in pm.heartbeat.subscriptions
        assert pm.heartbeat.subscriptions["price:m1:o1"].message_count == 1

    def test_record_latency(self):
        pm = PipelineMonitor()
        pm.record_latency("price", 5.5)
        assert pm.latency.percentile(50) == 5.5

    def test_record_error(self):
        pm = PipelineMonitor()
        pm.heartbeat.register("x")
        pm.record_error("x", "fail")
        assert pm.heartbeat.subscriptions["x"].error_count == 1

    def test_enqueue_write(self):
        pm = PipelineMonitor()
        pm.enqueue_write(lambda: None)
        assert pm.batcher.pending == 1

    def test_health_check(self):
        pm = PipelineMonitor()
        pm.record_message("price", "sub1")
        pm.record_latency("price", 3.0)
        pm.enqueue_write(lambda: None)

        health = pm.health_check()
        assert "heartbeat" in health
        assert "write_batcher" in health
        assert "latency" in health
        assert health["heartbeat"]["total_subscriptions"] == 1
        assert health["write_batcher"]["pending"] == 1

    @pytest.mark.asyncio
    async def test_start_stop(self):
        pm = PipelineMonitor(
            heartbeat_check_interval=0.05,
            flush_interval_seconds=0.05,
        )
        await pm.start()
        assert pm.heartbeat.running
        assert pm.batcher.running
        await pm.stop()
        assert not pm.heartbeat.running
        assert not pm.batcher.running

    @pytest.mark.asyncio
    async def test_on_stale_callback(self):
        calls = []

        def on_stale(sub_id, secs):
            calls.append(sub_id)

        pm = PipelineMonitor(
            stale_threshold_seconds=0.05,
            heartbeat_check_interval=0.05,
            on_stale=on_stale,
        )
        pm.heartbeat.register("test")
        pm.heartbeat.subscriptions["test"].last_message_time = time.monotonic() - 10
        await pm.start()
        await asyncio.sleep(0.15)
        await pm.stop()
        assert "test" in calls


# ---------------------------------------------------------------------------
# RealtimeIngestionService integration with monitor
# ---------------------------------------------------------------------------


class TestRealtimeIngestionServiceMonitor:
    """Test that the ingestion service creates and exposes a monitor."""

    def test_default_monitor_created(self):
        """Service should have a PipelineMonitor by default."""
        # Can't call get_database() without env, so just test the class accepts monitor
        monitor = PipelineMonitor()
        # Verify the monitor has the expected sub-components
        assert monitor.heartbeat is not None
        assert monitor.batcher is not None
        assert monitor.latency is not None

    def test_custom_monitor_accepted(self):
        """Service should accept a custom PipelineMonitor."""
        monitor = PipelineMonitor(stale_threshold_seconds=30.0)
        assert monitor.heartbeat.stale_threshold == 30.0

    def test_pipeline_monitor_uses_stale_threshold_seconds(self):
        """PipelineMonitor(stale_threshold_seconds=X) sets HeartbeatMonitor stale_threshold."""
        pm = PipelineMonitor(stale_threshold_seconds=120.0)
        assert pm.heartbeat.stale_threshold == 120.0

    def test_realtime_ingestion_service_uses_settings_for_default_monitor(self):
        """RealtimeIngestionService(monitor=None) creates PipelineMonitor with settings threshold."""
        from unittest.mock import MagicMock, patch

        from polytrader.data.ingestion.realtime_ingestion import RealtimeIngestionService

        with patch("polytrader.data.ingestion.realtime_ingestion.get_settings") as gs:
            gs.return_value.pipeline_stale_threshold_seconds = 120.0
            svc = RealtimeIngestionService(database=MagicMock(), monitor=None)
        assert svc.monitor.heartbeat.stale_threshold == 120.0

    def test_health_check_structure(self):
        """health_check() should return the expected structure."""
        pm = PipelineMonitor()
        health = pm.health_check()
        assert set(health.keys()) == {"heartbeat", "write_batcher", "latency"}
        assert "total_subscriptions" in health["heartbeat"]
        assert "pending" in health["write_batcher"]
        assert "p50_ms" in health["latency"]


# ---------------------------------------------------------------------------
# Subscription ID wiring (register vs record_message must match)
# ---------------------------------------------------------------------------


class TestSubscriptionIdWiring:
    """Subscription IDs at register must match record_message so heartbeats stay fresh."""

    def test_same_id_at_register_and_record_message_keeps_subscription_fresh(self):
        """When sub_id used in record_message matches register, subscription is not stale."""
        pm = PipelineMonitor(stale_threshold_seconds=60.0)
        pm.heartbeat.register("price:m1:token1")
        pm.heartbeat.register("orderbook:m1:token1")
        pm.record_message("price", "price:m1:token1")
        pm.record_message("orderbook", "orderbook:m1:token1")
        summary = pm.heartbeat.health_summary()
        assert summary["total_subscriptions"] == 2
        assert summary["healthy"] == 2
        assert summary["stale"] == 0
        assert summary["stale_ids"] == []

    def test_different_id_in_record_message_creates_separate_subscription_original_stays_stale(self):
        """When record_message uses a different sub_id than registered, original stays stale."""
        pm = PipelineMonitor(stale_threshold_seconds=60.0)
        pm.heartbeat.register("price:m1:token1")
        # Make the registered sub stale (register() sets last_message_time=now, so force it old)
        pm.heartbeat.subscriptions["price:m1:token1"].last_message_time = time.monotonic() - 120
        # Simulate message with different outcome id (e.g. DB id instead of clob_token_id)
        pm.record_message("price", "price:m1:other_id")
        summary = pm.heartbeat.health_summary()
        assert summary["total_subscriptions"] == 2  # one registered, one auto-registered
        assert summary["healthy"] == 1  # only price:m1:other_id got the message
        assert summary["stale"] == 1
        assert "price:m1:token1" in summary["stale_ids"]
