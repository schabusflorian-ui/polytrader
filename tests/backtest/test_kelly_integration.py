"""
Tests for Kelly criterion integration in backtesting.
"""

import pytest

from tests.backtest.conftest import requires_postgres_compatible_db

# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db
from datetime import datetime, timedelta
from decimal import Decimal

from polytrader.backtest import BacktestEngine, BacktestConfig
from polytrader.core.types import Timeframe
from polytrader.risk.polymarket.kelly.config import KellyConfig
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
def test_backtest_with_kelly_engine(test_database, test_market, test_outcome):
    """Test backtest with Kelly engine enabled."""
    from polytrader.core.models import OHLCVBar
    from polytrader.data.storage import OHLCVBarRepository, MarketRepository, OutcomeRepository
    from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager

    # Create test data
    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

        base_time = datetime(2024, 1, 1, 12, 0, 0)
        for i in range(10):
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

    # Create config with Kelly engine
    kelly_config = KellyConfig(
        base_fraction=0.5,
        max_bet_fraction=0.07,
        max_total_exposure=0.20,
    )
    
    backtest_config = BacktestConfig(
        kelly_config=kelly_config,
    )

    engine = BacktestEngine(database=test_database, config=backtest_config)

    result = engine.run_backtest(
        strategies=[MockStrategy()],
        start_date=base_time,
        end_date=base_time + timedelta(minutes=10),
        initial_capital=Decimal("10000"),
    )

    assert result is not None
    assert result.initial_capital == Decimal("10000")
    # Kelly metrics should be present (may be empty if no trades)
    assert hasattr(result, 'kelly_fractions')
    assert hasattr(result, 'avg_kelly_fraction')
    assert hasattr(result, 'kelly_utilization')


@pytest.mark.integration
def test_backtest_without_kelly_engine(test_database, test_market, test_outcome):
    """Test backtest without Kelly engine (should still work)."""
    from polytrader.core.models import OHLCVBar
    from polytrader.data.storage import OHLCVBarRepository, MarketRepository, OutcomeRepository

    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

        base_time = datetime(2024, 1, 1, 12, 0, 0)
        for i in range(10):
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

    # No Kelly config
    engine = BacktestEngine(database=test_database)

    result = engine.run_backtest(
        strategies=[MockStrategy()],
        start_date=base_time,
        end_date=base_time + timedelta(minutes=10),
        initial_capital=Decimal("10000"),
    )

    assert result is not None
    # Should still have Kelly metrics (but empty/default)
    assert hasattr(result, 'kelly_fractions')
    assert result.avg_kelly_fraction == Decimal("0")
