"""
Database performance benchmark tests.

Tests database performance under various load scenarios to ensure
scalability targets are met.

NOTE: These tests require:
- pytest-benchmark plugin
- A running PostgreSQL database

They are skipped if these requirements are not met.
"""

import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import text

from polytrader.core.models import OHLCVBar
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository, OHLCVBarRepository


def _can_connect_to_database() -> bool:
    """Check if we can connect to the database."""
    try:
        db = get_database()
        with db.session() as session:
            session.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def _has_benchmark_fixture() -> bool:
    """Check if pytest-benchmark is installed."""
    try:
        import pytest_benchmark
        return True
    except ImportError:
        return False


# Skip all tests if database is not available or benchmark plugin is missing
pytestmark = [
    pytest.mark.skipif(
        not _can_connect_to_database(),
        reason="PostgreSQL database not available"
    ),
    pytest.mark.skipif(
        not _has_benchmark_fixture(),
        reason="pytest-benchmark not installed"
    ),
]


@pytest.fixture
def db():
    """Get database instance."""
    return get_database()


@pytest.fixture
def session(db):
    """Get database session."""
    with db.session() as sess:
        yield sess


@pytest.fixture
def market_repo(session):
    """Get market repository."""
    return MarketRepository(session)


@pytest.fixture
def outcome_repo(session):
    """Get outcome repository."""
    return OutcomeRepository(session)


@pytest.fixture
def ohlcv_repo(session):
    """Get OHLCV bar repository."""
    return OHLCVBarRepository(session)


class TestQueryPerformance:
    """Test query performance benchmarks."""

    def test_list_open_markets_performance(self, market_repo, benchmark):
        """Benchmark listing open markets.
        
        Target: < 10ms for indexed query
        """
        result = benchmark(market_repo.list_open, limit=100)
        assert isinstance(result, list)

    def test_list_open_markets_paginated_performance(self, market_repo, benchmark):
        """Benchmark paginated market listing.
        
        Target: < 15ms for indexed query with count
        """
        result = benchmark(market_repo.list_open_paginated, page=1, page_size=100)
        assert isinstance(result, tuple)
        markets, total_count = result
        assert isinstance(markets, list)
        assert isinstance(total_count, int)

    def test_get_market_by_id_performance(self, market_repo, session, benchmark):
        """Benchmark single market retrieval.
        
        Target: < 5ms for primary key lookup
        """
        # Get a market ID from the database
        result = session.execute(text("SELECT id FROM markets LIMIT 1"))
        row = result.first()
        if row:
            market_id = row[0]
            result = benchmark(market_repo.get, market_id)
            assert result is not None

    def test_get_recent_ohlcv_performance(self, ohlcv_repo, session, benchmark):
        """Benchmark getting recent OHLCV bars.
        
        Target: < 20ms for composite index scan
        """
        # Get a market with OHLCV data
        result = session.execute(text("""
            SELECT DISTINCT market_id, outcome_id 
            FROM ohlcv_bars 
            LIMIT 1
        """))
        row = result.first()
        
        if row:
            market_id, outcome_id = row
            result = benchmark(
                ohlcv_repo.get_recent,
                market_id=market_id,
                outcome_id=outcome_id,
                timeframe=Timeframe.FIVE_MIN,
                limit=100
            )
            assert isinstance(result, list)

    def test_join_market_with_outcomes_performance(self, session, benchmark):
        """Benchmark JOIN query performance.
        
        Target: < 30ms for indexed JOIN
        """
        def query_with_join():
            return session.execute(text("""
                SELECT m.id, m.question, COUNT(o.id) as outcome_count
                FROM markets m
                LEFT JOIN outcomes o ON o.market_id = m.id
                WHERE m.status = 'open'
                GROUP BY m.id, m.question
                LIMIT 100
            """)).fetchall()
        
        result = benchmark(query_with_join)
        assert isinstance(result, list)


