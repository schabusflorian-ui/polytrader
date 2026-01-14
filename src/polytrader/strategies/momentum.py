"""Momentum-based trading strategy for prediction markets."""

from collections import deque
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from polytrader.core import OrderSide, Quote, Signal

from .base import Strategy, StrategyConfig


@dataclass
class MomentumConfig(StrategyConfig):
    """Configuration for momentum strategy."""

    name: str = "momentum"
    lookback_periods: int = 20  # Number of quotes to consider
    momentum_threshold: Decimal = Decimal("0.02")  # 2% price change
    volume_threshold: Decimal = Decimal("0")  # Minimum volume (0 = disabled)
    overbought_level: Decimal = Decimal("0.85")  # Don't buy above this
    oversold_level: Decimal = Decimal("0.15")  # Don't sell below this


class MomentumStrategy(Strategy):
    """Simple momentum strategy for prediction markets.

    Generates buy signals when price momentum is positive and
    sell signals when momentum is negative.
    """

    def __init__(self, config: MomentumConfig | None = None) -> None:
        """Initialize momentum strategy.

        Args:
            config: Strategy configuration.
        """
        super().__init__(config or MomentumConfig())
        self._config: MomentumConfig = self.config  # type: ignore
        self._price_history: dict[str, deque[Decimal]] = {}

    def _get_history(self, market_id: str) -> deque[Decimal]:
        """Get or create price history for a market."""
        if market_id not in self._price_history:
            self._price_history[market_id] = deque(
                maxlen=self._config.lookback_periods
            )
        return self._price_history[market_id]

    def update_quote(self, quote: Quote) -> None:
        """Update quote and price history."""
        super().update_quote(quote)

        if quote.mid_price is not None:
            history = self._get_history(quote.market_id)
            history.append(quote.mid_price)

    async def analyze(self, market_id: str) -> Signal | None:
        """Analyze market for momentum signals."""
        quote = self._quotes.get(market_id)
        if not quote:
            return None

        history = self._get_history(market_id)
        if len(history) < 2:
            return None

        current_price = quote.mid_price
        if current_price is None:
            return None

        # Calculate momentum
        oldest_price = history[0]
        if oldest_price == 0:
            return None

        momentum = (current_price - oldest_price) / oldest_price

        # Check overbought/oversold levels
        if current_price > self._config.overbought_level:
            # Don't generate buy signals when overbought
            if momentum > 0:
                return None
        elif current_price < self._config.oversold_level:
            # Don't generate sell signals when oversold
            if momentum < 0:
                return None

        # Generate signal based on momentum
        if abs(momentum) < self._config.momentum_threshold:
            return None

        # Check existing position
        position = self.get_position(market_id)
        if position and not position.is_flat:
            # Don't add to existing position
            if momentum > 0 and position.size > 0:
                return None
            if momentum < 0 and position.size < 0:
                return None

        # Calculate signal strength based on momentum magnitude
        strength = min(abs(momentum) / Decimal("0.1"), Decimal("1.0"))

        side = OrderSide.BUY if momentum > 0 else OrderSide.SELL
        reason = f"Momentum: {momentum:+.2%} over {len(history)} periods"

        return Signal(
            strategy_id=self.id,
            market_id=market_id,
            side=side,
            strength=strength,
            reason=reason,
            metadata={
                "momentum": float(momentum),
                "current_price": float(current_price),
                "oldest_price": float(oldest_price),
            },
        )

    def get_state(self) -> dict[str, Any]:
        """Get strategy state."""
        state = super().get_state()
        state["price_history_lengths"] = {
            k: len(v) for k, v in self._price_history.items()
        }
        return state


@dataclass
class MeanReversionConfig(StrategyConfig):
    """Configuration for mean reversion strategy."""

    name: str = "mean_reversion"
    lookback_periods: int = 50
    std_dev_threshold: Decimal = Decimal("2.0")  # Standard deviations from mean
    fair_value: Decimal = Decimal("0.5")  # Assumed fair value for prediction markets


class MeanReversionStrategy(Strategy):
    """Mean reversion strategy for prediction markets.

    Assumes prediction market prices revert to fair value (0.5)
    and generates signals when prices deviate significantly.
    """

    def __init__(self, config: MeanReversionConfig | None = None) -> None:
        """Initialize mean reversion strategy.

        Args:
            config: Strategy configuration.
        """
        super().__init__(config or MeanReversionConfig())
        self._config: MeanReversionConfig = self.config  # type: ignore
        self._price_history: dict[str, deque[Decimal]] = {}

    def _get_history(self, market_id: str) -> deque[Decimal]:
        """Get or create price history for a market."""
        if market_id not in self._price_history:
            self._price_history[market_id] = deque(
                maxlen=self._config.lookback_periods
            )
        return self._price_history[market_id]

    def update_quote(self, quote: Quote) -> None:
        """Update quote and price history."""
        super().update_quote(quote)

        if quote.mid_price is not None:
            history = self._get_history(quote.market_id)
            history.append(quote.mid_price)

    def _calculate_zscore(self, market_id: str) -> Decimal | None:
        """Calculate z-score of current price vs historical mean."""
        history = self._get_history(market_id)
        if len(history) < 10:  # Need minimum history
            return None

        quote = self._quotes.get(market_id)
        if not quote or quote.mid_price is None:
            return None

        # Calculate mean and std dev
        prices = list(history)
        mean = sum(prices) / len(prices)
        variance = sum((p - mean) ** 2 for p in prices) / len(prices)

        if variance == 0:
            return None

        std_dev = variance ** Decimal("0.5")
        if std_dev == 0:
            return None

        return (quote.mid_price - mean) / std_dev

    async def analyze(self, market_id: str) -> Signal | None:
        """Analyze market for mean reversion signals."""
        zscore = self._calculate_zscore(market_id)
        if zscore is None:
            return None

        quote = self._quotes.get(market_id)
        if not quote or quote.mid_price is None:
            return None

        threshold = self._config.std_dev_threshold

        # Generate signal if price deviates significantly from mean
        if abs(zscore) < threshold:
            return None

        # Check existing position
        position = self.get_position(market_id)

        # Buy when price is significantly below mean (negative z-score)
        # Sell when price is significantly above mean (positive z-score)
        if zscore < -threshold:
            if position and position.size > 0:
                return None  # Already long
            side = OrderSide.BUY
            reason = f"Price below mean by {abs(zscore):.1f} std devs"
        else:  # zscore > threshold
            if position and position.size < 0:
                return None  # Already short
            side = OrderSide.SELL
            reason = f"Price above mean by {zscore:.1f} std devs"

        # Signal strength proportional to z-score magnitude
        strength = min((abs(zscore) - threshold) / threshold, Decimal("1.0"))

        return Signal(
            strategy_id=self.id,
            market_id=market_id,
            side=side,
            strength=strength,
            reason=reason,
            metadata={
                "zscore": float(zscore),
                "current_price": float(quote.mid_price),
            },
        )
