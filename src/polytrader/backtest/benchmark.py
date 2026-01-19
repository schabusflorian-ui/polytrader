"""
Benchmark comparison for backtesting.

Compares strategy performance against buy-and-hold and market indices.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

import numpy as np
import pandas as pd

from polytrader.backtest.data_provider import DataProvider
from polytrader.backtest.results import BacktestResult
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


@dataclass
class BenchmarkResult:
    """Results from benchmark calculation."""

    initial_capital: Decimal
    final_equity: Decimal
    total_return: Decimal
    total_return_pct: float
    equity_curve: list[tuple[datetime, Decimal]]
    returns: list[float]


@dataclass
class ComparisonResult:
    """Results from strategy vs benchmark comparison."""

    strategy_result: BacktestResult
    benchmark_result: BenchmarkResult
    
    # Relative metrics
    excess_return: Decimal
    excess_return_pct: float
    alpha: float
    beta: float
    information_ratio: float
    tracking_error: float
    
    # Rolling comparison
    rolling_correlation: list[tuple[datetime, float]]


class BenchmarkComparator:
    """Compares strategy performance against benchmarks."""

    def __init__(self, database: Optional[Database] = None) -> None:
        """Initialize benchmark comparator.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()
        self.data_provider = DataProvider(self.database)

    def calculate_buy_and_hold_return(
        self,
        market_id: str,
        outcome_id: str,
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
    ) -> BenchmarkResult:
        """Calculate buy-and-hold baseline return.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            start_date: Start date.
            end_date: End date.
            initial_capital: Starting capital.

        Returns:
            BenchmarkResult with buy-and-hold performance.
        """
        # Load OHLCV data
        from polytrader.core.types import Timeframe

        ohlcv_bars = self.data_provider.load_ohlcv_bars(
            market_id=market_id,
            outcome_id=outcome_id,
            start_date=start_date,
            end_date=end_date,
            timeframe=Timeframe.MINUTE_1,
        )

        if not ohlcv_bars:
            logger.warning(
                "no_ohlcv_data_for_benchmark",
                market_id=market_id,
                outcome_id=outcome_id,
            )
            return BenchmarkResult(
                initial_capital=initial_capital,
                final_equity=initial_capital,
                total_return=Decimal("0"),
                total_return_pct=0.0,
                equity_curve=[],
                returns=[],
            )

        # Get entry and exit prices
        entry_price = ohlcv_bars[0].close
        exit_price = ohlcv_bars[-1].close

        # Calculate buy-and-hold return
        # For Polymarket: if outcome wins, price goes to $1, else $0
        # For simplicity, use price change
        price_change = exit_price - entry_price
        total_return = (price_change / entry_price) * initial_capital if entry_price > 0 else Decimal("0")
        final_equity = initial_capital + total_return
        total_return_pct = float((total_return / initial_capital) * Decimal("100")) if initial_capital > 0 else 0.0

        # Build equity curve
        equity_curve = []
        for bar in ohlcv_bars:
            price_change_pct = (bar.close - entry_price) / entry_price if entry_price > 0 else Decimal("0")
            equity = initial_capital * (Decimal("1") + price_change_pct)
            equity_curve.append((bar.timestamp, equity))

        # Calculate returns
        returns = []
        prev_equity = float(initial_capital)
        for _, equity in equity_curve:
            if prev_equity > 0:
                ret = (float(equity) - prev_equity) / prev_equity
                returns.append(ret)
            prev_equity = float(equity)

        return BenchmarkResult(
            initial_capital=initial_capital,
            final_equity=final_equity,
            total_return=total_return,
            total_return_pct=total_return_pct,
            equity_curve=equity_curve,
            returns=returns,
        )

    def compare_to_benchmark(
        self,
        strategy_result: BacktestResult,
        benchmark_result: BenchmarkResult,
    ) -> ComparisonResult:
        """Compare strategy performance to benchmark.

        Args:
            strategy_result: Strategy backtest result.
            benchmark_result: Benchmark result.

        Returns:
            ComparisonResult with relative metrics.
        """
        # Calculate excess return
        excess_return = strategy_result.total_return - benchmark_result.total_return
        excess_return_pct = (
            float((excess_return / strategy_result.initial_capital) * Decimal("100"))
            if strategy_result.initial_capital > 0
            else 0.0
        )

        # Calculate alpha and beta
        strategy_returns = self._extract_returns(strategy_result.equity_curve)
        benchmark_returns = benchmark_result.returns

        alpha, beta = self.calculate_alpha_beta(strategy_returns, benchmark_returns)

        # Calculate information ratio and tracking error
        excess_returns = [
            s - b
            for s, b in zip(strategy_returns, benchmark_returns)
            if len(strategy_returns) == len(benchmark_returns)
        ]

        if len(excess_returns) > 1:
            tracking_error = float(np.std(excess_returns))
            mean_excess_return = float(np.mean(excess_returns))
            information_ratio = (
                mean_excess_return / tracking_error if tracking_error > 0 else 0.0
            )
        else:
            tracking_error = 0.0
            information_ratio = 0.0

        # Calculate rolling correlation
        rolling_correlation = self._calculate_rolling_correlation(
            strategy_result.equity_curve, benchmark_result.equity_curve
        )

        return ComparisonResult(
            strategy_result=strategy_result,
            benchmark_result=benchmark_result,
            excess_return=excess_return,
            excess_return_pct=excess_return_pct,
            alpha=alpha,
            beta=beta,
            information_ratio=information_ratio,
            tracking_error=tracking_error,
            rolling_correlation=rolling_correlation,
        )

    def calculate_alpha_beta(
        self, strategy_returns: list[float], benchmark_returns: list[float]
    ) -> tuple[float, float]:
        """Calculate alpha and beta.

        Args:
            strategy_returns: Strategy returns.
            benchmark_returns: Benchmark returns.

        Returns:
            Tuple of (alpha, beta).
        """
        if len(strategy_returns) != len(benchmark_returns) or len(strategy_returns) < 2:
            return 0.0, 0.0

        # Calculate beta: covariance / variance of benchmark
        strategy_arr = np.array(strategy_returns)
        benchmark_arr = np.array(benchmark_returns)

        covariance = np.cov(strategy_arr, benchmark_arr)[0, 1]
        benchmark_variance = np.var(benchmark_arr)

        if benchmark_variance == 0:
            beta = 0.0
        else:
            beta = float(covariance / benchmark_variance)

        # Calculate alpha: mean(strategy) - beta * mean(benchmark)
        mean_strategy = np.mean(strategy_arr)
        mean_benchmark = np.mean(benchmark_arr)
        alpha = float(mean_strategy - beta * mean_benchmark)

        return alpha, beta

    def _extract_returns(
        self, equity_curve: list[tuple[datetime, Decimal]]
    ) -> list[float]:
        """Extract returns from equity curve.

        Args:
            equity_curve: Equity curve.

        Returns:
            List of returns.
        """
        if len(equity_curve) < 2:
            return []

        returns = []
        prev_equity = float(equity_curve[0][1])

        for _, equity in equity_curve[1:]:
            current_equity = float(equity)
            if prev_equity > 0:
                ret = (current_equity - prev_equity) / prev_equity
                returns.append(ret)
            prev_equity = current_equity

        return returns

    def _calculate_rolling_correlation(
        self,
        strategy_curve: list[tuple[datetime, Decimal]],
        benchmark_curve: list[tuple[datetime, Decimal]],
        window: int = 20,
    ) -> list[tuple[datetime, float]]:
        """Calculate rolling correlation between strategy and benchmark.

        Args:
            strategy_curve: Strategy equity curve.
            benchmark_curve: Benchmark equity curve.
            window: Rolling window size.

        Returns:
            List of (timestamp, correlation) tuples.
        """
        if len(strategy_curve) < window or len(benchmark_curve) < window:
            return []

        # Align curves by timestamp
        strategy_dict = {ts: eq for ts, eq in strategy_curve}
        benchmark_dict = {ts: eq for ts, eq in benchmark_curve}

        common_timestamps = sorted(set(strategy_dict.keys()) & set(benchmark_dict.keys()))

        if len(common_timestamps) < window:
            return []

        # Calculate returns
        strategy_returns = []
        benchmark_returns = []

        for i in range(1, len(common_timestamps)):
            ts_prev = common_timestamps[i - 1]
            ts_curr = common_timestamps[i]

            strat_prev = float(strategy_dict[ts_prev])
            strat_curr = float(strategy_dict[ts_curr])
            bench_prev = float(benchmark_dict[ts_prev])
            bench_curr = float(benchmark_dict[ts_curr])

            if strat_prev > 0 and bench_prev > 0:
                strat_ret = (strat_curr - strat_prev) / strat_prev
                bench_ret = (bench_curr - bench_prev) / bench_prev
                strategy_returns.append(strat_ret)
                benchmark_returns.append(bench_ret)

        # Calculate rolling correlation
        rolling_corr = []
        for i in range(window, len(strategy_returns)):
            window_strat = strategy_returns[i - window : i]
            window_bench = benchmark_returns[i - window : i]

            if len(window_strat) == len(window_bench) and len(window_strat) > 1:
                corr = float(np.corrcoef(window_strat, window_bench)[0, 1])
                if not np.isnan(corr):
                    rolling_corr.append((common_timestamps[i], corr))

        return rolling_corr
