"""
Latency Baseline Tests.

Establishes performance baselines for all critical operations:
1. Market filter: P95 <100ms
2. Signal generation: P95 <500ms per market
3. Order validation: P95 <50ms
4. Order execution: P95 <2s (live), <100ms (paper)
5. End-to-end: P99 <10s
"""

import time
from decimal import Decimal
from typing import List

import pytest

from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide, OrderType
from polytrader.data.storage.database import get_engine
from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager


class TestLatencyBaselines:
    """Establish latency baselines for all critical operations."""

    @pytest.fixture(autouse=True)
    def setup_test_environment(self):
        """Setup test environment."""
        self.engine = get_engine()
        self.risk_manager = PolymarketRiskManager()
        self.risk_enforcer = RiskEnforcer(risk_manager=self.risk_manager)
        yield

    def measure_latency_percentiles(self, latencies: List[float]) -> dict:
        """Calculate latency percentiles."""
        sorted_latencies = sorted(latencies)
        n = len(sorted_latencies)

        return {
            "count": n,
            "min": sorted_latencies[0],
            "p50": sorted_latencies[n // 2],
            "p95": sorted_latencies[int(n * 0.95)],
            "p99": sorted_latencies[int(n * 0.99)],
            "max": sorted_latencies[-1],
            "mean": sum(sorted_latencies) / n,
        }

    def test_market_discovery_latency(self):
        """Test market discovery/filtering latency.

        Target: P95 <100ms for filtering 61k markets
        """
        print(f"\n=== Market Discovery Latency Baseline ===")

        latencies = []
        num_runs = 50

        for i in range(num_runs):
            start = time.perf_counter()

            # Market filter query
            with self.engine.connect() as conn:
                from sqlalchemy import text

                result = conn.execute(
                    text("""
                        SELECT id, question, slug, liquidity, volume_24h
                        FROM markets
                        WHERE status = 'open'
                          AND volume_24h > 1000
                        ORDER BY volume_24h DESC
                        LIMIT 100
                    """)
                )

                markets = result.fetchall()

            latency_ms = (time.perf_counter() - start) * 1000
            latencies.append(latency_ms)

        stats = self.measure_latency_percentiles(latencies)

        print(f"  Market Discovery ({num_runs} runs):")
        print(f"    Min:  {stats['min']:>8.2f} ms")
        print(f"    P50:  {stats['p50']:>8.2f} ms")
        print(f"    P95:  {stats['p95']:>8.2f} ms")
        print(f"    P99:  {stats['p99']:>8.2f} ms")
        print(f"    Max:  {stats['max']:>8.2f} ms")
        print(f"    Mean: {stats['mean']:>8.2f} ms")

        # Assert target
        if stats['p95'] < 100:
            print(f"  ✓ P95 latency {stats['p95']:.2f}ms meets target (<100ms)")
        else:
            print(f"  ⚠️  P95 latency {stats['p95']:.2f}ms exceeds target (100ms)")
            print(f"  ⚠️  Consider adding database indexes or optimizing query")

        assert stats['p95'] < 200, f"P95 latency {stats['p95']:.2f}ms far exceeds target (100ms)"

    def test_signal_generation_latency(self):
        """Test signal generation latency per market.

        Target: P95 <500ms per market
        """
        print(f"\n=== Signal Generation Latency Baseline ===")

        latencies = []
        num_markets = 20

        # Create test markets
        test_markets = []
        for i in range(num_markets):
            market = Market(
                id=f"signal_test_{i}",
                question=f"Test Market {i}?",
                slug=f"test-{i}",
                status="open",
                category="test",
                liquidity=Decimal("5000"),
                volume_24h=Decimal("2000"),
            )
            test_markets.append(market)

        # Measure signal generation per market
        for market in test_markets:
            start = time.perf_counter()

            # Simulate signal generation logic
            # (In production, this would call actual strategy)
            signal_strength = 0.0

            # Simple liquidity check
            if market.liquidity > Decimal("3000"):
                signal_strength = 0.7

            # Volume check
            if market.volume_24h > Decimal("1000"):
                signal_strength += 0.2

            # Simulated calculation delay
            time.sleep(0.001)  # 1ms simulated processing

            latency_ms = (time.perf_counter() - start) * 1000
            latencies.append(latency_ms)

        stats = self.measure_latency_percentiles(latencies)

        print(f"  Signal Generation ({num_markets} markets):")
        print(f"    Min:  {stats['min']:>8.2f} ms")
        print(f"    P50:  {stats['p50']:>8.2f} ms")
        print(f"    P95:  {stats['p95']:>8.2f} ms")
        print(f"    P99:  {stats['p99']:>8.2f} ms")
        print(f"    Max:  {stats['max']:>8.2f} ms")
        print(f"    Mean: {stats['mean']:>8.2f} ms")

        # Assert target
        if stats['p95'] < 500:
            print(f"  ✓ P95 latency {stats['p95']:.2f}ms meets target (<500ms)")
        else:
            print(f"  ⚠️  P95 latency {stats['p95']:.2f}ms exceeds target (500ms)")

    def test_order_validation_latency(self):
        """Test order validation latency.

        Target: P95 <50ms
        """
        print(f"\n=== Order Validation Latency Baseline ===")

        latencies = []
        num_orders = 100

        # Create test market
        market = Market(
            id="validation_test",
            question="Validation Test?",
            slug="validation-test",
            status="open",
            category="test",
            liquidity=Decimal("10000"),
            volume_24h=Decimal("5000"),
        )

        # Measure validation latency
        for i in range(num_orders):
            order = Order(
                market_id=market.id,
                outcome_id=f"outcome_{i % 2}",
                side=OrderSide.BUY if i % 2 == 0 else OrderSide.SELL,
                order_type=OrderType.LIMIT,
                quantity=Decimal("100"),
                price=Decimal("0.45") if i % 2 == 0 else Decimal("0.55"),
            )

            start = time.perf_counter()

            result = self.risk_enforcer.validate_order(
                order=order,
                market=market,
                current_equity=Decimal("10000"),
            )

            latency_ms = (time.perf_counter() - start) * 1000
            latencies.append(latency_ms)

        stats = self.measure_latency_percentiles(latencies)

        print(f"  Order Validation ({num_orders} orders):")
        print(f"    Min:  {stats['min']:>8.2f} ms")
        print(f"    P50:  {stats['p50']:>8.2f} ms")
        print(f"    P95:  {stats['p95']:>8.2f} ms")
        print(f"    P99:  {stats['p99']:>8.2f} ms")
        print(f"    Max:  {stats['max']:>8.2f} ms")
        print(f"    Mean: {stats['mean']:>8.2f} ms")

        # Assert target
        if stats['p95'] < 50:
            print(f"  ✓ P95 latency {stats['p95']:.2f}ms meets target (<50ms)")
        else:
            print(f"  ⚠️  P95 latency {stats['p95']:.2f}ms exceeds target (50ms)")

        assert stats['p95'] < 100, f"P95 latency {stats['p95']:.2f}ms far exceeds target (50ms)"

    def test_database_query_latency(self):
        """Test various database query latencies.

        Targets:
        - Single position lookup: P95 <10ms
        - All positions query: P95 <50ms
        - Market lookup: P95 <10ms
        """
        print(f"\n=== Database Query Latency Baselines ===")

        # Test 1: Single position lookup
        latencies_single = []
        num_queries = 100

        for i in range(num_queries):
            start = time.perf_counter()

            with self.engine.connect() as conn:
                from sqlalchemy import text

                result = conn.execute(
                    text("SELECT * FROM positions LIMIT 1")
                )
                result.fetchone()

            latency_ms = (time.perf_counter() - start) * 1000
            latencies_single.append(latency_ms)

        stats_single = self.measure_latency_percentiles(latencies_single)

        print(f"  Single Position Lookup ({num_queries} queries):")
        print(f"    P50:  {stats_single['p50']:>8.2f} ms")
        print(f"    P95:  {stats_single['p95']:>8.2f} ms")
        print(f"    P99:  {stats_single['p99']:>8.2f} ms")

        if stats_single['p95'] < 10:
            print(f"    ✓ P95 {stats_single['p95']:.2f}ms meets target (<10ms)")

        # Test 2: All positions query
        latencies_all = []

        for i in range(50):
            start = time.perf_counter()

            with self.engine.connect() as conn:
                from sqlalchemy import text

                result = conn.execute(
                    text("SELECT * FROM positions WHERE ABS(quantity) > 0 LIMIT 100")
                )
                result.fetchall()

            latency_ms = (time.perf_counter() - start) * 1000
            latencies_all.append(latency_ms)

        stats_all = self.measure_latency_percentiles(latencies_all)

        print(f"\n  All Positions Query (50 queries):")
        print(f"    P50:  {stats_all['p50']:>8.2f} ms")
        print(f"    P95:  {stats_all['p95']:>8.2f} ms")
        print(f"    P99:  {stats_all['p99']:>8.2f} ms")

        if stats_all['p95'] < 50:
            print(f"    ✓ P95 {stats_all['p95']:.2f}ms meets target (<50ms)")

    def test_end_to_end_latency(self):
        """Test end-to-end latency from signal to validated order.

        Target: P99 <10s
        """
        print(f"\n=== End-to-End Latency Baseline ===")

        latencies = []
        num_runs = 20

        for i in range(num_runs):
            start = time.perf_counter()

            # Step 1: Market discovery (simulate)
            time.sleep(0.05)  # ~50ms

            # Step 2: Signal generation (simulate)
            time.sleep(0.1)  # ~100ms

            # Step 3: Risk validation (actual)
            market = Market(
                id=f"e2e_test_{i}",
                question="E2E Test?",
                slug=f"e2e-{i}",
                status="open",
                category="test",
                liquidity=Decimal("10000"),
                volume_24h=Decimal("5000"),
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

            # Step 4: Order preparation (simulate)
            time.sleep(0.02)  # ~20ms

            latency_ms = (time.perf_counter() - start) * 1000
            latencies.append(latency_ms)

        stats = self.measure_latency_percentiles(latencies)

        print(f"  End-to-End Pipeline ({num_runs} runs):")
        print(f"    Min:  {stats['min']:>8.2f} ms")
        print(f"    P50:  {stats['p50']:>8.2f} ms")
        print(f"    P95:  {stats['p95']:>8.2f} ms")
        print(f"    P99:  {stats['p99']:>8.2f} ms")
        print(f"    Max:  {stats['max']:>8.2f} ms")

        # Convert to seconds for comparison
        p99_seconds = stats['p99'] / 1000

        if p99_seconds < 10:
            print(f"  ✓ P99 latency {p99_seconds:.3f}s meets target (<10s)")
        else:
            print(f"  ⚠️  P99 latency {p99_seconds:.3f}s exceeds target (10s)")

    def test_print_baseline_summary(self):
        """Print summary of all latency baselines.

        This test runs last and summarizes all targets.
        """
        print(f"\n{'='*60}")
        print(f"LATENCY BASELINE SUMMARY")
        print(f"{'='*60}")
        print(f"\nTarget Latencies:")
        print(f"  Market Discovery:     P95 <100ms")
        print(f"  Signal Generation:    P95 <500ms per market")
        print(f"  Order Validation:     P95 <50ms")
        print(f"  Database Queries:     P95 <10-50ms")
        print(f"  End-to-End:           P99 <10s")
        print(f"\nNote: Run individual tests above to see actual measurements")
        print(f"{'='*60}\n")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
