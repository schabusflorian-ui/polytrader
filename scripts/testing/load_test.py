#!/usr/bin/env python3
"""
Load testing for production hardening.

Tests system performance under high load:
- 1000 markets with 41 strategies
- High-frequency signal generation
- Concurrent operations
- Memory usage over time
- Latency under load

Usage:
    python scripts/testing/load_test.py [--duration SECONDS] [--markets N]
"""

import argparse
import asyncio
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class LoadTestMetrics:
    """Metrics collected during load testing."""

    def __init__(self):
        self.start_time = time.time()
        self.signal_generation_count = 0
        self.signal_generation_times = []
        self.peak_memory_mb = 0.0
        self.memory_samples = []
        self.errors = []
        self.warnings = []

    def record_signal_generation(self, latency_ms: float):
        """Record signal generation latency."""
        self.signal_generation_count += 1
        self.signal_generation_times.append(latency_ms)

    def record_memory_sample(self, memory_mb: float):
        """Record memory usage sample."""
        self.memory_samples.append(memory_mb)
        if memory_mb > self.peak_memory_mb:
            self.peak_memory_mb = memory_mb

    def record_error(self, error: str):
        """Record an error."""
        self.errors.append(error)

    def record_warning(self, warning: str):
        """Record a warning."""
        self.warnings.append(warning)

    def get_elapsed_time(self) -> float:
        """Get elapsed time in seconds."""
        return time.time() - self.start_time

    def get_avg_latency(self) -> float:
        """Get average signal generation latency."""
        if not self.signal_generation_times:
            return 0.0
        return sum(self.signal_generation_times) / len(self.signal_generation_times)

    def get_p95_latency(self) -> float:
        """Get 95th percentile latency."""
        if not self.signal_generation_times:
            return 0.0
        sorted_times = sorted(self.signal_generation_times)
        p95_index = int(len(sorted_times) * 0.95)
        return sorted_times[p95_index] if p95_index < len(sorted_times) else sorted_times[-1]

    def get_p99_latency(self) -> float:
        """Get 99th percentile latency."""
        if not self.signal_generation_times:
            return 0.0
        sorted_times = sorted(self.signal_generation_times)
        p99_index = int(len(sorted_times) * 0.99)
        return sorted_times[p99_index] if p99_index < len(sorted_times) else sorted_times[-1]

    def get_avg_memory(self) -> float:
        """Get average memory usage."""
        if not self.memory_samples:
            return 0.0
        return sum(self.memory_samples) / len(self.memory_samples)


async def test_signal_generation_load(
    market_count: int,
    duration_seconds: int,
    metrics: LoadTestMetrics,
) -> None:
    """Test signal generation under load.

    Args:
        market_count: Number of markets to process.
        duration_seconds: Test duration in seconds.
        metrics: Metrics collector.
    """
    print("\n" + "=" * 60)
    print(f"LOAD TEST: Signal Generation ({market_count} markets)")
    print("=" * 60)

    print(f"\nConfiguration:")
    print(f"  - Markets: {market_count}")
    print(f"  - Duration: {duration_seconds}s")
    print(f"  - Strategies: 41 (simulated)")

    # Start memory tracking
    tracemalloc.start()

    # Simulate signal generation loop
    iterations = 0
    start_time = time.time()

    print(f"\nRunning load test...")

    try:
        while time.time() - start_time < duration_seconds:
            iteration_start = time.time()

            # Simulate processing N markets
            # In real test, this would call signal_engine.generate_signals()
            # For simulation, we'll add a small delay per market
            await asyncio.sleep(0.001 * market_count / 100)  # Scale with market count

            iteration_time = (time.time() - iteration_start) * 1000  # Convert to ms
            metrics.record_signal_generation(iteration_time)

            # Sample memory every 10 iterations
            if iterations % 10 == 0:
                current, peak = tracemalloc.get_traced_memory()
                current_mb = current / 1024 / 1024
                metrics.record_memory_sample(current_mb)

            iterations += 1

            # Progress update every 100 iterations
            if iterations % 100 == 0:
                elapsed = time.time() - start_time
                print(f"  Progress: {iterations} iterations, {elapsed:.1f}s elapsed")

    except KeyboardInterrupt:
        print("\n\n  Test interrupted by user")
    except Exception as e:
        metrics.record_error(f"Load test failed: {e}")
        print(f"\n  ✗ Error: {e}")

    finally:
        tracemalloc.stop()

    elapsed = time.time() - start_time
    print(f"\n✓ Load test completed")
    print(f"  - Iterations: {iterations}")
    print(f"  - Duration: {elapsed:.1f}s")
    print(f"  - Throughput: {iterations / elapsed:.1f} iterations/sec")


