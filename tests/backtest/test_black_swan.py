"""
Tests for black swan event simulation.
"""

import pytest

from tests.backtest.conftest import requires_postgres_compatible_db

# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db
from datetime import datetime, timedelta
from decimal import Decimal

from polytrader.backtest.black_swan import (
    BlackSwanSimulator,
    BlackSwanTestResult,
    BlackSwanEvent,
    BlackSwanEventType,
)
from polytrader.backtest import BacktestEngine, BacktestConfig
from polytrader.core.types import Timeframe
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult


class MockStrategy(BaseStrategy):
    """Mock strategy for testing."""

    @property
    def name(self) -> str:
        return "mock_strategy"

    @property
    def version(self) -> str:
        return "1.0.0"

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Generate mock signals."""
        from polytrader.core.models import Signal
        from polytrader.core.types import SignalDirection

        signals = []
        if market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            signal = Signal(
                market_id=market.id,
                outcome_id="test_outcome",
                direction=SignalDirection.LONG,
                strength=0.7,
                source=self.name,
            )
            signals.append(signal)

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=0.7 if signals else 0.0,
            market_conditions={},
            metadata={},
        )


@pytest.mark.integration
def test_black_swan_simulator_basic(test_database, test_market, test_outcome):
    """Test black swan simulator basic functionality."""
    from polytrader.core.models import OHLCVBar
    from polytrader.data.storage import OHLCVBarRepository, MarketRepository, OutcomeRepository

    # Create test data
    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

        base_time = datetime(2024, 1, 1, 12, 0, 0)
        for i in range(20):
            bar = OHLCVBar(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timestamp=base_time + timedelta(minutes=i),
                timeframe=Timeframe.MINUTE_1,
                open=Decimal("0.5"),
                high=Decimal("0.55"),
                low=Decimal("0.45"),
                close=Decimal("0.52"),
                volume=Decimal("100"),
            )
            bar_repo.create(bar)

    engine = BacktestEngine(database=test_database)
    simulator = BlackSwanSimulator(engine)

    # Create a black swan event
    event = BlackSwanEvent(
        event_type=BlackSwanEventType.VOLATILITY_SPIKE,
        start_time=base_time + timedelta(minutes=10),
        duration=timedelta(minutes=1),
        severity=10.0,
    )

    result = simulator.run_stress_test(
        strategies=[MockStrategy()],
        start_date=base_time,
        end_date=base_time + timedelta(minutes=20),
        initial_capital=Decimal("10000"),
        events=[event],
    )

    assert isinstance(result, BlackSwanTestResult)
    assert result.original_result is not None
    assert len(result.stress_results) == 1
    assert BlackSwanEventType.VOLATILITY_SPIKE in result.stress_results
    assert 0 <= result.survival_rate <= 1


def test_black_swan_event_types():
    """Test black swan event types."""
    base_time = datetime(2024, 1, 1)
    
    # Test all event types
    for event_type in BlackSwanEventType:
        event = BlackSwanEvent(
            event_type=event_type,
            start_time=base_time,
            duration=timedelta(days=1),
            severity=5.0,
        )
        
        assert event.event_type == event_type
        assert event.severity == 5.0
        assert event.duration == timedelta(days=1)


def test_black_swan_default_events():
    """Test default event generation."""
    from polytrader.backtest import BacktestEngine
    
    engine = BacktestEngine()
    simulator = BlackSwanSimulator(engine)
    
    start_date = datetime(2024, 1, 1)
    end_date = datetime(2024, 1, 31)
    
    events = simulator._generate_default_events(start_date, end_date)
    
    assert len(events) > 0
    assert all(isinstance(e, BlackSwanEvent) for e in events)
