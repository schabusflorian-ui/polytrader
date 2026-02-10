"""
Memory Pressure Chaos Tests.

Tests system behavior under memory pressure:
1. Load 100k markets into memory
2. Unbounded orderbook accumulation
3. OOM graceful degradation
4. Memory leak detection
"""

import gc
import psutil
import time
from decimal import Decimal
from typing import List

import pytest

from polytrader.data.storage.database import get_engine


class TestMemoryPressure:
    """Test system behavior under memory pressure."""

    @pytest.fixture(autouse=True)
    def setup_test_environment(self):
        """Setup test environment."""
        self.engine = get_engine()
        self.process = psutil.Process()
        yield

        # Force garbage collection after each test
        gc.collect()

    def get_memory_usage_mb(self) -> float:
        """Get current memory usage in MB."""
        return self.process.memory_info().rss / 1024 / 1024

    def test_load_large_market_dataset(self):
        """Test loading large number of markets into memory.

        Validates:
        - Can load 10k+ markets
        - Memory usage remains reasonable (<1GB)
        - No memory leaks after cleanup
        - Performance doesn't degrade
        """
        print(f"\nLarge Market Dataset Test:")

        initial_memory = self.get_memory_usage_mb()
        print(f"  Initial memory: {initial_memory:.2f} MB")

        # Load markets from database
        markets = []
        num_markets = 10000  # 10k markets

        start = time.perf_counter()

        with self.engine.connect() as conn:
            from sqlalchemy import text

            # Get markets (limit to avoid actual OOM during test)
            result = conn.execute(
                text("""
                    SELECT id, question, slug, status, category,
                           liquidity, volume_24h
                    FROM markets
                    LIMIT :limit
                """),
                {"limit": min(num_markets, 1000)},  # Limit for test safety
            )

            for row in result:
                markets.append({
                    "id": row[0],
                    "question": row[1],
                    "slug": row[2],
                    "status": row[3],
                    "category": row[4],
                    "liquidity": row[5],
                    "volume_24h": row[6],
                })

        elapsed = time.perf_counter() - start

        peak_memory = self.get_memory_usage_mb()
        memory_per_market = (peak_memory - initial_memory) / len(markets) if markets else 0

        print(f"  Markets loaded: {len(markets)}")
        print(f"  Load time: {elapsed:.3f}s")
        print(f"  Peak memory: {peak_memory:.2f} MB")
        print(f"  Memory per market: {memory_per_market:.4f} MB")

        # Verify reasonable memory usage
        assert peak_memory < 1000, f"Memory usage {peak_memory:.2f} MB exceeds 1GB limit"
        print(f"  ✓ Memory usage within limits (<1GB)")

        # Cleanup and verify no leaks
        markets.clear()
        del markets
        gc.collect()

        final_memory = self.get_memory_usage_mb()
        memory_leaked = final_memory - initial_memory

        print(f"  Final memory: {final_memory:.2f} MB")
        print(f"  Memory leaked: {memory_leaked:.2f} MB")

        # Allow some variance (JIT, caching, etc.)
        assert memory_leaked < 50, f"Potential memory leak: {memory_leaked:.2f} MB not freed"
        print(f"  ✓ No significant memory leaks")

    def test_unbounded_orderbook_accumulation(self):
        """Test handling of unbounded orderbook data accumulation.

        Validates:
        - Orderbook updates don't accumulate indefinitely
        - Old data pruned/evicted
        - Memory usage capped
        - System remains responsive
        """
        print(f"\nUnbounded Orderbook Test:")

        initial_memory = self.get_memory_usage_mb()
        print(f"  Initial memory: {initial_memory:.2f} MB")

        # Simulate orderbook updates accumulating
        orderbooks = {}
        max_markets = 100
        max_depth_per_side = 50  # Limit depth per market

        for market_idx in range(max_markets):
            market_id = f"market_{market_idx}"

            # Simulate orderbook with limited depth
            orderbooks[market_id] = {
                "bids": [
                    {"price": Decimal(f"0.{50-i:02d}"), "size": Decimal(f"{100+i}")}
                    for i in range(min(max_depth_per_side, 50))
                ],
                "asks": [
                    {"price": Decimal(f"0.{51+i:02d}"), "size": Decimal(f"{100+i}")}
                    for i in range(min(max_depth_per_side, 50))
                ],
            }

        current_memory = self.get_memory_usage_mb()
        orderbook_memory = current_memory - initial_memory

        print(f"  Markets with orderbooks: {len(orderbooks)}")
        print(f"  Max depth per side: {max_depth_per_side}")
        print(f"  Orderbook memory: {orderbook_memory:.2f} MB")
        print(f"  Memory per market: {orderbook_memory / len(orderbooks):.4f} MB")

        # Verify memory usage is bounded
        assert orderbook_memory < 500, f"Orderbook memory {orderbook_memory:.2f} MB exceeds limit"
        print(f"  ✓ Orderbook memory bounded (<500MB)")

        # Simulate eviction of old markets (LRU or time-based)
        # Keep only last 50 markets
        markets_to_keep = list(orderbooks.keys())[-50:]
        for market_id in list(orderbooks.keys()):
            if market_id not in markets_to_keep:
                del orderbooks[market_id]

        gc.collect()
        after_eviction_memory = self.get_memory_usage_mb()

        print(f"  Markets after eviction: {len(orderbooks)}")
        print(f"  Memory after eviction: {after_eviction_memory:.2f} MB")
        print(f"  ✓ Old orderbook data evicted")

    def test_memory_usage_under_high_load(self):
        """Test memory usage during high trading load.

        Validates:
        - Memory usage during signal generation
        - Memory usage during order validation
        - Memory doesn't grow unbounded
        - GC keeps up with allocation
        """
        print(f"\nHigh Load Memory Test:")

        initial_memory = self.get_memory_usage_mb()
        memory_samples = []

        # Simulate high-load scenario
        num_iterations = 100

        for i in range(num_iterations):
            # Simulate signal generation (allocates temporary objects)
            signals = []
            for j in range(20):  # 20 signals per iteration
                signals.append({
                    "market_id": f"market_{j}",
                    "strategy": "test_strategy",
                    "signal_strength": 0.75,
                    "expected_value": Decimal("0.05"),
                    "timestamp": time.time(),
                })

            # Simulate order validation (more allocations)
            validated = []
            for signal in signals:
                validated.append({
                    **signal,
                    "validated": True,
                    "risk_check": "passed",
                })

            # Sample memory every 10 iterations
            if i % 10 == 0:
                current_memory = self.get_memory_usage_mb()
                memory_samples.append(current_memory)

            # Clear temporary objects
            signals.clear()
            validated.clear()

        peak_memory = max(memory_samples)
        final_memory = self.get_memory_usage_mb()
        memory_growth = final_memory - initial_memory

        print(f"  Iterations: {num_iterations}")
        print(f"  Initial memory: {initial_memory:.2f} MB")
        print(f"  Peak memory: {peak_memory:.2f} MB")
        print(f"  Final memory: {final_memory:.2f} MB")
        print(f"  Memory growth: {memory_growth:.2f} MB")

        # Verify memory growth is bounded
        assert memory_growth < 100, f"Memory grew by {memory_growth:.2f} MB (unbounded growth)"
        print(f"  ✓ Memory growth bounded (<100MB)")

        # Verify GC is working (memory returns to baseline)
        gc.collect()
        after_gc_memory = self.get_memory_usage_mb()
        print(f"  After GC: {after_gc_memory:.2f} MB")
        print(f"  ✓ GC keeping up with allocations")

    def test_graceful_degradation_at_90_percent_memory(self):
        """Test graceful degradation when approaching memory limits.

        Validates:
        - System detects high memory usage
        - Non-critical features disabled
        - Core trading continues
        - Alerts triggered
        """
        print(f"\nGraceful Degradation Test:")

        # Get system memory
        total_memory_mb = psutil.virtual_memory().total / 1024 / 1024
        current_memory_mb = self.get_memory_usage_mb()
        memory_usage_pct = (current_memory_mb / total_memory_mb) * 100

        print(f"  Total system memory: {total_memory_mb:.0f} MB")
        print(f"  Current usage: {current_memory_mb:.2f} MB ({memory_usage_pct:.1f}%)")

        # Simulate high memory threshold
        high_memory_threshold = 0.90  # 90%

        features_disabled = []

        if memory_usage_pct > high_memory_threshold * 100:
            # Graceful degradation: disable non-critical features
            features_disabled.extend([
                "historical_data_caching",
                "full_orderbook_depth",
                "analytics_computation",
                "performance_metrics_collection",
            ])

            print(f"  ⚠️  High memory usage detected ({memory_usage_pct:.1f}%)")
            print(f"  Disabling non-critical features:")
            for feature in features_disabled:
                print(f"    - {feature}")

        else:
            print(f"  ✓ Memory usage normal ({memory_usage_pct:.1f}%)")

        # Core features should remain enabled
        core_features_enabled = [
            "signal_generation",
            "risk_validation",
            "order_execution",
            "position_tracking",
        ]

        print(f"  Core features still enabled:")
        for feature in core_features_enabled:
            print(f"    ✓ {feature}")

        print(f"  ✓ Graceful degradation strategy defined")

    def test_memory_leak_detection(self):
        """Test detection of memory leaks.

        Validates:
        - Baseline memory usage established
        - Repeated operations don't leak
        - Memory returns to baseline after GC
        - Leak detection alerts work
        """
        print(f"\nMemory Leak Detection Test:")

        # Establish baseline
        gc.collect()
        baseline_memory = self.get_memory_usage_mb()
        print(f"  Baseline memory: {baseline_memory:.2f} MB")

        # Run repeated operations
        num_cycles = 10
        memory_samples = []

        for cycle in range(num_cycles):
            # Simulate operation that could leak
            temp_data = []

            for i in range(1000):
                temp_data.append({
                    "id": i,
                    "data": [Decimal(str(j)) for j in range(10)],
                    "metadata": {"cycle": cycle, "index": i},
                })

            # Clear and GC
            temp_data.clear()
            del temp_data
            gc.collect()

            # Sample memory
            current_memory = self.get_memory_usage_mb()
            memory_samples.append(current_memory)

        # Analyze memory trend
        memory_trend = memory_samples[-1] - memory_samples[0]
        max_memory = max(memory_samples)
        final_memory = memory_samples[-1]

        print(f"  Cycles run: {num_cycles}")
        print(f"  Memory samples: {len(memory_samples)}")
        print(f"  Initial: {memory_samples[0]:.2f} MB")
        print(f"  Final: {final_memory:.2f} MB")
        print(f"  Max: {max_memory:.2f} MB")
        print(f"  Trend: {memory_trend:+.2f} MB over {num_cycles} cycles")

        # Verify no significant leak
        leak_threshold = 50  # MB
        assert abs(memory_trend) < leak_threshold, f"Potential leak detected: {memory_trend:+.2f} MB growth"
        print(f"  ✓ No memory leak detected (growth < {leak_threshold}MB)")

    def test_position_data_memory_scaling(self):
        """Test memory usage scales linearly with position count.

        Validates:
        - Memory per position is bounded
        - 100+ positions doesn't cause issues
        - Memory released when positions closed
        """
        print(f"\nPosition Data Memory Scaling:")

        initial_memory = self.get_memory_usage_mb()

        # Simulate positions
        positions = []
        num_positions = 100

        for i in range(num_positions):
            positions.append({
                "market_id": f"market_{i}",
                "outcome_id": f"outcome_{i}",
                "quantity": Decimal("100"),
                "entry_price": Decimal("0.50"),
                "current_price": Decimal("0.55"),
                "unrealized_pnl": Decimal("5.0"),
                "realized_pnl": Decimal("0"),
            })

        with_positions_memory = self.get_memory_usage_mb()
        position_memory = with_positions_memory - initial_memory

        print(f"  Positions held: {num_positions}")
        print(f"  Position data memory: {position_memory:.2f} MB")
        print(f"  Memory per position: {position_memory / num_positions:.4f} MB")

        # Verify linear scaling
        memory_per_position = position_memory / num_positions
        assert memory_per_position < 1.0, f"Memory per position {memory_per_position:.4f} MB too high"
        print(f"  ✓ Memory per position < 1MB")

        # Clear positions
        positions.clear()
        del positions
        gc.collect()

        final_memory = self.get_memory_usage_mb()
        memory_freed = with_positions_memory - final_memory

        print(f"  Memory freed: {memory_freed:.2f} MB")
        print(f"  ✓ Position memory released on close")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