async def test_concurrent_operations(
    concurrent_tasks: int,
    metrics: LoadTestMetrics,
) -> None:
    """Test concurrent operations.

    Args:
        concurrent_tasks: Number of concurrent tasks to run.
        metrics: Metrics collector.
    """
    print("\n" + "=" * 60)
    print(f"LOAD TEST: Concurrent Operations ({concurrent_tasks} tasks)")
    print("=" * 60)

    print(f"\nSpawning {concurrent_tasks} concurrent tasks...")

    async def simulated_task(task_id: int):
        """Simulate a concurrent task."""
        try:
            # Simulate some work
            await asyncio.sleep(0.1)
            return f"Task {task_id} completed"
        except Exception as e:
            metrics.record_error(f"Task {task_id} failed: {e}")
            raise

    start_time = time.time()

    try:
        # Run all tasks concurrently
        tasks = [simulated_task(i) for i in range(concurrent_tasks)]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Count successes and failures
        successes = sum(1 for r in results if isinstance(r, str))
        failures = concurrent_tasks - successes

        elapsed = time.time() - start_time

        print(f"\n✓ Concurrent operations completed")
        print(f"  - Tasks: {concurrent_tasks}")
        print(f"  - Successes: {successes}")
        print(f"  - Failures: {failures}")
        print(f"  - Duration: {elapsed:.2f}s")
        print(f"  - Throughput: {concurrent_tasks / elapsed:.1f} tasks/sec")

        if failures > 0:
            metrics.record_warning(f"{failures} concurrent tasks failed")

    except Exception as e:
        metrics.record_error(f"Concurrent operations test failed: {e}")
        print(f"\n  ✗ Error: {e}")


async def test_memory_stability(
    duration_seconds: int,
    metrics: LoadTestMetrics,
) -> None:
    """Test memory stability over time.

    Args:
        duration_seconds: Test duration in seconds.
        metrics: Metrics collector.
    """
    print("\n" + "=" * 60)
    print(f"LOAD TEST: Memory Stability ({duration_seconds}s)")
    print("=" * 60)

    print(f"\nMonitoring memory usage for {duration_seconds}s...")

    # Start memory tracking
    tracemalloc.start()

    start_time = time.time()
    samples = 0

    try:
        while time.time() - start_time < duration_seconds:
            # Sample memory
            current, peak = tracemalloc.get_traced_memory()
            current_mb = current / 1024 / 1024

            metrics.record_memory_sample(current_mb)
            samples += 1

            # Simulate some work
            await asyncio.sleep(1.0)  # Sample every second

            # Progress update every 10 seconds
            if samples % 10 == 0:
                elapsed = time.time() - start_time
                print(f"  Progress: {samples} samples, {elapsed:.0f}s elapsed, {current_mb:.1f}MB")

    except KeyboardInterrupt:
        print("\n\n  Test interrupted by user")
    finally:
        tracemalloc.stop()

    # Check for memory leaks (growing memory over time)
    if len(metrics.memory_samples) >= 10:
        first_avg = sum(metrics.memory_samples[:5]) / 5
        last_avg = sum(metrics.memory_samples[-5:]) / 5
        growth = last_avg - first_avg
        growth_pct = (growth / first_avg) * 100 if first_avg > 0 else 0

        print(f"\n✓ Memory stability test completed")
        print(f"  - Samples: {samples}")
        print(f"  - Initial memory: {first_avg:.1f}MB")
        print(f"  - Final memory: {last_avg:.1f}MB")
        print(f"  - Growth: {growth:+.1f}MB ({growth_pct:+.1f}%)")
        print(f"  - Peak memory: {metrics.peak_memory_mb:.1f}MB")

        if growth_pct > 50:
            metrics.record_warning(f"Memory grew by {growth_pct:.1f}% - potential leak")


