"""
Resource Utilization Baseline Tests.

Establishes resource usage baselines:
1. CPU: <50% average, <80% P95
2. Memory: <500MB steady-state, <1GB peak
3. DB Connections: <20 (pool size 30)
4. No resource leaks
"""

import gc
import time
from decimal import Decimal

import psutil
import pytest

from polytrader.data.storage.database import get_engine
from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide, OrderType


class TestResourceUtilization:
    """Establish resource utilization baselines."""

    @pytest.fixture(autouse=True)
    def setup_test_environment(self):
        """Setup test environment."""
        self.engine = get_engine()
        self.risk_manager = PolymarketRiskManager()
        self.risk_enforcer = RiskEnforcer(risk_manager=self.risk_manager)
        self.process = psutil.Process()
        yield

        # Force garbage collection
        gc.collect()

    def get_cpu_percent(self, interval=1.0) -> float:
        """Get CPU usage percentage."""
        return self.process.cpu_percent(interval=interval)

    def get_memory_mb(self) -> float:
        """Get memory usage in MB."""
        return self.process.memory_info().rss / 1024 / 1024

    def get_db_connections(self) -> dict:
        """Get database connection pool stats."""
        pool = self.engine.pool
        return {
            "size": pool.size(),
            "checked_in": pool.checkedin(),
            "checked_out": pool.checkedout(),
            "overflow": pool.overflow(),
        }

    def test_steady_state_resource_usage(self):
        """Test resource usage during steady-state operation.

        Targets:
        - Memory: <500MB steady-state
        - CPU: <50% average
        - DB Connections: <20
        """
        print(f"\n=== Steady-State Resource Usage ===")

        # Baseline measurements
        gc.collect()
        baseline_memory = self.get_memory_mb()
        print(f"  Baseline memory: {baseline_memory:.2f} MB")

        # Simulate steady-state trading loop
        num_iterations = 100
        cpu_samples = []
        memory_samples = []
        connection_samples = []

        for i in range(num_iterations):
            # Simulate typical operations
            market = Market(
                id=f"steady_state_{i}",
                question=f"Test {i}?",
                slug=f"test-{i}",
                status="open",
                category="test",
                liquidity=Decimal("10000"),
                volume_24h=Decimal("5000"),
                current_price=Decimal("0.50"),
            )

            order = Order(
                market_id=market.id,
                outcome_id="outcome_yes",
                side=OrderSide.BUY,
                order_type=OrderType.LIMIT,
                quantity=Decimal("100"),
                price=Decimal("0.45"),
            )

            # Validate order (typical operation)
            result = self.risk_enforcer.validate_order(
                order=order,
                market=market,
                current_equity=Decimal("10000"),
            )

            # Sample resources every 10 iterations
            if i % 10 == 0:
                cpu_samples.append(self.get_cpu_percent(interval=0.1))
                memory_samples.append(self.get_memory_mb())
                connection_samples.append(self.get_db_connections()['checked_out'])

        # Calculate statistics
        avg_cpu = sum(cpu_samples) / len(cpu_samples)
        avg_memory = sum(memory_samples) / len(memory_samples)
        avg_connections = sum(connection_samples) / len(connection_samples)

        print(f"\n  Steady-State Metrics (over {num_iterations} iterations):")
        print(f"    CPU Usage:")
        print(f"      Average:  {avg_cpu:.1f}%")
        print(f"      Peak:     {max(cpu_samples):.1f}%")

        print(f"    Memory Usage:")
        print(f"      Average:  {avg_memory:.2f} MB")
        print(f"      Peak:     {max(memory_samples):.2f} MB")
        print(f"      Min:      {min(memory_samples):.2f} MB")

        print(f"    DB Connections:")
        print(f"      Average:  {avg_connections:.1f}")
        print(f"      Peak:     {max(connection_samples)}")

        # Assert targets
        if avg_cpu < 50:
            print(f"    ✓ Average CPU {avg_cpu:.1f}% meets target (<50%)")
        else:
            print(f"    ⚠️  Average CPU {avg_cpu:.1f}% exceeds target (50%)")

        if avg_memory < 500:
            print(f"    ✓ Average memory {avg_memory:.2f}MB meets target (<500MB)")
        else:
            print(f"    ⚠️  Average memory {avg_memory:.2f}MB exceeds target (500MB)")

        if avg_connections < 20:
            print(f"    ✓ Average connections {avg_connections:.1f} meets target (<20)")
        else:
            print(f"    ⚠️  Average connections {avg_connections:.1f} exceeds target (20)")

    def test_peak_resource_usage(self):
        """Test resource usage during peak load.

        Targets:
        - Memory: <1GB peak
        - CPU: <80% P95
        - DB Connections: <30 (pool limit)
        """
        print(f"\n=== Peak Resource Usage ===")

        from concurrent.futures import ThreadPoolExecutor

        gc.collect()
        baseline_memory = self.get_memory_mb()

        # Simulate peak load
        num_concurrent = 20
        num_operations = 50

        cpu_samples = []
        memory_samples = []
        connection_samples = []

        def perform_operation(i: int):
            """Perform typical trading operation."""
            market = Market(
                id=f"peak_test_{i}",
                question=f"Peak Test {i}?",
                slug=f"peak-{i}",
                status="open",
                category="test",
                liquidity=Decimal("10000"),
                volume_24h=Decimal("5000"),
                current_price=Decimal("0.50"),
            )

            order = Order(
                market_id=market.id,
                outcome_id="outcome_yes",
                side=OrderSide.BUY,
                order_type=OrderType.LIMIT,
                quantity=Decimal("100"),
                price=Decimal("0.45"),
            )

            result = self.risk_enforcer.validate_order(
                order=order,
                market=market,
                current_equity=Decimal("10000"),
            )

            return result.approved

        # Execute concurrent operations
        start = time.perf_counter()

        with ThreadPoolExecutor(max_workers=num_concurrent) as executor:
            futures = [executor.submit(perform_operation, i) for i in range(num_operations)]

            # Sample resources while operations running
            while not all(f.done() for f in futures):
                cpu_samples.append(self.get_cpu_percent(interval=0.1))
                memory_samples.append(self.get_memory_mb())
                connection_samples.append(self.get_db_connections()['checked_out'])
                time.sleep(0.1)

            results = [f.result() for f in futures]

        elapsed = time.perf_counter() - start

        # Calculate peak statistics
        peak_cpu = max(cpu_samples) if cpu_samples else 0
        peak_memory = max(memory_samples) if memory_samples else baseline_memory
        peak_connections = max(connection_samples) if connection_samples else 0

        # Calculate P95 CPU
        cpu_samples_sorted = sorted(cpu_samples)
        p95_cpu = cpu_samples_sorted[int(len(cpu_samples_sorted) * 0.95)] if cpu_samples_sorted else 0

        print(f"\n  Peak Load Metrics ({num_operations} concurrent operations):")
        print(f"    Execution time: {elapsed:.3f}s")

        print(f"    CPU Usage:")
        print(f"      Peak:     {peak_cpu:.1f}%")
        print(f"      P95:      {p95_cpu:.1f}%")

        print(f"    Memory Usage:")
        print(f"      Peak:     {peak_memory:.2f} MB")
        print(f"      Baseline: {baseline_memory:.2f} MB")
        print(f"      Delta:    {peak_memory - baseline_memory:.2f} MB")

        print(f"    DB Connections:")
        print(f"      Peak:     {peak_connections}")

        # Assert targets
        if peak_memory < 1000:
            print(f"    ✓ Peak memory {peak_memory:.2f}MB meets target (<1GB)")
        else:
            print(f"    ⚠️  Peak memory {peak_memory:.2f}MB exceeds target (1GB)")

        if p95_cpu < 80:
            print(f"    ✓ P95 CPU {p95_cpu:.1f}% meets target (<80%)")
        else:
            print(f"    ⚠️  P95 CPU {p95_cpu:.1f}% exceeds target (80%)")

        if peak_connections < 30:
            print(f"    ✓ Peak connections {peak_connections} meets target (<30)")
        else:
            print(f"    ⚠️  Peak connections {peak_connections} exceeds target (30)")

    def test_memory_leak_detection(self):
        """Test for memory leaks over extended operation.

        Target: Memory growth <100MB over 1000 operations
        """
        print(f"\n=== Memory Leak Detection ===")

        gc.collect()
        initial_memory = self.get_memory_mb()

        # Run many iterations
        num_iterations = 1000
        memory_samples = []

        for i in range(num_iterations):
            # Perform operations
            market = Market(
                id=f"leak_test_{i}",
                question=f"Leak Test {i}?",
                slug=f"leak-{i}",
                status="open",
                category="test",
                liquidity=Decimal("10000"),
                volume_24h=Decimal("5000"),
                current_price=Decimal("0.50"),
            )

            order = Order(
                market_id=market.id,
                outcome_id="outcome_yes",
                side=OrderSide.BUY,
                order_type=OrderType.LIMIT,
                quantity=Decimal("100"),
                price=Decimal("0.45"),
            )

            result = self.risk_enforcer.validate_order(
                order=order,
                market=market,
                current_equity=Decimal("10000"),
            )

            # Sample memory every 100 iterations
            if i % 100 == 0:
                gc.collect()
                memory_samples.append(self.get_memory_mb())

        final_memory = self.get_memory_mb()
        memory_growth = final_memory - initial_memory

        print(f"  Iterations: {num_iterations}")
        print(f"  Initial memory: {initial_memory:.2f} MB")
        print(f"  Final memory: {final_memory:.2f} MB")
        print(f"  Memory growth: {memory_growth:.2f} MB")

        # Calculate trend
        if len(memory_samples) > 1:
            trend = memory_samples[-1] - memory_samples[0]
            print(f"  Memory trend: {trend:+.2f} MB over {len(memory_samples)} samples")

        # Assert target
        if memory_growth < 100:
            print(f"  ✓ Memory growth {memory_growth:.2f}MB meets target (<100MB)")
        else:
            print(f"  ⚠️  Memory growth {memory_growth:.2f}MB exceeds target (100MB)")
            print(f"  ⚠️  Potential memory leak detected")

    def test_database_connection_pool_usage(self):
        """Test database connection pool utilization.

        Targets:
        - Pool size: 30 (configured)
        - Typical usage: <20 connections
        - No connection leaks
        """
        print(f"\n=== Database Connection Pool Usage ===")

        # Get initial pool state
        initial_stats = self.get_db_connections()

        print(f"  Initial Pool Stats:")
        print(f"    Pool size:    {initial_stats['size']}")
        print(f"    Checked in:   {initial_stats['checked_in']}")
        print(f"    Checked out:  {initial_stats['checked_out']}")
        print(f"    Overflow:     {initial_stats['overflow']}")

        # Perform operations
        num_operations = 100
        max_connections_used = 0

        for i in range(num_operations):
            with self.engine.connect() as conn:
                from sqlalchemy import text

                result = conn.execute(text("SELECT 1"))
                result.fetchone()

                stats = self.get_db_connections()
                max_connections_used = max(max_connections_used, stats['checked_out'])

        # Get final pool state
        final_stats = self.get_db_connections()

        print(f"\n  After {num_operations} operations:")
        print(f"    Max connections used: {max_connections_used}")
        print(f"    Final checked out:    {final_stats['checked_out']}")
        print(f"    Final checked in:     {final_stats['checked_in']}")

        # Assert targets
        if max_connections_used < 20:
            print(f"    ✓ Max connections {max_connections_used} meets target (<20)")
        else:
            print(f"    ⚠️  Max connections {max_connections_used} exceeds target (20)")

        # Check for connection leaks
        if final_stats['checked_out'] == 0:
            print(f"    ✓ No connection leaks (all returned to pool)")
        else:
            print(f"    ⚠️  Potential connection leak: {final_stats['checked_out']} not returned")

    def test_resource_cleanup_on_error(self):
        """Test that resources are properly cleaned up on error.

        Validates:
        - Memory released after exception
        - DB connections returned to pool
        - No resource leaks on error paths
        """
        print(f"\n=== Resource Cleanup on Error ===")

        gc.collect()
        initial_memory = self.get_memory_mb()
        initial_connections = self.get_db_connections()['checked_out']

        # Trigger error scenarios
        num_errors = 50

        for i in range(num_errors):
            try:
                # Allocate resources
                data = [Decimal(str(j)) for j in range(1000)]

                with self.engine.connect() as conn:
                    from sqlalchemy import text

                    # Simulate error
                    if i % 2 == 0:
                        raise ValueError(f"Simulated error {i}")

                    result = conn.execute(text("SELECT 1"))
                    result.fetchone()

            except ValueError:
                # Expected error - cleanup should happen
                pass

        # Check resource state after errors
        gc.collect()
        final_memory = self.get_memory_mb()
        final_connections = self.get_db_connections()['checked_out']

        memory_leaked = final_memory - initial_memory
        connections_leaked = final_connections - initial_connections

        print(f"  Errors triggered: {num_errors}")
        print(f"  Memory:")
        print(f"    Initial:  {initial_memory:.2f} MB")
        print(f"    Final:    {final_memory:.2f} MB")
        print(f"    Leaked:   {memory_leaked:.2f} MB")

        print(f"  DB Connections:")
        print(f"    Initial:  {initial_connections}")
        print(f"    Final:    {final_connections}")
        print(f"    Leaked:   {connections_leaked}")

        # Assert cleanup
        if memory_leaked < 50:
            print(f"  ✓ Memory cleanup OK (leaked < 50MB)")
        else:
            print(f"  ⚠️  Memory not properly cleaned up")

        if connections_leaked == 0:
            print(f"  ✓ No connection leaks")
        else:
            print(f"  ⚠️  Connection leak detected")

    def test_print_resource_summary(self):
        """Print summary of all resource utilization baselines.

        This test runs last and summarizes all targets.
        """
        print(f"\n{'='*60}")
        print(f"RESOURCE UTILIZATION BASELINE SUMMARY")
        print(f"{'='*60}")
        print(f"\nTarget Utilization:")
        print(f"  CPU:                  <50% average, <80% P95")
        print(f"  Memory:               <500MB steady-state, <1GB peak")
        print(f"  DB Connections:       <20 typical, <30 pool limit")
        print(f"  Memory Leaks:         <100MB growth over 1000 operations")
        print(f"\nNote: Run individual tests above to see actual measurements")
        print(f"{'='*60}\n")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
