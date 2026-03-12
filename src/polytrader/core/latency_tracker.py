"""
Latency tracking infrastructure.

Tracks end-to-end latency and per-component breakdown for performance monitoring.
Implements recommendations from Crypto Trader expert.

Enhanced with:
- E2E latency tracking for trading paths (arbitrage, batch signals)
- Jitter (variance) calculation for latency stability analysis
- Checkpoint-based trace tracking for detailed breakdowns
"""

from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from polytrader.core.logging import get_logger, sampled_warning

logger = get_logger(__name__)


@dataclass
class LatencyMeasurement:
    """Single latency measurement."""

    operation_name: str
    """Name of the operation."""

    latency_ms: float
    """Latency in milliseconds."""

    component: Optional[str] = None
    """Component name (e.g., 'signal_engine', 'risk_manager')."""

    metadata: dict = field(default_factory=dict)
    """Additional metadata."""

    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """Measurement timestamp (UTC, timezone-aware)."""


@dataclass
class LatencyBreakdown:
    """Latency breakdown for an operation."""

    total_latency_ms: float
    """Total latency in milliseconds."""

    components: dict[str, float]
    """Per-component latency breakdown."""

    operation_name: str
    """Operation name."""

    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class LatencyCheckpoint:
    """Single checkpoint in an E2E trace."""

    name: str
    """Checkpoint name (e.g., 'websocket_received', 'arbitrage_detected')."""

    timestamp_ns: int
    """Nanosecond timestamp from time.perf_counter_ns()."""

    metadata: dict = field(default_factory=dict)
    """Additional checkpoint metadata."""


@dataclass
class LatencyTrace:
    """End-to-end latency trace with checkpoints."""

    trace_id: str
    """Unique trace identifier."""

    path: str
    """Trading path name (e.g., 'arbitrage', 'batch_signal')."""

    checkpoints: list[LatencyCheckpoint] = field(default_factory=list)
    """Ordered list of checkpoints."""

    start_time: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """Trace start time."""

    end_time: Optional[datetime] = None
    """Trace end time (set on finalize)."""

    metadata: dict = field(default_factory=dict)
    """Trace-level metadata (market_id, strategy, etc.)."""

    def total_latency_ms(self) -> float:
        """Calculate total latency from first to last checkpoint.

        Returns:
            Total latency in milliseconds, or 0 if fewer than 2 checkpoints.
        """
        if len(self.checkpoints) < 2:
            return 0.0
        first = self.checkpoints[0].timestamp_ns
        last = self.checkpoints[-1].timestamp_ns
        return (last - first) / 1_000_000  # ns to ms

    def checkpoint_latencies(self) -> dict[str, float]:
        """Get latency between each consecutive checkpoint pair.

        Returns:
            Dict mapping "checkpoint1→checkpoint2" to latency in ms.
        """
        result = {}
        for i in range(1, len(self.checkpoints)):
            prev = self.checkpoints[i - 1]
            curr = self.checkpoints[i]
            key = f"{prev.name}→{curr.name}"
            result[key] = (curr.timestamp_ns - prev.timestamp_ns) / 1_000_000
        return result


