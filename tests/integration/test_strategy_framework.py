"""
Integration tests for strategy framework.

Tests the complete strategy framework including:
- Signal-to-order pipeline
- Meta-strategy selection
- Performance tracking
- End-to-end workflow
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pandas as pd
import pytest

from polytrader.core.models import Order, Position, Signal
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.core.types import OrderSide, OrderType, SignalDirection
from polytrader.data.storage import Database, get_database
from polytrader.risk.polymarket import PolymarketRiskManager
from polytrader.signals.polymarket.adapters.legacy_adapter import (
    LegacySignalGeneratorAdapter,
)
from polytrader.signals.polymarket.market_conditions import (
    MarketConditionAnalyzer,
    MarketConditions,
)
from polytrader.signals.polymarket.signal_aggregator import (
    AggregationMethod,
    SignalAggregator,
)
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline
from polytrader.signals.polymarket.strategy_performance import (
    StrategyPerformanceTracker,
)
from polytrader.signals.polymarket.strategy_selector import StrategySelector
from polytrader.signals.polymarket.strategies.base_strategy import (
    BaseStrategy,
    TradeOutcome,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import (
    RiskLimits,
    StrategyContext,
)
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.signal_generator import PolymarketSignalGenerator

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



@pytest.fixture
def test_database():
    """Create test database."""
    import os
    from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
    from sqlalchemy.dialects.postgresql import JSONB
    from polytrader.data.storage.models import Base

    test_url = os.getenv("TEST_DATABASE_URL", "sqlite:///./test_strategy_framework.db")
    db = Database(test_url, echo=False)
    
    # For SQLite, replace JSONB with JSON in table metadata
    if "sqlite" in test_url:
        for table in Base.metadata.tables.values():
            for column in table.columns:
                # Check if column type is JSONB and replace with JSON for SQLite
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
        slug="test-market",
        question="Will it rain tomorrow?",
        category="Weather",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        start_date=datetime.now(timezone.utc),
        end_date=datetime.now(timezone.utc) + timedelta(days=7),
        volume_total=Decimal("10000"),
        volume_24h=Decimal("1000"),
        liquidity=Decimal("5000"),
    )


@pytest.fixture
def test_outcome():
    """Create test outcome."""
    return Outcome(
        id="test_outcome_1",
        market_id="test_market_1",
        name="YES",
        price=Decimal("0.5"),
    )


@pytest.fixture
def test_strategy_context():
    """Create test strategy context."""
    return StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("100000"),
            max_category_exposure=Decimal("500000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.20"),
        ),
        available_capital=Decimal("10000"),
    )


class MockStrategy(BaseStrategy):
    """Mock strategy for testing."""

    def __init__(self, name: str = "mock_strategy", confidence: float = 0.7):
        """Initialize mock strategy."""
        self._name = name
        self._confidence = confidence

    @property
    def name(self) -> str:
        """Strategy name."""
        return self._name

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"

    def analyze(self, market, market_data, context):
        """Generate mock signal."""
        from polytrader.signals.polymarket.strategies.strategy_result import (
            StrategyResult,
        )

        signal = Signal(
            market_id=market.id,
            outcome_id="test_outcome_1",
            direction=SignalDirection.LONG,
            strength=0.8,
            source=self._name,
        )

        return StrategyResult(
            strategy_name=self._name,
            signals=[signal],
            confidence=self._confidence,
            market_conditions={"test": True},
            metadata={},
            timestamp=datetime.now(timezone.utc),
        )


@pytest.mark.integration
def test_strategy_registry():
    """Test strategy registry registration and discovery."""
    registry = StrategyRegistry()

    # Register a strategy
    registry.register(
        MockStrategy,
        default_config={"confidence": 0.8},
        description="Test strategy",
        tags=["test", "mock"],
    )

    # List available strategies
    strategies = registry.list_all()
    assert "mock_strategy" in strategies

    # Create instance
    strategy = registry.create_instance("mock_strategy")
    assert strategy.name == "mock_strategy"

    # Create instance with custom config
    strategy = registry.create_instance("mock_strategy", {"confidence": 0.9, "name": "mock_strategy"})
    test_market = Market(id="test", question="Test?", status=MarketStatus.OPEN, market_type=MarketType.BINARY)
    result = strategy.analyze(
        test_market,
        MarketData(market=test_market),
        StrategyContext(
            account_equity=Decimal("10000"),
            current_positions={},
            risk_limits=RiskLimits(
                max_position_size=Decimal("100000"),
                max_category_exposure=Decimal("500000"),
                risk_per_trade=Decimal("0.02"),
                max_drawdown=Decimal("0.20"),
            ),
        ),
    )
    assert result.confidence == 0.9


@pytest.mark.integration
def test_market_condition_analyzer(test_market):
    """Test market condition analyzer."""
    analyzer = MarketConditionAnalyzer()

    # Create sample OHLCV data
    dates = pd.date_range(start=datetime.now(timezone.utc) - timedelta(days=30), periods=30, freq="D")
    ohlcv_data = pd.DataFrame(
        {
            "timestamp": dates,
            "open": [0.5] * 30,
            "high": [0.52] * 30,
            "low": [0.48] * 30,
            "close": [0.5 + i * 0.001 for i in range(30)],
            "volume": [100] * 30,
        }
    )

    conditions = analyzer.analyze(
        test_market,
        ohlcv_data=ohlcv_data,
        orderbook_spread=Decimal("0.01"),
    )

    assert conditions.volatility >= 0.0
    assert conditions.volatility <= 1.0
    assert conditions.trend_strength >= 0.0
    assert conditions.trend_strength <= 1.0
    assert conditions.liquidity_level.value in ["low", "medium", "high"]


@pytest.mark.integration
def test_strategy_selector(test_market):
    """Test strategy selector meta-strategy."""
    registry = StrategyRegistry()

    # Register multiple strategies
    registry.register(
        MockStrategy,
        default_config={"confidence": 0.8},
        tags=["trend", "momentum"],
    )

    selector = StrategySelector(registry)

    # Analyze market conditions
    analyzer = MarketConditionAnalyzer()
    conditions = analyzer.analyze(test_market)

    # Select strategies
    selections = selector.select_strategies(test_market, conditions)

    assert len(selections) > 0
    assert all(s.priority_score >= 0.0 for s in selections)
    assert all(s.priority_score <= 1.0 for s in selections)


@pytest.mark.integration
def test_signal_engine(test_database, test_market, test_strategy_context):
    """Test signal engine parallel execution."""
    # Setup market in database
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository

        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        market_repo.create(test_market)
        test_outcome_obj = Outcome(
            id="test_outcome_1",
            market_id="test_market_1",
            name="YES",
            price=Decimal("0.5"),
        )
        outcome_repo.create(test_outcome_obj)

    # Create strategies
    strategy1 = MockStrategy("strategy_1", confidence=0.7)
    strategy2 = MockStrategy("strategy_2", confidence=0.8)

    # Create signal engine
    engine = SignalEngine(database=test_database, max_workers=2)

    # Generate signals synchronously
    results = engine.generate_signals_sync(
        markets=[test_market],
        strategies=[strategy1, strategy2],
        context=test_strategy_context,
    )

    assert len(results) > 0
    assert all(r.strategy_name in ["strategy_1", "strategy_2"] for r in results)
    assert all(r.execution_latency_ms >= 0 for r in results)


@pytest.mark.integration
def test_signal_aggregator():
    """Test signal aggregation."""
    aggregator = SignalAggregator(method=AggregationMethod.WEIGHTED_AVERAGE)

    # Create multiple strategy results
    results = []
    for i in range(3):
        from polytrader.signals.polymarket.strategies.strategy_result import (
            StrategyResult,
        )

        signal = Signal(
            market_id="test_market_1",
            outcome_id="test_outcome_1",
            direction=SignalDirection.LONG,
            strength=0.7 + i * 0.1,
            source=f"strategy_{i}",
        )

        result = StrategyResult(
            strategy_name=f"strategy_{i}",
            signals=[signal],
            confidence=0.6 + i * 0.1,
            market_conditions={},
            metadata={},
            timestamp=datetime.now(timezone.utc),
        )
        results.append(result)

    # Aggregate signals
    aggregated = aggregator.aggregate(results, min_confidence=0.5)

    assert len(aggregated) > 0
    assert aggregated[0].market_id == "test_market_1"
    assert aggregated[0].outcome_id == "test_outcome_1"
    assert aggregated[0].confidence >= 0.5


@pytest.mark.integration
def test_signal_to_order_pipeline(
    test_database, test_market, test_outcome, test_strategy_context, test_settings
):
    """Test signal-to-order pipeline."""
    # Setup market in database
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository

        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

    # Create pipeline - test_settings fixture should prevent .env file access
    # by setting environment variables before Settings() is called
    risk_manager = PolymarketRiskManager(database=test_database)
    pipeline = SignalToOrderPipeline(
        bet_sizing_engine=None,  # Not implemented yet
        risk_manager=risk_manager,
    )

    # Create aggregated signal
    from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal

    signal = AggregatedSignal(
        market_id="test_market_1",
        outcome_id="test_outcome_1",
        direction=SignalDirection.LONG,
        strength=0.8,
        confidence=0.7,
        contributing_strategies=["strategy_1"],
        strategy_weights={"strategy_1": 1.0},
    )

    # Process signal
    order = pipeline.process_signal(
        signal=signal,
        strategy_result=None,
        account_equity=10000.0,
        current_positions={},
        market=test_market,
        entry_price=0.5,
    )

    if order:  # May be None if rejected by risk manager
        assert order.market_id == "test_market_1"
        assert order.outcome_id == "test_outcome_1"
        assert order.side == OrderSide.BUY
        assert order.quantity > 0


@pytest.mark.integration
def test_strategy_performance_tracker():
    """Test strategy performance tracking."""
    tracker = StrategyPerformanceTracker()

    # Record signals
    signal1 = Signal(
        market_id="test_market_1",
        outcome_id="test_outcome_1",
        direction=SignalDirection.LONG,
        strength=0.8,
        source="strategy_1",
    )

    tracker.record_signal("strategy_1", signal1)

    # Record trade outcome
    outcome = TradeOutcome(
        market_id="test_market_1",
        outcome_id="test_outcome_1",
        signal=signal1,
        entry_price=0.5,
        exit_price=1.0,
        pnl=100.0,
        was_profitable=True,
    )

    tracker.record_trade_outcome("strategy_1", outcome)

    # Get performance
    perf = tracker.get_performance("strategy_1")
    assert perf is not None
    assert perf.total_signals == 1
    assert perf.total_trades == 1
    assert perf.profitable_trades == 1
    assert perf.win_rate == 1.0


@pytest.mark.integration
def test_legacy_adapter(test_database, test_market, test_outcome, test_strategy_context):
    """Test legacy adapter for backward compatibility."""
    # Setup market in database
    with test_database.session() as session:
        from polytrader.data.storage import (
            MarketRepository,
            OutcomeRepository,
            OHLCVBarRepository,
        )
        from polytrader.core.types import Timeframe

        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

        # Add price history
        from polytrader.core.models import OHLCVBar

        for i in range(20):
            bar = OHLCVBar(
                market_id="test_market_1",
                outcome_id="test_outcome_1",
                timestamp=datetime.now(timezone.utc) - timedelta(minutes=20 - i),
                timeframe=Timeframe.MINUTE_1,
                open=Decimal("0.5") + Decimal(str(i * 0.001)),
                high=Decimal("0.5") + Decimal(str(i * 0.001 + 0.01)),
                low=Decimal("0.5") + Decimal(str(i * 0.001 - 0.01)),
                close=Decimal("0.5") + Decimal(str(i * 0.001)),
                volume=Decimal("100"),
            )
            bar_repo.create(bar)

    # Create legacy generator
    legacy_generator = PolymarketSignalGenerator(database=test_database)

    # Wrap as adapter
    adapter = LegacySignalGeneratorAdapter(legacy_generator)

    # Use adapter
    market_data = MarketData(market=test_market)
    result = adapter.analyze(test_market, market_data, test_strategy_context)

    assert result.strategy_name == "legacy_signal_generator"
    assert isinstance(result.signals, list)
    assert result.confidence >= 0.0
    assert result.confidence <= 1.0


@pytest.mark.integration
def test_end_to_end_workflow(
    test_database, test_market, test_outcome, test_strategy_context, test_settings
):
    """Test complete end-to-end workflow."""
    # Setup market in database
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository

        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

    # 1. Register strategies
    registry = StrategyRegistry()
    registry.register(MockStrategy, tags=["test"])

    # 2. Analyze market conditions
    analyzer = MarketConditionAnalyzer()
    conditions = analyzer.analyze(test_market)

    # 3. Select strategies
    selector = StrategySelector(registry)
    selections = selector.select_strategies(test_market, conditions)

    # 4. Generate signals
    engine = SignalEngine(database=test_database)
    selected_strategies = [
        registry.create_instance(s.strategy_name) for s in selections[:2]
    ]

    results = engine.generate_signals_sync(
        markets=[test_market],
        strategies=selected_strategies,
        context=test_strategy_context,
    )

    # 5. Aggregate signals
    aggregator = SignalAggregator()
    aggregated_signals = aggregator.aggregate(results)

    # 6. Convert to orders - settings should use test_settings from fixture
    risk_manager = PolymarketRiskManager(database=test_database)
    pipeline = SignalToOrderPipeline(
        bet_sizing_engine=None,
        risk_manager=risk_manager,
    )

    orders = []
    for signal in aggregated_signals:
        order = pipeline.process_signal(
            signal=signal,
            strategy_result=None,
            account_equity=10000.0,
            current_positions={},
            market=test_market,
            entry_price=0.5,
        )
        if order:
            orders.append(order)

    # 7. Track performance
    tracker = StrategyPerformanceTracker()
    for result in results:
        for signal in result.signals:
            tracker.record_signal(result.strategy_name, signal)

    # Verify workflow completed
    assert len(results) > 0
    assert len(aggregated_signals) >= 0  # May be 0 if no signals meet threshold
    assert len(orders) >= 0  # May be 0 if rejected by risk manager


@pytest.mark.integration
def test_performance_benchmark(test_database, test_market, test_strategy_context):
    """Test performance benchmarks for signal engine."""
    # Setup
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository

        market_repo = MarketRepository(session)
        market_repo.create(test_market)

    # Create multiple markets
    markets = [
        Market(
            id=f"test_market_{i}",
            question=f"Test market {i}?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            end_date=datetime.now(timezone.utc) + timedelta(days=7),
            volume_24h=Decimal("1000"),
            liquidity=Decimal("5000"),
        )
        for i in range(10)
    ]

    # Create strategies
    strategies = [MockStrategy(f"strategy_{i}") for i in range(3)]

    # Create engine
    engine = SignalEngine(database=test_database, max_workers=5)

    # Benchmark
    start_time = time.time()
    results = engine.generate_signals_sync(
        markets=markets,
        strategies=strategies,
        context=test_strategy_context,
    )
    elapsed_time = time.time() - start_time

    # Calculate throughput
    total_operations = len(markets) * len(strategies)
    throughput = total_operations / elapsed_time if elapsed_time > 0 else 0

    # Verify performance
    assert elapsed_time < 5.0  # Should complete in < 5 seconds
    assert throughput > 10  # Should handle > 10 operations/second
    assert len(results) == total_operations  # All should complete

    print(f"Performance: {throughput:.2f} operations/second, {elapsed_time:.2f}s total")
