"""
Latency tracking infrastructure.

Tracks end-to-end latency and per-component breakdown for performance monitoring.
Implements recommendations from Crypto Trader expert.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from polytrader.core.logging import get_logger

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

    timestamp: datetime = field(default_factory=datetime.utcnow)
    """Measurement timestamp."""


@dataclass
class LatencyBreakdown:
    """Latency breakdown for an operation."""

    total_latency_ms: float
    """Total latency in milliseconds."""

    components: dict[str, float]
    """Per-component latency breakdown."""

    operation_name: str
    """Operation name."""

    timestamp: datetime = field(default_factory=datetime.utcnow)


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

            del self._active_operations[operation_name]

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

        # Log if latency is high
        if measurement.latency_ms > 1000.0:  # > 1 second
            logger.warning(
                "high_latency_detected",
                operation=measurement.operation_name,
                component=measurement.component,
                latency_ms=measurement.latency_ms,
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


# Global latency tracker instance
_global_tracker: Optional[LatencyTracker] = None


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
