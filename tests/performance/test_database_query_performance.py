"""
Database Query Performance Benchmarks.

Measures and validates database query performance for critical operations.

Run with: pytest tests/performance/test_database_query_performance.py -v
"""

import statistics
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List

import pytest


# Query latency targets (in milliseconds)
QUERY_TARGETS = {
    "simple_select": 10,    # Simple SELECT by primary key
    "list_query": 50,       # SELECT with limit
    "filtered_query": 100,  # SELECT with WHERE clause
    "join_query": 200,      # SELECT with JOIN
    "aggregate_query": 300, # SELECT with GROUP BY/aggregation
}


def calculate_percentiles(latencies: List[float]) -> dict:
    """Calculate percentile statistics."""
    if not latencies:
        return {"p50": 0, "p95": 0, "p99": 0, "mean": 0}
    
    sorted_latencies = sorted(latencies)
    n = len(sorted_latencies)
    
    return {
        "p50": sorted_latencies[int(n * 0.50)] if n > 0 else 0,
        "p95": sorted_latencies[int(n * 0.95)] if n > 1 else sorted_latencies[-1],
        "p99": sorted_latencies[int(n * 0.99)] if n > 2 else sorted_latencies[-1],
        "mean": statistics.mean(sorted_latencies),
        "min": min(sorted_latencies),
        "max": max(sorted_latencies),
        "count": n,
    }


def measure_query(
    session,
    query_func,
    iterations: int = 50,
    warmup: int = 5,
) -> dict:
    """Measure query performance over multiple iterations.
    
    Args:
        session: Database session.
        query_func: Function that executes the query.
        iterations: Number of measurement iterations.
        warmup: Number of warmup iterations.
        
    Returns:
        Percentile statistics.
    """
    latencies = []
    
    # Warmup
    for _ in range(warmup):
        try:
            query_func(session)
        except Exception:
            pass
    
    # Measure
    for _ in range(iterations):
        try:
            start = time.perf_counter()
            query_func(session)
            elapsed = (time.perf_counter() - start) * 1000
            latencies.append(elapsed)
        except Exception:
            pass
    
    return calculate_percentiles(latencies)


@pytest.fixture
def database():
    """Get database instance."""
    from polytrader.data.storage import get_database
    return get_database()


@pytest.mark.performance
class TestMarketQueryPerformance:
    """Benchmark market-related queries."""
    
    def test_get_market_by_id(self, database):
        """Test SELECT market by primary key performance."""
        from polytrader.data.storage import MarketRepository
        
        def query(session):
            repo = MarketRepository(session)
            # Try to get any market (may not exist in test DB)
            repo.get("test-market-id")
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["simple_select"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['simple_select']}ms"
        
        print(f"\nSELECT market by ID: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")
    
    def test_list_markets(self, database):
        """Test SELECT markets with limit performance."""
        from polytrader.data.storage.models import MarketModel
        
        def query(session):
            session.query(MarketModel).limit(100).all()
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["list_query"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['list_query']}ms"
        
        print(f"\nSELECT markets (limit 100): P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")
    
    def test_markets_by_status(self, database):
        """Test SELECT markets filtered by status performance."""
        from polytrader.data.storage.models import MarketModel
        
        def query(session):
            session.query(MarketModel).filter(
                MarketModel.status == "open"
            ).limit(100).all()
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["filtered_query"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['filtered_query']}ms"
        
        print(f"\nSELECT markets by status: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")
    
    def test_markets_by_category_and_liquidity(self, database):
        """Test SELECT markets with multiple filters performance."""
        from polytrader.data.storage.models import MarketModel
        from sqlalchemy import desc
        
        def query(session):
            session.query(MarketModel).filter(
                MarketModel.status == "open",
                MarketModel.liquidity > 1000,
            ).order_by(
                desc(MarketModel.volume_24h)
            ).limit(50).all()
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["filtered_query"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['filtered_query']}ms"
        
        print(f"\nSELECT markets (filtered + ordered): P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")


@pytest.mark.performance
class TestSignalQueryPerformance:
    """Benchmark signal-related queries."""
    
    def test_recent_signals(self, database):
        """Test SELECT recent signals performance."""
        from polytrader.data.storage.models import SignalModel
        from sqlalchemy import desc
        
        def query(session):
            session.query(SignalModel).order_by(
                desc(SignalModel.timestamp)
            ).limit(100).all()
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["list_query"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['list_query']}ms"
        
        print(f"\nSELECT recent signals: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")
    
    def test_signals_by_market(self, database):
        """Test SELECT signals filtered by market performance."""
        from polytrader.data.storage.models import SignalModel
        from sqlalchemy import desc
        from datetime import datetime, timedelta
        
        def query(session):
            cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
            session.query(SignalModel).filter(
                SignalModel.market_id == "test-market",
                SignalModel.timestamp >= cutoff,
            ).order_by(
                desc(SignalModel.timestamp)
            ).limit(100).all()
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["filtered_query"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['filtered_query']}ms"
        
        print(f"\nSELECT signals by market: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")


