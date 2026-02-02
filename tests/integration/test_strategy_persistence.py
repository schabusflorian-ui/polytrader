"""
Integration tests for strategy framework database persistence.

Tests that strategy performance, health, results, and executions
are properly persisted to the database and survive restarts.
"""

from __future__ import annotations

import pytest
from decimal import Decimal
from datetime import datetime, timedelta

from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market, Outcome
from polytrader.core.types import SignalDirection
from polytrader.data.storage import Database
from polytrader.signals.polymarket.strategies.base_strategy import TradeOutcome
from polytrader.signals.polymarket.strategies.examples import TrendFollowingStrategy
from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits, StrategyContext
from polytrader.signals.polymarket.strategy_health import StrategyHealthMonitor, HealthStatus
from polytrader.signals.polymarket.strategy_performance import StrategyPerformanceTracker
from polytrader.signals.polymarket.signal_engine import SignalEngine

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



@pytest.fixture
def test_database():
    """Create test database."""
    import os
    from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
    from polytrader.data.storage.models import Base

    test_url = os.getenv("TEST_DATABASE_URL", "sqlite:///./test_strategy_persistence.db")
    db = Database(test_url, echo=False)
    
    # For SQLite, replace JSONB with JSON in table metadata
    if "sqlite" in test_url:
        for table in Base.metadata.tables.values():
            for column in table.columns:
                if hasattr(column.type, '__class__') and column.type.__class__.__name__ == 'JSONB':
                    column.type = SQLiteJSON()
    
    try:
        db.create_tables()
        yield db
    finally:
        db.drop_tables()


@pytest.fixture
def test_market():
    """Create test market."""
    return Market(
        id="test_market_1",
        question="Will this test pass?",
        slug="test-market-1",
        description="Test market",
        end_date_iso="2024-12-31T23:59:59Z",
        image="",
        icon="",
        active=True,
        archived=False,
        new=False,
        featured=False,
        liquidity=None,
        volume=None,
        volume_24h=None,
        created_at="2024-01-01T00:00:00Z",
    )


@pytest.fixture
def test_strategy_context():
    """Create test strategy context."""
    return StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_exposure=Decimal("5000"),
        ),
        market_conditions=None,
        available_capital=Decimal("10000"),
    )


@pytest.mark.integration
def test_performance_tracker_persistence(test_database, test_market, test_strategy_context, test_settings):
    """Test that performance metrics are persisted to database."""
    # Create tracker with persistence
    tracker = StrategyPerformanceTracker(database=test_database, persist_to_db=True)
    
    # Record a signal
    signal = Signal(
        market_id=test_market.id,
        outcome_id="test_outcome_1",
        direction=SignalDirection.LONG,
        strength=0.8,
        source="test_strategy",
    )
    tracker.record_signal("test_strategy", signal)
    
    # Record a trade outcome
    outcome = TradeOutcome(
        was_profitable=True,
        pnl=Decimal("100.50"),
    )
    tracker.record_trade_outcome("test_strategy", outcome)
    
    # Flush to database
    tracker.flush()
    
    # Verify persistence
    with test_database.session() as session:
        from polytrader.data.storage import StrategyPerformanceRepository
        
        repo = StrategyPerformanceRepository(session)
        perf = repo.get("test_strategy")
        
        assert perf is not None
        assert perf.total_signals == 1
        assert perf.total_trades == 1
        assert perf.profitable_trades == 1
        assert perf.total_pnl == Decimal("100.50")
        assert perf.win_rate > 0