class LatencyTracker:
    """Track latency for operations and components.
    
    Provides context managers for easy latency tracking:
    
    ```python
    tracker = LatencyTracker()
    
    with tracker.measure("signal_generation"):
        with tracker.measure_component("market_data_load"):
            data = load_market_data()
        with tracker.measure_component("strategy_analysis"):
            result = strategy.analyze(...)
    ```
    """

    # Default warning threshold (ms) for operations not in the override map
    DEFAULT_WARNING_THRESHOLD_MS = 1000.0

    # Operations where higher latency is expected (e.g., external REST API calls
    # for data collection). These are not latency-critical trading paths.
    OPERATION_WARNING_THRESHOLDS: dict[str, float] = {
        "tier1_single_market": 5000.0,
        "tier2_single_market": 5000.0,
        "websocket_db_update": 500.0,
        "db_orderbook_get_latest": 5000.0,
    }

    def __init__(self, max_history: int = 10000):
        """Initialize latency tracker.

        Args:
            max_history: Maximum number of measurements to keep in history.
        """
        self.max_history = max_history
        self._measurements: list[LatencyMeasurement] = []
        self._active_operations: dict[str, float] = {}  # operation_name -> start_time
        self._component_stack: list[tuple[str, float]] = []  # (component, start_time)

    @contextmanager
    def measure(self, operation_name: str, metadata: Optional[dict] = None):
        """Context manager to measure operation latency.
        
        Args:
            operation_name: Name of the operation.
            metadata: Optional metadata to attach.
        
        Example:
            with tracker.measure("signal_generation"):
                # ... operation code ...
        """
        start_time = time.time()
        self._active_operations[operation_name] = start_time

        try:
            yield
        finally:
            end_time = time.time()
            latency_ms = (end_time - start_time) * 1000.0

            measurement = LatencyMeasurement(
                operation_name=operation_name,
                latency_ms=latency_ms,
                metadata=metadata or {},
            )
            self._record_measurement(measurement)

            # Safe deletion - may not exist if concurrent tasks use same operation_name
            self._active_operations.pop(operation_name, None)

    @contextmanager
    def measure_component(self, component_name: str, metadata: Optional[dict] = None):
        """Context manager to measure component latency within an operation.
        
        Args:
            component_name: Name of the component.
            metadata: Optional metadata.
        
        Example:
            with tracker.measure("signal_generation"):
                with tracker.measure_component("market_data_load"):
                    data = load_market_data()
        """
        start_time = time.time()
        self._component_stack.append((component_name, start_time))

        try:
            yield
        finally:
            end_time = time.time()
            latency_ms = (end_time - start_time) * 1000.0

            # Record component measurement
            measurement = LatencyMeasurement(
                operation_name=self._get_current_operation() or "unknown",
                latency_ms=latency_ms,
                component=component_name,
                metadata=metadata or {},
            )
            self._record_measurement(measurement)

            self._component_stack.pop()

    def _get_current_operation(self) -> Optional[str]:
        """Get current active operation name."""
        if not self._active_operations:
            return None
        # Return the most recent operation
        return max(self._active_operations.items(), key=lambda x: x[1])[0]

    def _record_measurement(self, measurement: LatencyMeasurement) -> None:
        """Record a latency measurement.
        
        Args:
            measurement: Measurement to record.
        """
        self._measurements.append(measurement)

        # Trim history if needed
        if len(self._measurements) > self.max_history:
            self._measurements = self._measurements[-self.max_history :]

        # Log if latency exceeds the operation/component-specific threshold.
        # Check component name first (more specific), then operation name.
        threshold = self.OPERATION_WARNING_THRESHOLDS.get(
            measurement.component,
            self.OPERATION_WARNING_THRESHOLDS.get(
                measurement.operation_name, self.DEFAULT_WARNING_THRESHOLD_MS
            ),
        )
        if measurement.latency_ms > threshold:
            sampled_warning(
                logger,
                "high_latency_detected",
                operation=measurement.operation_name,
                component=measurement.component,
                latency_ms=measurement.latency_ms,
                threshold_ms=threshold,
                **measurement.metadata,
            )

    def get_recent_measurements(
        self, operation_name: Optional[str] = None, limit: int = 100
    ) -> list[LatencyMeasurement]:
        """Get recent latency measurements.
        
        Args:
            operation_name: Optional operation name filter.
            limit: Maximum number of measurements.
        
        Returns:
            List of recent measurements.
        """
        measurements = self._measurements[-limit:] if limit else self._measurements

        if operation_name:
            measurements = [m for m in measurements if m.operation_name == operation_name]

        return measurements

    def get_average_latency(
        self, operation_name: str, component: Optional[str] = None
    ) -> float:
        """Get average latency for operation/component.
        
        Args:
            operation_name: Operation name.
            component: Optional component name.
        
        Returns:
            Average latency in milliseconds.
        """
        measurements = [
            m
            for m in self._measurements
            if m.operation_name == operation_name
            and (component is None or m.component == component)
        ]

        if not measurements:
            return 0.0

        return sum(m.latency_ms for m in measurements) / len(measurements)

    def get_latency_breakdown(self, operation_name: str) -> LatencyBreakdown:
        """Get latency breakdown for an operation.
        
        Args:
            operation_name: Operation name.
        
        Returns:
            LatencyBreakdown with per-component breakdown.
        """
        # Get all measurements for this operation
        operation_measurements = [
            m for m in self._measurements if m.operation_name == operation_name
        ]

        if not operation_measurements:
            return LatencyBreakdown(
                total_latency_ms=0.0,
                components={},
                operation_name=operation_name,
            )

        # Calculate total latency (sum of all measurements)
        total_latency = sum(m.latency_ms for m in operation_measurements)

        # Group by component
        components: dict[str, list[float]] = {}
        for m in operation_measurements:
            comp_name = m.component or "unknown"
            if comp_name not in components:
                components[comp_name] = []
            components[comp_name].append(m.latency_ms)

        # Calculate averages per component
        component_averages = {
            comp: sum(latencies) / len(latencies)
            for comp, latencies in components.items()
        }

        return LatencyBreakdown(
            total_latency_ms=total_latency,
            components=component_averages,
            operation_name=operation_name,
        )

    def get_p95_latency(
        self, operation_name: str, component: Optional[str] = None
    ) -> float:
        """Get 95th percentile latency.
        
        Args:
            operation_name: Operation name.
            component: Optional component name.
        
        Returns:
            95th percentile latency in milliseconds.
        """
        measurements = [
            m
            for m in self._measurements
            if m.operation_name == operation_name
            and (component is None or m.component == component)
        ]

        if not measurements:
            return 0.0

        latencies = sorted([m.latency_ms for m in measurements])
        p95_index = int(len(latencies) * 0.95)
        return latencies[p95_index] if p95_index < len(latencies) else latencies[-1]

    def get_p99_latency(
        self, operation_name: str, component: Optional[str] = None
    ) -> float:
        """Get 99th percentile latency.

        Args:
            operation_name: Operation name.
            component: Optional component name.

        Returns:
            99th percentile latency in milliseconds.
        """
        measurements = [
            m
            for m in self._measurements
            if m.operation_name == operation_name
            and (component is None or m.component == component)
        ]

        if not measurements:
            return 0.0

        latencies = sorted([m.latency_ms for m in measurements])
        p99_index = int(len(latencies) * 0.99)
        return latencies[p99_index] if p99_index < len(latencies) else latencies[-1]

    def get_jitter(
        self, operation_name: str, component: Optional[str] = None
    ) -> float:
        """Get latency standard deviation (jitter).

        Jitter measures latency variance. For arbitrage, high jitter is worse
        than slightly higher mean latency because it makes execution timing
        unpredictable.

        Args:
            operation_name: Operation name.
            component: Optional component name.

        Returns:
            Standard deviation in milliseconds, or 0 if fewer than 2 measurements.
        """
        measurements = [
            m
            for m in self._measurements
            if m.operation_name == operation_name
            and (component is None or m.component == component)
        ]

        if len(measurements) < 2:
            return 0.0

        latencies = [m.latency_ms for m in measurements]
        mean = sum(latencies) / len(latencies)
        variance = sum((x - mean) ** 2 for x in latencies) / len(latencies)
        return variance**0.5

    def get_min_latency(
        self, operation_name: str, component: Optional[str] = None
    ) -> float:
        """Get minimum latency.

        Args:
            operation_name: Operation name.
            component: Optional component name.

        Returns:
            Minimum latency in milliseconds, or 0 if no measurements.
        """
        measurements = [
            m
            for m in self._measurements
            if m.operation_name == operation_name
            and (component is None or m.component == component)
        ]

        if not measurements:
            return 0.0

        return min(m.latency_ms for m in measurements)

    def get_max_latency(
        self, operation_name: str, component: Optional[str] = None
    ) -> float:
        """Get maximum latency.

        Args:
            operation_name: Operation name.
            component: Optional component name.

        Returns:
            Maximum latency in milliseconds, or 0 if no measurements.
        """
        measurements = [
            m
            for m in self._measurements
            if m.operation_name == operation_name
            and (component is None or m.component == component)
        ]

        if not measurements:
            return 0.0

        return max(m.latency_ms for m in measurements)

    def get_statistics(
        self, operation_name: str, component: Optional[str] = None
    ) -> dict[str, float]:
        """Get full statistics for an operation.

        Args:
            operation_name: Operation name.
            component: Optional component name.

        Returns:
            Dict with mean, p50, p95, p99, jitter, min, max, count.
        """
        measurements = [
            m
            for m in self._measurements
            if m.operation_name == operation_name
            and (component is None or m.component == component)
        ]

        if not measurements:
            return {
                "mean": 0.0,
                "p50": 0.0,
                "p95": 0.0,
                "p99": 0.0,
                "jitter": 0.0,
                "min": 0.0,
                "max": 0.0,
                "count": 0,
            }

        latencies = sorted([m.latency_ms for m in measurements])
        n = len(latencies)
        mean = sum(latencies) / n
        variance = sum((x - mean) ** 2 for x in latencies) / n if n > 1 else 0.0

        return {
            "mean": mean,
            "p50": latencies[int(n * 0.50)] if n > 0 else 0.0,
            "p95": latencies[int(n * 0.95)] if n > 1 else latencies[-1],
            "p99": latencies[int(n * 0.99)] if n > 2 else latencies[-1],
            "jitter": variance**0.5,
            "min": latencies[0],
            "max": latencies[-1],
            "count": n,
        }

    def check_latency_budget(
        self, operation_name: str, budget_ms: float
    ) -> tuple[bool, float]:
        """Check if operation meets latency budget.
        
        Args:
            operation_name: Operation name.
            budget_ms: Latency budget in milliseconds.
        
        Returns:
            Tuple of (within_budget, current_p95_latency).
        """
        p95_latency = self.get_p95_latency(operation_name)
        within_budget = p95_latency <= budget_ms

        if not within_budget:
            logger.warning(
                "latency_budget_exceeded",
                operation=operation_name,
                p95_latency=p95_latency,
                budget=budget_ms,
            )

        return within_budget, p95_latency

    def clear_history(self) -> None:
        """Clear measurement history."""
        self._measurements.clear()
        logger.debug("latency_history_cleared")


