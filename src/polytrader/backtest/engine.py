"""Backtesting engine for PolyTrader."""

from dataclasses import dataclass, field
from datetime import datetime, UTC
from decimal import Decimal
from typing import Any

import structlog

from polytrader.core import (
    Balance,
    Market,
    MarketStatus,
    Order,
    OrderSide,
    OrderType,
    Position,
    Quote,
    Signal,
    Trade,
)
from polytrader.exchanges import PaperExchange
from polytrader.risk import RiskLimits, RiskManager
from polytrader.strategies import Strategy


log = structlog.get_logger()


@dataclass
class BacktestConfig:
    """Configuration for backtesting."""

    initial_balance: Decimal = Decimal("10000")
    fee_rate: Decimal = Decimal("0.001")
    slippage: Decimal = Decimal("0.001")
    risk_limits: RiskLimits = field(default_factory=RiskLimits)


@dataclass
class BacktestResult:
    """Results from a backtest run."""

    start_time: datetime
    end_time: datetime
    initial_balance: Decimal
    final_balance: Decimal
    total_trades: int
    winning_trades: int
    losing_trades: int
    total_pnl: Decimal
    max_drawdown: Decimal
    sharpe_ratio: Decimal | None
    trades: list[Trade]
    equity_curve: list[tuple[datetime, Decimal]]
    signals: list[Signal]

    @property
    def return_pct(self) -> Decimal:
        """Calculate total return percentage."""
        if self.initial_balance == 0:
            return Decimal("0")
        return (self.final_balance - self.initial_balance) / self.initial_balance

    @property
    def win_rate(self) -> Decimal:
        """Calculate win rate."""
        if self.total_trades == 0:
            return Decimal("0")
        return Decimal(str(self.winning_trades)) / Decimal(str(self.total_trades))

    @property
    def profit_factor(self) -> Decimal | None:
        """Calculate profit factor (gross profit / gross loss)."""
        gross_profit = sum(t.value for t in self.trades if self._is_winning_trade(t))
        gross_loss = abs(sum(t.value for t in self.trades if not self._is_winning_trade(t)))
        if gross_loss == 0:
            return None
        return gross_profit / gross_loss

    def _is_winning_trade(self, trade: Trade) -> bool:
        """Determine if a trade was profitable (simplified)."""
        # This is a simplified check - real implementation would track entry/exit pairs
        return trade.side == OrderSide.SELL

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat(),
            "initial_balance": float(self.initial_balance),
            "final_balance": float(self.final_balance),
            "total_return_pct": float(self.return_pct),
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "win_rate": float(self.win_rate),
            "total_pnl": float(self.total_pnl),
            "max_drawdown": float(self.max_drawdown),
            "sharpe_ratio": float(self.sharpe_ratio) if self.sharpe_ratio else None,
            "profit_factor": float(self.profit_factor) if self.profit_factor else None,
        }