class TestWritePerformance:
    """Test write operation performance benchmarks."""

    def test_single_market_insert_performance(self, market_repo, benchmark):
        """Benchmark single market insert.
        
        Target: < 5ms per insert
        """
        def create_market():
            market = Market(
                id=f"test_market_{int(time.time() * 1000000)}",
                question="Test market for benchmark",
                status=MarketStatus.OPEN,
                market_type=MarketType.BINARY,
            )
            return market_repo.create(market)
        
        result = benchmark(create_market)
        assert result is not None

    def test_bulk_market_insert_performance(self, market_repo, benchmark):
        """Benchmark bulk market insert.
        
        Target: < 100ms for 100 markets (< 1ms per market)
        """
        def create_markets():
            timestamp = int(time.time() * 1000000)
            markets = [
                Market(
                    id=f"bulk_test_market_{timestamp}_{i}",
                    question=f"Test market {i}",
                    status=MarketStatus.OPEN,
                    market_type=MarketType.BINARY,
                )
                for i in range(100)
            ]
            return market_repo.bulk_create(markets)
        
        result = benchmark(create_markets)
        assert len(result) == 100

    def test_bulk_ohlcv_insert_performance(self, ohlcv_repo, session, benchmark):
        """Benchmark bulk OHLCV bar insert.
        
        Target: < 200ms for 1000 bars (< 0.2ms per bar)
        """
        # Get a market/outcome
        result = session.execute(text("""
            SELECT id FROM markets LIMIT 1
        """))
        market_row = result.first()
        
        if not market_row:
            pytest.skip("No markets in database")
        
        market_id = market_row[0]
        
        result = session.execute(text("""
            SELECT id FROM outcomes WHERE market_id = :market_id LIMIT 1
        """), {"market_id": market_id})
        outcome_row = result.first()
        
        if not outcome_row:
            pytest.skip("No outcomes in database")
        
        outcome_id = outcome_row[0]
        
        def create_bars():
            base_time = datetime.now(timezone.utc) - timedelta(hours=1)
            bars = [
                OHLCVBar(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    timestamp=base_time + timedelta(minutes=i),
                    timeframe=Timeframe.ONE_MIN,
                    open=Decimal("0.50"),
                    high=Decimal("0.55"),
                    low=Decimal("0.45"),
                    close=Decimal("0.52"),
                    volume=Decimal("1000.0"),
                )
                for i in range(1000)
            ]
            return ohlcv_repo.bulk_create(bars)
        
        result = benchmark(create_bars)
        assert len(result) == 1000

    def test_update_market_performance(self, market_repo, session, benchmark):
        """Benchmark market update.
        
        Target: < 10ms per update
        """
        # Get a market
        result = session.execute(text("SELECT id FROM markets LIMIT 1"))
        row = result.first()
        
        if not row:
            pytest.skip("No markets in database")
        
        market_id = row[0]
        market = market_repo.get(market_id)
        
        if not market:
            pytest.skip("Market not found")
        
        def update_market():
            market_obj = Market(
                id=market.id,
                slug=market.slug,
                question=market.question,
                description=market.description,
                category=market.category,
                status=MarketStatus(market.status),
                market_type=MarketType(market.market_type) if market.market_type else MarketType.BINARY,
                volume_24h=Decimal("12345.67"),  # Update this field
                liquidity=market.liquidity,
            )
            return market_repo.update(market_obj)
        
        result = benchmark(update_market)
        assert result is not None


class TestIndexUsage:
    """Test that queries use indexes correctly."""

    def test_markets_status_index_used(self, session):
        """Verify that queries on markets.status use index."""
        result = session.execute(text("""
            EXPLAIN (FORMAT JSON) 
            SELECT * FROM markets WHERE status = 'open' LIMIT 100
        """))
        
        plan = result.scalar()
        # Check that it's using index scan, not sequential scan
        assert "Index" in str(plan) or "Seq" not in str(plan)

    def test_ohlcv_composite_index_used(self, session):
        """Verify that OHLCV queries use composite index."""
        result = session.execute(text("""
            SELECT market_id, outcome_id FROM ohlcv_bars LIMIT 1
        """))
        row = result.first()
        
        if not row:
            pytest.skip("No OHLCV bars in database")
        
        market_id, outcome_id = row
        
        result = session.execute(text("""
            EXPLAIN (FORMAT JSON)
            SELECT * FROM ohlcv_bars
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
              AND timeframe = '5m'
            ORDER BY timestamp DESC
            LIMIT 100
        """), {"market_id": market_id, "outcome_id": outcome_id})
        
        plan = result.scalar()
        assert "Index" in str(plan)

    def test_foreign_key_index_exists(self, session):
        """Verify foreign key indexes exist."""
        # Check for outcomes.market_id index
        result = session.execute(text("""
            SELECT indexname 
            FROM pg_indexes 
            WHERE tablename = 'outcomes' 
              AND indexname LIKE '%market_id%'
        """))
        
        indexes = [row[0] for row in result.fetchall()]
        assert len(indexes) > 0, "Missing index on outcomes.market_id"


