"""
Performance tests for database query latency.

Validates that hot path database queries meet P95 targets:
- Orderbook get_latest: <50ms P95
- Position get: <50ms P95
- OHLCV get_recent: <100ms P95 (more data)

Run: pytest tests/performance/test_database_query_latency.py -v -s
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.core.latency_tracker import LatencyTracker, set_latency_tracker
from polytrader.core.models import OHLCVBar, Position, Timeframe
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, OrderbookSnapshot, Outcome
from polytrader.data.storage import (
    MarketRepository,
    OHLCVBarRepository,
    OrderbookSnapshotRepository,
    OutcomeRepository,
    PositionRepository,
)
from tests.integration.conftest import requires_postgres_compatible_db
from tests.performance.latency_targets import LATENCY_TARGETS

pytestmark = [requires_postgres_compatible_db, pytest.mark.performance]


@pytest.fixture
def latency_tracker():
    """Fresh latency tracker for each test."""
    tracker = LatencyTracker()
    set_latency_tracker(tracker)
    yield tracker
    tracker.clear_history()


@pytest.fixture
def test_market_data(test_database):
    """Create test market with outcomes, orderbook snapshots, and OHLCV bars."""
    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        orderbook_repo = OrderbookSnapshotRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)

        # Create market
        market = Market(
            id="db_query_perf_001",
            slug="db-query-performance",
            question="Database query performance test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            liquidity=Decimal("10000"),
            volume_24h=Decimal("5000"),
            end_date=datetime.now(timezone.utc) + timedelta(days=7),
        )
        market_repo.create(market)

        # Create outcomes
        outcomes = []
        for i, name in enumerate(["Yes", "No"]):
            outcome = Outcome(
                id=f"db_query_outcome_{i}",
                market_id="db_query_perf_001",
                name=name,
                price=Decimal("0.5"),
            )
            outcome_repo.create(outcome)
            outcomes.append(outcome)

        # Create orderbook snapshots (10 snapshots per outcome)
        base_time = datetime.now(timezone.utc) - timedelta(hours=10)
        for outcome in outcomes:
            for i in range(10):
                snapshot = OrderbookSnapshot(
                    market_id="db_query_perf_001",
                    outcome_id=outcome.id,
                    timestamp=base_time + timedelta(hours=i),
                    best_bid_price=Decimal("0.48"),
                    best_bid_size=Decimal("100"),
                    best_ask_price=Decimal("0.52"),
                    best_ask_size=Decimal("100"),
                    midpoint=Decimal("0.50"),
                    spread=Decimal("0.04"),
                    bids=[],
                    asks=[],
                )
                orderbook_repo.create(snapshot)

        # Create OHLCV bars (100 bars per outcome)
        ohlcv_base_time = datetime.now(timezone.utc) - timedelta(hours=100)
        for outcome in outcomes:
            for i in range(100):
                bar = OHLCVBar(
                    market_id="db_query_perf_001",
                    outcome_id=outcome.id,
                    timestamp=ohlcv_base_time + timedelta(hours=i),
                    timeframe=Timeframe.ONE_HOUR,
                    open=Decimal("0.5"),
                    high=Decimal("0.51"),
                    low=Decimal("0.49"),
                    close=Decimal("0.5"),
                    volume=Decimal("1000"),
                )
                ohlcv_repo.create(bar)

        session.commit()

    yield market, outcomes

    # Cleanup
    from sqlalchemy import text

    with test_database.session() as session:
        session.execute(text("DELETE FROM ohlcv_bars WHERE market_id = 'db_query_perf_001'"))
        session.execute(text("DELETE FROM orderbook_snapshots WHERE market_id = 'db_query_perf_001'"))
        session.execute(text("DELETE FROM outcomes WHERE market_id = 'db_query_perf_001'"))
        session.execute(text("DELETE FROM markets WHERE id = 'db_query_perf_001'"))
        session.commit()


def test_orderbook_get_latest_latency(
    latency_tracker, test_database, test_market_data
):
    """Test orderbook get_latest query P95 < 50ms."""
    market, outcomes = test_market_data

    # Run 100 queries to get statistical distribution
    n_iterations = 100
    for i in range(n_iterations):
        with test_database.session() as session:
            repo = OrderbookSnapshotRepository(session)
            # Query each outcome
            for outcome in outcomes:
                repo.get_latest("db_query_perf_001", outcome.id)

    # Get statistics
    stats = latency_tracker.get_statistics(component="db_orderbook_get_latest")

    print(f"\nOrderbook get_latest Latency (n={stats['count']}):"),
    print(f"  Mean:   {stats['mean']:.2f}ms")
    print(f"  P50:    {stats['p50']:.2f}ms")
    print(f"  P95:    {stats['p95']:.2f}ms")
    print(f"  P99:    {stats['p99']:.2f}ms")
    print(f"  Min:    {stats['min']:.2f}ms")
    print(f"  Max:    {stats['max']:.2f}ms")

    # Assert P95 meets target
    assert stats["count"] >= 50, f"Need at least 50 measurements, got {stats['count']}"
    assert stats["p95"] < LATENCY_TARGETS["db_query_p95"], (
        f"Orderbook get_latest P95 {stats['p95']:.2f}ms exceeds {LATENCY_TARGETS['db_query_p95']}ms target"
    )


def test_position_get_latency(latency_tracker, test_database, test_market_data):
    """Test position get query P95 < 50ms."""
    market, outcomes = test_market_data

    # Create test positions
    with test_database.session() as session:
        position_repo = PositionRepository(session)
        for i, outcome in enumerate(outcomes):
            position = Position(
                market_id="db_query_perf_001",
                outcome_id=outcome.id,
                quantity=Decimal("10"),
                entry_price=Decimal("0.5"),
            )
            position_repo.create_or_update(position)
        session.commit()

    # Run 100 queries
    n_iterations = 100
    for i in range(n_iterations):
        with test_database.session() as session:
            repo = PositionRepository(session)
            for outcome in outcomes:
                repo.get(market_id="db_query_perf_001", outcome_id=outcome.id)

    # Get statistics
    stats = latency_tracker.get_statistics(component="db_position_get")

    print(f"\nPosition get Latency (n={stats['count']}):"),
    print(f"  Mean:   {stats['mean']:.2f}ms")
    print(f"  P95:    {stats['p95']:.2f}ms")

    assert stats["count"] >= 50, f"Need at least 50 measurements, got {stats['count']}"
    assert stats["p95"] < LATENCY_TARGETS["db_query_p95"], (
        f"Position get P95 {stats['p95']:.2f}ms exceeds {LATENCY_TARGETS['db_query_p95']}ms target"
    )

    # Cleanup positions
    from sqlalchemy import text

    with test_database.session() as session:
        session.execute(text("DELETE FROM positions WHERE market_id = 'db_query_perf_001'"))
        session.commit()


def test_position_get_all_open_latency(latency_tracker, test_database, test_market_data):
    """Test position get_all_active_positions query P95 < 50ms."""
    market, outcomes = test_market_data

    # Create multiple test positions
    with test_database.session() as session:
        position_repo = PositionRepository(session)
        for i in range(20):
            position = Position(
                market_id="db_query_perf_001",
                outcome_id=f"db_query_outcome_{i % 2}",
                quantity=Decimal("10"),
                entry_price=Decimal("0.5"),
            )
            position_repo.create_or_update(position)
        session.commit()

    # Run 100 queries
    n_iterations = 100
    for i in range(n_iterations):
        with test_database.session() as session:
            repo = PositionRepository(session)
            repo.get_all_active_positions()

    # Get statistics
    stats = latency_tracker.get_statistics(component="db_position_get_all_open")

    print(f"\nPosition get_all_active_positions Latency (n={stats['count']}):"),
    print(f"  Mean:   {stats['mean']:.2f}ms")
    print(f"  P95:    {stats['p95']:.2f}ms")

    assert stats["count"] >= 50, f"Need at least 50 measurements, got {stats['count']}"
    assert stats["p95"] < LATENCY_TARGETS["db_query_p95"], (
        f"Position get_all_open P95 {stats['p95']:.2f}ms exceeds {LATENCY_TARGETS['db_query_p95']}ms target"
    )

    # Cleanup positions
    from sqlalchemy import text

    with test_database.session() as session:
        session.execute(text("DELETE FROM positions WHERE market_id = 'db_query_perf_001'"))
        session.commit()


def test_ohlcv_get_recent_latency(latency_tracker, test_database, test_market_data):
    """Test OHLCV get_recent query P95 < 100ms (more data)."""
    market, outcomes = test_market_data

    # Run 100 queries
    n_iterations = 100
    for i in range(n_iterations):
        with test_database.session() as session:
            repo = OHLCVBarRepository(session)
            for outcome in outcomes:
                # Query 100 bars per outcome (realistic workload)
                repo.get_recent(
                    market_id="db_query_perf_001",
                    outcome_id=outcome.id,
                    limit=100,
                )

    # Get statistics
    stats = latency_tracker.get_statistics(component="db_ohlcv_get_recent")

    print(f"\nOHLCV get_recent Latency (n={stats['count']}):"),
    print(f"  Mean:   {stats['mean']:.2f}ms")
    print(f"  P95:    {stats['p95']:.2f}ms")
    print(f"  P99:    {stats['p99']:.2f}ms")

    assert stats["count"] >= 50, f"Need at least 50 measurements, got {stats['count']}"

    # OHLCV gets more data, allow 2x the normal query target
    ohlcv_target = LATENCY_TARGETS["db_query_p95"] * 2
    assert stats["p95"] < ohlcv_target, (
        f"OHLCV get_recent P95 {stats['p95']:.2f}ms exceeds {ohlcv_target}ms target"
    )


def test_database_query_jitter(latency_tracker, test_database, test_market_data):
    """Test that database queries have acceptable jitter."""
    market, outcomes = test_market_data

    # Run mixed queries
    for i in range(50):
        with test_database.session() as session:
            orderbook_repo = OrderbookSnapshotRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)

            # Mix of queries
            orderbook_repo.get_latest("db_query_perf_001", outcomes[0].id)
            ohlcv_repo.get_recent("db_query_perf_001", outcomes[0].id, limit=50)

    # Check orderbook jitter
    orderbook_stats = latency_tracker.get_statistics(component="db_orderbook_get_latest")
    print(f"\nOrderbook get_latest Jitter: {orderbook_stats['jitter']:.2f}ms")

    assert orderbook_stats["jitter"] < LATENCY_TARGETS["jitter_max"], (
        f"Orderbook query jitter {orderbook_stats['jitter']:.2f}ms exceeds {LATENCY_TARGETS['jitter_max']}ms"
    )

    # Check OHLCV jitter (allow 2x for larger queries)
    ohlcv_stats = latency_tracker.get_statistics(component="db_ohlcv_get_recent")
    print(f"OHLCV get_recent Jitter: {ohlcv_stats['jitter']:.2f}ms")

    ohlcv_jitter_target = LATENCY_TARGETS["jitter_max"] * 2
    assert ohlcv_stats["jitter"] < ohlcv_jitter_target, (
        f"OHLCV query jitter {ohlcv_stats['jitter']:.2f}ms exceeds {ohlcv_jitter_target}ms"
    )
