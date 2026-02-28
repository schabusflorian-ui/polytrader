"""
Batch backtest execution.

Enables running backtests on multiple markets/strategies systematically.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Optional

import yaml

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.results import BacktestResult
from polytrader.backtest.parallel import ParallelBacktestExecutor
from polytrader.backtest.comparison import compare_strategies, StrategyComparison
from polytrader.backtest.reporting import generate_html_report
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.risk.polymarket.kelly.config import KellyConfig

logger = get_logger(__name__)


@dataclass
class BatchBacktestConfig:
    """Configuration for batch backtest execution."""

    strategies: list[str]
    """List of strategy names to test."""
    
    markets: Optional[list[str]] = None
    """List of market IDs to test (None = all available markets)."""
    
    start_date: datetime = field(default_factory=lambda: datetime(2024, 1, 1))
    """Backtest start date."""
    
    end_date: datetime = field(default_factory=lambda: datetime(2024, 12, 31))
    """Backtest end date."""
    
    initial_capital: Decimal = Decimal("10000")
    """Initial capital for each backtest."""
    
    backtest_config: Optional[BacktestConfig] = None
    """Backtest configuration (slippage, fees, etc.)."""
    
    parallel: bool = True
    """Whether to run backtests in parallel."""
    
    max_workers: Optional[int] = None
    """Maximum number of parallel workers (None = auto)."""

    @classmethod
    def from_file(cls, filepath: str) -> "BatchBacktestConfig":
        """Load batch config from YAML/JSON file.

        Args:
            filepath: Path to config file.

        Returns:
            BatchBacktestConfig object.
        """
        path = Path(filepath)
        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {filepath}")

        with open(path) as f:
            if path.suffix in [".yaml", ".yml"]:
                data = yaml.safe_load(f)
            elif path.suffix == ".json":
                data = json.load(f)
            else:
                raise ValueError(f"Unsupported config format: {path.suffix}")

        # Build backtest config if present
        backtest_config = None
        if "backtest" in data:
            bt_data = data["backtest"]
            backtest_config = BacktestConfig(
                slippage_bps=bt_data.get("slippage_bps", 20),
                fee_rate=Decimal(str(bt_data.get("fee_rate", 0.025))),
                gas_fee_per_trade=Decimal(str(bt_data.get("gas_fee_per_trade", 0.05))),
                risk_free_rate=bt_data.get("risk_free_rate", 0.02),
                timestep_minutes=bt_data.get("timestep_minutes", 1),
            )

        return cls(
            strategies=data["strategies"],
            markets=data.get("markets"),
            start_date=datetime.fromisoformat(data["start_date"]),
            end_date=datetime.fromisoformat(data["end_date"]),
            initial_capital=Decimal(str(data.get("initial_capital", 10000))),
            backtest_config=backtest_config,
            parallel=data.get("parallel", True),
            max_workers=data.get("max_workers"),
        )


@dataclass
class BatchBacktestResult:
    """Results from batch backtest execution."""

    results: dict[str, BacktestResult] = field(default_factory=dict)
    """Strategy name -> BacktestResult mapping."""
    
    summary: dict[str, any] = field(default_factory=dict)
    """Summary statistics across all runs."""
    
    comparison: Optional[StrategyComparison] = None
    """Strategy comparison if multiple strategies tested."""

    def __post_init__(self):
        """Calculate summary statistics."""
        if not self.results:
            return

        # Calculate aggregate metrics
        total_returns = [r.total_return_pct for r in self.results.values()]
        sharpe_ratios = [r.sharpe_ratio for r in self.results.values()]
        max_drawdowns = [r.max_drawdown_pct for r in self.results.values()]
        win_rates = [r.win_rate for r in self.results.values()]

        self.summary = {
            "num_backtests": len(self.results),
            "avg_return": sum(total_returns) / len(total_returns) if total_returns else 0.0,
            "avg_sharpe": sum(sharpe_ratios) / len(sharpe_ratios) if sharpe_ratios else 0.0,
            "avg_max_drawdown": sum(max_drawdowns) / len(max_drawdowns) if max_drawdowns else 0.0,
            "avg_win_rate": sum(win_rates) / len(win_rates) if win_rates else 0.0,
            "best_return": max(total_returns) if total_returns else 0.0,
            "worst_return": min(total_returns) if total_returns else 0.0,
        }

        # Create comparison if multiple strategies
        if len(self.results) > 1:
            self.comparison = compare_strategies(list(self.results.values()))


class BatchBacktestRunner:
    """Runs batch backtests on multiple markets/strategies."""

    def __init__(self, database=None):
        """Initialize batch runner.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()

    def run_batch(
        self,
        config: BatchBacktestConfig,
    ) -> BatchBacktestResult:
        """Run batch backtests.

        Args:
            config: BatchBacktestConfig object.

        Returns:
            BatchBacktestResult with all results.
        """
        logger.info(
            "batch_backtest_started",
            num_strategies=len(config.strategies),
            num_markets=len(config.markets) if config.markets else "all",
            start_date=config.start_date.isoformat(),
            end_date=config.end_date.isoformat(),
        )

        results = {}

        if config.parallel and len(config.strategies) > 1:
            # Run in parallel
            results = self._run_parallel(config)
        else:
            # Run sequentially
            results = self._run_sequential(config)

        batch_result = BatchBacktestResult(results=results)
        
        logger.info(
            "batch_backtest_completed",
            num_completed=len(results),
            avg_return=batch_result.summary.get("avg_return", 0.0),
        )

        return batch_result

    def _run_sequential(self, config: BatchBacktestConfig) -> dict[str, BacktestResult]:
        """Run backtests sequentially.

        Args:
            config: BatchBacktestConfig object.

        Returns:
            Dictionary of strategy name -> BacktestResult.
        """
        results = {}
        backtest_config = config.backtest_config or BacktestConfig()
        engine = BacktestEngine(database=self.database, config=backtest_config)

        from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
        registry = StrategyRegistry()

        for strategy_name in config.strategies:
            try:
                # Create strategy instance
                strategy = registry.create_instance(strategy_name)

                # Run backtest
                result = engine.run_backtest(
                    strategies=[strategy],
                    start_date=config.start_date,
                    end_date=config.end_date,
                    initial_capital=config.initial_capital,
                )

                results[strategy_name] = result

                logger.info(
                    "batch_backtest_completed_strategy",
                    strategy=strategy_name,
                    return_pct=result.total_return_pct,
                    sharpe=result.sharpe_ratio,
                )
            except Exception as e:
                logger.error(
                    "batch_backtest_failed_strategy",
                    strategy=strategy_name,
                    error=str(e),
                )
                continue

        return results

    def _run_parallel(self, config: BatchBacktestConfig) -> dict[str, BacktestResult]:
        """Run backtests in parallel.

        Args:
            config: BatchBacktestConfig object.

        Returns:
            Dictionary of strategy name -> BacktestResult.
        """
        # Use ParallelBacktestExecutor
        executor = ParallelBacktestExecutor(
            database=self.database,
            max_workers=config.max_workers,
        )

        from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
        registry = StrategyRegistry()

        # Prepare backtest tasks
        tasks = []
        for strategy_name in config.strategies:
            try:
                strategy = registry.create_instance(strategy_name)
                tasks.append({
                    "strategies": [strategy],
                    "start_date": config.start_date,
                    "end_date": config.end_date,
                    "initial_capital": config.initial_capital,
                    "backtest_config": config.backtest_config,
                    "database": self.database,
                })
            except Exception as e:
                logger.error(
                    "batch_backtest_prepare_failed",
                    strategy=strategy_name,
                    error=str(e),
                )
                continue

        # Execute in parallel
        parallel_results = executor.run_parallel_backtests(tasks)

        # Map results to strategy names
        results = {}
        for i, (task, result) in enumerate(zip(tasks, parallel_results)):
            strategy_name = config.strategies[i]
            results[strategy_name] = result

        return results

    def generate_summary_report(
        self,
        batch_result: BatchBacktestResult,
        output_path: str,
    ) -> None:
        """Generate summary report for batch results.

        Args:
            batch_result: BatchBacktestResult object.
            output_path: Output file path.
        """
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        html = []
        html.append("<!DOCTYPE html>")
        html.append("<html>")
        html.append("<head>")
        html.append('<meta charset="UTF-8">')
        html.append("<title>Batch Backtest Summary</title>")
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

        html.append("<h1>Batch Backtest Summary</h1>")

        # Summary statistics
        html.append("<h2>Summary Statistics</h2>")
        html.append("<table>")
        summary = batch_result.summary
        html.append(f"<tr><th>Number of Backtests</th><td>{summary.get('num_backtests', 0)}</td></tr>")
        html.append(f"<tr><th>Average Return</th><td>{summary.get('avg_return', 0.0):.2f}%</td></tr>")
        html.append(f"<tr><th>Average Sharpe Ratio</th><td>{summary.get('avg_sharpe', 0.0):.2f}</td></tr>")
        html.append(f"<tr><th>Average Max Drawdown</th><td>{summary.get('avg_max_drawdown', 0.0):.2f}%</td></tr>")
        html.append(f"<tr><th>Average Win Rate</th><td>{summary.get('avg_win_rate', 0.0):.2%}</td></tr>")
        html.append(f"<tr><th>Best Return</th><td>{summary.get('best_return', 0.0):.2f}%</td></tr>")
        html.append(f"<tr><th>Worst Return</th><td>{summary.get('worst_return', 0.0):.2f}%</td></tr>")
        html.append("</table>")

        # Individual results
        html.append("<h2>Individual Results</h2>")
        html.append("<table>")
        html.append("<tr><th>Strategy</th><th>Return %</th><th>Sharpe</th><th>Max DD %</th><th>Win Rate</th><th>Trades</th></tr>")
        for strategy_name, result in batch_result.results.items():
            html.append(f"<tr>")
            html.append(f"<td>{strategy_name}</td>")
            html.append(f"<td>{result.total_return_pct:.2f}%</td>")
            html.append(f"<td>{result.sharpe_ratio:.2f}</td>")
            html.append(f"<td>{result.max_drawdown_pct:.2f}%</td>")
            html.append(f"<td>{result.win_rate:.2%}</td>")
            html.append(f"<td>{result.total_trades}</td>")
            html.append("</tr>")
        html.append("</table>")

        # Comparison if available
        if batch_result.comparison:
            html.append("<h2>Strategy Comparison</h2>")
            html.append("<table>")
            html.append("<tr><th>Metric</th>")
            for strategy_name in batch_result.results.keys():
                html.append(f"<th>{strategy_name}</th>")
            html.append("</tr>")

            for metric_name in ["total_return_pct", "sharpe_ratio", "max_drawdown_pct", "win_rate"]:
                if metric_name in batch_result.comparison.comparison_metrics:
                    html.append(f"<tr><td>{metric_name}</td>")
                    for strategy_name in batch_result.results.keys():
                        value = batch_result.comparison.comparison_metrics[metric_name].get(strategy_name, "N/A")
                        if isinstance(value, float):
                            html.append(f"<td>{value:.2f}</td>")
                        else:
                            html.append(f"<td>{value}</td>")
                    html.append("</tr>")
            html.append("</table>")

        html.append("</body>")
        html.append("</html>")

        with open(path, "w") as f:
            f.write("\n".join(html))

        logger.info("batch_summary_report_generated", output_path=str(path))
