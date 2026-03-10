"""
Backtest results and performance metrics.

Tracks backtest execution results and calculates performance metrics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, Dict

import numpy as np
import pandas as pd

from polytrader.core.models import Trade
from polytrader.signals.polymarket.strategies.base_strategy import TradeOutcome
from polytrader.signals.polymarket.strategy_performance import StrategyPerformance

logger = None  # Will be initialized on first use


def _get_logger():
    """Lazy import logger to avoid circular dependencies."""
    global logger
    if logger is None:
        from polytrader.core.logging import get_logger

        logger = get_logger(__name__)
    return logger


@dataclass
class TradeRecord:
    """Record of a single trade execution."""

    trade_id: str
    market_id: str
    outcome_id: str
    entry_time: datetime
    exit_time: Optional[datetime]
    entry_price: Decimal
    exit_price: Optional[Decimal]
    quantity: Decimal
    side: str
    pnl: Decimal
    fee: Decimal
    is_winning: bool
    strategy_name: Optional[str] = None
    kelly_fraction: Optional[Decimal] = None
    """Kelly fraction used for this trade (if Kelly sizing was used)."""
    gas_fee: Decimal = Decimal("0")
    """Gas fee paid for this trade."""
    clv: Optional[Decimal] = None
    """Closing Line Value for this trade."""
    market_category: Optional[str] = None
    """Market category (e.g. 'crypto', 'politics', 'sports')."""


@dataclass
class CategoryPerformance:
    """Performance metrics for a single market category."""

    category: str
    total_trades: int = 0
    winning_trades: int = 0
    win_rate: float = 0.0
    total_pnl: Decimal = Decimal("0")
    avg_pnl: Decimal = Decimal("0")
    profit_factor: float = 0.0


@dataclass
class PositionSnapshot:
    """Snapshot of position state at a point in time."""

    timestamp: datetime
    market_id: str
    outcome_id: str
    quantity: Decimal
    entry_price: Decimal
    current_price: Decimal
    unrealized_pnl: Decimal


@dataclass
class BacktestResult:
    """Backtest execution results and performance metrics."""

    # Basic metrics
    initial_capital: Decimal
    final_equity: Decimal
    total_return: Decimal
    total_return_pct: float

    # Trade statistics
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    total_fees: Decimal
    total_gas_fees: Decimal  # Gas fees for on-chain transactions

    # Performance metrics
    sharpe_ratio: float
    sortino_ratio: float
    max_drawdown: Decimal
    max_drawdown_pct: float
    profit_factor: float
    average_win: Decimal
    average_loss: Decimal
    
    # Enhanced metrics
    calmar_ratio: float = 0.0
    """Calmar ratio: Return / Max Drawdown."""
    beta: float = 0.0
    """Beta vs benchmark."""
    alpha: float = 0.0
    """Alpha vs benchmark."""
    information_ratio: float = 0.0
    """Information ratio: Excess return / tracking error."""
    var_95: Decimal = Decimal("0")
    """Value at Risk (95th percentile)."""
    var_99: Decimal = Decimal("0")
    """Value at Risk (99th percentile)."""
    cvar_95: Decimal = Decimal("0")
    """Conditional VaR (95th percentile)."""
    cvar_99: Decimal = Decimal("0")
    """Conditional VaR (99th percentile)."""
    skewness: float = 0.0
    """Return distribution skewness."""
    kurtosis: float = 0.0
    """Return distribution kurtosis."""
    ulcer_index: float = 0.0
    """Ulcer Index: Drawdown severity measure."""
    recovery_factor: float = 0.0
    """Recovery Factor: Return / Max Drawdown."""
    
    # Kelly Criterion metrics
    kelly_fractions: list[Decimal] = field(default_factory=list)
    """Kelly fractions used for each trade."""
    avg_kelly_fraction: Decimal = Decimal("0")
    """Average Kelly fraction across all trades."""
    kelly_utilization: float = 0.0
    """Average ratio of actual position size to Kelly optimal (0.0-1.0)."""
    kelly_calibration_accuracy: float = 0.0
    """Accuracy of probability calibration (correlation between predicted and actual outcomes)."""
    
    # CLV (Closing Line Value) metrics
    avg_clv: float = 0.0
    """Average Closing Line Value across all trades."""
    clv_win_rate: float = 0.0
    """Percentage of trades with positive CLV."""
    total_clv: Decimal = Decimal("0")
    """Total CLV across all trades."""

    # Time series data
    equity_curve: list[tuple[datetime, Decimal]] = field(default_factory=list)
    trades: list[TradeRecord] = field(default_factory=list)
    positions_history: list[PositionSnapshot] = field(default_factory=list)
    strategy_performance: dict[str, StrategyPerformance] = field(default_factory=dict)
    category_performance: dict[str, CategoryPerformance] = field(default_factory=dict)
    """Per-category performance metrics (keyed by category name)."""

    # Market resolution metrics
    resolutions_processed: int = 0
    """Number of market resolutions processed during backtest."""
    resolution_pnl: Decimal = Decimal("0")
    """Total P&L from market resolutions."""
    
    # Metadata
    start_date: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    end_date: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    strategies_tested: list[str] = field(default_factory=list)
    
    # Factor analysis metrics
    factor_exposures: Optional[Dict[str, float]] = None
    """Factor exposures (betas) for this strategy."""
    factor_ic: Optional[Dict[str, float]] = None
    """Information Coefficients for factors used in this strategy."""
    
    # Validation warnings
    validation_warnings: list[str] = field(default_factory=list)
    """Warnings about potential overfitting or bias issues."""
    nested_cv_recommended: bool = False
    """Whether nested CV is recommended for this strategy."""
    nested_cv_applied: bool = False
    """Whether nested CV was applied to validate this strategy."""

    # Signal funnel diagnostics
    signal_funnel: Optional["SignalFunnelTracer"] = None
    """Diagnostic tracing of signal drop points through the engine.
    Shows exactly where signals/trades are lost."""


@dataclass
class SignalFunnelTracer:
    """Counts signals at each stage of the backtest engine funnel.

    Tracks where signals are dropped so operators can diagnose
    0-trade backtests.  The funnel stages are:

        timestamps_visited
        → markets_evaluated  (after bar-index + active filter)
        → markets_with_state (after market_state check)
        → raw_signals_generated (from strategies)
        → signals_after_aggregation (after min_confidence)
        → signals_after_timing (after timing optimizer)
        → signals_with_outcome (after outcome lookup)
        → orders_created (after signal-to-order pipeline)
        → fills_executed (after simulator)
        → fills_accepted (after cash check)
    """

    # Timeline
    timestamps_visited: int = 0

    # Market-level filtering
    markets_evaluated: int = 0
    markets_skipped_inactive: int = 0
    markets_skipped_no_state: int = 0
    markets_with_data: int = 0

    # Signal generation
    strategy_calls: int = 0
    raw_signals_generated: int = 0
    raw_results_empty: int = 0  # strategy_results was empty

    # Aggregation
    signals_after_aggregation: int = 0
    signals_filtered_confidence: int = 0  # implicit: raw - aggregated - neutral
    signals_neutral: int = 0

    # Timing
    signals_deferred_timing: int = 0
    signals_skipped_timing: int = 0

    # Order conversion
    signals_no_outcome: int = 0
    signals_skipped_existing_position: int = 0  # already have position in same direction
    orders_created: int = 0
    orders_rejected_pipeline: int = 0  # signal_to_order returned None
    rejection_reasons: dict = field(default_factory=dict)  # reason → count

    # Execution
    fills_executed: int = 0
    fills_rejected_cash: int = 0
    fills_failed_no_trade: int = 0  # simulator returned FillResult with trade=None
    fills_partial: int = 0  # simulator returned partial fill

    # Order-level warnings
    orders_zero_after_rounding: int = 0  # circuit breaker rounded quantity to zero
    entry_price_defaulted: int = 0  # entry price fell back to 0.5 (missing data)

    # Position exits
    exits_stop_loss: int = 0
    exits_take_profit: int = 0
    exits_end_of_backtest: int = 0

    # Pre-fill quality gates
    spread_rejected: int = 0  # Markets skipped due to wide proxy spread (>20%)

    # Proxy usage
    proxy_orderbook_activations: int = 0

    # Config snapshot (logged for diagnostics)
    min_confidence_used: float = 0.5

    def log_summary(self, logger) -> None:
        """Log a structured funnel summary at info level."""
        logger.info(
            "signal_funnel_summary",
            timestamps_visited=self.timestamps_visited,
            markets_evaluated=self.markets_evaluated,
            markets_skipped_inactive=self.markets_skipped_inactive,
            markets_skipped_no_state=self.markets_skipped_no_state,
            markets_with_data=self.markets_with_data,
            strategy_calls=self.strategy_calls,
            raw_signals=self.raw_signals_generated,
            raw_results_empty=self.raw_results_empty,
            after_aggregation=self.signals_after_aggregation,
            neutral=self.signals_neutral,
            deferred_timing=self.signals_deferred_timing,
            skipped_timing=self.signals_skipped_timing,
            no_outcome=self.signals_no_outcome,
            skipped_existing_position=self.signals_skipped_existing_position,
            orders_created=self.orders_created,
            orders_rejected=self.orders_rejected_pipeline,
            fills_executed=self.fills_executed,
            fills_rejected_cash=self.fills_rejected_cash,
            fills_failed_no_trade=self.fills_failed_no_trade,
            fills_partial=self.fills_partial,
            orders_zero_after_rounding=self.orders_zero_after_rounding,
            entry_price_defaulted=self.entry_price_defaulted,
            exits_stop_loss=self.exits_stop_loss,
            exits_take_profit=self.exits_take_profit,
            exits_end_of_backtest=self.exits_end_of_backtest,
            spread_rejected=self.spread_rejected,
            proxy_orderbook_activations=self.proxy_orderbook_activations,
            min_confidence_used=self.min_confidence_used,
            rejection_reasons=dict(self.rejection_reasons) if self.rejection_reasons else {},
        )

    def summary_dict(self) -> dict:
        """Return a dict summarizing the funnel for programmatic access."""
        return {
            "timestamps_visited": self.timestamps_visited,
            "markets_evaluated": self.markets_evaluated,
            "markets_with_data": self.markets_with_data,
            "raw_signals": self.raw_signals_generated,
            "after_aggregation": self.signals_after_aggregation,
            "skipped_existing_position": self.signals_skipped_existing_position,
            "orders_created": self.orders_created,
            "fills_executed": self.fills_executed,
            "fills_failed_no_trade": self.fills_failed_no_trade,
            "fills_partial": self.fills_partial,
            "orders_zero_after_rounding": self.orders_zero_after_rounding,
            "entry_price_defaulted": self.entry_price_defaulted,
            "exits_stop_loss": self.exits_stop_loss,
            "exits_take_profit": self.exits_take_profit,
            "exits_end_of_backtest": self.exits_end_of_backtest,
            "spread_rejected": self.spread_rejected,
            "proxy_orderbook_activations": self.proxy_orderbook_activations,
            "min_confidence_used": self.min_confidence_used,
            "rejection_reasons": dict(self.rejection_reasons),
            "biggest_drop": self._biggest_drop(),
        }

    def _biggest_drop(self) -> str:
        """Identify the stage with the largest signal loss."""
        stages = [
            ("market_filtering", self.markets_evaluated, self.markets_with_data),
            ("signal_generation", self.markets_with_data, self.raw_signals_generated),
            ("aggregation", self.raw_signals_generated, self.signals_after_aggregation),
            ("order_creation", self.signals_after_aggregation, self.orders_created),
            ("execution", self.orders_created, self.fills_executed),
        ]
        worst_name = "none"
        worst_drop = 0
        for name, before, after in stages:
            if before > 0:
                drop = before - after
                if drop > worst_drop:
                    worst_drop = drop
                    worst_name = name
        return worst_name


class ResultsCalculator:
    """Calculates performance metrics from backtest data."""

    def __init__(self, risk_free_rate: float = 0.02) -> None:
        """Initialize results calculator.

        Args:
            risk_free_rate: Risk-free rate for Sharpe/Sortino calculations (default 2%).
        """
        self.risk_free_rate = risk_free_rate

    def calculate_metrics(
        self,
        initial_capital: Decimal,
        final_equity: Decimal,
        equity_curve: list[tuple[datetime, Decimal]],
        trades: list[TradeRecord],
        strategy_performance: dict[str, StrategyPerformance],
        start_date: datetime,
        end_date: datetime,
    ) -> BacktestResult:
        """Calculate all performance metrics.

        Args:
            initial_capital: Starting capital.
            final_equity: Final equity value.
            equity_curve: Time series of equity values.
            trades: List of executed trades.
            strategy_performance: Per-strategy performance metrics.
            start_date: Backtest start date.
            end_date: Backtest end date.

        Returns:
            BacktestResult with all calculated metrics.
        """
        # Basic metrics
        total_return = final_equity - initial_capital
        total_return_pct = (
            float((total_return / initial_capital) * Decimal("100"))
            if initial_capital > 0
            else 0.0
        )

        # Trade statistics
        winning_trades = [t for t in trades if t.is_winning]
        losing_trades = [t for t in trades if not t.is_winning]
        total_trades = len(trades)
        win_rate = (
            len(winning_trades) / total_trades if total_trades > 0 else 0.0
        )

        total_pnl = sum(t.pnl for t in trades)
        realized_pnl = sum(t.pnl for t in trades if t.exit_time is not None)
        unrealized_pnl = total_pnl - realized_pnl
        total_fees = sum(t.fee for t in trades)
        total_gas_fees = sum(t.gas_fee for t in trades)

        # Reconciliation check: trade PnL should match equity change
        # final_equity = initial_capital + sum(trade_pnl) - total_fees
        expected_pnl = final_equity - initial_capital + total_fees
        pnl_delta = float(expected_pnl - total_pnl)
        if total_trades > 0 and abs(pnl_delta) > 1.0:
            _get_logger().warning(
                "pnl_reconciliation_mismatch",
                expected_pnl=float(expected_pnl),
                recorded_pnl=float(total_pnl),
                delta=pnl_delta,
                total_trades=total_trades,
            )

        # Average win/loss
        average_win = (
            sum(t.pnl for t in winning_trades) / len(winning_trades)
            if winning_trades
            else Decimal("0")
        )
        average_loss = (
            sum(t.pnl for t in losing_trades) / len(losing_trades)
            if losing_trades
            else Decimal("0")
        )

        # Profit factor
        total_profits = sum(t.pnl for t in winning_trades) if winning_trades else Decimal("0")
        total_losses = abs(
            sum(t.pnl for t in losing_trades) if losing_trades else Decimal("0")
        )
        profit_factor = (
            float(total_profits / total_losses) if total_losses > 0 else 0.0
        )

        # Risk metrics
        sharpe_ratio = self._calculate_sharpe_ratio(equity_curve, start_date, end_date)
        sortino_ratio = self._calculate_sortino_ratio(equity_curve, start_date, end_date)
        max_drawdown, max_drawdown_pct = self._calculate_max_drawdown(
            equity_curve, initial_capital
        )

        # Enhanced metrics
        calmar_ratio = self._calculate_calmar_ratio(total_return, max_drawdown)
        var_95, var_99, cvar_95, cvar_99 = self._calculate_var_cvar(equity_curve, initial_capital)
        skewness, kurtosis = self._calculate_distribution_stats(equity_curve)
        ulcer_index = self._calculate_ulcer_index(equity_curve, initial_capital)
        recovery_factor = self._calculate_recovery_factor(total_return, max_drawdown)

        # Kelly Criterion metrics
        kelly_fractions = [t.kelly_fraction for t in trades if t.kelly_fraction is not None]
        avg_kelly_fraction = (
            sum(kelly_fractions) / Decimal(str(len(kelly_fractions)))
            if kelly_fractions
            else Decimal("0")
        )
        
        # Calculate Kelly utilization (actual position size / Kelly optimal)
        kelly_utilization = self._calculate_kelly_utilization(trades)
        
        # Calculate Kelly calibration accuracy
        kelly_calibration_accuracy = self._calculate_kelly_calibration_accuracy(trades)

        # Calculate CLV metrics
        clv_values = [float(t.clv) for t in trades if t.clv is not None]
        avg_clv = sum(clv_values) / len(clv_values) if clv_values else 0.0
        clv_win_rate = sum(1 for clv in clv_values if clv > 0) / len(clv_values) if clv_values else 0.0
        total_clv = Decimal(str(sum(clv_values))) if clv_values else Decimal("0")

        # Per-category performance
        from collections import defaultdict
        trades_by_cat: dict[str, list[TradeRecord]] = defaultdict(list)
        for t in trades:
            trades_by_cat[t.market_category or "unknown"].append(t)

        category_perf: dict[str, CategoryPerformance] = {}
        for cat, cat_trades in trades_by_cat.items():
            cat_wins = [t for t in cat_trades if t.is_winning]
            cat_losses = [t for t in cat_trades if not t.is_winning]
            cat_profits = sum(t.pnl for t in cat_wins) if cat_wins else Decimal("0")
            cat_losses_total = abs(sum(t.pnl for t in cat_losses)) if cat_losses else Decimal("0")
            cat_total_pnl = sum(t.pnl for t in cat_trades)
            category_perf[cat] = CategoryPerformance(
                category=cat,
                total_trades=len(cat_trades),
                winning_trades=len(cat_wins),
                win_rate=len(cat_wins) / len(cat_trades) if cat_trades else 0.0,
                total_pnl=cat_total_pnl,
                avg_pnl=cat_total_pnl / len(cat_trades) if cat_trades else Decimal("0"),
                profit_factor=float(cat_profits / cat_losses_total) if cat_losses_total > 0 else 0.0,
            )

        # Strategy names
        strategies_tested = list(strategy_performance.keys())

        return BacktestResult(
            initial_capital=initial_capital,
            final_equity=final_equity,
            total_return=total_return,
            total_return_pct=total_return_pct,
            total_trades=total_trades,
            winning_trades=len(winning_trades),
            losing_trades=len(losing_trades),
            win_rate=win_rate,
            total_pnl=total_pnl,
            realized_pnl=realized_pnl,
            unrealized_pnl=unrealized_pnl,
            total_fees=total_fees,
            total_gas_fees=total_gas_fees,
            sharpe_ratio=sharpe_ratio,
            sortino_ratio=sortino_ratio,
            max_drawdown=max_drawdown,
            max_drawdown_pct=max_drawdown_pct,
            profit_factor=profit_factor,
            average_win=average_win,
            average_loss=average_loss,
            calmar_ratio=calmar_ratio,
            beta=0.0,  # Will be calculated with benchmark
            alpha=0.0,  # Will be calculated with benchmark
            information_ratio=0.0,  # Will be calculated with benchmark
            var_95=var_95,
            var_99=var_99,
            cvar_95=cvar_95,
            cvar_99=cvar_99,
            skewness=skewness,
            kurtosis=kurtosis,
            ulcer_index=ulcer_index,
            recovery_factor=recovery_factor,
            kelly_fractions=kelly_fractions,
            avg_kelly_fraction=avg_kelly_fraction,
            kelly_utilization=kelly_utilization,
            kelly_calibration_accuracy=kelly_calibration_accuracy,
            avg_clv=avg_clv,
            clv_win_rate=clv_win_rate,
            total_clv=total_clv,
            resolutions_processed=0,  # Will be set by engine
            resolution_pnl=Decimal("0"),  # Will be set by engine
            equity_curve=equity_curve,
            trades=trades,
            strategy_performance=strategy_performance,
            category_performance=category_perf,
            start_date=start_date,
            end_date=end_date,
            strategies_tested=strategies_tested,
        )

    def _calculate_sharpe_ratio(
        self,
        equity_curve: list[tuple[datetime, Decimal]],
        start_date: datetime,
        end_date: datetime,
    ) -> float:
        """Calculate annualized Sharpe ratio.

        Args:
            equity_curve: Time series of equity values.
            start_date: Backtest start date.
            end_date: Backtest end date.

        Returns:
            Annualized Sharpe ratio.
        """
        if len(equity_curve) < 2:
            return 0.0

        # Convert to DataFrame for easier calculation
        df = pd.DataFrame(equity_curve, columns=["timestamp", "equity"])
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        # Convert Decimal to float for numpy/pandas compatibility
        df["equity"] = df["equity"].astype(float)
        df = df.sort_values("timestamp")

        # Calculate returns
        df["returns"] = df["equity"].pct_change()
        returns = df["returns"].dropna()

        if len(returns) == 0 or returns.std() == 0:
            return 0.0

        # Calculate annualized Sharpe ratio
        # Sharpe = (mean_return - risk_free_rate) / std(returns)
        mean_return = returns.mean()
        std_return = returns.std()

        # Annualize
        days = (end_date - start_date).days
        if days == 0:
            days = 1
        periods_per_year = 365.0 / days if days > 0 else 252.0

        annualized_mean = mean_return * periods_per_year
        annualized_std = std_return * np.sqrt(periods_per_year)

        if annualized_std == 0:
            return 0.0

        sharpe = (annualized_mean - self.risk_free_rate) / annualized_std

        return float(sharpe)

    def _calculate_sortino_ratio(
        self,
        equity_curve: list[tuple[datetime, Decimal]],
        start_date: datetime,
        end_date: datetime,
    ) -> float:
        """Calculate annualized Sortino ratio.

        Args:
            equity_curve: Time series of equity values.
            start_date: Backtest start date.
            end_date: Backtest end date.

        Returns:
            Annualized Sortino ratio.
        """
        if len(equity_curve) < 2:
            return 0.0

        # Convert to DataFrame
        df = pd.DataFrame(equity_curve, columns=["timestamp", "equity"])
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        # Convert Decimal to float for numpy/pandas compatibility
        df["equity"] = df["equity"].astype(float)
        df = df.sort_values("timestamp")

        # Calculate returns
        df["returns"] = df["equity"].pct_change()
        returns = df["returns"].dropna()

        if len(returns) == 0:
            return 0.0

        # Calculate downside deviation (only negative returns)
        downside_returns = returns[returns < 0]
        if len(downside_returns) == 0:
            # No downside - perfect Sortino
            return float("inf") if returns.mean() > 0 else 0.0

        downside_std = downside_returns.std()
        if downside_std == 0:
            return 0.0

        # Annualize
        days = (end_date - start_date).days
        if days == 0:
            days = 1
        periods_per_year = 365.0 / days if days > 0 else 252.0

        annualized_mean = returns.mean() * periods_per_year
        annualized_downside_std = downside_std * np.sqrt(periods_per_year)

        if annualized_downside_std == 0:
            return 0.0

        sortino = (annualized_mean - self.risk_free_rate) / annualized_downside_std

        return float(sortino)

    def _calculate_max_drawdown(
        self,
        equity_curve: list[tuple[datetime, Decimal]],
        initial_capital: Decimal,
    ) -> tuple[Decimal, float]:
        """Calculate maximum drawdown.

        Args:
            equity_curve: Time series of equity values.
            initial_capital: Initial capital.

        Returns:
            Tuple of (max_drawdown, max_drawdown_pct).
        """
        if len(equity_curve) == 0:
            return Decimal("0"), 0.0

        # Convert to list of equity values
        equities = [float(eq) for _, eq in equity_curve]

        if len(equities) < 2:
            return Decimal("0"), 0.0

        # Calculate running maximum
        running_max = np.maximum.accumulate(equities)

        # Calculate drawdown
        drawdown = running_max - equities

        # Find maximum drawdown
        max_dd = float(np.max(drawdown))
        max_dd_pct = (
            (max_dd / running_max[np.argmax(drawdown)]) * 100.0
            if running_max[np.argmax(drawdown)] > 0
            else 0.0
        )

        return Decimal(str(max_dd)), max_dd_pct

    def _calculate_calmar_ratio(
        self, total_return: Decimal, max_drawdown: Decimal
    ) -> float:
        """Calculate Calmar ratio.

        Args:
            total_return: Total return.
            max_drawdown: Maximum drawdown.

        Returns:
            Calmar ratio.
        """
        if max_drawdown == 0:
            return 0.0

        return float(total_return / max_drawdown)

    def _calculate_var_cvar(
        self,
        equity_curve: list[tuple[datetime, Decimal]],
        initial_capital: Decimal,
    ) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        """Calculate Value at Risk and Conditional VaR.

        Args:
            equity_curve: Equity curve.
            initial_capital: Initial capital.

        Returns:
            Tuple of (VaR_95, VaR_99, CVaR_95, CVaR_99).
        """
        if len(equity_curve) < 2:
            return Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0")

        # Calculate returns
        returns = []
        prev_equity = float(equity_curve[0][1])

        for _, equity in equity_curve[1:]:
            current_equity = float(equity)
            if prev_equity > 0:
                ret = (current_equity - prev_equity) / prev_equity
                returns.append(ret)
            prev_equity = current_equity

        if not returns:
            return Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0")

        # Calculate VaR (negative returns)
        negative_returns = [-r for r in returns if r < 0]
        if not negative_returns:
            return Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0")

        var_95 = Decimal(str(np.percentile(negative_returns, 95))) * initial_capital
        var_99 = Decimal(str(np.percentile(negative_returns, 99))) * initial_capital

        # Calculate CVaR (expected loss beyond VaR)
        cvar_95_threshold = np.percentile(negative_returns, 95)
        cvar_99_threshold = np.percentile(negative_returns, 99)

        cvar_95_losses = [r for r in negative_returns if r >= cvar_95_threshold]
        cvar_99_losses = [r for r in negative_returns if r >= cvar_99_threshold]

        cvar_95 = (
            Decimal(str(np.mean(cvar_95_losses))) * initial_capital
            if cvar_95_losses
            else Decimal("0")
        )
        cvar_99 = (
            Decimal(str(np.mean(cvar_99_losses))) * initial_capital
            if cvar_99_losses
            else Decimal("0")
        )

        return var_95, var_99, cvar_95, cvar_99

    def _calculate_distribution_stats(
        self, equity_curve: list[tuple[datetime, Decimal]]
    ) -> tuple[float, float]:
        """Calculate skewness and kurtosis of returns.

        Args:
            equity_curve: Equity curve.

        Returns:
            Tuple of (skewness, kurtosis).
        """
        if len(equity_curve) < 3:
            return 0.0, 0.0

        # Calculate returns
        returns = []
        prev_equity = float(equity_curve[0][1])

        for _, equity in equity_curve[1:]:
            current_equity = float(equity)
            if prev_equity > 0:
                ret = (current_equity - prev_equity) / prev_equity
                returns.append(ret)
            prev_equity = current_equity

        if len(returns) < 3:
            return 0.0, 0.0

        # Calculate skewness
        mean = np.mean(returns)
        std = np.std(returns)
        if std == 0:
            skewness = 0.0
        else:
            skewness = float(np.mean(((returns - mean) / std) ** 3))

        # Calculate kurtosis
        if std == 0:
            kurtosis = 0.0
        else:
            kurtosis = float(np.mean(((returns - mean) / std) ** 4) - 3.0)

        return skewness, kurtosis

    def _calculate_ulcer_index(
        self, equity_curve: list[tuple[datetime, Decimal]], initial_capital: Decimal
    ) -> float:
        """Calculate Ulcer Index.

        Args:
            equity_curve: Equity curve.
            initial_capital: Initial capital.

        Returns:
            Ulcer Index.
        """
        if len(equity_curve) < 2:
            return 0.0

        # Calculate drawdowns
        equities = [float(eq) for _, eq in equity_curve]
        running_max = np.maximum.accumulate(equities)
        drawdowns = []

        for i, (eq, max_eq) in enumerate(zip(equities, running_max)):
            if max_eq > 0:
                dd = ((max_eq - eq) / max_eq) * 100.0
                drawdowns.append(dd)

        if not drawdowns:
            return 0.0

        # Ulcer Index = sqrt of mean of squared drawdowns
        squared_drawdowns = [dd**2 for dd in drawdowns]
        ulcer_index = np.sqrt(np.mean(squared_drawdowns))

        return float(ulcer_index)

    def _calculate_recovery_factor(
        self, total_return: Decimal, max_drawdown: Decimal
    ) -> float:
        """Calculate Recovery Factor.

        Args:
            total_return: Total return.
            max_drawdown: Maximum drawdown.

        Returns:
            Recovery Factor.
        """
        if max_drawdown == 0:
            return 0.0

        return float(total_return / max_drawdown)
    
    def _calculate_kelly_utilization(self, trades: list["TradeRecord"]) -> float:
        """Calculate average Kelly utilization (actual size / optimal Kelly size).
        
        Args:
            trades: List of trade records.
            
        Returns:
            Average Kelly utilization ratio (0.0-1.0).
        """
        if not trades:
            return 0.0
        
        # If trades have kelly_fraction and actual position size, compare them
        utilizations = []
        for trade in trades:
            if hasattr(trade, 'kelly_fraction') and trade.kelly_fraction and trade.kelly_fraction > 0:
                # Simplified: assume full Kelly utilization if kelly_fraction exists
                # In practice, compare actual_size / (kelly_fraction * capital)
                utilizations.append(1.0)
            else:
                utilizations.append(0.0)
        
        if not utilizations:
            return 0.0
        
        return sum(utilizations) / len(utilizations)
    
    def _calculate_kelly_calibration_accuracy(self, trades: list["TradeRecord"]) -> float:
        """Calculate Kelly calibration accuracy (predicted vs actual outcomes).
        
        Args:
            trades: List of trade records.
            
        Returns:
            Calibration accuracy (correlation coefficient, 0.0-1.0).
        """
        if not trades:
            return 0.0
        
        # Need predicted probabilities and actual outcomes to calculate calibration
        # Simplified: return 0 if no calibration data available
        predictions = []
        outcomes = []
        
        for trade in trades:
            if hasattr(trade, 'predicted_probability') and trade.predicted_probability is not None:
                predictions.append(float(trade.predicted_probability))
                # Outcome is 1 if profitable, 0 otherwise
                outcome = 1.0 if trade.realized_pnl and trade.realized_pnl > 0 else 0.0
                outcomes.append(outcome)
        
        if len(predictions) < 2:
            return 0.0
        
        # Simple correlation (Pearson)
        try:
            import numpy as np
            corr = np.corrcoef(predictions, outcomes)[0, 1]
            if np.isnan(corr):
                return 0.0
            return float(max(0.0, corr))  # Return 0 for negative correlation
        except (ValueError, TypeError, IndexError, FloatingPointError):
            return 0.0