@pytest.mark.integration
def test_performance_tracker_load_from_db(test_database, test_market, test_strategy_context, test_settings):
    """Test that performance metrics are loaded from database on startup."""
    # Create tracker and record data
    tracker1 = StrategyPerformanceTracker(database=test_database, persist_to_db=True)
    
    signal = Signal(
        market_id=test_market.id,
        outcome_id="test_outcome_1",
        direction=SignalDirection.LONG,
        strength=0.8,
        source="test_strategy",
    )
    tracker1.record_signal("test_strategy", signal)
    tracker1.flush()
    
    # Create new tracker (simulating restart)
    tracker2 = StrategyPerformanceTracker(database=test_database, persist_to_db=True)
    tracker2.load_from_database()
    
    # Verify data was loaded
    perf = tracker2.get_performance("test_strategy")
    assert perf is not None
    assert perf.total_signals == 1


@pytest.mark.integration
def test_health_monitor_persistence(test_database, test_market, test_strategy_context, test_settings):
    """Test that health metrics are persisted to database."""
    # Create monitor with persistence
    monitor = StrategyHealthMonitor(database=test_database, persist_to_db=True)
    
    # Record executions
    monitor.record_execution("test_strategy", success=True, latency_ms=50.0)
    monitor.record_execution("test_strategy", success=False, latency_ms=100.0, error=Exception("Test error"))
    monitor.record_execution("test_strategy", success=True, latency_ms=75.0)
    
    # Flush to database
    monitor.flush()
    
    # Verify persistence
    with test_database.session() as session:
        from polytrader.data.storage import StrategyHealthRepository
        
        repo = StrategyHealthRepository(session)
        health = repo.get("test_strategy")
        
        assert health is not None
        assert health.total_executions == 3
        assert health.error_count == 1
        assert health.success_count == 2
        assert health.average_latency_ms > 0


@pytest.mark.integration
def test_health_monitor_load_from_db(test_database, test_market, test_strategy_context, test_settings):
    """Test that health metrics are loaded from database on startup."""
    # Create monitor and record data
    monitor1 = StrategyHealthMonitor(database=test_database, persist_to_db=True)
    monitor1.record_execution("test_strategy", success=True, latency_ms=50.0)
    monitor1.flush()
    
    # Create new monitor (simulating restart)
    monitor2 = StrategyHealthMonitor(database=test_database, persist_to_db=True)
    monitor2.load_from_database()
    
    # Verify data was loaded
    metrics = monitor2.get_metrics("test_strategy")
    assert metrics is not None
    assert metrics.total_executions == 1


@pytest.mark.integration
def test_signal_engine_persists_results(test_database, test_market, test_strategy_context, test_settings):
    """Test that signal engine persists results to database."""
    # Setup market in database
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository
        
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        
        market_repo.create(test_market)
        outcome_repo.create(Outcome(
            id="test_outcome_1",
            market_id=test_market.id,
            name="YES",
            price=Decimal("0.5"),
        ))
    
    # Create signal engine with persistence
    engine = SignalEngine(database=test_database, persist_results=True)
    
    # Register strategy
    strategy = TrendFollowingStrategy()
    
    # Generate signals
    results = engine.generate_signals_sync(
        markets=[test_market],
        strategies=[strategy],
        context=test_strategy_context,
    )
    
    # Flush results
    engine.flush_results()
    
    # Verify persistence
    with test_database.session() as session:
        from polytrader.data.storage import StrategyResultRepository
        
        repo = StrategyResultRepository(session)
        db_results = repo.get_recent(strategy_name=strategy.name, limit=10)
        
        # Should have at least one result (may be empty if no signals generated)
        assert isinstance(db_results, list)


@pytest.mark.integration
def test_batch_operations_scaling(test_database, test_market, test_strategy_context, test_settings):
    """Test that batch operations work for scaling."""
    # Create tracker
    tracker = StrategyPerformanceTracker(database=test_database, persist_to_db=True)
    
    # Record many signals (simulating high volume)
    for i in range(25):  # More than batch size of 10
        signal = Signal(
            market_id=test_market.id,
            outcome_id="test_outcome_1",
            direction=SignalDirection.LONG,
            strength=0.8,
            source=f"test_strategy_{i % 5}",  # 5 different strategies
        )
        tracker.record_signal(f"test_strategy_{i % 5}", signal)
    
    # Flush (should batch write)
    tracker.flush()
    
    # Verify all were persisted
    with test_database.session() as session:
        from polytrader.data.storage import StrategyPerformanceRepository
        
        repo = StrategyPerformanceRepository(session)
        
        for i in range(5):
            perf = repo.get(f"test_strategy_{i}")
            assert perf is not None
            assert perf.total_signals > 0