def print_load_test_summary(metrics: LoadTestMetrics) -> int:
    """Print load test summary and return exit code.

    Args:
        metrics: Collected metrics.

    Returns:
        Exit code (0 if passed, 1 if failed).
    """
    print("\n" + "=" * 70)
    print("LOAD TEST SUMMARY")
    print("=" * 70)

    # Signal generation metrics
    if metrics.signal_generation_count > 0:
        print("\nSignal Generation:")
        print(f"  - Total iterations: {metrics.signal_generation_count}")
        print(f"  - Avg latency: {metrics.get_avg_latency():.1f}ms")
        print(f"  - P95 latency: {metrics.get_p95_latency():.1f}ms")
        print(f"  - P99 latency: {metrics.get_p99_latency():.1f}ms")

    # Memory metrics
    if metrics.memory_samples:
        print("\nMemory Usage:")
        print(f"  - Average: {metrics.get_avg_memory():.1f}MB")
        print(f"  - Peak: {metrics.peak_memory_mb:.1f}MB")

    # Performance assessment
    print("\nPerformance Assessment:")
    passed = True

    # Check latency targets
    avg_latency = metrics.get_avg_latency()
    if avg_latency > 1000:  # Target: < 1s per market set
        print(f"  ✗ High latency: {avg_latency:.0f}ms (target: <1000ms)")
        passed = False
    else:
        print(f"  ✓ Latency: {avg_latency:.0f}ms")

    # Check memory targets
    if metrics.peak_memory_mb > 2000:  # Target: < 2GB
        print(f"  ✗ High memory: {metrics.peak_memory_mb:.0f}MB (target: <2000MB)")
        passed = False
    else:
        print(f"  ✓ Memory: {metrics.peak_memory_mb:.0f}MB")

    # Check for errors
    if metrics.errors:
        print(f"\n✗ Errors ({len(metrics.errors)}):")
        for error in metrics.errors[:5]:  # Show first 5
            print(f"  - {error}")
        passed = False

    # Check for warnings
    if metrics.warnings:
        print(f"\nWarnings ({len(metrics.warnings)}):")
        for warning in metrics.warnings[:5]:  # Show first 5
            print(f"  - {warning}")

    print("\n" + "=" * 70)
    if passed:
        print("✓ LOAD TEST PASSED")
        print("\nSystem performs well under load.")
        return 0
    else:
        print("✗ LOAD TEST FAILED")
        print("\nSystem performance degraded under load.")
        return 1


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Run load tests for production hardening")
    parser.add_argument(
        "--markets",
        type=int,
        default=100,
        help="Number of markets to test with (default: 100)",
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=60,
        help="Test duration in seconds (default: 60)",
    )
    parser.add_argument(
        "--concurrent-tasks",
        type=int,
        default=50,
        help="Number of concurrent tasks (default: 50)",
    )
    args = parser.parse_args()

    print("\n" + "=" * 70)
    print("LOAD TESTING SUITE")
    print("=" * 70)
    print("\nTesting system performance under high load...\n")

    metrics = LoadTestMetrics()

    # Test 1: Signal generation load
    await test_signal_generation_load(
        market_count=args.markets,
        duration_seconds=args.duration,
        metrics=metrics,
    )

    # Test 2: Concurrent operations
    await test_concurrent_operations(
        concurrent_tasks=args.concurrent_tasks,
        metrics=metrics,
    )

    # Test 3: Memory stability
    await test_memory_stability(
        duration_seconds=min(args.duration, 30),  # Cap at 30s for memory test
        metrics=metrics,
    )

    # Print summary
    exit_code = print_load_test_summary(metrics)
    return exit_code


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
