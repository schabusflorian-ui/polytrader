"""
Pipeline health monitoring for real-time data ingestion.

Provides:
1. Heartbeat monitoring — detects when WebSocket streams go silent
2. Write batching — batches DB writes to reduce pressure under load
3. Latency metrics — tracks end-to-end pipeline latency and throughput

Usage:
    monitor = PipelineMonitor(database=db)
    monitor.record_message("price", market_id="m1", outcome_id="o1")
    monitor.enqueue_write(write_fn, args)
    health = monitor.health_check()
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Callable, Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Heartbeat monitoring
# ---------------------------------------------------------------------------


@dataclass
class SubscriptionHeartbeat:
    """Tracks liveness of a single subscription stream."""

    subscription_id: str
    last_message_time: float = field(default_factory=time.monotonic)
    message_count: int = 0
    error_count: int = 0
    last_error: Optional[str] = None

    def record_message(self) -> None:
        self.last_message_time = time.monotonic()
        self.message_count += 1

    def record_error(self, error: str) -> None:
        self.error_count += 1
        self.last_error = error

    def seconds_since_last(self) -> float:
        return time.monotonic() - self.last_message_time

    def is_stale(self, threshold_seconds: float) -> bool:
        return self.seconds_since_last() > threshold_seconds


class HeartbeatMonitor:
    """Monitors liveness of WebSocket subscription streams.

    Detects:
    - Streams that have gone silent (no messages in N seconds)
    - Streams with high error rates
    - Complete connection loss
    """

    def __init__(
        self,
        stale_threshold_seconds: float = 60.0,
        check_interval_seconds: float = 10.0,
        on_stale: Optional[Callable[[str, float], None]] = None,
        health_log_throttle_seconds: float = 300.0,
    ) -> None:
        """Initialize heartbeat monitor.

        Args:
            stale_threshold_seconds: Seconds of silence before a stream is stale.
            check_interval_seconds: How often to check stream health.
            on_stale: Callback(subscription_id, seconds_since_last) when stale detected.
            health_log_throttle_seconds: Log subscription_health_check at most this often (default 5 min).
        """
        self.stale_threshold = stale_threshold_seconds
        self.check_interval = check_interval_seconds
        self.on_stale = on_stale
        self.health_log_throttle_seconds = health_log_throttle_seconds
        self._last_health_check_log_at: float = 0.0
        self.subscriptions: dict[str, SubscriptionHeartbeat] = {}
        self._check_task: Optional[asyncio.Task] = None
        self.running = False

    def register(self, subscription_id: str) -> None:
        """Register a subscription for heartbeat tracking."""
        if subscription_id not in self.subscriptions:
            self.subscriptions[subscription_id] = SubscriptionHeartbeat(
                subscription_id=subscription_id,
            )
            logger.debug("heartbeat_registered", subscription_id=subscription_id)

    def unregister(self, subscription_id: str) -> None:
        """Remove a subscription from heartbeat tracking."""
        self.subscriptions.pop(subscription_id, None)

    def record_message(self, subscription_id: str) -> None:
        """Record that a message was received for a subscription."""
        hb = self.subscriptions.get(subscription_id)
        if hb:
            hb.record_message()
        else:
            # Auto-register on first message (ID mismatch if many: message used different id than at register)
            logger.debug(
                "heartbeat_auto_registered",
                subscription_id=subscription_id,
                hint="message arrived for unregistered sub_id; if frequent, register and message IDs may differ",
            )
            self.register(subscription_id)
            self.subscriptions[subscription_id].record_message()

    def record_error(self, subscription_id: str, error: str) -> None:
        """Record an error for a subscription."""
        hb = self.subscriptions.get(subscription_id)
        if hb:
            hb.record_error(error)

    def get_stale_subscriptions(self) -> list[SubscriptionHeartbeat]:
        """Return all subscriptions that have exceeded the stale threshold."""
        return [
            hb for hb in self.subscriptions.values()
            if hb.is_stale(self.stale_threshold)
        ]

    def health_summary(self) -> dict[str, Any]:
        """Return a summary of all subscription health."""
        total = len(self.subscriptions)
        stale = self.get_stale_subscriptions()
        total_messages = sum(hb.message_count for hb in self.subscriptions.values())
        total_errors = sum(hb.error_count for hb in self.subscriptions.values())

        return {
            "total_subscriptions": total,
            "healthy": total - len(stale),
            "stale": len(stale),
            "stale_ids": [hb.subscription_id for hb in stale],
            "total_messages": total_messages,
            "total_errors": total_errors,
        }

    async def start(self) -> None:
        """Start the background heartbeat check loop."""
        if self.running:
            return
        self.running = True
        self._check_task = asyncio.create_task(self._check_loop())
        logger.info(
            "heartbeat_monitor_started",
            stale_threshold=self.stale_threshold,
            check_interval=self.check_interval,
            subscriptions=len(self.subscriptions),
        )

    async def stop(self) -> None:
        """Stop the heartbeat check loop."""
        self.running = False
        if self._check_task and not self._check_task.done():
            self._check_task.cancel()
            try:
                await self._check_task
            except asyncio.CancelledError:
                pass
        self._check_task = None
        logger.info("heartbeat_monitor_stopped")

    async def _check_loop(self) -> None:
        """Background loop that checks for stale subscriptions."""
        while self.running:
            try:
                stale = self.get_stale_subscriptions()
                if stale:
                    total_subs = len(self.subscriptions)
                    stale_count = len(stale)
                    stale_pct = (stale_count / total_subs * 100) if total_subs > 0 else 0

                    # Log at WARNING at most every health_log_throttle_seconds (reduce log volume)
                    now = time.monotonic()
                    if (now - self._last_health_check_log_at) >= self.health_log_throttle_seconds:
                        log_fn = logger.warning if stale_pct < 50 else logger.info
                        log_fn(
                            "subscription_health_check",
                            total_subscriptions=total_subs,
                            stale_count=stale_count,
                            stale_percentage=round(stale_pct, 1),
                            healthy_count=total_subs - stale_count,
                        )
                        self._last_health_check_log_at = now

                    # Log individual stale subscriptions at DEBUG level only
                    for hb in stale:
                        seconds = hb.seconds_since_last()
                        logger.debug(
                            "subscription_stale_detail",
                            subscription_id=hb.subscription_id,
                            seconds_since_last=round(seconds, 1),
                            message_count=hb.message_count,
                            error_count=hb.error_count,
                        )
                        if self.on_stale:
                            try:
                                self.on_stale(hb.subscription_id, seconds)
                            except Exception as e:
                                logger.error(
                                    "on_stale_callback_error",
                                    error=str(e),
                                    subscription_id=hb.subscription_id,
                                )

                await asyncio.sleep(self.check_interval)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("heartbeat_check_error", error=str(e))
                await asyncio.sleep(self.check_interval)


# ---------------------------------------------------------------------------
# Write batching
# ---------------------------------------------------------------------------


@dataclass
class _PendingWrite:
    """A DB write queued for batch execution."""

    write_fn: Callable
    args: tuple
    kwargs: dict
    enqueued_at: float = field(default_factory=time.monotonic)


class WriteBatcher:
    """Batches database writes to reduce pressure under high-frequency updates.

    Accumulates writes in a buffer and flushes them:
    - When the buffer reaches max_batch_size, OR
    - When flush_interval_seconds has elapsed since last flush,
    whichever comes first.
    """

    def __init__(
        self,
        max_batch_size: int = 50,
        flush_interval_seconds: float = 1.0,
    ) -> None:
        """Initialize write batcher.

        Args:
            max_batch_size: Flush when this many writes are buffered.
            flush_interval_seconds: Maximum delay before flushing.
        """
        self.max_batch_size = max_batch_size
        self.flush_interval = flush_interval_seconds
        self._buffer: deque[_PendingWrite] = deque()
        self._flush_task: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()
        self.running = False

        # Metrics
        self.total_enqueued: int = 0
        self.total_flushed: int = 0
        self.total_flush_errors: int = 0
        self.flush_count: int = 0

    def enqueue(
        self,
        write_fn: Callable,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        """Enqueue a write for batched execution.

        Args:
            write_fn: Callable that performs the DB write.
            *args: Positional args for write_fn.
            **kwargs: Keyword args for write_fn.
        """
        self._buffer.append(_PendingWrite(
            write_fn=write_fn,
            args=args,
            kwargs=kwargs,
        ))
        self.total_enqueued += 1

        # Trigger immediate flush if buffer is full
        if len(self._buffer) >= self.max_batch_size:
            if self.running:
                asyncio.get_event_loop().call_soon(
                    lambda: asyncio.ensure_future(self.flush())
                )

    async def flush(self) -> int:
        """Flush all pending writes.

        Returns:
            Number of writes executed.
        """
        async with self._lock:
            if not self._buffer:
                return 0

            batch = list(self._buffer)
            self._buffer.clear()

        executed = 0
        errors = 0
        for pw in batch:
            try:
                result = pw.write_fn(*pw.args, **pw.kwargs)
                # Support async write functions
                if asyncio.iscoroutine(result):
                    await result
                executed += 1
            except Exception as e:
                errors += 1
                logger.error(
                    "batch_write_error",
                    error=str(e),
                    write_fn=pw.write_fn.__name__ if hasattr(pw.write_fn, '__name__') else str(pw.write_fn),
                )

        self.total_flushed += executed
        self.total_flush_errors += errors
        self.flush_count += 1

        if executed > 0:
            logger.debug(
                "batch_flushed",
                executed=executed,
                errors=errors,
                total_flushed=self.total_flushed,
            )

        return executed

    @property
    def pending(self) -> int:
        """Number of writes waiting in the buffer."""
        return len(self._buffer)

    async def start(self) -> None:
        """Start the periodic flush loop."""
        if self.running:
            return
        self.running = True
        self._flush_task = asyncio.create_task(self._flush_loop())
        logger.info(
            "write_batcher_started",
            max_batch_size=self.max_batch_size,
            flush_interval=self.flush_interval,
        )

    async def stop(self) -> None:
        """Stop the flush loop and flush remaining writes."""
        self.running = False
        if self._flush_task and not self._flush_task.done():
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass
        # Final flush
        remaining = await self.flush()
        if remaining > 0:
            logger.info("write_batcher_final_flush", remaining=remaining)
        logger.info(
            "write_batcher_stopped",
            total_enqueued=self.total_enqueued,
            total_flushed=self.total_flushed,
            total_errors=self.total_flush_errors,
        )

    async def _flush_loop(self) -> None:
        """Background loop that periodically flushes buffered writes."""
        while self.running:
            try:
                await asyncio.sleep(self.flush_interval)
                await self.flush()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("flush_loop_error", error=str(e))

    def metrics(self) -> dict[str, Any]:
        """Return write batcher metrics."""
        return {
            "pending": self.pending,
            "total_enqueued": self.total_enqueued,
            "total_flushed": self.total_flushed,
            "total_errors": self.total_flush_errors,
            "flush_count": self.flush_count,
        }


# ---------------------------------------------------------------------------
# Latency metrics
# ---------------------------------------------------------------------------


@dataclass
class _LatencySample:
    """A single latency measurement."""

    timestamp: float
    latency_ms: float
    stream_type: str  # "price", "orderbook", "trade"


class LatencyTracker:
    """Tracks end-to-end latency and throughput of the ingestion pipeline.

    Records:
    - Per-message processing latency (WebSocket receive → DB write)
    - Throughput (messages/sec) per stream type
    - P50/P95/P99 latency percentiles
    """

    def __init__(self, window_seconds: float = 60.0) -> None:
        """Initialize latency tracker.

        Args:
            window_seconds: Sliding window for percentile calculations.
        """
        self.window_seconds = window_seconds
        self._samples: deque[_LatencySample] = deque()
        self._message_counts: dict[str, int] = {}
        self._window_start: float = time.monotonic()

    def record(self, stream_type: str, latency_ms: float) -> None:
        """Record a latency measurement.

        Args:
            stream_type: Type of stream ("price", "orderbook", "trade").
            latency_ms: End-to-end latency in milliseconds.
        """
        now = time.monotonic()
        self._samples.append(_LatencySample(
            timestamp=now,
            latency_ms=latency_ms,
            stream_type=stream_type,
        ))
        self._message_counts[stream_type] = self._message_counts.get(stream_type, 0) + 1
        self._evict_old(now)

    def _evict_old(self, now: float) -> None:
        """Remove samples older than the window."""
        cutoff = now - self.window_seconds
        while self._samples and self._samples[0].timestamp < cutoff:
            self._samples.popleft()

    def percentile(self, p: float, stream_type: Optional[str] = None) -> float:
        """Calculate latency percentile over the current window.

        Args:
            p: Percentile (0-100), e.g. 50, 95, 99.
            stream_type: Filter to specific stream type, or None for all.

        Returns:
            Latency in ms at the given percentile, or 0.0 if no samples.
        """
        self._evict_old(time.monotonic())
        values = [
            s.latency_ms for s in self._samples
            if stream_type is None or s.stream_type == stream_type
        ]
        if not values:
            return 0.0
        values.sort()
        idx = int(len(values) * p / 100.0)
        idx = min(idx, len(values) - 1)
        return values[idx]

    def throughput(self, stream_type: Optional[str] = None) -> float:
        """Calculate messages per second over the current window.

        Args:
            stream_type: Filter to specific stream type, or None for all.

        Returns:
            Messages per second.
        """
        self._evict_old(time.monotonic())
        count = sum(
            1 for s in self._samples
            if stream_type is None or s.stream_type == stream_type
        )
        if self.window_seconds <= 0:
            return 0.0
        return count / self.window_seconds

    def metrics(self, stream_type: Optional[str] = None) -> dict[str, Any]:
        """Return full latency metrics.

        Args:
            stream_type: Filter to specific stream type, or None for all.
        """
        return {
            "p50_ms": round(self.percentile(50, stream_type), 2),
            "p95_ms": round(self.percentile(95, stream_type), 2),
            "p99_ms": round(self.percentile(99, stream_type), 2),
            "throughput_per_sec": round(self.throughput(stream_type), 2),
            "samples_in_window": len(self._samples),
            "total_messages": dict(self._message_counts),
        }


# ---------------------------------------------------------------------------
# Unified pipeline monitor
# ---------------------------------------------------------------------------


class PipelineMonitor:
    """Unified monitor combining heartbeat, batching, and latency tracking.

    Provides a single entry point for all pipeline health operations:
    - ``record_message(stream_type, subscription_id)`` — heartbeat + throughput
    - ``record_latency(stream_type, latency_ms)`` — end-to-end timing
    - ``enqueue_write(write_fn, *args)`` — batched DB writes
    - ``health_check()`` — full health snapshot
    """

    def __init__(
        self,
        stale_threshold_seconds: float = 60.0,
        heartbeat_check_interval: float = 10.0,
        batch_size: int = 50,
        flush_interval_seconds: float = 1.0,
        latency_window_seconds: float = 60.0,
        on_stale: Optional[Callable[[str, float], None]] = None,
    ) -> None:
        self.heartbeat = HeartbeatMonitor(
            stale_threshold_seconds=stale_threshold_seconds,
            check_interval_seconds=heartbeat_check_interval,
            on_stale=on_stale,
        )
        self.batcher = WriteBatcher(
            max_batch_size=batch_size,
            flush_interval_seconds=flush_interval_seconds,
        )
        self.latency = LatencyTracker(
            window_seconds=latency_window_seconds,
        )

    def record_message(self, stream_type: str, subscription_id: str) -> None:
        """Record an incoming message (updates heartbeat + throughput)."""
        self.heartbeat.record_message(subscription_id)
        self.latency.record(stream_type, 0.0)  # throughput only; latency added via record_latency

    def record_latency(self, stream_type: str, latency_ms: float) -> None:
        """Record end-to-end processing latency for a message."""
        self.latency.record(stream_type, latency_ms)

    def record_error(self, subscription_id: str, error: str) -> None:
        """Record an error for a subscription."""
        self.heartbeat.record_error(subscription_id, error)

    def enqueue_write(self, write_fn: Callable, *args: Any, **kwargs: Any) -> None:
        """Enqueue a database write for batched execution."""
        self.batcher.enqueue(write_fn, *args, **kwargs)

    def health_check(self) -> dict[str, Any]:
        """Return comprehensive health status."""
        return {
            "heartbeat": self.heartbeat.health_summary(),
            "write_batcher": self.batcher.metrics(),
            "latency": self.latency.metrics(),
        }

    async def start(self) -> None:
        """Start all monitoring background tasks."""
        await self.heartbeat.start()
        await self.batcher.start()
        logger.info("pipeline_monitor_started")

    async def stop(self) -> None:
        """Stop all monitoring and flush remaining writes."""
        await self.heartbeat.stop()
        await self.batcher.stop()
        logger.info("pipeline_monitor_stopped")
