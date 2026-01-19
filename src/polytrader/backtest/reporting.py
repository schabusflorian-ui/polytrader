"""
Backtest reporting and visualization.

Generates human-readable reports with charts and statistics.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from polytrader.backtest.results import BacktestResult
from polytrader.backtest.monte_carlo import MonteCarloResult
from polytrader.backtest.optimization import OptimizationResult
from polytrader.backtest.comparison import StrategyComparison

logger = None  # Will be initialized on first use


def _get_logger():
    """Lazy import logger to avoid circular dependencies."""
    global logger
    if logger is None:
        from polytrader.core.logging import get_logger

        logger = get_logger(__name__)
    return logger


def generate_report(result: BacktestResult) -> str:
    """Generate text report from backtest results.

    Args:
        result: BacktestResult object.

    Returns:
        Formatted text report.
    """
    report_lines = []
    report_lines.append("=" * 80)
    report_lines.append("BACKTEST REPORT")
    report_lines.append("=" * 80)
    report_lines.append("")

    # Summary
    report_lines.append("SUMMARY")
    report_lines.append("-" * 80)
    report_lines.append(f"Period: {result.start_date.date()} to {result.end_date.date()}")
    report_lines.append(f"Initial Capital: ${result.initial_capital:,.2f}")
    report_lines.append(f"Final Equity: ${result.final_equity:,.2f}")
    report_lines.append(f"Total Return: ${result.total_return:,.2f} ({result.total_return_pct:.2f}%)")
    report_lines.append("")

    # Performance Metrics
    report_lines.append("PERFORMANCE METRICS")
    report_lines.append("-" * 80)
    report_lines.append(f"Sharpe Ratio: {result.sharpe_ratio:.2f}")
    report_lines.append(f"Sortino Ratio: {result.sortino_ratio:.2f}")
    report_lines.append(f"Max Drawdown: ${result.max_drawdown:,.2f} ({result.max_drawdown_pct:.2f}%)")
    report_lines.append(f"Profit Factor: {result.profit_factor:.2f}")
    report_lines.append(f"Calmar Ratio: {result.calmar_ratio:.2f}")
    report_lines.append("")

    # Trade Statistics
    report_lines.append("TRADE STATISTICS")
    report_lines.append("-" * 80)
    report_lines.append(f"Total Trades: {result.total_trades}")
    report_lines.append(f"Winning Trades: {result.winning_trades}")
    report_lines.append(f"Losing Trades: {result.losing_trades}")
    report_lines.append(f"Win Rate: {result.win_rate:.2%}")
    report_lines.append(f"Average Win: ${result.average_win:,.2f}")
    report_lines.append(f"Average Loss: ${result.average_loss:,.2f}")
    report_lines.append(f"Total P&L: ${result.total_pnl:,.2f}")
    report_lines.append(f"Total Fees: ${result.total_fees:,.2f}")
    
    if result.resolutions_processed > 0:
        report_lines.append(f"Resolutions Processed: {result.resolutions_processed}")
        report_lines.append(f"Resolution P&L: ${result.resolution_pnl:,.2f}")
    report_lines.append("")

    return "\n".join(report_lines)


def generate_html_report(result: BacktestResult, filepath: Optional[str] = None) -> str:
    """Generate HTML report with charts.

    Args:
        result: BacktestResult object.
        filepath: Optional file path to save report.

    Returns:
        HTML report string.
    """
    html = []
    html.append("<!DOCTYPE html>")
    html.append("<html>")
    html.append("<head>")
    html.append('<meta charset="UTF-8">')
    html.append("<title>Backtest Report</title>")
    html.append('<style>')
    html.append('body { font-family: Arial, sans-serif; margin: 20px; }')
    html.append('h1 { color: #333; }')
    html.append('h2 { color: #666; margin-top: 30px; }')
    html.append('table { border-collapse: collapse; width: 100%; margin: 20px 0; }')
    html.append('th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }')
    html.append('th { background-color: #f2f2f2; }')
    html.append('</style>')
    html.append("</head>")
    html.append("<body>")

    html.append("<h1>Backtest Report</h1>")

    # Summary
    html.append("<h2>Summary</h2>")
    html.append("<table>")
    html.append(f"<tr><th>Period</th><td>{result.start_date.date()} to {result.end_date.date()}</td></tr>")
    html.append(f"<tr><th>Initial Capital</th><td>${result.initial_capital:,.2f}</td></tr>")
    html.append(f"<tr><th>Final Equity</th><td>${result.final_equity:,.2f}</td></tr>")
    html.append(f"<tr><th>Total Return</th><td>${result.total_return:,.2f} ({result.total_return_pct:.2f}%)</td></tr>")
    if result.resolutions_processed > 0:
        html.append(f"<tr><th>Resolutions Processed</th><td>{result.resolutions_processed}</td></tr>")
        html.append(f"<tr><th>Resolution P&L</th><td>${result.resolution_pnl:,.2f}</td></tr>")
    html.append("</table>")

    # Performance Metrics
    html.append("<h2>Performance Metrics</h2>")
    html.append("<table>")
    html.append(f"<tr><th>Sharpe Ratio</th><td>{result.sharpe_ratio:.2f}</td></tr>")
    html.append(f"<tr><th>Sortino Ratio</th><td>{result.sortino_ratio:.2f}</td></tr>")
    html.append(f"<tr><th>Max Drawdown</th><td>${result.max_drawdown:,.2f} ({result.max_drawdown_pct:.2f}%)</td></tr>")
    html.append(f"<tr><th>Profit Factor</th><td>{result.profit_factor:.2f}</td></tr>")
    html.append(f"<tr><th>Calmar Ratio</th><td>{result.calmar_ratio:.2f}</td></tr>")
    html.append("</table>")

    # Trade Statistics
    html.append("<h2>Trade Statistics</h2>")
    html.append("<table>")
    html.append(f"<tr><th>Total Trades</th><td>{result.total_trades}</td></tr>")
    html.append(f"<tr><th>Winning Trades</th><td>{result.winning_trades}</td></tr>")
    html.append(f"<tr><th>Losing Trades</th><td>{result.losing_trades}</td></tr>")
    html.append(f"<tr><th>Win Rate</th><td>{result.win_rate:.2%}</td></tr>")
    html.append(f"<tr><th>Average Win</th><td>${result.average_win:,.2f}</td></tr>")
    html.append(f"<tr><th>Average Loss</th><td>${result.average_loss:,.2f}</td></tr>")
    html.append(f"<tr><th>Total P&L</th><td>${result.total_pnl:,.2f}</td></tr>")
    html.append(f"<tr><th>Total Fees</th><td>${result.total_fees:,.2f}</td></tr>")
    html.append("</table>")

    # Strategy Performance
    if result.strategy_performance:
        html.append("<h2>Strategy Performance</h2>")
        html.append("<table>")
        html.append("<tr><th>Strategy</th><th>Trades</th><th>Win Rate</th><th>Total P&L</th><th>Avg P&L</th></tr>")
        for strategy_name, perf in result.strategy_performance.items():
            html.append(f"<tr>")
            html.append(f"<td>{strategy_name}</td>")
            html.append(f"<td>{perf.total_trades}</td>")
            html.append(f"<td>{perf.win_rate:.2%}</td>")
            html.append(f"<td>${perf.total_pnl:,.2f}</td>")
            html.append(f"<td>${perf.average_pnl:,.2f}</td>")
            html.append("</tr>")
        html.append("</table>")

    html.append("</body>")
    html.append("</html>")

    html_content = "\n".join(html)
    
    # Write to file if filepath provided
    if filepath:
        from pathlib import Path
        Path(filepath).parent.mkdir(parents=True, exist_ok=True)
        with open(filepath, "w") as f:
            f.write(html_content)
        _get_logger().info("html_report_generated", filepath=filepath)

    return html_content


def plot_equity_curve(result: BacktestResult) -> Optional[object]:
    """Plot equity curve chart.

    Args:
        result: BacktestResult object.

    Returns:
        Matplotlib figure or None if matplotlib not available.
    """
    try:
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
    except ImportError:
        _get_logger().warning("matplotlib_not_available", message="Cannot generate charts without matplotlib")
        return None

    if not result.equity_curve:
        return None

    # Extract data
    timestamps = [ts for ts, _ in result.equity_curve]
    equities = [float(eq) for _, eq in result.equity_curve]

    # Create figure
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(timestamps, equities, linewidth=2, label="Equity")
    ax.axhline(y=float(result.initial_capital), color="r", linestyle="--", label="Initial Capital")
    ax.set_xlabel("Date")
    ax.set_ylabel("Equity ($)")
    ax.set_title("Equity Curve")
    ax.legend()
    ax.grid(True, alpha=0.3)

    # Format x-axis dates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
    plt.xticks(rotation=45)
    plt.tight_layout()

    return fig


def plot_drawdown(result: BacktestResult) -> Optional[object]:
    """Plot drawdown chart.

    Args:
        result: BacktestResult object.

    Returns:
        Matplotlib figure or None if matplotlib not available.
    """
    try:
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
        import numpy as np
    except ImportError:
        _get_logger().warning("matplotlib_not_available", message="Cannot generate charts without matplotlib")
        return None

    if not result.equity_curve:
        return None

    # Extract data
    timestamps = [ts for ts, _ in result.equity_curve]
    equities = np.array([float(eq) for _, eq in result.equity_curve])

    # Calculate drawdown
    running_max = np.maximum.accumulate(equities)
    drawdown = running_max - equities
    drawdown_pct = (drawdown / running_max) * 100.0

    # Create figure
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.fill_between(timestamps, 0, -drawdown_pct, alpha=0.3, color="red", label="Drawdown")
    ax.plot(timestamps, -drawdown_pct, linewidth=2, color="red")
    ax.set_xlabel("Date")
    ax.set_ylabel("Drawdown (%)")
    ax.set_title("Drawdown Chart")
    ax.legend()
    ax.grid(True, alpha=0.3)

    # Format x-axis dates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
    plt.xticks(rotation=45)
    plt.tight_layout()

    return fig


def plot_trade_distribution(result: BacktestResult) -> Optional[object]:
    """Plot P&L distribution chart.

    Args:
        result: BacktestResult object.

    Returns:
        Matplotlib figure or None if matplotlib not available.
    """
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        _get_logger().warning("matplotlib_not_available", message="Cannot generate charts without matplotlib")
        return None

    if not result.trades:
        return None

    # Extract P&L values
    pnls = [float(trade.pnl) for trade in result.trades if trade.exit_time is not None]

    if not pnls:
        return None

    # Create figure
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.hist(pnls, bins=30, edgecolor="black", alpha=0.7)
    ax.axvline(x=0, color="r", linestyle="--", linewidth=2, label="Break Even")
    ax.set_xlabel("P&L ($)")
    ax.set_ylabel("Frequency")
    ax.set_title("Trade P&L Distribution")
    ax.legend()
    ax.grid(True, alpha=0.3)
    plt.tight_layout()

    return fig


def plot_strategy_comparison(comparison: StrategyComparison) -> Optional[object]:
    """Plot strategy comparison charts.

    Args:
        comparison: StrategyComparison object.

    Returns:
        Matplotlib figure or None if matplotlib not available.
    """
    try:
        import matplotlib.pyplot as plt
        import numpy as np
    except ImportError:
        _get_logger().warning("matplotlib_not_available", message="Cannot generate charts without matplotlib")
        return None

    if not comparison.results:
        return None

    # Create figure with subplots
    fig, axes = plt.subplots(2, 2, figsize=(16, 12))

    # 1. Equity curves overlaid
    ax1 = axes[0, 0]
    for i, result in enumerate(comparison.results):
        if result.equity_curve:
            timestamps = [ts for ts, _ in result.equity_curve]
            equities = [float(eq) for _, eq in result.equity_curve]
            strategy_name = result.strategies_tested[0] if result.strategies_tested else f"Strategy_{i}"
            ax1.plot(timestamps, equities, label=strategy_name, linewidth=2)
    ax1.set_xlabel("Date")
    ax1.set_ylabel("Equity ($)")
    ax1.set_title("Equity Curves Comparison")
    ax1.legend()
    ax1.grid(True, alpha=0.3)

    # 2. Metric bar chart (Sharpe Ratio)
    ax2 = axes[0, 1]
    if "sharpe_ratio" in comparison.comparison_metrics:
        strategies = list(comparison.comparison_metrics["sharpe_ratio"].keys())
        values = list(comparison.comparison_metrics["sharpe_ratio"].values())
        ax2.bar(strategies, values, alpha=0.7)
        ax2.set_ylabel("Sharpe Ratio")
        ax2.set_title("Sharpe Ratio Comparison")
        ax2.tick_params(axis="x", rotation=45)
        ax2.grid(True, alpha=0.3, axis="y")

    # 3. Metric bar chart (Total Return %)
    ax3 = axes[1, 0]
    if "total_return_pct" in comparison.comparison_metrics:
        strategies = list(comparison.comparison_metrics["total_return_pct"].keys())
        values = list(comparison.comparison_metrics["total_return_pct"].values())
        colors = ["green" if v > 0 else "red" for v in values]
        ax3.bar(strategies, values, alpha=0.7, color=colors)
        ax3.set_ylabel("Total Return (%)")
        ax3.set_title("Total Return Comparison")
        ax3.axhline(y=0, color="black", linestyle="--", linewidth=1)
        ax3.tick_params(axis="x", rotation=45)
        ax3.grid(True, alpha=0.3, axis="y")

    # 4. Metric bar chart (Max Drawdown %)
    ax4 = axes[1, 1]
    if "max_drawdown_pct" in comparison.comparison_metrics:
        strategies = list(comparison.comparison_metrics["max_drawdown_pct"].keys())
        values = list(comparison.comparison_metrics["max_drawdown_pct"].values())
        ax4.bar(strategies, values, alpha=0.7, color="red")
        ax4.set_ylabel("Max Drawdown (%)")
        ax4.set_title("Max Drawdown Comparison")
        ax4.tick_params(axis="x", rotation=45)
        ax4.grid(True, alpha=0.3, axis="y")

    plt.tight_layout()
    return fig


def plot_rolling_metrics(result: BacktestResult, window_days: int = 30) -> Optional[object]:
    """Plot rolling metrics over time.

    Args:
        result: BacktestResult object.
        window_days: Rolling window size in days.

    Returns:
        Matplotlib figure or None if matplotlib not available.
    """
    try:
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
        import numpy as np
        import pandas as pd
    except ImportError:
        _get_logger().warning("matplotlib_not_available", message="Cannot generate charts without matplotlib")
        return None

    if not result.equity_curve or len(result.equity_curve) < window_days:
        return None

    # Convert equity curve to DataFrame
    df = pd.DataFrame(
        [(ts, float(eq)) for ts, eq in result.equity_curve],
        columns=["timestamp", "equity"],
    )
    df.set_index("timestamp", inplace=True)

    # Calculate rolling returns
    df["returns"] = df["equity"].pct_change()
    df["rolling_sharpe"] = df["returns"].rolling(window=window_days).apply(
        lambda x: np.mean(x) / np.std(x) * np.sqrt(252) if np.std(x) > 0 else 0
    )
    df["rolling_return"] = df["returns"].rolling(window=window_days).sum() * 100

    # Calculate rolling win rate
    if result.trades:
        trades_df = pd.DataFrame(
            [
                (t.entry_time, float(t.pnl), t.is_winning)
                for t in result.trades
                if t.entry_time
            ],
            columns=["timestamp", "pnl", "is_winning"],
        )
        trades_df.set_index("timestamp", inplace=True)
        trades_df["rolling_win_rate"] = (
            trades_df["is_winning"].rolling(window=window_days).mean() * 100
        )
    else:
        trades_df = pd.DataFrame()

    # Create figure
    fig, axes = plt.subplots(3, 1, figsize=(12, 10))

    # Rolling Sharpe
    ax1 = axes[0]
    ax1.plot(df.index, df["rolling_sharpe"], linewidth=2, label="Rolling Sharpe")
    ax1.axhline(y=0, color="r", linestyle="--", linewidth=1)
    ax1.set_ylabel("Sharpe Ratio")
    ax1.set_title(f"Rolling Metrics (Window: {window_days} days)")
    ax1.legend()
    ax1.grid(True, alpha=0.3)

    # Rolling Return
    ax2 = axes[1]
    ax2.plot(df.index, df["rolling_return"], linewidth=2, label="Rolling Return %", color="green")
    ax2.axhline(y=0, color="r", linestyle="--", linewidth=1)
    ax2.set_ylabel("Return (%)")
    ax2.legend()
    ax2.grid(True, alpha=0.3)

    # Rolling Win Rate
    ax3 = axes[2]
    if not trades_df.empty:
        ax3.plot(trades_df.index, trades_df["rolling_win_rate"], linewidth=2, label="Rolling Win Rate %", color="blue")
        ax3.set_ylabel("Win Rate (%)")
        ax3.set_xlabel("Date")
        ax3.legend()
        ax3.grid(True, alpha=0.3)

    # Format x-axis dates
    for ax in axes:
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
        plt.setp(ax.xaxis.get_majorticklabels(), rotation=45)

    plt.tight_layout()
    return fig


def plot_monte_carlo_fan(monte_carlo_result: MonteCarloResult) -> Optional[object]:
    """Plot Monte Carlo simulation fan chart.

    Args:
        monte_carlo_result: MonteCarloResult object.

    Returns:
        Matplotlib figure or None if matplotlib not available.
    """
    try:
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
        import numpy as np
    except ImportError:
        _get_logger().warning("matplotlib_not_available", message="Cannot generate charts without matplotlib")
        return None

    if not monte_carlo_result.simulations or not monte_carlo_result.simulations[0].equity_curve:
        return None

    # Get timestamps from first simulation
    first_sim = monte_carlo_result.simulations[0]
    timestamps = [ts for ts, _ in first_sim.equity_curve]

    # Collect all equity curves
    all_equities = []
    for sim in monte_carlo_result.simulations:
        if sim.equity_curve:
            equities = [float(eq) for _, eq in sim.equity_curve]
            all_equities.append(equities)

    if not all_equities:
        return None

    # Calculate percentiles
    all_equities = np.array(all_equities)
    p5 = np.percentile(all_equities, 5, axis=0)
    p25 = np.percentile(all_equities, 25, axis=0)
    p50 = np.percentile(all_equities, 50, axis=0)
    p75 = np.percentile(all_equities, 75, axis=0)
    p95 = np.percentile(all_equities, 95, axis=0)

    # Create figure
    fig, ax = plt.subplots(figsize=(12, 6))
    
    # Fill between percentiles
    ax.fill_between(timestamps, p5, p95, alpha=0.2, color="blue", label="90% Confidence")
    ax.fill_between(timestamps, p25, p75, alpha=0.3, color="blue", label="50% Confidence")
    ax.plot(timestamps, p50, linewidth=2, color="blue", label="Median")
    
    ax.set_xlabel("Date")
    ax.set_ylabel("Equity ($)")
    ax.set_title("Monte Carlo Simulation Fan Chart")
    ax.legend()
    ax.grid(True, alpha=0.3)

    # Format x-axis dates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
    plt.xticks(rotation=45)
    plt.tight_layout()

    return fig


def plot_parameter_sensitivity(optimization_result: OptimizationResult) -> Optional[object]:
    """Plot parameter sensitivity heatmap.

    Args:
        optimization_result: OptimizationResult object.

    Returns:
        Matplotlib figure or None if matplotlib not available.
    """
    try:
        import matplotlib.pyplot as plt
        import seaborn as sns
        import pandas as pd
    except ImportError:
        _get_logger().warning("matplotlib_not_available", message="Cannot generate charts without matplotlib")
        return None

    if not optimization_result.results:
        return None

    # Extract parameter combinations and Sharpe ratios
    data = []
    for result in optimization_result.results:
        params = result.get("parameters", {})
        sharpe = result.get("sharpe_ratio", 0.0)
        data.append({**params, "sharpe_ratio": sharpe})

    if not data:
        return None

    df = pd.DataFrame(data)

    # If we have 2 parameters, create heatmap
    param_cols = [col for col in df.columns if col != "sharpe_ratio"]
    if len(param_cols) == 2:
        pivot = df.pivot_table(
            values="sharpe_ratio",
            index=param_cols[0],
            columns=param_cols[1],
            aggfunc="mean",
        )

        fig, ax = plt.subplots(figsize=(10, 8))
        sns.heatmap(pivot, annot=True, fmt=".2f", cmap="RdYlGn", ax=ax)
        ax.set_title("Parameter Sensitivity Heatmap (Sharpe Ratio)")
        plt.tight_layout()
        return fig

    return None


def plot_benchmark_comparison(
    result: BacktestResult, benchmark_result: Optional[BacktestResult] = None
) -> Optional[object]:
    """Plot strategy vs benchmark comparison.

    Args:
        result: Strategy BacktestResult.
        benchmark_result: Benchmark BacktestResult (optional).

    Returns:
        Matplotlib figure or None if matplotlib not available.
    """
    try:
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
    except ImportError:
        _get_logger().warning("matplotlib_not_available", message="Cannot generate charts without matplotlib")
        return None

    if not result.equity_curve:
        return None

    # Create figure
    fig, ax = plt.subplots(figsize=(12, 6))

    # Plot strategy equity curve
    timestamps = [ts for ts, _ in result.equity_curve]
    equities = [float(eq) for _, eq in result.equity_curve]
    ax.plot(timestamps, equities, linewidth=2, label="Strategy", color="blue")

    # Plot benchmark if provided
    if benchmark_result and benchmark_result.equity_curve:
        bench_timestamps = [ts for ts, _ in benchmark_result.equity_curve]
        bench_equities = [float(eq) for _, eq in benchmark_result.equity_curve]
        ax.plot(bench_timestamps, bench_equities, linewidth=2, label="Benchmark", color="gray", linestyle="--")

    ax.axhline(y=float(result.initial_capital), color="r", linestyle=":", linewidth=1, label="Initial Capital")
    ax.set_xlabel("Date")
    ax.set_ylabel("Equity ($)")
    ax.set_title("Strategy vs Benchmark Comparison")
    ax.legend()
    ax.grid(True, alpha=0.3)

    # Format x-axis dates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
    plt.xticks(rotation=45)
    plt.tight_layout()

    return fig
