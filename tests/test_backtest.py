"""Tests for backtesting engine."""

from decimal import Decimal
from datetime import datetime, timedelta, UTC

import pytest

from polytrader.core import (
    Market,
    MarketStatus,
    Quote,
)
from polytrader.backtest import BacktestConfig, BacktestEngine
from polytrader.strategies import MomentumConfig, MomentumStrategy


@pytest.fixture
def backtest_engine() -> BacktestEngine:
    """Create a backtest engine for testing."""
    config = BacktestConfig(
        initial_balance=Decimal("10000"),
        fee_rate=Decimal("0.001"),
        slippage=Decimal("0.001"),
    )
    return BacktestEngine(config)


@pytest.fixture
def sample_market() -> Market:
    """Create a sample market."""
    return Market(
        id="test-market",
        exchange="backtest",
        question="Test market?",
        status=MarketStatus.OPEN,
    )


class TestBacktestEngine:
    """Tests for BacktestEngine."""

    @pytest.mark.asyncio
    async def test_empty_backtest(self, backtest_engine: BacktestEngine) -> None:
        """Test backtest with no data."""
        result = await backtest_engine.run()

        assert result.total_trades == 0
        assert result.initial_balance == Decimal("10000")
        assert result.final_balance == Decimal("10000")

    @pytest.mark.asyncio
    async def test_backtest_with_data(
        self, backtest_engine: BacktestEngine, sample_market: Market
    ) -> None:
        """Test backtest with sample data."""
        backtest_engine.add_market(sample_market)

        # Add momentum strategy
        config = MomentumConfig(
            lookback_periods=5,
            momentum_threshold=Decimal("0.02"),
            min_signal_strength=Decimal("0.3"),
        )
        strategy = MomentumStrategy(config)
        backtest_engine.add_strategy(strategy)

        # Generate sample quotes (trending up then down)
        base_time = datetime.now(UTC) - timedelta(days=1)
        prices = (
            [Decimal("0.50") + Decimal(str(i * 0.02)) for i in range(10)]
            + [Decimal("0.70") - Decimal(str(i * 0.02)) for i in range(10)]
        )

        for i, price in enumerate(prices):
            quote = Quote(
                market_id="test-market",
                timestamp=base_time + timedelta(hours=i),
                bid=price - Decimal("0.01"),
                ask=price + Decimal("0.01"),
                last=price,
            )
            backtest_engine.add_quote(quote)

        result = await backtest_engine.run()

        assert result.start_time < result.end_time
        assert len(result.equity_curve) > 0
        # May or may not have trades depending on strategy signals

    @pytest.mark.asyncio
    async def test_backtest_result_metrics(
        self, backtest_engine: BacktestEngine, sample_market: Market
    ) -> None:
        """Test backtest result metrics calculation."""
        backtest_engine.add_market(sample_market)

        # Simple strategy
        strategy = MomentumStrategy(MomentumConfig(
            lookback_periods=3,
            momentum_threshold=Decimal("0.01"),
        ))
        backtest_engine.add_strategy(strategy)

        # Generate uptrend data
        base_time = datetime.now(UTC) - timedelta(hours=10)
        for i in range(10):
            price = Decimal("0.50") + Decimal(str(i * 0.03))
            quote = Quote(
                market_id="test-market",
                timestamp=base_time + timedelta(hours=i),
                bid=price - Decimal("0.01"),
                ask=price + Decimal("0.01"),
            )
            backtest_engine.add_quote(quote)

        result = await backtest_engine.run()

        # Check result structure
        result_dict = result.to_dict()
        assert "start_time" in result_dict
        assert "end_time" in result_dict
        assert "initial_balance" in result_dict
        assert "final_balance" in result_dict
        assert "total_return_pct" in result_dict
        assert "max_drawdown" in result_dict

    @pytest.mark.asyncio
    async def test_load_quotes(
        self, backtest_engine: BacktestEngine, sample_market: Market
    ) -> None:
        """Test loading quotes in bulk."""
        backtest_engine.add_market(sample_market)

        base_time = datetime.now(UTC) - timedelta(hours=5)
        quotes = [
            Quote(
                market_id="test-market",
                timestamp=base_time + timedelta(hours=i),
                bid=Decimal("0.50"),
                ask=Decimal("0.52"),
            )
            for i in range(5)
        ]

        backtest_engine.load_quotes("test-market", quotes)
        assert len(backtest_engine._quotes_history["test-market"]) == 5
