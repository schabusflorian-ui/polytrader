"""
Backtesting engine for strategies.

Simulates strategy execution on historical data with realistic fill simulation.

**Historical Data**: As of 2026-01-19, 190K+ OHLCV bars available covering 
11K+ markets. Data automatically loaded via DataProvider.

See docs/HISTORICAL_DATA_ACCESS_GUIDE.md for data availability details.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional, TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.core.models import Order, Position, Trade
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide, OrderStatus, Timeframe
from polytrader.data.storage import Database, get_database
from polytrader.risk.polymarket.kelly.config import KellyConfig

if TYPE_CHECKING:
    from polytrader.risk.polymarket import PolymarketRiskManager
# Lazy import to avoid circular dependency with kelly.engine
from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal, SignalAggregator
from polytrader.signals.polymarket.signal_engine import SignalEngine
# Lazy import to avoid circular dependency
# from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy, TradeOutcome
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits, StrategyContext
from polytrader.signals.polymarket.strategy_performance import StrategyPerformanceTracker

from .data_provider import DataProvider
from .results import BacktestResult, ResultsCalculator, TradeRecord
from .simulator import Simulator

logger = get_logger(__name__)


@dataclass
class BacktestConfig:
    """Configuration for backtest execution."""

    slippage_bps: int = 10  # Slippage in basis points (default 0.1%)
    fee_rate: Decimal = Decimal("0.025")  # Trading fee rate (2.5%)
    gas_fee_per_trade: Decimal = Decimal("0.05")  # Gas fee per trade (default $0.05 for Polygon)
    risk_free_rate: float = 0.02  # Risk-free rate for Sharpe calculation (2%)
    timestep_minutes: int = 1  # Backtest timestep resolution
    enable_slippage: bool = True  # Enable slippage simulation
    enable_fees: bool = True  # Enable fee calculation
    enable_gas_fees: bool = True  # Enable gas fee calculation
    min_liquidity: Decimal = Decimal("100")  # Minimum liquidity for trading
    timeframe: Timeframe = Timeframe.MINUTE_1  # Default timeframe for OHLCV data
    kelly_config: Optional[KellyConfig] = None  # Kelly bet sizing configuration


class BacktestEngine:
    """Backtesting engine for strategies."""

    def __init__(
        self,
        database: Optional[Database] = None,
        config: Optional[BacktestConfig] = None,
    ) -> None:
        """Initialize backtesting engine.

        Args:
            database: Database instance (uses global if None).
            config: Backtest configuration (uses defaults if None).
        """
        self.database = database or get_database()
        self.config = config or BacktestConfig()
        self.data_provider = DataProvider(self.database)
        self.simulator = Simulator(
            slippage_bps=self.config.slippage_bps,
            fee_rate=self.config.fee_rate,
            enable_slippage=self.config.enable_slippage,
            enable_fees=self.config.enable_fees,
            gas_fee_per_trade=self.config.gas_fee_per_trade if self.config.enable_gas_fees else Decimal("0"),
        )
        self.results_calculator = ResultsCalculator(
            risk_free_rate=self.config.risk_free_rate
        )

    def run_backtest(
        self,
        strategies: list[BaseStrategy],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
    ) -> BacktestResult:
        """Run backtest on historical data.

        Args:
            strategies: List of strategies to test.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.

        Returns:
            BacktestResult with performance metrics.
        """
        logger.info(
            "backtest_started",
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            initial_capital=str(initial_capital),
            strategy_count=len(strategies),
        )

        # Load markets active in time range
        markets = self.data_provider.load_markets(start_date, end_date)
        if not markets:
            logger.warning("no_markets_found", start_date=start_date.isoformat(), end_date=end_date.isoformat())
            return self._create_empty_result(initial_capital, start_date, end_date, strategies)

        # Initialize state
        account_equity = initial_capital
        cash = initial_capital
        positions: dict[str, Position] = {}  # market_id -> Position
        trades: list[TradeRecord] = []
        equity_curve: list[tuple[datetime, Decimal]] = []
        positions_history: list = []
        resolved_markets: set[str] = set()  # Track markets that have been resolved
        resolutions_processed: int = 0
        resolution_pnl: Decimal = Decimal("0")

        # Initialize components
        signal_engine = SignalEngine(database=self.database, enable_caching=False)
        signal_aggregator = SignalAggregator()
        # Lazy import to avoid circular dependency
        from polytrader.risk.polymarket import PolymarketRiskManager
        risk_manager = PolymarketRiskManager(database=self.database)
        performance_tracker = StrategyPerformanceTracker()
        
        # Initialize Kelly engine if configured
        kelly_engine = None
        if self.config.kelly_config:
            # Lazy import to avoid circular dependency
            from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
            kelly_engine = KellyBetSizingEngine(
                config=self.config.kelly_config,
                risk_manager=risk_manager,
                performance_tracker=performance_tracker,
            )
        
        # Lazy import to avoid circular dependency
        from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline
        signal_to_order_pipeline = SignalToOrderPipeline(
            bet_sizing_engine=kelly_engine,
            risk_manager=risk_manager,
        )

        # Initialize strategy states
        for strategy in strategies:
            if strategy.is_stateful:
                strategy.reset_state()

        # Simulate time progression
        current_time = start_date
        timestep = timedelta(minutes=self.config.timestep_minutes)

        while current_time <= end_date:
            # Record equity at this timestep
            equity_curve.append((current_time, account_equity))

            # Process each market
            for market in markets:
                # Skip if market wasn't active at this time
                if market.start_date and market.start_date > current_time:
                    continue
                if market.end_date and market.end_date < current_time:
                    continue

                # Get market state at current time (no future data)
                market_state = self.data_provider.get_market_state_at_timestamp(
                    market.id, current_time, self.config.timeframe
                )

                if not market_state or not market_state.get("outcomes"):
                    continue

                outcomes = market_state["outcomes"]
                ohlcv_bars = market_state.get("ohlcv_bars", [])
                orderbook = market_state.get("orderbook")

                # Build MarketData (only data up to current time)
                market_data = self._build_market_data(
                    market, outcomes, ohlcv_bars, orderbook, current_time
                )

                # Build StrategyContext
                context = StrategyContext(
                    account_equity=account_equity,
                    current_positions=positions,
                    risk_limits=RiskLimits(
                        max_position_size=Decimal("100000"),
                        max_category_exposure=Decimal("500000"),
                        risk_per_trade=Decimal("0.02"),
                        max_drawdown=Decimal("0.20"),
                    ),
                    available_capital=cash,
                )

                # Generate signals
                strategy_results = signal_engine.generate_signals_sync(
                    markets=[market],
                    strategies=strategies,
                    context=context,
                )

                # Aggregate signals
                aggregated_signals = signal_aggregator.aggregate(
                    strategy_results,
                    min_confidence=0.5,
                )

                # Record signals
                for result in strategy_results:
                    for signal in result.signals:
                        performance_tracker.record_signal(result.strategy_name, signal)

                # Convert signals to orders
                orders = []
                kelly_fractions_map = {}  # Track Kelly fractions per order
                
                for signal in aggregated_signals:
                    # AggregatedSignal is always actionable (non-NEUTRAL)
                    if signal.direction.value == 0:  # NEUTRAL
                        continue

                    # Get outcome for this signal
                    outcome = next(
                        (o for o in outcomes if o.id == signal.outcome_id), None
                    )
                    if not outcome:
                        continue

                    # Get entry price from orderbook or outcome
                    entry_price = Decimal("0.5")
                    if orderbook:
                        if signal.direction.value > 0:  # LONG
                            entry_price = orderbook.best_ask_price if orderbook.best_ask_price else (outcome.price if outcome.price else Decimal("0.5"))
                        else:  # SHORT
                            entry_price = orderbook.best_bid_price if orderbook.best_bid_price else (outcome.price if outcome.price else Decimal("0.5"))
                    else:
                        entry_price = outcome.price if outcome.price else Decimal("0.5")

                    # Calculate Kelly fraction if Kelly engine is available
                    kelly_fraction = None
                    if kelly_engine:
                        try:
                            from polytrader.core.models import Signal as CoreSignal
                            from polytrader.risk.polymarket.bet_sizing_interface import BetSizingRequest
                            
                            core_signal = CoreSignal(
                                market_id=signal.market_id,
                                outcome_id=signal.outcome_id,
                                direction=signal.direction,
                                strength=signal.strength,
                                source="aggregated",
                            )
                            
                            bet_request = BetSizingRequest(
                                signal=core_signal,
                                strategy_confidence=signal.confidence,
                                account_equity=account_equity,
                                market=market,
                                current_positions=positions,
                                entry_price=entry_price,
                            )
                            
                            bet_result = kelly_engine.calculate_position_size(bet_request)
                            # Kelly fraction is the recommended size as fraction of account equity
                            if bet_result.recommended_size > 0 and account_equity > 0:
                                kelly_fraction = bet_result.recommended_size / account_equity
                        except Exception as e:
                            logger.debug(
                                "kelly_fraction_calculation_failed",
                                error=str(e),
                                market_id=signal.market_id,
                            )

                    # Process signal to order
                    order = signal_to_order_pipeline.process_signal(
                        signal=signal,
                        account_equity=float(account_equity),
                        current_positions=positions,
                        market=market,
                        entry_price=float(entry_price),
                    )

                    if order:
                        orders.append(order)
                        if kelly_fraction is not None:
                            kelly_fractions_map[id(order)] = kelly_fraction

                # Simulate order fills
                for order_idx, order in enumerate(orders):
                    # Get entry price for this order
                    order_entry_price = Decimal("0.5")
                    if orderbook:
                        if order.side == OrderSide.BUY:
                            order_entry_price = orderbook.best_ask_price if orderbook.best_ask_price else (outcome.price if outcome.price else Decimal("0.5"))
                        else:  # SELL
                            order_entry_price = orderbook.best_bid_price if orderbook.best_bid_price else (outcome.price if outcome.price else Decimal("0.5"))
                    else:
                        order_entry_price = outcome.price if outcome.price else Decimal("0.5")

                    fill_result = self.simulator.simulate_fill(
                        order, orderbook, order_entry_price
                    )

                    if fill_result.trade:
                        trade = fill_result.trade

                        # Calculate gas fee
                        gas_fee = self.config.gas_fee_per_trade if self.config.enable_gas_fees else Decimal("0")
                        total_trade_fee = trade.fee + gas_fee

                        # Check if we have enough cash
                        trade_cost = trade.quantity * trade.price + total_trade_fee
                        if trade.side == OrderSide.BUY and trade_cost > cash:
                            logger.debug(
                                "insufficient_cash",
                                trade_cost=str(trade_cost),
                                cash=str(cash),
                            )
                            continue

                        # Update cash
                        if trade.side == OrderSide.BUY:
                            cash -= trade_cost
                        else:  # SELL
                            cash += (trade.quantity * trade.price) - total_trade_fee

                        # Update positions
                        position = self._update_position(
                            positions, trade, market, outcome
                        )

                        # Get Kelly fraction for this trade (from the order that generated it)
                        kelly_fraction = kelly_fractions_map.get(id(order)) if order else None
                        
                        # Record trade
                        trade_record = TradeRecord(
                            trade_id=trade.id or f"trade_{current_time.timestamp()}",
                            market_id=trade.market_id or "",
                            outcome_id=trade.outcome_id or "",
                            entry_time=current_time,
                            exit_time=None,  # Will be set on resolution
                            entry_price=trade.price,
                            exit_price=None,
                            quantity=trade.quantity,
                            side=trade.side.name,
                            pnl=Decimal("0"),  # Will be calculated on resolution
                            fee=total_trade_fee,  # Include gas fee in total fee
                            gas_fee=gas_fee,
                            is_winning=False,
                            kelly_fraction=kelly_fraction,
                        )
                        trades.append(trade_record)

                        # Update account equity (approximate with unrealized P&L)
                        account_equity = cash + self._calculate_positions_value(
                            positions, market_state
                        )

            # Check for market resolutions
            for market in markets:
                # Skip if already resolved
                if market.id in resolved_markets:
                    continue
                    
                # Check if market should resolve at this time
                if market.resolution_date and market.resolution_date <= current_time:
                    # Load resolution data to ensure we have resolved_outcome_id
                    resolved_market = self.data_provider.load_resolutions(
                        market.id,
                        start_date,
                        end_date,
                        max_timestamp=current_time,
                    )
                    
                    if resolved_market and resolved_market.resolved_outcome_id:
                        # Use the resolved market data
                        market = resolved_market
                    
                    # Handle resolution
                    resolution_result = self._handle_market_resolution(
                        market,
                        positions,
                        trades,
                        performance_tracker,
                        current_time,
                    )

                    if resolution_result:
                        new_account_equity, cash_from_resolution, resolution_pnl_delta = resolution_result
                        account_equity = new_account_equity
                        cash += cash_from_resolution  # Add cash from closing position
                        resolution_pnl += resolution_pnl_delta
                        resolutions_processed += 1
                        resolved_markets.add(market.id)
                        
                        logger.info(
                            "market_resolution_processed",
                            market_id=market.id,
                            resolution_date=market.resolution_date.isoformat() if market.resolution_date else None,
                            resolved_outcome_id=market.resolved_outcome_id,
                            pnl=str(resolution_pnl_delta),
                        )

            # Advance time
            current_time += timestep

        # Calculate final metrics
        final_equity = cash + self._calculate_final_positions_value(positions)

        result = self.results_calculator.calculate_metrics(
            initial_capital=initial_capital,
            final_equity=final_equity,
            equity_curve=equity_curve,
            trades=trades,
            strategy_performance=performance_tracker._performances,
            start_date=start_date,
            end_date=end_date,
        )
        
        # Add resolution metrics
        result.resolutions_processed = resolutions_processed
        result.resolution_pnl = resolution_pnl

        logger.info(
            "backtest_completed",
            final_equity=str(final_equity),
            total_return=str(result.total_return),
            total_trades=result.total_trades,
            resolutions_processed=resolutions_processed,
        )

        return result

    def _build_market_data(
        self,
        market: Market,
        outcomes: list,
        ohlcv_bars: list,
        orderbook: Optional,
        current_time: datetime,
    ) -> MarketData:
        """Build MarketData object from historical data.

        Args:
            market: Market object.
            outcomes: List of outcomes.
            ohlcv_bars: OHLCV bars up to current time.
            orderbook: Current orderbook snapshot.
            current_time: Current timestamp.

        Returns:
            MarketData object.
        """
        import pandas as pd

        # Convert OHLCV bars to DataFrame
        ohlcv_df = None
        if ohlcv_bars:
            data = []
            for bar in ohlcv_bars:
                data.append(
                    {
                        "timestamp": bar.timestamp,
                        "open": float(bar.open),
                        "high": float(bar.high),
                        "low": float(bar.low),
                        "close": float(bar.close),
                        "volume": float(bar.volume),
                    }
                )

            if data:
                ohlcv_df = pd.DataFrame(data)
                ohlcv_df = ohlcv_df.sort_values("timestamp")
                ohlcv_df = ohlcv_df.set_index("timestamp")

        return MarketData(
            market=market,
            ohlcv=ohlcv_df,
            orderbook=orderbook,
            timestamp=current_time,
        )

    def _update_position(
        self,
        positions: dict[str, Position],
        trade: Trade,
        market: Market,
        outcome,
    ) -> Position:
        """Update position after trade execution.

        Args:
            positions: Dictionary of positions by market_id.
            trade: Executed trade.
            market: Market object.
            outcome: Outcome object.

        Returns:
            Updated position.
        """
        market_id = trade.market_id or market.id

        if market_id not in positions:
            positions[market_id] = Position(
                market_id=market_id,
                outcome_id=trade.outcome_id,
                quantity=Decimal("0"),
                entry_price=None,
                current_price=trade.price,
            )

        position = positions[market_id]

        # Update quantity
        if trade.side == OrderSide.BUY:
            position.quantity += trade.quantity
            if position.outcome_token_quantity is None:
                position.outcome_token_quantity = Decimal("0")
            position.outcome_token_quantity += trade.quantity
        else:  # SELL
            position.quantity -= trade.quantity
            if position.outcome_token_quantity is None:
                position.outcome_token_quantity = Decimal("0")
            position.outcome_token_quantity -= trade.quantity

        # Update entry price (weighted average)
        if position.entry_price is None:
            position.entry_price = trade.price
        else:
            # Weighted average entry price
            total_cost = (position.entry_price * (position.quantity - trade.quantity)) + (
                trade.price * trade.quantity
            )
            if position.quantity != 0:
                position.entry_price = total_cost / abs(position.quantity)

        position.current_price = trade.price
        position.updated_at = trade.timestamp

        return position

    def _calculate_positions_value(
        self,
        positions: dict[str, Position],
        market_state: dict,
    ) -> Decimal:
        """Calculate total value of all positions.

        Args:
            positions: Dictionary of positions.
            market_state: Current market state.

        Returns:
            Total positions value.
        """
        total_value = Decimal("0")

        for position in positions.values():
            if position.current_price and position.quantity:
                # For Polymarket, use outcome_token_quantity
                qty = position.outcome_token_quantity or position.quantity
                total_value += qty * position.current_price

        return total_value

    def _calculate_final_positions_value(
        self,
        positions: dict[str, Position],
    ) -> Decimal:
        """Calculate final value of unresolved positions.

        Args:
            positions: Dictionary of positions.

        Returns:
            Total positions value.
        """
        total_value = Decimal("0")

        for position in positions.values():
            if position.current_price and position.quantity:
                qty = position.outcome_token_quantity or position.quantity
                total_value += qty * position.current_price

        return total_value

    def _handle_market_resolution(
        self,
        market: Market,
        positions: dict[str, Position],
        trades: list[TradeRecord],
        performance_tracker: StrategyPerformanceTracker,
        resolution_time: datetime,
    ) -> Optional[tuple[Decimal, Decimal, Decimal]]:
        """Handle market resolution and calculate realized P&L.

        Args:
            market: Resolved market.
            positions: Dictionary of positions.
            trades: List of trades.
            performance_tracker: Performance tracker.
            resolution_time: Resolution timestamp.

        Returns:
            Tuple of (new_account_equity, new_cash, resolution_pnl) or None if no positions.
        """
        market_id = market.id

        if market_id not in positions:
            return None

        position = positions[market_id]

        if position.quantity == 0:
            return None

        # Determine resolution price
        # Winning outcome = $1, losing outcome = $0
        resolution_price = Decimal("0")
        if market.resolved_outcome_id and position.outcome_id:
            if market.resolved_outcome_id == position.outcome_id:
                resolution_price = Decimal("1")  # Winning outcome
            else:
                resolution_price = Decimal("0")  # Losing outcome

        # Calculate P&L
        if position.entry_price:
            qty = position.outcome_token_quantity or position.quantity
            pnl = (resolution_price - position.entry_price) * qty

            # Update trades with exit information
            for trade_record in trades:
                if (
                    trade_record.market_id == market_id
                    and trade_record.exit_time is None
                ):
                    trade_record.exit_time = resolution_time
                    trade_record.exit_price = resolution_price
                    trade_record.pnl = pnl
                    trade_record.is_winning = pnl > 0
                    
                    # Calculate CLV (Closing Line Value)
                    if trade_record.entry_price and trade_record.entry_price > 0:
                        if trade_record.side == "BUY":
                            clv = (resolution_price - trade_record.entry_price) / trade_record.entry_price
                        else:  # SELL
                            clv = (trade_record.entry_price - resolution_price) / trade_record.entry_price
                        trade_record.clv = clv

            # Create TradeOutcome for performance tracking
            from polytrader.core.models import Signal
            from polytrader.core.types import SignalDirection

            # Find the original signal from trades
            original_signal = None
            for trade_record in trades:
                if trade_record.market_id == market_id and trade_record.exit_time is None:
                    # Create a placeholder signal for the outcome
                    original_signal = Signal(
                        market_id=market_id,
                        outcome_id=position.outcome_id or "",
                        direction=SignalDirection.LONG,  # Placeholder
                        strength=0.5,
                    )
                    break

            if not original_signal:
                original_signal = Signal(
                    market_id=market_id,
                    outcome_id=position.outcome_id or "",
                    direction=SignalDirection.LONG,
                    strength=0.5,
                )

            outcome = TradeOutcome(
                market_id=market_id,
                outcome_id=position.outcome_id or "",
                signal=original_signal,
                entry_price=float(position.entry_price),
                exit_price=float(resolution_price),
                pnl=float(pnl),
                was_profitable=pnl > 0,
            )

            # Record outcome (need to find strategy name from trades)
            strategy_name = None
            for trade_record in trades:
                if trade_record.market_id == market_id:
                    strategy_name = trade_record.strategy_name
                    break

            if strategy_name:
                performance_tracker.record_trade_outcome(strategy_name, outcome)

            # Update cash (close position)
            qty = position.outcome_token_quantity or position.quantity
            cash_from_resolution = qty * resolution_price
            
            # Calculate new account equity (remaining positions + cash from resolution)
            # Note: We return cash_from_resolution which the caller will add to cash balance
            remaining_positions_value = self._calculate_final_positions_value(positions)
            new_account_equity = cash_from_resolution + remaining_positions_value

            # Remove position
            del positions[market_id]

            return (new_account_equity, cash_from_resolution, pnl)

        return None

    def _create_empty_result(
        self,
        initial_capital: Decimal,
        start_date: datetime,
        end_date: datetime,
        strategies: list[BaseStrategy],
    ) -> BacktestResult:
        """Create empty result when no markets found.

        Args:
            initial_capital: Initial capital.
            start_date: Start date.
            end_date: End date.
            strategies: List of strategies.

        Returns:
            Empty BacktestResult.
        """
        return BacktestResult(
            initial_capital=initial_capital,
            final_equity=initial_capital,
            total_return=Decimal("0"),
            total_return_pct=0.0,
            total_trades=0,
            winning_trades=0,
            losing_trades=0,
            win_rate=0.0,
            total_pnl=Decimal("0"),
            realized_pnl=Decimal("0"),
            unrealized_pnl=Decimal("0"),
            total_fees=Decimal("0"),
            sharpe_ratio=0.0,
            sortino_ratio=0.0,
            max_drawdown=Decimal("0"),
            max_drawdown_pct=0.0,
            profit_factor=0.0,
            average_win=Decimal("0"),
            average_loss=Decimal("0"),
            start_date=start_date,
            end_date=end_date,
            strategies_tested=[s.name for s in strategies],
        )