class BacktestEngine:
    """Engine for running backtests on historical data.

    Uses the paper trading exchange to simulate order execution
    with realistic fills, slippage, and fees.
    """

    def __init__(self, config: BacktestConfig | None = None) -> None:
        """Initialize backtest engine.

        Args:
            config: Backtest configuration.
        """
        self.config = config or BacktestConfig()
        self._exchange: PaperExchange | None = None
        self._risk_manager: RiskManager | None = None
        self._strategies: list[Strategy] = []
        self._markets: dict[str, Market] = {}
        self._quotes_history: dict[str, list[Quote]] = {}
        self._equity_curve: list[tuple[datetime, Decimal]] = []
        self._trades: list[Trade] = []
        self._signals: list[Signal] = []
        self._high_water_mark = Decimal("0")
        self._max_drawdown = Decimal("0")

    def add_strategy(self, strategy: Strategy) -> None:
        """Add a strategy to the backtest.

        Args:
            strategy: Strategy to add.
        """
        self._strategies.append(strategy)

    def add_market(self, market: Market) -> None:
        """Add a market to the backtest.

        Args:
            market: Market to add.
        """
        self._markets[market.id] = market
        self._quotes_history[market.id] = []

    def add_quote(self, quote: Quote) -> None:
        """Add a historical quote to the backtest data.

        Args:
            quote: Historical quote.
        """
        if quote.market_id not in self._quotes_history:
            self._quotes_history[quote.market_id] = []
        self._quotes_history[quote.market_id].append(quote)

    def load_quotes(self, market_id: str, quotes: list[Quote]) -> None:
        """Load historical quotes for a market.

        Args:
            market_id: Market identifier.
            quotes: List of historical quotes (should be sorted by time).
        """
        self._quotes_history[market_id] = sorted(quotes, key=lambda q: q.timestamp)

    async def run(self) -> BacktestResult:
        """Run the backtest.

        Returns:
            BacktestResult with performance metrics.
        """
        # Initialize exchange
        self._exchange = PaperExchange(
            initial_balance=self.config.initial_balance,
            fee_rate=self.config.fee_rate,
            slippage=self.config.slippage,
        )
        await self._exchange.connect()

        # Add markets to exchange
        for market in self._markets.values():
            self._exchange.add_market(market)

        # Initialize risk manager
        self._risk_manager = RiskManager(self.config.risk_limits)
        balance = await self._exchange.get_balance()
        self._risk_manager.initialize(balance, [])

        # Initialize strategies
        for strategy in self._strategies:
            strategy.set_markets(list(self._markets.values()))

        # Collect all quotes and sort by timestamp
        all_quotes: list[Quote] = []
        for quotes in self._quotes_history.values():
            all_quotes.extend(quotes)
        all_quotes.sort(key=lambda q: q.timestamp)

        if not all_quotes:
            return self._create_empty_result()

        start_time = all_quotes[0].timestamp
        end_time = all_quotes[-1].timestamp

        # Initialize tracking
        self._equity_curve = [(start_time, self.config.initial_balance)]
        self._high_water_mark = self.config.initial_balance
        self._max_drawdown = Decimal("0")
        self._trades = []
        self._signals = []

        log.info(
            "Starting backtest",
            start=start_time.isoformat(),
            end=end_time.isoformat(),
            quotes=len(all_quotes),
            strategies=len(self._strategies),
        )

        # Process quotes
        for quote in all_quotes:
            await self._process_quote(quote)

        # Calculate final metrics
        final_balance = (await self._exchange.get_balance()).total

        # Count winning/losing trades
        positions = await self._exchange.get_positions()
        winning = 0
        losing = 0
        for pos in positions:
            if pos.realized_pnl > 0:
                winning += 1
            elif pos.realized_pnl < 0:
                losing += 1

        total_pnl = final_balance - self.config.initial_balance

        # Calculate Sharpe ratio (simplified - using equity curve)
        sharpe = self._calculate_sharpe()

        log.info(
            "Backtest completed",
            final_balance=float(final_balance),
            total_trades=len(self._trades),
            return_pct=float((final_balance - self.config.initial_balance) / self.config.initial_balance),
            max_drawdown=float(self._max_drawdown),
        )

        return BacktestResult(
            start_time=start_time,
            end_time=end_time,
            initial_balance=self.config.initial_balance,
            final_balance=final_balance,
            total_trades=len(self._trades),
            winning_trades=winning,
            losing_trades=losing,
            total_pnl=total_pnl,
            max_drawdown=self._max_drawdown,
            sharpe_ratio=sharpe,
            trades=self._trades,
            equity_curve=self._equity_curve,
            signals=self._signals,
        )

    async def _process_quote(self, quote: Quote) -> None:
        """Process a single quote in the backtest."""
        if not self._exchange or not self._risk_manager:
            return

        # Update exchange quote
        self._exchange.set_quote(quote.market_id, quote)
        self._risk_manager.update_quote(quote)

        # Get signals from strategies
        for strategy in self._strategies:
            signal = await strategy.on_quote(quote)
            if signal:
                self._signals.append(signal)
                await self._execute_signal(signal, quote)

        # Update equity curve
        balance = await self._exchange.get_balance()
        self._equity_curve.append((quote.timestamp, balance.total))

        # Track drawdown
        if balance.total > self._high_water_mark:
            self._high_water_mark = balance.total
        else:
            drawdown = (self._high_water_mark - balance.total) / self._high_water_mark
            if drawdown > self._max_drawdown:
                self._max_drawdown = drawdown

        self._risk_manager.update_balance(balance)

    async def _execute_signal(self, signal: Signal, quote: Quote) -> None:
        """Execute a trading signal."""
        if not self._exchange or not self._risk_manager:
            return

        # Get current position
        position = await self._exchange.get_position(signal.market_id)
        balance = await self._exchange.get_balance()

        # Calculate order size
        if signal.target_size:
            size = signal.target_size
        else:
            price = quote.mid_price or Decimal("0.5")
            size = self._risk_manager.calculate_position_size(
                signal.market_id,
                signal.strength,
                price,
                balance,
            )

        if size <= 0:
            return

        # Create order
        order = Order(
            market_id=signal.market_id,
            exchange=self._exchange.name,
            side=signal.side,
            order_type=OrderType.MARKET,
            size=size,
            price=signal.limit_price,
        )

        # Validate against risk limits
        try:
            self._risk_manager.validate_order(order, balance, position)
        except Exception as e:
            log.debug("Order rejected by risk manager", error=str(e))
            return

        # Execute order
        try:
            executed_order = await self._exchange.place_order(
                market_id=signal.market_id,
                side=signal.side,
                size=size,
                price=signal.limit_price,
            )

            # Record trade
            trades = await self._exchange.get_trades(signal.market_id, limit=1)
            if trades:
                self._trades.append(trades[0])

            # Update strategy position tracking
            new_position = await self._exchange.get_position(signal.market_id)
            for strategy in self._strategies:
                strategy.update_position(new_position)
            self._risk_manager.update_position(new_position)

        except Exception as e:
            log.warning("Order execution failed", error=str(e))

    def _calculate_sharpe(self) -> Decimal | None:
        """Calculate Sharpe ratio from equity curve."""
        if len(self._equity_curve) < 2:
            return None

        # Calculate returns
        returns: list[Decimal] = []
        for i in range(1, len(self._equity_curve)):
            prev_equity = self._equity_curve[i - 1][1]
            curr_equity = self._equity_curve[i][1]
            if prev_equity > 0:
                ret = (curr_equity - prev_equity) / prev_equity
                returns.append(ret)

        if not returns:
            return None

        # Calculate mean and std dev
        mean_return = sum(returns) / len(returns)
        if len(returns) < 2:
            return None

        variance = sum((r - mean_return) ** 2 for r in returns) / (len(returns) - 1)
        std_dev = variance ** Decimal("0.5")

        if std_dev == 0:
            return None

        # Annualize (assuming daily data)
        annualization_factor = Decimal("252") ** Decimal("0.5")
        sharpe = (mean_return * Decimal("252")) / (std_dev * annualization_factor)

        return sharpe.quantize(Decimal("0.01"))

    def _create_empty_result(self) -> BacktestResult:
        """Create empty result when no data available."""
        now = datetime.now(UTC)
        return BacktestResult(
            start_time=now,
            end_time=now,
            initial_balance=self.config.initial_balance,
            final_balance=self.config.initial_balance,
            total_trades=0,
            winning_trades=0,
            losing_trades=0,
            total_pnl=Decimal("0"),
            max_drawdown=Decimal("0"),
            sharpe_ratio=None,
            trades=[],
            equity_curve=[],
            signals=[],
        )