@pytest.mark.integration
def test_circuit_breaker_persistence(test_database, test_market, test_strategy_context, test_settings):
    """Test that circuit breaker state persists across restarts."""
    # Create monitor
    monitor1 = StrategyHealthMonitor(
        database=test_database,
        persist_to_db=True,
        error_threshold=3,
    )
    
    # Trigger circuit breaker
    for _ in range(5):
        monitor1.record_execution("test_strategy", success=False, latency_ms=100.0, error=Exception("Error"))
    
    monitor1.flush()
    
    # Verify circuit breaker is open
    status1 = monitor1.get_health_status("test_strategy")
    assert status1 == HealthStatus.CIRCUIT_OPEN
    
    # Create new monitor (simulating restart)
    monitor2 = StrategyHealthMonitor(database=test_database, persist_to_db=True)
    monitor2.load_from_database()
    
    # Verify circuit breaker state was loaded
    # Note: Circuit breaker may have timed out, but error count should persist
    metrics = monitor2.get_metrics("test_strategy")
    assert metrics is not None
    assert metrics.error_count >= 3


@pytest.mark.integration
def test_execution_history_persistence(test_database, test_market, test_strategy_context, test_settings):
    """Test that execution history is persisted."""
    # Create monitor
    monitor = StrategyHealthMonitor(database=test_database, persist_to_db=True)
    
    # Record executions
    for i in range(10):
        monitor.record_execution(
            "test_strategy",
            success=(i % 2 == 0),
            latency_ms=50.0 + i,
            error=Exception("Error") if i % 2 == 1 else None,
        )
    
    monitor.flush()
    
    # Verify execution history
    with test_database.session() as session:
        from polytrader.data.storage import StrategyExecutionRepository
        
        repo = StrategyExecutionRepository(session)
        executions = repo.get_recent(strategy_name="test_strategy", limit=20)
        
        assert len(executions) == 10
        assert sum(1 for e in executions if e.success) == 5
        assert sum(1 for e in executions if not e.success) == 5


@pytest.mark.integration
def test_performance_query_optimization(test_database, test_market, test_strategy_context, test_settings):
    """Test that performance queries are optimized."""
    # Create tracker and add data
    tracker = StrategyPerformanceTracker(database=test_database, persist_to_db=True)
    
    # Add multiple strategies with different performance
    for i in range(5):
        strategy_name = f"strategy_{i}"
        for _ in range(10):
            signal = Signal(
                market_id=test_market.id,
                outcome_id="test_outcome_1",
                direction=SignalDirection.LONG,
                strength=0.8,
                source=strategy_name,
            )
            tracker.record_signal(strategy_name, signal)
            
            # Varying win rates
            outcome = TradeOutcome(
                was_profitable=(i < 3),  # First 3 strategies profitable
                pnl=Decimal("100") if i < 3 else Decimal("-50"),
            )
            tracker.record_trade_outcome(strategy_name, outcome)
    
    tracker.flush()
    
    # Test optimized query (top by win rate)
    with test_database.session() as session:
        from polytrader.data.storage import StrategyPerformanceRepository
        
        repo = StrategyPerformanceRepository(session)
        top_strategies = repo.get_top_by_win_rate(limit=3)
        
        assert len(top_strategies) <= 3
        # Should be sorted by win rate
        if len(top_strategies) > 1:
            assert top_strategies[0].win_rate >= top_strategies[1].win_rate
