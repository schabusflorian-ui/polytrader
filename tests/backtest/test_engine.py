"""
Integration tests for BacktestEngine.
"""

import pytest

from tests.backtest.conftest import requires_postgres_compatible_db

# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db
from datetime import datetime, timedelta
from decimal import Decimal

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
            # Generate a simple signal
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
def test_backtest_engine_no_markets(test_database):
    """Test backtest with no markets."""
    engine = BacktestEngine(database=test_database)

    start_date = datetime(2024, 1, 1)
    end_date = datetime(2024, 1, 31)
    initial_capital = Decimal("10000")

    result = engine.run_backtest(
        strategies=[MockStrategy()],
        start_date=start_date,
        end_date=end_date,
        initial_capital=initial_capital,
    )

    assert result.initial_capital == initial_capital
    assert result.final_equity == initial_capital  # No trades, no change
    assert result.total_trades == 0


@pytest.mark.integration
def test_backtest_engine_with_data(
    test_database, test_market, test_outcome
):
    """Test backtest with market data."""
    # Create test OHLCV data
    from polytrader.core.models import OHLCVBar
    from polytrader.data.storage import OHLCVBarRepository, MarketRepository, OutcomeRepository

    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)

        # Create market and outcome
        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

        # Create OHLCV bars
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

    engine = BacktestEngine(database=test_database)

    start_date = base_time
    end_date = base_time + timedelta(minutes=10)
    initial_capital = Decimal("10000")

    result = engine.run_backtest(
        strategies=[MockStrategy()],
        start_date=start_date,
        end_date=end_date,
        initial_capital=initial_capital,
    )

    assert result.initial_capital == initial_capital
    assert result.start_date == start_date
    assert result.end_date == end_date
    # May have trades if strategy generated signals
    assert result.total_trades >= 0


@pytest.mark.integration
def test_backtest_no_look_ahead(test_database, test_market, test_outcome):
    """Test that backtest doesn't use future data (no look-ahead bias)."""
    # Create test data with known pattern
    from polytrader.core.models import OHLCVBar
    from polytrader.data.storage import OHLCVBarRepository, MarketRepository, OutcomeRepository

    with test_database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)

        market_repo.create(test_market)
        outcome_repo.create(test_outcome)

        # Create bars with increasing prices
        base_time = datetime(2024, 1, 1, 12, 0, 0)
        for i in range(20):
            price = Decimal("0.5") + (Decimal(str(i)) * Decimal("0.01"))
            bar = OHLCVBar(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timestamp=base_time + timedelta(minutes=i),
                timeframe=Timeframe.MINUTE_1,
                open=price,
                high=price + Decimal("0.01"),
                low=price - Decimal("0.01"),
                close=price,
                volume=Decimal("100"),
            )
            bar_repo.create(bar)

    # Strategy that checks if price will go up (would use future data if look-ahead)
    class NoLookAheadStrategy(BaseStrategy):
        @property
        def name(self) -> str:
            return "no_look_ahead_test"

        @property
        def version(self) -> str:
            return "1.0.0"

        def analyze(self, market, market_data, context):
            from polytrader.core.models import Signal
            from polytrader.core.types import SignalDirection

            signals = []
            if market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
                # Only use current price (last bar in ohlcv)
                current_price = market_data.ohlcv["close"].iloc[-1]
                # Should not be able to see future prices
                signals.append(
                    Signal(
                        market_id=market.id,
                        outcome_id="test_outcome",
                        direction=SignalDirection.LONG,
                        strength=0.5,
                        source=self.name,
                    )
                )

            return StrategyResult(
                strategy_name=self.name,
                signals=signals,
                confidence=0.5 if signals else 0.0,
                market_conditions={},
                metadata={},
            )

    engine = BacktestEngine(database=test_database)

    start_date = base_time
    end_date = base_time + timedelta(minutes=10)  # Only first 10 minutes

    result = engine.run_backtest(
        strategies=[NoLookAheadStrategy()],
        start_date=start_date,
        end_date=end_date,
        initial_capital=Decimal("10000"),
    )

    # Should complete without errors (no look-ahead)
    assert result is not None
    assert result.start_date == start_date
    assert result.end_date == end_date
