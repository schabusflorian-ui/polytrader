"""
Monte Carlo simulation for backtesting.

Tests strategy robustness under random variations using bootstrap resampling
and randomized execution parameters.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.backtest.results import BacktestResult, TradeRecord
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class MonteCarloIteration:
    """Results from a single Monte Carlo iteration."""

    final_equity: Decimal
    total_return: Decimal
    sharpe_ratio: float
    max_drawdown: Decimal
    total_trades: int
    win_rate: float


@dataclass
class MonteCarloResult:
    """Results from Monte Carlo simulation."""

    iterations: list[MonteCarloIteration] = field(default_factory=list)
    
    # Percentile statistics
    p5_final_equity: Decimal = Decimal("0")
    p50_final_equity: Decimal = Decimal("0")
    p95_final_equity: Decimal = Decimal("0")
    
    p5_return: Decimal = Decimal("0")
    p50_return: Decimal = Decimal("0")
    p95_return: Decimal = Decimal("0")
    
    p5_sharpe: float = 0.0
    p50_sharpe: float = 0.0
    p95_sharpe: float = 0.0
    
    # Risk metrics
    risk_of_ruin: float = 0.0
    """Probability of equity dropping below ruin threshold."""
    
    expected_max_drawdown: Decimal = Decimal("0")
    worst_case_drawdown: Decimal = Decimal("0")
    
    # Distribution statistics
    mean_return: Decimal = Decimal("0")
    std_return: Decimal = Decimal("0")
    skewness: float = 0.0
    kurtosis: float = 0.0


class MonteCarloSimulator:
    """Monte Carlo simulation for strategy robustness testing."""

    def __init__(
        self,
        randomize_slippage: bool = True,
        randomize_fees: bool = True,
        randomize_fills: bool = True,
        slippage_std: float = 0.1,
        fee_std: float = 0.05,
    ) -> None:
        """Initialize Monte Carlo simulator.

        Args:
            randomize_slippage: Randomize slippage in each iteration.
            randomize_fees: Randomize fees in each iteration.
            randomize_fills: Randomize fill timing/partial fills.
            slippage_std: Standard deviation for slippage randomization (as fraction).
            fee_std: Standard deviation for fee randomization (as fraction).
        """
        self.randomize_slippage = randomize_slippage
        self.randomize_fees = randomize_fees
        self.randomize_fills = randomize_fills
        self.slippage_std = slippage_std
        self.fee_std = fee_std

    def run_monte_carlo(
        self,
        backtest_result: BacktestResult,
        iterations: int = 1000,
        ruin_threshold: Optional[Decimal] = None,
        random_seed: Optional[int] = None,
    ) -> MonteCarloResult:
        """Run Monte Carlo simulation on backtest results.

        Args:
            backtest_result: Original backtest result to simulate.
            iterations: Number of Monte Carlo iterations.
            ruin_threshold: Equity threshold for risk of ruin (defaults to 10% of initial).
            random_seed: Random seed for reproducibility.

        Returns:
            MonteCarloResult with percentile statistics and risk metrics.
        """
        if random_seed is not None:
            np.random.seed(random_seed)

        if ruin_threshold is None:
            ruin_threshold = backtest_result.initial_capital * Decimal("0.1")

        logger.info(
            "monte_carlo_started",
            iterations=iterations,
            initial_capital=str(backtest_result.initial_capital),
            ruin_threshold=str(ruin_threshold),
        )

        mc_iterations = []

        for i in range(iterations):
            if (i + 1) % 100 == 0:
                logger.debug("monte_carlo_progress", iteration=i + 1, total=iterations)

            iteration = self._run_single_iteration(backtest_result, ruin_threshold)
            mc_iterations.append(iteration)

        # Calculate statistics
        result = self._calculate_statistics(
            mc_iterations, backtest_result.initial_capital, ruin_threshold
        )

        logger.info(
            "monte_carlo_completed",
            iterations=iterations,
            p50_return=str(result.p50_return),
            risk_of_ruin=result.risk_of_ruin,
        )

        return result

    def _run_single_iteration(
        self,
        backtest_result: BacktestResult,
        ruin_threshold: Decimal,
    ) -> MonteCarloIteration:
        """Run a single Monte Carlo iteration.

        Args:
            backtest_result: Original backtest result.
            ruin_threshold: Ruin threshold.

        Returns:
            MonteCarloIteration with results.
        """
        # Bootstrap resample trades
        trades = backtest_result.trades
        if not trades:
            # No trades - return original result
            return MonteCarloIteration(
                final_equity=backtest_result.final_equity,
                total_return=backtest_result.total_return,
                sharpe_ratio=backtest_result.sharpe_ratio,
                max_drawdown=backtest_result.max_drawdown,
                total_trades=0,
                win_rate=0.0,
            )

        # Resample trades with replacement
        n_trades = len(trades)
        resampled_indices = np.random.choice(n_trades, size=n_trades, replace=True)
        resampled_trades = [trades[i] for i in resampled_indices]

        # Calculate equity curve with randomized parameters
        equity_curve = self._simulate_equity_curve(
            backtest_result.initial_capital,
            resampled_trades,
            backtest_result.equity_curve,
        )

        # Calculate metrics
        final_equity = equity_curve[-1][1] if equity_curve else backtest_result.initial_capital
        total_return = final_equity - backtest_result.initial_capital

        # Calculate Sharpe ratio (simplified)
        returns = self._calculate_returns(equity_curve)
        sharpe_ratio = self._calculate_sharpe_from_returns(returns)

        # Calculate max drawdown
        max_drawdown = self._calculate_max_drawdown_from_equity(equity_curve)

        # Calculate win rate
        winning_trades = sum(1 for t in resampled_trades if t.is_winning and t.exit_time)
        total_closed_trades = sum(1 for t in resampled_trades if t.exit_time)
        win_rate = winning_trades / total_closed_trades if total_closed_trades > 0 else 0.0

        return MonteCarloIteration(
            final_equity=final_equity,
            total_return=total_return,
            sharpe_ratio=sharpe_ratio,
            max_drawdown=max_drawdown,
            total_trades=len(resampled_trades),
            win_rate=win_rate,
        )

    def _simulate_equity_curve(
        self,
        initial_capital: Decimal,
        trades: list[TradeRecord],
        original_equity_curve: list[tuple[datetime, Decimal]],
    ) -> list[tuple[datetime, Decimal]]:
        """Simulate equity curve with randomized parameters.

        Args:
            initial_capital: Starting capital.
            trades: Resampled trades.
            original_equity_curve: Original equity curve for timing.

        Returns:
            Simulated equity curve.
        """
        equity = initial_capital
        equity_curve = []

        # Use original timestamps if available
        timestamps = [ts for ts, _ in original_equity_curve] if original_equity_curve else []

        for i, trade in enumerate(trades):
            # Randomize slippage and fees
            base_pnl = trade.pnl
            base_fee = trade.fee

            if self.randomize_slippage:
                slippage_multiplier = np.random.normal(1.0, self.slippage_std)
                slippage_multiplier = max(0.5, min(2.0, slippage_multiplier))  # Clamp
                base_pnl = base_pnl * Decimal(str(slippage_multiplier))

            if self.randomize_fees:
                fee_multiplier = np.random.normal(1.0, self.fee_std)
                fee_multiplier = max(0.5, min(2.0, fee_multiplier))  # Clamp
                adjusted_fee = base_fee * Decimal(str(fee_multiplier))
            else:
                adjusted_fee = base_fee

            # Update equity
            if trade.exit_time:  # Only count closed trades
                equity += base_pnl - adjusted_fee

            # Record equity
            if timestamps and i < len(timestamps):
                equity_curve.append((timestamps[i], equity))
            else:
                # Fallback timestamp
                timestamp = trade.exit_time or trade.entry_time
                equity_curve.append((timestamp, equity))

        return equity_curve

    def _calculate_returns(
        self, equity_curve: list[tuple[datetime, Decimal]]
    ) -> list[float]:
        """Calculate returns from equity curve.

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

    def _calculate_sharpe_from_returns(self, returns: list[float]) -> float:
        """Calculate Sharpe ratio from returns.

        Args:
            returns: List of returns.

        Returns:
            Sharpe ratio.
        """
        if not returns or len(returns) < 2:
            return 0.0

        mean_return = np.mean(returns)
        std_return = np.std(returns)

        if std_return == 0:
            return 0.0

        # Annualized Sharpe (assuming daily returns)
        annualized_sharpe = (mean_return / std_return) * np.sqrt(252)

        return float(annualized_sharpe)

    def _calculate_max_drawdown_from_equity(
        self, equity_curve: list[tuple[datetime, Decimal]]
    ) -> Decimal:
        """Calculate max drawdown from equity curve.

        Args:
            equity_curve: Equity curve.

        Returns:
            Maximum drawdown.
        """
        if not equity_curve:
            return Decimal("0")

        equities = [float(eq) for _, eq in equity_curve]
        running_max = np.maximum.accumulate(equities)
        drawdowns = running_max - equities

        max_dd = float(np.max(drawdowns)) if len(drawdowns) > 0 else 0.0

        return Decimal(str(max_dd))

    def _calculate_statistics(
        self,
        iterations: list[MonteCarloIteration],
        initial_capital: Decimal,
        ruin_threshold: Decimal,
    ) -> MonteCarloResult:
        """Calculate statistics from Monte Carlo iterations.

        Args:
            iterations: List of Monte Carlo iterations.
            initial_capital: Initial capital.
            ruin_threshold: Ruin threshold.

        Returns:
            MonteCarloResult with statistics.
        """
        if not iterations:
            return MonteCarloResult()

        # Extract metrics
        final_equities = [float(it.final_equity) for it in iterations]
        returns = [float(it.total_return) for it in iterations]
        sharpes = [it.sharpe_ratio for it in iterations]
        drawdowns = [float(it.max_drawdown) for it in iterations]

        # Calculate percentiles
        p5_final_equity = Decimal(str(np.percentile(final_equities, 5)))
        p50_final_equity = Decimal(str(np.percentile(final_equities, 50)))
        p95_final_equity = Decimal(str(np.percentile(final_equities, 95)))

        p5_return = Decimal(str(np.percentile(returns, 5)))
        p50_return = Decimal(str(np.percentile(returns, 50)))
        p95_return = Decimal(str(np.percentile(returns, 95)))

        p5_sharpe = float(np.percentile(sharpes, 5))
        p50_sharpe = float(np.percentile(sharpes, 50))
        p95_sharpe = float(np.percentile(sharpes, 95))

        # Calculate risk of ruin
        ruin_count = sum(1 for eq in final_equities if eq < float(ruin_threshold))
        risk_of_ruin = ruin_count / len(iterations)

        # Calculate drawdown statistics
        expected_max_drawdown = Decimal(str(np.mean(drawdowns)))
        worst_case_drawdown = Decimal(str(np.percentile(drawdowns, 95)))

        # Distribution statistics
        mean_return = Decimal(str(np.mean(returns)))
        std_return = Decimal(str(np.std(returns)))
        skewness = float(self._calculate_skewness(returns))
        kurtosis = float(self._calculate_kurtosis(returns))

        return MonteCarloResult(
            iterations=iterations,
            p5_final_equity=p5_final_equity,
            p50_final_equity=p50_final_equity,
            p95_final_equity=p95_final_equity,
            p5_return=p5_return,
            p50_return=p50_return,
            p95_return=p95_return,
            p5_sharpe=p5_sharpe,
            p50_sharpe=p50_sharpe,
            p95_sharpe=p95_sharpe,
            risk_of_ruin=risk_of_ruin,
            expected_max_drawdown=expected_max_drawdown,
            worst_case_drawdown=worst_case_drawdown,
            mean_return=mean_return,
            std_return=std_return,
            skewness=skewness,
            kurtosis=kurtosis,
        )

    def _calculate_skewness(self, returns: list[float]) -> float:
        """Calculate skewness of returns.

        Args:
            returns: List of returns.

        Returns:
            Skewness.
        """
        if len(returns) < 3:
            return 0.0

        return float(
            (3 * (np.mean(returns) - np.median(returns))) / np.std(returns)
            if np.std(returns) > 0
            else 0.0
        )

    def _calculate_kurtosis(self, returns: list[float]) -> float:
        """Calculate kurtosis of returns.

        Args:
            returns: List of returns.

        Returns:
            Kurtosis.
        """
        if len(returns) < 4:
            return 0.0

        try:
            from scipy import stats
            return float(stats.kurtosis(returns))
        except ImportError:
            # Fallback: manual calculation
            mean = np.mean(returns)
            std = np.std(returns)
            if std == 0:
                return 0.0
            n = len(returns)
            kurt = np.mean(((returns - mean) / std) ** 4) - 3.0
            return float(kurt)

    def calculate_risk_of_ruin(
        self,
        equity_curves: list[list[tuple[datetime, Decimal]]],
        ruin_threshold: Decimal,
    ) -> float:
        """Calculate risk of ruin from equity curves.

        Args:
            equity_curves: List of equity curves from Monte Carlo iterations.
            ruin_threshold: Equity threshold for ruin.

        Returns:
            Probability of ruin (0.0 to 1.0).
        """
        if not equity_curves:
            return 0.0

        ruin_count = 0
        for curve in equity_curves:
            min_equity = min(eq for _, eq in curve) if curve else Decimal("0")
            if min_equity < ruin_threshold:
                ruin_count += 1

        return ruin_count / len(equity_curves)

    def generate_percentile_report(self, result: MonteCarloResult) -> str:
        """Generate percentile-based report.

        Args:
            result: MonteCarloResult to report on.

        Returns:
            Formatted text report.
        """
        report_lines = []
        report_lines.append("=" * 80)
        report_lines.append("MONTE CARLO SIMULATION REPORT")
        report_lines.append("=" * 80)
        report_lines.append("")

        # Percentile statistics
        report_lines.append("PERCENTILE STATISTICS")
        report_lines.append("-" * 80)
        report_lines.append(f"Final Equity:")
        report_lines.append(f"  5th Percentile: ${result.p5_final_equity:,.2f}")
        report_lines.append(f"  50th Percentile: ${result.p50_final_equity:,.2f}")
        report_lines.append(f"  95th Percentile: ${result.p95_final_equity:,.2f}")
        report_lines.append("")

        report_lines.append(f"Total Return:")
        report_lines.append(f"  5th Percentile: ${result.p5_return:,.2f}")
        report_lines.append(f"  50th Percentile: ${result.p50_return:,.2f}")
        report_lines.append(f"  95th Percentile: ${result.p95_return:,.2f}")
        report_lines.append("")

        report_lines.append(f"Sharpe Ratio:")
        report_lines.append(f"  5th Percentile: {result.p5_sharpe:.2f}")
        report_lines.append(f"  50th Percentile: {result.p50_sharpe:.2f}")
        report_lines.append(f"  95th Percentile: {result.p95_sharpe:.2f}")
        report_lines.append("")

        # Risk metrics
        report_lines.append("RISK METRICS")
        report_lines.append("-" * 80)
        report_lines.append(f"Risk of Ruin: {result.risk_of_ruin:.2%}")
        report_lines.append(f"Expected Max Drawdown: ${result.expected_max_drawdown:,.2f}")
        report_lines.append(f"Worst Case Drawdown (95th): ${result.worst_case_drawdown:,.2f}")
        report_lines.append("")

        # Distribution statistics
        report_lines.append("DISTRIBUTION STATISTICS")
        report_lines.append("-" * 80)
        report_lines.append(f"Mean Return: ${result.mean_return:,.2f}")
        report_lines.append(f"Std Return: ${result.std_return:,.2f}")
        report_lines.append(f"Skewness: {result.skewness:.2f}")
        report_lines.append(f"Kurtosis: {result.kurtosis:.2f}")
        report_lines.append("")

        report_lines.append("=" * 80)

        return "\n".join(report_lines)
