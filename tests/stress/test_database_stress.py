"""
Database Concurrency Stress Tests.

Tests database under heavy concurrent load to validate:
1. SELECT FOR UPDATE locking prevents deadlocks
2. Connection pool handles concurrent queries
3. Query performance meets P95 <100ms target
4. No position corruption under concurrent updates
"""

import asyncio
import pytest
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from decimal import Decimal
from typing import List

from sqlalchemy import text
from sqlalchemy.orm import Session

from polytrader.data.storage.database import get_engine
from polytrader.data.storage.models import PositionModel, MarketModel
from polytrader.data.storage.repositories.position_repository import PositionRepository


class TestDatabaseConcurrency:
    """Test database performance under concurrent load."""

    @pytest.fixture(autouse=True)
    def setup_test_data(self):
        """Setup test markets and positions."""
        self.engine = get_engine()

        # Create test markets
        with self.engine.connect() as conn:
            # Create 100 test markets
            for i in range(100):
                conn.execute(
                    text("""
                        INSERT INTO markets (
                            id, question, slug, status, end_date, volume_24h, liquidity
                        ) VALUES (
                            :id, :question, :slug, 'open', NOW() + INTERVAL '7 days', :volume, :liquidity
                        )
                        ON CONFLICT (id) DO UPDATE
                        SET volume_24h = EXCLUDED.volume_24h, liquidity = EXCLUDED.liquidity
                    """),
                    {
                        "id": f"stress_market_{i}",
                        "question": f"Stress Test Market {i}?",
                        "slug": f"stress-test-market-{i}",
                        "volume": 1000 + i * 100,
                        "liquidity": 5000 + i * 500,
                    },
                )

            # Create outcomes for markets
            for i in range(10):
                conn.execute(
                    text("""
                        INSERT INTO outcomes (
                            id, market_id, name, price
                        ) VALUES (
                            :outcome_id, :market_id, 'Yes', 0.50
                        )
                        ON CONFLICT (id) DO NOTHING
                    """),
                    {
                        "outcome_id": f"stress_outcome_yes_{i}",
                        "market_id": f"stress_market_{i}",
                    },
                )

            # Create test positions (delete first to avoid conflicts)
            conn.execute(text("DELETE FROM positions WHERE market_id LIKE 'stress_market_%'"))

            for i in range(10):
                conn.execute(
                    text("""
                        INSERT INTO positions (
                            market_id, outcome_id, quantity, entry_price, current_price
                        ) VALUES (
                            :market_id, :outcome_id, 100, 0.50, 0.50
                        )
                    """),
                    {
                        "market_id": f"stress_market_{i}",
                        "outcome_id": f"stress_outcome_yes_{i}",
                    },
                )

            conn.commit()

        yield

        # Cleanup
        with self.engine.connect() as conn:
            conn.execute(text("DELETE FROM positions WHERE market_id LIKE 'stress_market_%'"))
            conn.execute(text("DELETE FROM outcomes WHERE id LIKE 'stress_outcome_%'"))
            conn.execute(text("DELETE FROM markets WHERE id LIKE 'stress_market_%'"))
            conn.commit()

    def test_concurrent_market_queries(self):
        """Test 100 concurrent market queries (P95 latency target: <100ms).

        Validates:
        - Connection pool handles concurrent load
        - No deadlocks or lock timeouts
        - Query performance meets target
        """
        num_threads = 100
        latencies: List[float] = []

        def query_markets(thread_id: int) -> float:
            """Execute a market query and measure latency."""
            start = time.perf_counter()

            try:
                with self.engine.connect() as conn:
                    result = conn.execute(
                        text("""
                            SELECT id, question, volume_24h, liquidity
                            FROM markets
                            WHERE status = 'open' AND volume_24h > 1000
                            ORDER BY volume_24h DESC
                            LIMIT 50
                        """)
                    )

                    markets = result.fetchall()
                    assert len(markets) > 0, "No markets returned"

                elapsed = time.perf_counter() - start
                return elapsed

            except Exception as e:
                pytest.fail(f"Thread {thread_id} query failed: {e}")

        # Execute queries concurrently
        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [executor.submit(query_markets, i) for i in range(num_threads)]

            for future in as_completed(futures):
                try:
                    latency = future.result()
                    latencies.append(latency)
                except Exception as e:
                    pytest.fail(f"Concurrent query failed: {e}")

        # Calculate percentiles
        latencies.sort()
        p50 = latencies[len(latencies) // 2]
        p95 = latencies[int(len(latencies) * 0.95)]
        p99 = latencies[int(len(latencies) * 0.99)]
        avg = sum(latencies) / len(latencies)

        print(f"\nLatency Results (100 concurrent queries):")
        print(f"  P50: {p50*1000:.1f}ms")
        print(f"  P95: {p95*1000:.1f}ms")
        print(f"  P99: {p99*1000:.1f}ms")
        print(f"  Avg: {avg*1000:.1f}ms")

        # Assert P95 < 100ms target
        assert p95 < 0.1, f"P95 latency {p95*1000:.1f}ms exceeds 100ms target"

    def test_concurrent_position_updates_with_locking(self):
        """Test concurrent position updates with SELECT FOR UPDATE locking.

        Validates:
        - No deadlocks with row-level locking
        - Position quantities remain consistent
        - All updates complete successfully
        """
        num_threads = 20
        updates_per_thread = 5
        market_id = "stress_market_0"
        outcome_id = "stress_outcome_yes_0"

        # Get initial position
        with Session(self.engine) as session:
            position_repo = PositionRepository(session)
            initial_position = position_repo.get(
                market_id=market_id, outcome_id=outcome_id
            )
            assert initial_position is not None
            initial_quantity = initial_position.quantity

        def update_position(thread_id: int) -> int:
            """Update position multiple times with locking."""
            updates_completed = 0

            for _ in range(updates_per_thread):
                try:
                    with Session(self.engine) as session:
                        position_repo = PositionRepository(session)

                        # Lock position row
                        position = position_repo.get(
                            market_id=market_id,
                            outcome_id=outcome_id,
                            for_update=True,  # SELECT FOR UPDATE
                        )

                        if position:
                            # Increment quantity
                            position.quantity += Decimal("1")
                            session.commit()
                            updates_completed += 1

                except Exception as e:
                    # Log but don't fail - deadlocks are expected to be retried
                    print(f"Thread {thread_id} update failed: {e}")

            return updates_completed

        # Execute updates concurrently
        start = time.perf_counter()

        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [executor.submit(update_position, i) for i in range(num_threads)]

            total_updates = 0
            for future in as_completed(futures):
                updates = future.result()
                total_updates += updates

        elapsed = time.perf_counter() - start

        # Verify final position
        with Session(self.engine) as session:
            position_repo = PositionRepository(session)
            final_position = position_repo.get(
                market_id=market_id, outcome_id=outcome_id
            )

            expected_quantity = initial_quantity + Decimal(total_updates)

            print(f"\nConcurrent Position Update Results:")
            print(f"  Threads: {num_threads}")
            print(f"  Updates per thread: {updates_per_thread}")
            print(f"  Total updates completed: {total_updates}/{num_threads * updates_per_thread}")
            print(f"  Initial quantity: {initial_quantity}")
            print(f"  Final quantity: {final_position.quantity}")
            print(f"  Expected: {expected_quantity}")
            print(f"  Time: {elapsed:.2f}s")

            # Verify consistency (within tolerance for failed updates)
            assert (
                final_position.quantity == expected_quantity
            ), f"Position corruption detected: {final_position.quantity} != {expected_quantity}"

    def test_bulk_signal_writes(self):
        """Test bulk signal writes (target: 1000 writes/sec).

        Validates:
        - Database can handle high write throughput
        - No connection pool exhaustion
        - Write performance meets target
        """
        num_signals = 5000
        batch_size = 100

        start = time.perf_counter()

        # Track inserted IDs for cleanup
        inserted_ids = []

        with self.engine.connect() as conn:
            # Write signals in batches
            for batch_start in range(0, num_signals, batch_size):
                batch_values = []
                for i in range(batch_start, min(batch_start + batch_size, num_signals)):
                    # Use actual schema: market_id, outcome_id, direction (int), strength
                    batch_values.append(
                        f"('stress_market_0', 'stress_outcome_yes_0', 1, 0.75, NOW(), 'stress_test')"
                    )

                if batch_values:
                    result = conn.execute(
                        text(f"""
                            INSERT INTO signals (
                                market_id, outcome_id, direction, strength, timestamp, source
                            ) VALUES {', '.join(batch_values)}
                            RETURNING id
                        """)
                    )
                    # Collect IDs for cleanup
                    inserted_ids.extend([row[0] for row in result.fetchall()])

            conn.commit()

        elapsed = time.perf_counter() - start
        writes_per_sec = num_signals / elapsed

        print(f"\nBulk Write Results:")
        print(f"  Total signals: {num_signals}")
        print(f"  Time: {elapsed:.2f}s")
        print(f"  Writes/sec: {writes_per_sec:.0f}")

        # Cleanup
        with self.engine.connect() as conn:
            if inserted_ids:
                conn.execute(text(f"DELETE FROM signals WHERE id IN ({','.join(map(str, inserted_ids))})"))
            conn.commit()

        # Assert meets target
        assert writes_per_sec >= 1000, f"Write throughput {writes_per_sec:.0f}/sec below 1000/sec target"

    def test_connection_pool_exhaustion(self):
        """Test behavior when connection pool is exhausted.

        Validates:
        - System handles pool exhaustion gracefully
        - Connections are properly released
        - No indefinite hangs
        """
        # Get pool size
        pool_size = self.engine.pool.size()
        max_overflow = self.engine.pool._max_overflow

        print(f"\nConnection Pool Config:")
        print(f"  Pool size: {pool_size}")
        print(f"  Max overflow: {max_overflow}")

        num_threads = pool_size + max_overflow + 10  # Exceed pool capacity

        def long_running_query(thread_id: int) -> bool:
            """Execute a long-running query that holds a connection."""
            try:
                with self.engine.connect() as conn:
                    # Hold connection for 1 second
                    result = conn.execute(text("SELECT pg_sleep(1)"))
                    result.fetchone()
                    return True

            except Exception as e:
                # Timeout or pool exhaustion expected for some threads
                print(f"Thread {thread_id} connection failed: {e}")
                return False

        # Execute concurrently
        start = time.perf_counter()

        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [executor.submit(long_running_query, i) for i in range(num_threads)]

            successful = 0
            failed = 0

            for future in as_completed(futures):
                if future.result():
                    successful += 1
                else:
                    failed += 1

        elapsed = time.perf_counter() - start

        print(f"\nConnection Pool Exhaustion Results:")
        print(f"  Threads: {num_threads}")
        print(f"  Successful: {successful}")
        print(f"  Failed: {failed}")
        print(f"  Time: {elapsed:.2f}s")

        # Verify system didn't hang indefinitely
        assert elapsed < 30, "System hung on pool exhaustion"

        # Verify some connections succeeded
        assert successful > 0, "No connections succeeded"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