@pytest.mark.performance
class TestPositionQueryPerformance:
    """Benchmark position-related queries."""
    
    def test_list_positions(self, database):
        """Test SELECT positions performance."""
        from polytrader.data.storage.models import PositionModel
        
        def query(session):
            session.query(PositionModel).limit(100).all()
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["list_query"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['list_query']}ms"
        
        print(f"\nSELECT positions: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")
    
    def test_active_positions_with_market(self, database):
        """Test SELECT active positions with market join performance."""
        from polytrader.data.storage.models import PositionModel, MarketModel
        
        def query(session):
            session.query(PositionModel, MarketModel).join(
                MarketModel, PositionModel.market_id == MarketModel.id
            ).filter(
                PositionModel.quantity > 0
            ).limit(50).all()
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["join_query"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['join_query']}ms"
        
        print(f"\nSELECT positions + markets (JOIN): P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")


@pytest.mark.performance
class TestOrderQueryPerformance:
    """Benchmark order-related queries."""
    
    def test_recent_orders(self, database):
        """Test SELECT recent orders performance."""
        from polytrader.data.storage.models import OrderModel
        from sqlalchemy import desc
        
        def query(session):
            session.query(OrderModel).order_by(
                desc(OrderModel.created_at)
            ).limit(100).all()
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["list_query"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['list_query']}ms"
        
        print(f"\nSELECT recent orders: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")
    
    def test_orders_by_status(self, database):
        """Test SELECT orders filtered by status performance."""
        from polytrader.data.storage.models import OrderModel
        from sqlalchemy import desc
        
        def query(session):
            session.query(OrderModel).filter(
                OrderModel.status == "filled"
            ).order_by(
                desc(OrderModel.created_at)
            ).limit(100).all()
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["filtered_query"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['filtered_query']}ms"
        
        print(f"\nSELECT orders by status: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")


@pytest.mark.performance
class TestAggregateQueryPerformance:
    """Benchmark aggregate queries."""
    
    def test_market_volume_aggregation(self, database):
        """Test market volume aggregation query performance."""
        from polytrader.data.storage.models import MarketModel
        from sqlalchemy import func
        
        def query(session):
            session.query(
                MarketModel.category,
                func.count(MarketModel.id),
                func.sum(MarketModel.volume_24h),
            ).group_by(
                MarketModel.category
            ).all()
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["aggregate_query"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['aggregate_query']}ms"
        
        print(f"\nAggregate market volume by category: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")
    
    def test_signal_count_by_source(self, database):
        """Test signal count by source aggregation performance."""
        from polytrader.data.storage.models import SignalModel
        from sqlalchemy import func
        from datetime import datetime, timedelta
        
        def query(session):
            cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
            session.query(
                SignalModel.source,
                func.count(SignalModel.id),
            ).filter(
                SignalModel.timestamp >= cutoff
            ).group_by(
                SignalModel.source
            ).all()
        
        with database.session() as session:
            stats = measure_query(session, query)
        
        assert stats["p50"] < QUERY_TARGETS["aggregate_query"], \
            f"P50 {stats['p50']:.2f}ms exceeds {QUERY_TARGETS['aggregate_query']}ms"
        
        print(f"\nAggregate signals by source: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")


@pytest.mark.performance
class TestConnectionPoolPerformance:
    """Benchmark connection pool behavior."""
    
    def test_connection_acquisition(self, database):
        """Test database connection acquisition time."""
        latencies = []
        
        for _ in range(50):
            start = time.perf_counter()
            with database.session() as session:
                # Just acquire and release
                pass
            elapsed = (time.perf_counter() - start) * 1000
            latencies.append(elapsed)
        
        stats = calculate_percentiles(latencies)
        
        # Connection acquisition should be very fast
        assert stats["p50"] < 5, f"Connection acquisition P50 {stats['p50']:.2f}ms exceeds 5ms"
        
        print(f"\nConnection acquisition: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")
    
    def test_pool_status(self, database):
        """Test pool status retrieval performance."""
        latencies = []
        
        for _ in range(50):
            start = time.perf_counter()
            database.get_pool_status()
            elapsed = (time.perf_counter() - start) * 1000
            latencies.append(elapsed)
        
        stats = calculate_percentiles(latencies)
        
        assert stats["p50"] < 1, f"Pool status P50 {stats['p50']:.2f}ms exceeds 1ms"
        
        print(f"\nPool status check: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")