class E2ELatencyTracker:
    """End-to-end latency tracking for trading paths.

    Tracks latency through the complete trading flow with named checkpoints.
    Supports multiple concurrent traces (e.g., multiple arbitrage opportunities).

    Usage:
        tracker = E2ELatencyTracker()

        # Start a trace when price tick arrives
        trace_id = tracker.start_trace("arbitrage", metadata={"market_id": "abc123"})

        # Record checkpoints along the path
        tracker.checkpoint(trace_id, "websocket_received")
        tracker.checkpoint(trace_id, "arbitrage_detected")
        tracker.checkpoint(trace_id, "order_created")
        tracker.checkpoint(trace_id, "risk_validated")
        tracker.checkpoint(trace_id, "api_call_started")
        tracker.checkpoint(trace_id, "api_response_received")

        # Finalize and get the trace
        trace = tracker.finalize_trace(trace_id)
        print(f"Total latency: {trace.total_latency_ms():.2f}ms")
        print(f"Breakdown: {trace.checkpoint_latencies()}")
    """

    def __init__(self, max_traces: int = 1000, max_age_seconds: float = 60.0):
        """Initialize E2E latency tracker.

        Args:
            max_traces: Maximum number of active traces to keep.
            max_age_seconds: Auto-expire traces older than this.
        """
        self.max_traces = max_traces
        self.max_age_seconds = max_age_seconds
        self._active_traces: dict[str, LatencyTrace] = {}
        self._completed_traces: list[LatencyTrace] = []

    def start_trace(
        self, path: str, metadata: Optional[dict] = None
    ) -> str:
        """Start a new E2E latency trace.

        Args:
            path: Trading path name (e.g., 'arbitrage', 'batch_signal').
            metadata: Optional trace-level metadata (market_id, strategy, etc.).

        Returns:
            Unique trace ID for recording checkpoints.
        """
        # Clean up old traces
        self._cleanup_expired_traces()

        trace_id = str(uuid.uuid4())[:8]  # Short ID for readability
        trace = LatencyTrace(
            trace_id=trace_id,
            path=path,
            metadata=metadata or {},
        )
        self._active_traces[trace_id] = trace

        # Limit active traces
        if len(self._active_traces) > self.max_traces:
            # Remove oldest trace
            oldest_id = min(
                self._active_traces.keys(),
                key=lambda k: self._active_traces[k].start_time,
            )
            del self._active_traces[oldest_id]
            logger.warning(
                "e2e_trace_evicted",
                trace_id=oldest_id,
                reason="max_traces_exceeded",
            )

        return trace_id

    def checkpoint(
        self,
        trace_id: str,
        name: str,
        metadata: Optional[dict] = None,
        timestamp_ns: Optional[int] = None,
    ) -> None:
        """Record a checkpoint in an active trace.

        Args:
            trace_id: Trace ID from start_trace().
            name: Checkpoint name (e.g., 'arbitrage_detected').
            metadata: Optional checkpoint metadata.
            timestamp_ns: Optional explicit timestamp (defaults to now).
        """
        trace = self._active_traces.get(trace_id)
        if trace is None:
            logger.debug(
                "e2e_checkpoint_orphan",
                trace_id=trace_id,
                checkpoint=name,
            )
            return

        checkpoint = LatencyCheckpoint(
            name=name,
            timestamp_ns=timestamp_ns or time.perf_counter_ns(),
            metadata=metadata or {},
        )
        trace.checkpoints.append(checkpoint)

    def finalize_trace(self, trace_id: str) -> Optional[LatencyTrace]:
        """Finalize a trace and return the complete data.

        Args:
            trace_id: Trace ID to finalize.

        Returns:
            Completed LatencyTrace, or None if trace not found.
        """
        trace = self._active_traces.pop(trace_id, None)
        if trace is None:
            return None

        trace.end_time = datetime.now(timezone.utc)

        # Store completed trace
        self._completed_traces.append(trace)
        if len(self._completed_traces) > self.max_traces:
            self._completed_traces = self._completed_traces[-self.max_traces :]

        # Log the trace summary
        total_ms = trace.total_latency_ms()
        logger.info(
            "e2e_trace_completed",
            trace_id=trace_id,
            path=trace.path,
            total_latency_ms=round(total_ms, 2),
            checkpoints=len(trace.checkpoints),
            breakdown=trace.checkpoint_latencies(),
            **trace.metadata,
        )

        return trace

    def get_active_trace(self, trace_id: str) -> Optional[LatencyTrace]:
        """Get an active trace by ID.

        Args:
            trace_id: Trace ID.

        Returns:
            Active trace or None.
        """
        return self._active_traces.get(trace_id)

    def get_completed_traces(
        self, path: Optional[str] = None, limit: int = 100
    ) -> list[LatencyTrace]:
        """Get completed traces.

        Args:
            path: Optional path filter.
            limit: Maximum number of traces.

        Returns:
            List of completed traces (most recent first).
        """
        traces = self._completed_traces[-limit:]
        if path:
            traces = [t for t in traces if t.path == path]
        return list(reversed(traces))

    def get_path_statistics(self, path: str) -> dict[str, float]:
        """Get aggregated statistics for a trading path.

        Args:
            path: Trading path name.

        Returns:
            Dict with mean, p95, p99, jitter, count for total latency.
        """
        traces = [t for t in self._completed_traces if t.path == path]
        if not traces:
            return {
                "mean": 0.0,
                "p95": 0.0,
                "p99": 0.0,
                "jitter": 0.0,
                "count": 0,
            }

        latencies = sorted([t.total_latency_ms() for t in traces])
        n = len(latencies)
        mean = sum(latencies) / n
        variance = sum((x - mean) ** 2 for x in latencies) / n if n > 1 else 0.0

        return {
            "mean": mean,
            "p95": latencies[int(n * 0.95)] if n > 1 else latencies[-1],
            "p99": latencies[int(n * 0.99)] if n > 2 else latencies[-1],
            "jitter": variance**0.5,
            "count": n,
        }

    def get_checkpoint_statistics(
        self, path: str, checkpoint_pair: str
    ) -> dict[str, float]:
        """Get statistics for a specific checkpoint transition.

        Args:
            path: Trading path name.
            checkpoint_pair: Checkpoint pair like "websocket_received→arbitrage_detected".

        Returns:
            Dict with mean, p95, p99, jitter for the transition.
        """
        traces = [t for t in self._completed_traces if t.path == path]
        latencies = []

        for trace in traces:
            breakdown = trace.checkpoint_latencies()
            if checkpoint_pair in breakdown:
                latencies.append(breakdown[checkpoint_pair])

        if not latencies:
            return {"mean": 0.0, "p95": 0.0, "p99": 0.0, "jitter": 0.0, "count": 0}

        latencies.sort()
        n = len(latencies)
        mean = sum(latencies) / n
        variance = sum((x - mean) ** 2 for x in latencies) / n if n > 1 else 0.0

        return {
            "mean": mean,
            "p95": latencies[int(n * 0.95)] if n > 1 else latencies[-1],
            "p99": latencies[int(n * 0.99)] if n > 2 else latencies[-1],
            "jitter": variance**0.5,
            "count": n,
        }

    def _cleanup_expired_traces(self) -> None:
        """Remove traces older than max_age_seconds."""
        now = datetime.now(timezone.utc)
        expired = []

        for trace_id, trace in self._active_traces.items():
            age = (now - trace.start_time).total_seconds()
            if age > self.max_age_seconds:
                expired.append(trace_id)

        for trace_id in expired:
            trace = self._active_traces.pop(trace_id)
            logger.warning(
                "e2e_trace_expired",
                trace_id=trace_id,
                path=trace.path,
                age_seconds=round((now - trace.start_time).total_seconds(), 2),
            )

    def clear(self) -> None:
        """Clear all traces."""
        self._active_traces.clear()
        self._completed_traces.clear()


# Global latency tracker instance
_global_tracker: Optional[LatencyTracker] = None
_global_e2e_tracker: Optional[E2ELatencyTracker] = None


def get_latency_tracker() -> LatencyTracker:
    """Get global latency tracker instance.

    Returns:
        Global LatencyTracker instance.
    """
    global _global_tracker
    if _global_tracker is None:
        _global_tracker = LatencyTracker()
    return _global_tracker


def set_latency_tracker(tracker: LatencyTracker) -> None:
    """Set global latency tracker instance.

    Args:
        tracker: LatencyTracker instance to use.
    """
    global _global_tracker
    _global_tracker = tracker


def get_e2e_latency_tracker() -> E2ELatencyTracker:
    """Get global E2E latency tracker instance.

    Returns:
        Global E2ELatencyTracker instance.
    """
    global _global_e2e_tracker
    if _global_e2e_tracker is None:
        _global_e2e_tracker = E2ELatencyTracker()
    return _global_e2e_tracker


def set_e2e_latency_tracker(tracker: E2ELatencyTracker) -> None:
    """Set global E2E latency tracker instance.

    Args:
        tracker: E2ELatencyTracker instance to use.
    """
    global _global_e2e_tracker
    _global_e2e_tracker = tracker
