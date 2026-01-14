"""Tests for trading strategies."""

from decimal import Decimal
from datetime import datetime, timedelta, UTC

import pytest

from polytrader.core import (
    Market,
    MarketStatus,
    OrderSide,
    Quote,
)
from polytrader.strategies import (
    MomentumConfig,
    MomentumStrategy,
    MeanReversionConfig,
    MeanReversionStrategy,
)


@pytest.fixture
def sample_market() -> Market:
    """Create a sample market."""
    return Market(
        id="test-market",
        exchange="test",
        question="Test market?",
        status=MarketStatus.OPEN,
    )


class TestMomentumStrategy:
    """Tests for MomentumStrategy."""

    def test_create_strategy(self) -> None:
        """Test creating momentum strategy."""
        strategy = MomentumStrategy()
        assert strategy.name == "momentum"
        assert strategy.is_enabled

    def test_set_markets(self, sample_market: Market) -> None:
        """Test setting markets."""
        strategy = MomentumStrategy()
        strategy.set_markets([sample_market])

        assert "test-market" in strategy._markets

    @pytest.mark.asyncio
    async def test_no_signal_without_history(self, sample_market: Market) -> None:
        """Test no signal generated without price history."""
        strategy = MomentumStrategy()
        strategy.set_markets([sample_market])

        quote = Quote(
            market_id="test-market",
            bid=Decimal("0.50"),
            ask=Decimal("0.52"),
        )

        signal = await strategy.on_quote(quote)
        assert signal is None  # Not enough history

    @pytest.mark.asyncio
    async def test_buy_signal_on_upward_momentum(self, sample_market: Market) -> None:
        """Test buy signal on upward momentum."""
        config = MomentumConfig(
            lookback_periods=5,
            momentum_threshold=Decimal("0.01"),
            min_signal_strength=Decimal("0.1"),
        )
        strategy = MomentumStrategy(config)
        strategy.set_markets([sample_market])

        # Simulate upward price movement
        base_time = datetime.now(UTC)
        prices = [Decimal("0.50"), Decimal("0.52"), Decimal("0.54"), Decimal("0.56"), Decimal("0.58")]

        signal = None
        for i, price in enumerate(prices):
            quote = Quote(
                market_id="test-market",
                timestamp=base_time + timedelta(minutes=i),
                bid=price - Decimal("0.01"),
                ask=price + Decimal("0.01"),
            )
            signal = await strategy.on_quote(quote)

        # Should generate buy signal due to positive momentum
        assert signal is not None
        assert signal.side == OrderSide.BUY

    @pytest.mark.asyncio
    async def test_sell_signal_on_downward_momentum(self, sample_market: Market) -> None:
        """Test sell signal on downward momentum."""
        config = MomentumConfig(
            lookback_periods=5,
            momentum_threshold=Decimal("0.01"),
            min_signal_strength=Decimal("0.1"),
        )
        strategy = MomentumStrategy(config)
        strategy.set_markets([sample_market])

        # Simulate downward price movement
        base_time = datetime.now(UTC)
        prices = [Decimal("0.60"), Decimal("0.58"), Decimal("0.56"), Decimal("0.54"), Decimal("0.52")]

        signal = None
        for i, price in enumerate(prices):
            quote = Quote(
                market_id="test-market",
                timestamp=base_time + timedelta(minutes=i),
                bid=price - Decimal("0.01"),
                ask=price + Decimal("0.01"),
            )
            signal = await strategy.on_quote(quote)

        # Should generate sell signal due to negative momentum
        assert signal is not None
        assert signal.side == OrderSide.SELL

    def test_disable_enable(self) -> None:
        """Test enabling and disabling strategy."""
        strategy = MomentumStrategy()
        assert strategy.is_enabled

        strategy.disable()
        assert not strategy.is_enabled

        strategy.enable()
        assert strategy.is_enabled


class TestMeanReversionStrategy:
    """Tests for MeanReversionStrategy."""

    def test_create_strategy(self) -> None:
        """Test creating mean reversion strategy."""
        strategy = MeanReversionStrategy()
        assert strategy.name == "mean_reversion"

    @pytest.mark.asyncio
    async def test_no_signal_near_mean(self, sample_market: Market) -> None:
        """Test no signal when price is near mean."""
        config = MeanReversionConfig(
            lookback_periods=10,
            std_dev_threshold=Decimal("2.0"),
        )
        strategy = MeanReversionStrategy(config)
        strategy.set_markets([sample_market])

        # Simulate stable price around 0.50
        for i in range(15):
            quote = Quote(
                market_id="test-market",
                bid=Decimal("0.49"),
                ask=Decimal("0.51"),
            )
            signal = await strategy.on_quote(quote)

        # Price is stable, no signal expected
        assert signal is None

    def test_get_state(self, sample_market: Market) -> None:
        """Test getting strategy state."""
        strategy = MeanReversionStrategy()
        strategy.set_markets([sample_market])

        state = strategy.get_state()
        assert "id" in state
        assert "name" in state
        assert state["name"] == "mean_reversion"
