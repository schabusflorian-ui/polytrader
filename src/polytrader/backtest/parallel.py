"""
Parallel execution support for backtesting.

Enables parallel execution of walk-forward windows, Monte Carlo iterations,
and parameter optimization trials.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Callable, Optional

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.monte_carlo import MonteCarloResult, MonteCarloSimulator
from polytrader.backtest.optimization import OptimizationResult, ParameterOptimizer
from polytrader.backtest.walk_forward import WalkForwardResult, WalkForwardAnalyzer
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


class ParallelBacktestExecutor:
    """Executes backtests in parallel."""

    def __init__(
        self,
        max_workers: Optional[int] = None,
        use_processes: bool = True,
    ) -> None:
        """Initialize parallel executor.

        Args:
            max_workers: Maximum number of parallel workers (None = CPU count).
            use_processes: Use processes instead of threads (better for CPU-bound tasks).
        """
        import os

        self.max_workers = max_workers or os.cpu_count() or 4
        self.use_processes = use_processes
        self.executor_class = ProcessPoolExecutor if use_processes else ThreadPoolExecutor

    def run_parallel_backtests(
        self,
        backtest_configs: list[dict],
    ) -> list:
        """Run multiple backtests in parallel.

        Args:
            backtest_configs: List of backtest configuration dictionaries.
                Each dict should contain: strategies, start_date, end_date, initial_capital.

        Returns:
            List of BacktestResult objects.
        """
        logger.info(
            "parallel_backtests_started",
            total_backtests=len(backtest_configs),
            max_workers=self.max_workers,
        )

        results = []

        with self.executor_class(max_workers=self.max_workers) as executor:
            # Submit all backtests
            futures = []
            for config in backtest_configs:
                future = executor.submit(self._run_single_backtest, config)
                futures.append(future)

            # Collect results
            for future in as_completed(futures):
                try:
                    result = future.result()
                    results.append(result)
                except Exception as e:
                    logger.error("parallel_backtest_failed", error=str(e))

        logger.info("parallel_backtests_completed", completed=len(results))

        return results

    @staticmethod
    def _run_single_backtest(config: dict):
        """Run a single backtest (for parallel execution).

        Args:
            config: Backtest configuration dictionary.

        Returns:
            BacktestResult.
        """
        from polytrader.data.storage import get_database
        database = config.get("database") or get_database()
        engine = BacktestEngine(database=database, config=config.get("backtest_config"))
        return engine.run_backtest(
            strategies=config["strategies"],
            start_date=config["start_date"],
            end_date=config["end_date"],
            initial_capital=config["initial_capital"],
        )


class ParallelWalkForward:
    """Parallel walk-forward analysis."""

    def __init__(
        self,
        analyzer: WalkForwardAnalyzer,
        max_workers: Optional[int] = None,
    ) -> None:
        """Initialize parallel walk-forward executor.

        Args:
            analyzer: WalkForwardAnalyzer instance.
            max_workers: Maximum number of parallel workers.
        """
        import os

        self.analyzer = analyzer
        self.max_workers = max_workers or os.cpu_count() or 4

    def run_parallel_walk_forward(
        self,
        strategies: list[BaseStrategy],
        start_date: datetime,
        end_date: datetime,
        train_period: timedelta,
        test_period: timedelta,
        step_size: Optional[timedelta] = None,
        initial_capital: Decimal = Decimal("10000"),
    ) -> WalkForwardResult:
        """Run walk-forward analysis with parallel window execution.

        Args:
            strategies: List of strategies to test.
            start_date: Start date for analysis.
            end_date: End date for analysis.
            train_period: Duration of training period.
            test_period: Duration of testing period.
            step_size: Step size for sliding window.
            initial_capital: Starting capital.

        Returns:
            WalkForwardResult with all window results.
        """
        # Generate windows
        if step_size is None:
            step_size = test_period

        windows = []
        current_start = start_date

        while current_start < end_date:
            train_start = current_start
            train_end = train_start + train_period
            test_start = train_end
            test_end = test_start + test_period

            if test_end > end_date:
                break

            windows.append({
                "train_start": train_start,
                "train_end": train_end,
                "test_start": test_start,
                "test_end": test_end,
            })

            current_start += step_size

        logger.info(
            "parallel_walk_forward_started",
            total_windows=len(windows),
            max_workers=self.max_workers,
        )

        # Execute windows in parallel
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = []
            for window in windows:
                future = executor.submit(
                    self._run_window,
                    strategies,
                    window,
                    initial_capital,
                )
                futures.append((window, future))

            # Collect results
            from polytrader.backtest.walk_forward import WalkForwardWindow

            completed_windows = []
            for window_config, future in futures:
                try:
                    train_result, test_result = future.result()
                    window = WalkForwardWindow(
                        train_start=window_config["train_start"],
                        train_end=window_config["train_end"],
                        test_start=window_config["test_start"],
                        test_end=window_config["test_end"],
                        train_result=train_result,
                        test_result=test_result,
                    )
                    completed_windows.append(window)
                except Exception as e:
                    logger.error("parallel_window_failed", window=window_config, error=str(e))

        # Aggregate results
        train_results = [w.train_result for w in completed_windows if w.train_result]
        test_results = [w.test_result for w in completed_windows if w.test_result]

        return self.analyzer._aggregate_results(completed_windows, train_results, test_results)

    def _run_window(
        self,
        strategies: list[BaseStrategy],
        window: dict,
        initial_capital: Decimal,
    ) -> tuple:
        """Run a single walk-forward window.

        Args:
            strategies: List of strategies.
            window: Window configuration.
            initial_capital: Starting capital.

        Returns:
            Tuple of (train_result, test_result).
        """
        train_result = self.analyzer.engine.run_backtest(
            strategies=strategies,
            start_date=window["train_start"],
            end_date=window["train_end"],
            initial_capital=initial_capital,
        )

        test_result = self.analyzer.engine.run_backtest(
            strategies=strategies,
            start_date=window["test_start"],
            end_date=window["test_end"],
            initial_capital=initial_capital,
        )

        return train_result, test_result


class ParallelMonteCarlo:
    """Parallel Monte Carlo simulation."""

    def __init__(
        self,
        simulator: MonteCarloSimulator,
        max_workers: Optional[int] = None,
    ) -> None:
        """Initialize parallel Monte Carlo executor.

        Args:
            simulator: MonteCarloSimulator instance.
            max_workers: Maximum number of parallel workers.
        """
        import os

        self.simulator = simulator
        self.max_workers = max_workers or os.cpu_count() or 4

    def run_parallel_monte_carlo(
        self,
        backtest_result,
        iterations: int = 1000,
        ruin_threshold: Optional[Decimal] = None,
        random_seed: Optional[int] = None,
    ) -> MonteCarloResult:
        """Run Monte Carlo simulation with parallel iterations.

        Args:
            backtest_result: Original backtest result.
            iterations: Number of iterations.
            ruin_threshold: Ruin threshold.
            random_seed: Random seed.

        Returns:
            MonteCarloResult with statistics.
        """
        # Split iterations across workers
        iterations_per_worker = iterations // self.max_workers
        remainder = iterations % self.max_workers

        logger.info(
            "parallel_monte_carlo_started",
            total_iterations=iterations,
            max_workers=self.max_workers,
            iterations_per_worker=iterations_per_worker,
        )

        all_iterations = []

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = []
            for i in range(self.max_workers):
                worker_iterations = iterations_per_worker + (1 if i < remainder else 0)
                if worker_iterations > 0:
                    future = executor.submit(
                        self._run_monte_carlo_worker,
                        backtest_result,
                        worker_iterations,
                        ruin_threshold,
                        random_seed + i if random_seed else None,
                    )
                    futures.append(future)

            # Collect results
            for future in as_completed(futures):
                try:
                    worker_iterations = future.result()
                    all_iterations.extend(worker_iterations)
                except Exception as e:
                    logger.error("parallel_monte_carlo_worker_failed", error=str(e))

        # Calculate statistics
        return self.simulator._calculate_statistics(
            all_iterations,
            backtest_result.initial_capital,
            ruin_threshold or backtest_result.initial_capital * Decimal("0.1"),
        )

    def _run_monte_carlo_worker(
        self,
        backtest_result,
        iterations: int,
        ruin_threshold: Optional[Decimal],
        random_seed: Optional[int],
    ) -> list:
        """Run Monte Carlo iterations for a worker.

        Args:
            backtest_result: Original backtest result.
            iterations: Number of iterations for this worker.
            ruin_threshold: Ruin threshold.
            random_seed: Random seed.

        Returns:
            List of MonteCarloIteration objects.
        """
        iterations_list = []
        for _ in range(iterations):
            iteration = self.simulator._run_single_iteration(backtest_result, ruin_threshold)
            iterations_list.append(iteration)
        return iterations_list
