"""Base strategy framework for PolyTrader."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import structlog

from polytrader.core import (
    Market,
    OrderSide,
    Position,
    Quote,
    Signal,
)


log = structlog.get_logger()


@dataclass
class StrategyConfig:
    """Base configuration for strategies."""

    name: str = "base"
    enabled: bool = True
    markets: list[str] = field(default_factory=list)  # Empty = all markets
    max_positions: int = 5
    position_size_pct: Decimal = Decimal("0.1")  # 10% of portfolio per position
    min_signal_strength: Decimal = Decimal("0.5")  # Minimum strength to generate signal
    parameters: dict[str, Any] = field(default_factory=dict)


class Strategy(ABC):
    """Abstract base class for trading strategies.

    Strategies analyze market data and generate trading signals.
    They do not execute trades directly - that's handled by the orchestrator.
    """

    def __init__(self, config: StrategyConfig | None = None) -> None:
        """Initialize strategy with configuration.

        Args:
            config: Strategy configuration. Uses defaults if not provided.
        """
        self.config = config or StrategyConfig()
        self._id = f"{self.config.name}_{id(self)}"
        self._markets: dict[str, Market] = {}
        self._quotes: dict[str, Quote] = {}
        self._positions: dict[str, Position] = {}
        self._enabled = self.config.enabled

    @property
    def id(self) -> str:
        """Return strategy identifier."""
        return self._id

    @property
    def name(self) -> str:
        """Return strategy name."""
        return self.config.name

    @property
    def is_enabled(self) -> bool:
        """Return True if strategy is enabled."""
        return self._enabled

    def enable(self) -> None:
        """Enable the strategy."""
        self._enabled = True
        log.info("Strategy enabled", strategy=self.name)

    def disable(self) -> None:
        """Disable the strategy."""
        self._enabled = False
        log.info("Strategy disabled", strategy=self.name)

    def set_markets(self, markets: list[Market]) -> None:
        """Set available markets.

        Args:
            markets: List of available markets.
        """
        if self.config.markets:
            # Filter to configured markets
            self._markets = {
                m.id: m for m in markets if m.id in self.config.markets
            }
        else:
            self._markets = {m.id: m for m in markets}

    def update_quote(self, quote: Quote) -> None:
        """Update market quote.

        Args:
            quote: New quote data.
        """
        self._quotes[quote.market_id] = quote

    def update_position(self, position: Position) -> None:
        """Update position information.

        Args:
            position: Updated position.
        """
        if position.is_flat:
            self._positions.pop(position.market_id, None)
        else:
            self._positions[position.market_id] = position

    def get_position(self, market_id: str) -> Position | None:
        """Get current position for a market.

        Args:
            market_id: Market identifier.

        Returns:
            Position if exists, None otherwise.
        """
        return self._positions.get(market_id)

    @abstractmethod
    async def analyze(self, market_id: str) -> Signal | None:
        """Analyze a market and generate a signal.

        Args:
            market_id: Market to analyze.

        Returns:
            Trading signal if conditions are met, None otherwise.
        """
        ...

    async def on_quote(self, quote: Quote) -> Signal | None:
        """Handle quote update and potentially generate signal.

        Args:
            quote: New quote data.

        Returns:
            Trading signal if conditions are met, None otherwise.
        """
        if not self._enabled:
            return None

        if quote.market_id not in self._markets:
            return None

        self.update_quote(quote)
        signal = await self.analyze(quote.market_id)

        if signal and signal.strength >= self.config.min_signal_strength:
            log.info(
                "Signal generated",
                strategy=self.name,
                market=quote.market_id,
                side=signal.side.value,
                strength=float(signal.strength),
            )
            return signal

        return None

    async def run(self, quotes: AsyncIterator[Quote]) -> AsyncIterator[Signal]:
        """Run strategy on quote stream.

        Args:
            quotes: Async iterator of quotes.

        Yields:
            Trading signals when conditions are met.
        """
        async for quote in quotes:
            signal = await self.on_quote(quote)
            if signal:
                yield signal

    def get_state(self) -> dict[str, Any]:
        """Get strategy state for persistence/debugging.

        Returns:
            Dictionary with strategy state.
        """
        return {
            "id": self._id,
            "name": self.name,
            "enabled": self._enabled,
            "markets": list(self._markets.keys()),
            "positions": len(self._positions),
        }


class CompositeStrategy(Strategy):
    """Strategy that combines multiple sub-strategies.

    Useful for creating ensemble strategies that aggregate signals
    from multiple sources.
    """

    def __init__(
        self,
        strategies: list[Strategy],
        config: StrategyConfig | None = None,
        aggregation: str = "majority",  # majority, unanimous, any
    ) -> None:
        """Initialize composite strategy.

        Args:
            strategies: List of sub-strategies.
            config: Strategy configuration.
            aggregation: How to aggregate signals (majority, unanimous, any).
        """
        super().__init__(config)
        self._strategies = strategies
        self._aggregation = aggregation

    def set_markets(self, markets: list[Market]) -> None:
        """Set markets for all sub-strategies."""
        super().set_markets(markets)
        for strategy in self._strategies:
            strategy.set_markets(markets)

    def update_quote(self, quote: Quote) -> None:
        """Update quote for all sub-strategies."""
        super().update_quote(quote)
        for strategy in self._strategies:
            strategy.update_quote(quote)

    def update_position(self, position: Position) -> None:
        """Update position for all sub-strategies."""
        super().update_position(position)
        for strategy in self._strategies:
            strategy.update_position(position)

    async def analyze(self, market_id: str) -> Signal | None:
        """Analyze market using all sub-strategies and aggregate signals."""
        signals: list[Signal] = []

        for strategy in self._strategies:
            if not strategy.is_enabled:
                continue
            signal = await strategy.analyze(market_id)
            if signal:
                signals.append(signal)

        if not signals:
            return None

        return self._aggregate_signals(signals, market_id)

    def _aggregate_signals(
        self, signals: list[Signal], market_id: str
    ) -> Signal | None:
        """Aggregate multiple signals into one.

        Args:
            signals: List of signals from sub-strategies.
            market_id: Market identifier.

        Returns:
            Aggregated signal or None.
        """
        if not signals:
            return None

        buy_signals = [s for s in signals if s.side == OrderSide.BUY]
        sell_signals = [s for s in signals if s.side == OrderSide.SELL]

        if self._aggregation == "unanimous":
            # All strategies must agree
            if len(buy_signals) == len(signals):
                side = OrderSide.BUY
                relevant_signals = buy_signals
            elif len(sell_signals) == len(signals):
                side = OrderSide.SELL
                relevant_signals = sell_signals
            else:
                return None
        elif self._aggregation == "majority":
            # Majority wins
            if len(buy_signals) > len(sell_signals):
                side = OrderSide.BUY
                relevant_signals = buy_signals
            elif len(sell_signals) > len(buy_signals):
                side = OrderSide.SELL
                relevant_signals = sell_signals
            else:
                return None  # Tie
        else:  # any
            # Any signal triggers
            if buy_signals:
                side = OrderSide.BUY
                relevant_signals = buy_signals
            elif sell_signals:
                side = OrderSide.SELL
                relevant_signals = sell_signals
            else:
                return None

        # Aggregate strength as average
        avg_strength = sum(s.strength for s in relevant_signals) / len(relevant_signals)

        # Combine reasons
        reasons = [s.reason for s in relevant_signals if s.reason]
        combined_reason = "; ".join(reasons) if reasons else ""

        return Signal(
            strategy_id=self._id,
            market_id=market_id,
            side=side,
            strength=avg_strength,
            reason=combined_reason,
        )
