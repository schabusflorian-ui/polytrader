"""Orchestrator - main trading loop for PolyTrader."""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, UTC
from decimal import Decimal
from typing import Any

import structlog

from polytrader.core import (
    Balance,
    Order,
    OrderType,
    Position,
    Quote,
    Signal,
    RiskLimitError,
)
from polytrader.data import SQLiteRepository
from polytrader.exchanges import Exchange
from polytrader.risk import RiskLimits, RiskManager
from polytrader.strategies import Strategy


log = structlog.get_logger()


@dataclass
class OrchestratorConfig:
    """Configuration for the orchestrator."""

    # Trading settings
    enabled: bool = True
    poll_interval: float = 1.0  # Seconds between market data polls
    max_signals_per_minute: int = 60

    # Risk settings
    risk_limits: RiskLimits = field(default_factory=RiskLimits)

    # Data persistence
    db_path: str = "polytrader.db"
    persist_quotes: bool = True
    persist_trades: bool = True

    # Market filters
    market_ids: list[str] = field(default_factory=list)  # Empty = all markets


class Orchestrator:
    """Main orchestrator for the trading system.

    Coordinates between:
    - Exchange (market data and order execution)
    - Strategies (signal generation)
    - Risk Manager (order validation)
    - Data Layer (persistence)
    """

    def __init__(
        self,
        exchange: Exchange,
        strategies: list[Strategy],
        config: OrchestratorConfig | None = None,
    ) -> None:
        """Initialize orchestrator.

        Args:
            exchange: Exchange adapter for market data and execution.
            strategies: List of trading strategies.
            config: Orchestrator configuration.
        """
        self.exchange = exchange
        self.strategies = strategies
        self.config = config or OrchestratorConfig()

        self._risk_manager = RiskManager(self.config.risk_limits)
        self._repository: SQLiteRepository | None = None
        self._running = False
        self._tasks: list[asyncio.Task[Any]] = []
        self._signal_count = 0
        self._last_signal_reset = datetime.now(UTC)

    @property
    def is_running(self) -> bool:
        """Return True if orchestrator is running."""
        return self._running

    async def start(self) -> None:
        """Start the orchestrator."""
        if self._running:
            log.warning("Orchestrator already running")
            return

        log.info("Starting orchestrator")

        # Connect to exchange
        if not self.exchange.is_connected:
            await self.exchange.connect()

        # Initialize data layer
        self._repository = SQLiteRepository(self.config.db_path)
        await self._repository.connect()
        await self._repository.initialize()

        # Initialize risk manager
        balance = await self.exchange.get_balance()
        positions = await self.exchange.get_positions()
        self._risk_manager.initialize(balance, positions)

        # Initialize strategies
        markets = await self.exchange.get_markets()
        if self.config.market_ids:
            markets = [m for m in markets if m.id in self.config.market_ids]

        for strategy in self.strategies:
            strategy.set_markets(markets)

        # Sync positions to strategies
        for position in positions:
            for strategy in self.strategies:
                strategy.update_position(position)

        self._running = True
        log.info(
            "Orchestrator started",
            exchange=self.exchange.name,
            strategies=len(self.strategies),
            markets=len(markets),
        )

    async def stop(self) -> None:
        """Stop the orchestrator."""
        if not self._running:
            return

        log.info("Stopping orchestrator")
        self._running = False

        # Cancel running tasks
        for task in self._tasks:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        self._tasks.clear()

        # Disconnect
        if self._repository:
            await self._repository.disconnect()
            self._repository = None

        await self.exchange.disconnect()
        log.info("Orchestrator stopped")

    async def run(self) -> None:
        """Run the main trading loop."""
        await self.start()

        try:
            while self._running:
                await self._trading_cycle()
                await asyncio.sleep(self.config.poll_interval)
        except asyncio.CancelledError:
            log.info("Trading loop cancelled")
        finally:
            await self.stop()

    async def run_once(self) -> None:
        """Run a single trading cycle (useful for testing)."""
        if not self._running:
            await self.start()

        await self._trading_cycle()

    async def _trading_cycle(self) -> None:
        """Execute a single trading cycle."""
        if not self.config.enabled:
            return

        # Get current market data
        markets = await self.exchange.get_markets()
        if self.config.market_ids:
            markets = [m for m in markets if m.id in self.config.market_ids]

        # Process each market
        for market in markets:
            try:
                quote = await self.exchange.get_quote(market.id)
                await self._process_quote(quote)
            except Exception as e:
                log.warning("Failed to process market", market=market.id, error=str(e))

        # Reset signal counter periodically
        now = datetime.now(UTC)
        if (now - self._last_signal_reset).total_seconds() >= 60:
            self._signal_count = 0
            self._last_signal_reset = now

    async def _process_quote(self, quote: Quote) -> None:
        """Process a quote update."""
        # Update risk manager with quote
        self._risk_manager.update_quote(quote)

        # Persist quote if enabled
        if self.config.persist_quotes and self._repository:
            await self._repository.save_quote(quote)

        # Get signals from strategies
        for strategy in self.strategies:
            if not strategy.is_enabled:
                continue

            try:
                signal = await strategy.on_quote(quote)
                if signal:
                    await self._process_signal(signal, quote)
            except Exception as e:
                log.error(
                    "Strategy error",
                    strategy=strategy.name,
                    error=str(e),
                )

    async def _process_signal(self, signal: Signal, quote: Quote) -> None:
        """Process a trading signal."""
        # Check rate limit
        if self._signal_count >= self.config.max_signals_per_minute:
            log.warning("Signal rate limit reached", signal=signal.id)
            return

        self._signal_count += 1

        log.info(
            "Processing signal",
            strategy=signal.strategy_id,
            market=signal.market_id,
            side=signal.side.value,
            strength=float(signal.strength),
        )

        # Get current state
        balance = await self.exchange.get_balance()
        position = await self.exchange.get_position(signal.market_id)

        # Calculate order size
        price = quote.mid_price or Decimal("0.5")
        if signal.target_size:
            size = signal.target_size
        else:
            size = self._risk_manager.calculate_position_size(
                signal.market_id,
                signal.strength,
                price,
                balance,
            )

        if size <= 0:
            log.debug("Calculated size is zero", signal=signal.id)
            return

        # Create order
        order = Order(
            market_id=signal.market_id,
            exchange=self.exchange.name,
            side=signal.side,
            order_type=OrderType.MARKET,
            size=size,
            price=signal.limit_price,
        )

        # Validate with risk manager
        try:
            self._risk_manager.validate_order(order, balance, position)
        except RiskLimitError as e:
            log.warning(
                "Order rejected by risk manager",
                signal=signal.id,
                reason=str(e),
            )
            return

        # Execute order
        try:
            executed_order = await self.exchange.place_order(
                market_id=signal.market_id,
                side=signal.side,
                size=size,
                price=signal.limit_price,
            )

            log.info(
                "Order executed",
                order_id=str(executed_order.id),
                market=signal.market_id,
                side=signal.side.value,
                size=float(size),
                status=executed_order.status.value,
            )

            # Update state after execution
            new_position = await self.exchange.get_position(signal.market_id)
            new_balance = await self.exchange.get_balance()

            # Update risk manager
            self._risk_manager.update_position(new_position)
            self._risk_manager.update_balance(new_balance)

            # Update strategies
            for strategy in self.strategies:
                strategy.update_position(new_position)

            # Persist order and trades
            if self._repository:
                await self._repository.save_order(executed_order)
                await self._repository.save_position(new_position)

                if self.config.persist_trades:
                    trades = await self.exchange.get_trades(signal.market_id, limit=1)
                    for trade in trades:
                        await self._repository.save_trade(trade)

        except Exception as e:
            log.error(
                "Order execution failed",
                signal=signal.id,
                error=str(e),
            )

    def get_status(self) -> dict[str, Any]:
        """Get orchestrator status."""
        return {
            "running": self._running,
            "enabled": self.config.enabled,
            "exchange": self.exchange.name,
            "exchange_connected": self.exchange.is_connected,
            "strategies": [
                {"name": s.name, "enabled": s.is_enabled}
                for s in self.strategies
            ],
            "risk": self._risk_manager.get_risk_report(),
            "signals_this_minute": self._signal_count,
        }

    def enable_trading(self) -> None:
        """Enable trading."""
        self.config.enabled = True
        log.info("Trading enabled")

    def disable_trading(self) -> None:
        """Disable trading (will continue collecting data)."""
        self.config.enabled = False
        log.info("Trading disabled")