class TestConnectionPool:
    """Test connection pool behavior."""

    def test_connection_pool_stress(self, db):
        """Test connection pool under stress.
        
        Target: Handle 50 concurrent connections without timeout
        """
        import concurrent.futures
        
        def query_markets():
            with db.session() as session:
                return session.execute(text("SELECT COUNT(*) FROM markets")).scalar()
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=50) as executor:
            futures = [executor.submit(query_markets) for _ in range(100)]
            results = [f.result() for f in concurrent.futures.as_completed(futures)]
        
        assert len(results) == 100
        assert all(isinstance(r, int) for r in results)

    def test_connection_pool_recovery(self, db):
        """Test that connection pool recovers from errors."""
        # Force an error
        try:
            with db.session() as session:
                session.execute(text("SELECT * FROM nonexistent_table"))
        except Exception:
            pass
        
        # Verify pool can still provide connections
        with db.session() as session:
            result = session.execute(text("SELECT 1"))
            assert result.scalar() == 1


class TestDataVolume:
    """Test performance with large data volumes."""

    def test_query_performance_with_large_result_set(self, session):
        """Test query performance with large result set.
        
        Target: Pagination handles large datasets efficiently
        """
        start_time = time.time()
        
        # Query with pagination
        result = session.execute(text("""
            SELECT * FROM ohlcv_bars
            ORDER BY timestamp DESC
            LIMIT 1000 OFFSET 0
        """))
        
        rows = result.fetchall()
        elapsed = time.time() - start_time
        
        # Should complete in reasonable time even with millions of rows
        assert elapsed < 1.0, f"Query took {elapsed}s, expected < 1.0s"

    def test_count_performance(self, session):
        """Test COUNT performance on large tables.
        
        Target: < 100ms for COUNT on indexed column
        """
        start_time = time.time()
        
        result = session.execute(text("""
            SELECT COUNT(*) FROM markets WHERE status = 'open'
        """))
        
        count = result.scalar()
        elapsed = time.time() - start_time
        
        assert elapsed < 0.1, f"COUNT took {elapsed}s, expected < 0.1s"
        assert isinstance(count, int)


@pytest.mark.benchmark(group="database")
class TestBenchmarkSuite:
    """Comprehensive benchmark suite for reporting."""

    def test_read_throughput(self, market_repo, benchmark):
        """Measure read throughput (operations per second)."""
        result = benchmark(market_repo.list_open, limit=100)
        assert len(result) <= 100

    def test_write_throughput(self, market_repo, benchmark):
        """Measure write throughput (operations per second)."""
        timestamp = int(time.time() * 1000000)
        markets = [
            Market(
                id=f"throughput_test_{timestamp}_{i}",
                question=f"Test {i}",
                status=MarketStatus.OPEN,
                market_type=MarketType.BINARY,
            )
            for i in range(10)
        ]
        result = benchmark(market_repo.bulk_create, markets)
        assert len(result) == 10

    def test_mixed_workload(self, market_repo, outcome_repo, benchmark):
        """Test mixed read/write workload."""
        def mixed_operations():
            # Read
            markets = market_repo.list_open(limit=10)
            
            # Write
            if markets:
                market = markets[0]
                outcomes = outcome_repo.get_by_market(market.id)
                
            return len(markets)
        
        result = benchmark(mixed_operations)
        assert isinstance(result, int)


if __name__ == "__main__":
    """Run benchmarks with reporting."""
    pytest.main([
        __file__,
        "-v",
        "--benchmark-only",
        "--benchmark-autosave",
        "--benchmark-save-data",
        "--benchmark-compare",
    ])
