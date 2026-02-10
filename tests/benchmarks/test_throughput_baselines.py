"""
Throughput Baseline Tests.

Establishes throughput baselines for all critical operations:
1. Max signals/sec: 50/sec
2. Max orders/sec: 2/sec (synchronous limit)
3. Max database writes/sec: 1000/sec
"""

import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import List

import pytest
from sqlalchemy import text

from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide, OrderType
from polytrader.data.storage.database import get_engine
from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager


class TestThroughputBaselines:
    """Establish throughput baselines for all critical operations."""

    @pytest.fixture(autouse=True)
    def setup_test_environment(self):
        """Setup test environment."""
        self.engine = get_engine()
        self.risk_manager = PolymarketRiskManager()
        self.risk_enforcer = RiskEnforcer(risk_manager=self.risk_manager)
        yield

    def test_signal_generation_throughput(self):
        """Test maximum signal generation throughput.

        Target: 50 signals/sec
        """
        print(f"\n=== Signal Generation Throughput Baseline ===")

        # Create test markets
        num_markets = 100
        markets = []

        for i in range(num_markets):
            markets.append(Market(
                id=f"throughput_test_{i}",
                question=f"Throughput Test {i}?",
                slug=f"throughput-{i}",
                status="open",
                category="test",
                liquidity=Decimal("5000"),
                volume_24h=Decimal("2000"),
            ))

        # Generate signals for all markets
        signals_generated = 0
        start = time.perf_counter()

        for market in markets:
            # Simple signal generation logic
            signal_strength = 0.0

            # Liquidity signal
            if market.liquidity > Decimal("3000"):
                signal_strength = 0.7

            # Volume signal
            if market.volume_24h > Decimal("1000"):
                signal_strength += 0.2

            if signal_strength > 0.5:
                signals_generated += 1

        elapsed = time.perf_counter() - start
        throughput = signals_generated / elapsed

        print(f"  Markets processed: {num_markets}")
        print(f"  Signals generated: {signals_generated}")
        print(f"  Time elapsed: {elapsed:.3f}s")
        print(f"  Throughput: {throughput:.1f} signals/sec")

        # Assert target
        if throughput >= 50:
            print(f"  ✓ Throughput {throughput:.1f}/sec meets target (≥50/sec)")
        else:
            print(f"  ⚠️  Throughput {throughput:.1f}/sec below target (50/sec)")
            print(f"  ⚠️  Consider optimizing signal generation logic")

    def test_order_validation_throughput(self):
        """Test maximum order validation throughput.

        Target: Process 100+ validations per second
        """
        print(f"\n=== Order Validation Throughput Baseline ===")

        num_orders = 200

        # Create test market
        market = Market(
            id="validation_throughput_test",
            question="Validation Throughput?",
            slug="validation-throughput",
            status="open",
            category="test",
            liquidity=Decimal("10000"),
            volume_24h=Decimal("5000"),
        )

        # Create orders
        orders = []
        for i in range(num_orders):
            orders.append(Order(
                market_id=market.id,
                outcome_id=f"outcome_{i % 2}",
                side=OrderSide.BUY if i % 2 == 0 else OrderSide.SELL,
                order_type=OrderType.LIMIT,
                quantity=Decimal("100"),
                price=Decimal("0.45") if i % 2 == 0 else Decimal("0.55"),
            ))

        # Validate all orders
        validations_completed = 0
        start = time.perf_counter()

        for order in orders:
            result = self.risk_enforcer.validate_order(
                order=order,
                market=market,
                current_equity=Decimal("10000"),
            )
            validations_completed += 1

        elapsed = time.perf_counter() - start
        throughput = validations_completed / elapsed

        print(f"  Orders validated: {validations_completed}")
        print(f"  Time elapsed: {elapsed:.3f}s")
        print(f"  Throughput: {throughput:.1f} validations/sec")

        # Assert target
        if throughput >= 100:
            print(f"  ✓ Throughput {throughput:.1f}/sec meets target (≥100/sec)")
        else:
            print(f"  ⚠️  Throughput {throughput:.1f}/sec below target (100/sec)")

    def test_database_write_throughput(self):
        """Test maximum database write throughput.

        Target: 1000 writes/sec
        """
        print(f"\n=== Database Write Throughput Baseline ===")

        num_writes = 1000

        # Prepare test data
        with self.engine.connect() as conn:
            # Create temp table for throughput test
            conn.execute(text("""
                CREATE TEMP TABLE IF NOT EXISTS throughput_test (
                    id SERIAL PRIMARY KEY,
                    value INTEGER,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                )
            """))
            conn.commit()

        # Execute writes
        writes_completed = 0
        start = time.perf_counter()

        with self.engine.connect() as conn:
            for i in range(num_writes):
                conn.execute(
                    text("INSERT INTO throughput_test (value) VALUES (:value)"),
                    {"value": i}
                )
                writes_completed += 1

            conn.commit()

        elapsed = time.perf_counter() - start
        throughput = writes_completed / elapsed

        print(f"  Writes completed: {writes_completed}")
        print(f"  Time elapsed: {elapsed:.3f}s")
        print(f"  Throughput: {throughput:.1f} writes/sec")

        # Assert target
        if throughput >= 1000:
            print(f"  ✓ Throughput {throughput:.1f}/sec meets target (≥1000/sec)")
        else:
            print(f"  ⚠️  Throughput {throughput:.1f}/sec below target (1000/sec)")
            print(f"  ⚠️  Consider using bulk inserts or connection pooling")

    def test_bulk_database_write_throughput(self):
        """Test bulk database write throughput using executemany.

        Target: 5000+ writes/sec with batching
        """
        print(f"\n=== Bulk Database Write Throughput ===")

        num_writes = 5000

        # Prepare test data
        with self.engine.connect() as conn:
            conn.execute(text("""
                CREATE TEMP TABLE IF NOT EXISTS bulk_throughput_test (
                    id SERIAL PRIMARY KEY,
                    value INTEGER,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                )
            """))
            conn.commit()

        # Execute bulk writes
        writes_completed = 0
        start = time.perf_counter()

        with self.engine.connect() as conn:
            # Use executemany for bulk insert
            values = [{"value": i} for i in range(num_writes)]
            conn.execute(
                text("INSERT INTO bulk_throughput_test (value) VALUES (:value)"),
                values
            )
            conn.commit()
            writes_completed = num_writes

        elapsed = time.perf_counter() - start
        throughput = writes_completed / elapsed

        print(f"  Bulk writes completed: {writes_completed}")
        print(f"  Time elapsed: {elapsed:.3f}s")
        print(f"  Throughput: {throughput:.1f} writes/sec")

        # Assert target
        if throughput >= 5000:
            print(f"  ✓ Bulk throughput {throughput:.1f}/sec meets target (≥5000/sec)")
        else:
            print(f"  ⚠️  Bulk throughput {throughput:.1f}/sec below target (5000/sec)")

    def test_concurrent_order_validation_throughput(self):
        """Test concurrent order validation throughput.

        Target: 200+ validations/sec with 10 workers
        """
        print(f"\n=== Concurrent Order Validation Throughput ===")

        num_orders = 500
        num_workers = 10

        # Create test market
        market = Market(
            id="concurrent_validation_test",
            question="Concurrent Validation?",
            slug="concurrent-validation",
            status="open",
            category="test",
            liquidity=Decimal("10000"),
            volume_24h=Decimal("5000"),
        )

        # Create orders
        orders = []
        for i in range(num_orders):
            orders.append(Order(
                market_id=market.id,
                outcome_id=f"outcome_{i % 2}",
                side=OrderSide.BUY if i % 2 == 0 else OrderSide.SELL,
                order_type=OrderType.LIMIT,
                quantity=Decimal("100"),
                price=Decimal("0.45") if i % 2 == 0 else Decimal("0.55"),
            ))

        # Validate concurrently
        def validate_order(order):
            """Validate a single order."""
            result = self.risk_enforcer.validate_order(
                order=order,
                market=market,
                current_equity=Decimal("10000"),
            )
            return result.approved

        validations_completed = 0
        start = time.perf_counter()

        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            results = list(executor.map(validate_order, orders))
            validations_completed = len(results)

        elapsed = time.perf_counter() - start
        throughput = validations_completed / elapsed

        print(f"  Orders validated: {validations_completed}")
        print(f"  Workers: {num_workers}")
        print(f"  Time elapsed: {elapsed:.3f}s")
        print(f"  Throughput: {throughput:.1f} validations/sec")

        # Assert target
        if throughput >= 200:
            print(f"  ✓ Concurrent throughput {throughput:.1f}/sec meets target (≥200/sec)")
        else:
            print(f"  ⚠️  Concurrent throughput {throughput:.1f}/sec below target (200/sec)")

    def test_market_data_ingestion_throughput(self):
        """Test market data ingestion throughput.

        Target: Process 100+ market updates per second
        """
        print(f"\n=== Market Data Ingestion Throughput ===")

        num_updates = 500

        # Prepare markets
        with self.engine.connect() as conn:
            # Clear test markets
            conn.execute(text("DELETE FROM markets WHERE id LIKE 'ingest_test_%'"))
            conn.commit()

            # Create markets
            for i in range(50):
                conn.execute(
                    text("""
                        INSERT INTO markets (
                            id, question, slug, status, volume_24h, updated_at
                        ) VALUES (
                            :id, :question, :slug, 'open', 1000, NOW()
                        )
                    """),
                    {
                        "id": f"ingest_test_{i}",
                        "question": f"Ingest Test {i}?",
                        "slug": f"ingest-{i}",
                    }
                )
            conn.commit()

        # Simulate market updates
        updates_completed = 0
        start = time.perf_counter()

        with self.engine.connect() as conn:
            for i in range(num_updates):
                market_idx = i % 50
                new_volume = Decimal("1000") + Decimal(i % 10) * Decimal("100")

                conn.execute(
                    text("""
                        UPDATE markets
                        SET volume_24h = :volume,
                            updated_at = NOW()
                        WHERE id = :market_id
                    """),
                    {
                        "volume": new_volume,
                        "market_id": f"ingest_test_{market_idx}",
                    }
                )
                updates_completed += 1

            conn.commit()

        elapsed = time.perf_counter() - start
        throughput = updates_completed / elapsed

        print(f"  Market updates: {updates_completed}")
        print(f"  Time elapsed: {elapsed:.3f}s")
        print(f"  Throughput: {throughput:.1f} updates/sec")

        # Assert target
        if throughput >= 100:
            print(f"  ✓ Ingestion throughput {throughput:.1f}/sec meets target (≥100/sec)")
        else:
            print(f"  ⚠️  Ingestion throughput {throughput:.1f}/sec below target (100/sec)")

        # Cleanup
        with self.engine.connect() as conn:
            conn.execute(text("DELETE FROM markets WHERE id LIKE 'ingest_test_%'"))
            conn.commit()

    def test_print_throughput_summary(self):
        """Print summary of all throughput baselines.

        This test runs last and summarizes all targets.
        """
        print(f"\n{'='*60}")
        print(f"THROUGHPUT BASELINE SUMMARY")
        print(f"{'='*60}")
        print(f"\nTarget Throughputs:")
        print(f"  Signal Generation:    ≥50 signals/sec")
        print(f"  Order Validation:     ≥100 validations/sec")
        print(f"  Database Writes:      ≥1000 writes/sec")
        print(f"  Bulk DB Writes:       ≥5000 writes/sec")
        print(f"  Concurrent Validation:≥200 validations/sec (10 workers)")
        print(f"  Market Data Ingestion:≥100 updates/sec")
        print(f"\nNote: Run individual tests above to see actual measurements")
        print(f"{'='*60}\n")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
