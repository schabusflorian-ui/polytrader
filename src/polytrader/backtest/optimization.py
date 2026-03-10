"""
Parameter optimization for strategies.

Finds optimal strategy parameters using grid search or Bayesian optimization.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Callable, Optional

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.results import BacktestResult
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


@dataclass
class OptimizationResult:
    """Result from parameter optimization."""

    best_params: dict[str, Any]
    best_score: float
    best_result: BacktestResult
    all_results: list[tuple[dict[str, Any], BacktestResult, float]] = None
    """List of (params, result, score) tuples for all trials."""


class ParameterOptimizer:
    """Optimizes strategy parameters using various methods."""

    def __init__(
        self,
        engine: Optional[BacktestEngine] = None,
        config: Optional[BacktestConfig] = None,
    ) -> None:
        """Initialize parameter optimizer.

        Args:
            engine: BacktestEngine instance (creates new if None).
            config: Backtest configuration (uses defaults if None).
        """
        self.engine = engine or BacktestEngine(config=config)
        self.config = config or BacktestConfig()

    def optimize_parameters(
        self,
        strategy_class: type[BaseStrategy],
        param_space: dict[str, Any],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal = Decimal("10000"),
        objective: str = "sharpe_ratio",
        method: str = "grid_search",
        max_markets: Optional[int] = None,
        **kwargs,
    ) -> OptimizationResult:
        """Optimize strategy parameters.

        Args:
            strategy_class: Strategy class to optimize.
            param_space: Parameter space definition.
                For grid search: dict of param_name -> list of values
                For Bayesian: dict of param_name -> (min, max) tuple
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
            objective: Objective metric to optimize ('sharpe_ratio', 'total_return', 'profit_factor').
            method: Optimization method ('grid_search' or 'bayesian').
            **kwargs: Additional arguments for optimization methods.

        Returns:
            OptimizationResult with best parameters and results.
        """
        logger.info(
            "parameter_optimization_started",
            strategy_class=strategy_class.__name__,
            objective=objective,
            method=method,
        )

        if method == "grid_search":
            return self.grid_search(
                strategy_class=strategy_class,
                param_grid=param_space,
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
                objective=objective,
                max_markets=max_markets,
                **kwargs,
            )
        elif method == "bayesian":
            return self.bayesian_optimization(
                strategy_class=strategy_class,
                param_bounds=param_space,
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
                objective=objective,
                max_markets=max_markets,
                **kwargs,
            )
        else:
            raise ValueError(f"Unknown optimization method: {method}")

    def grid_search(
        self,
        strategy_class: type[BaseStrategy],
        param_grid: dict[str, list[Any]],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal = Decimal("10000"),
        objective: str = "sharpe_ratio",
        max_combinations: Optional[int] = None,
        max_markets: Optional[int] = None,
    ) -> OptimizationResult:
        """Grid search optimization.

        Args:
            strategy_class: Strategy class to optimize.
            param_grid: Dictionary of parameter names to lists of values.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
            objective: Objective metric to optimize.
            max_combinations: Maximum number of combinations to test (None = all).

        Returns:
            OptimizationResult with best parameters.
        """
        from itertools import product

        # Generate all parameter combinations
        param_names = list(param_grid.keys())
        param_values = list(param_grid.values())
        combinations = list(product(*param_values))

        if max_combinations and len(combinations) > max_combinations:
            logger.warning(
                "too_many_combinations",
                total=len(combinations),
                max=max_combinations,
                message="Limiting to max_combinations",
            )
            combinations = combinations[:max_combinations]

        logger.info(
            "grid_search_started",
            total_combinations=len(combinations),
            params=param_names,
        )

        # Pre-load markets and prefetch data ONCE for all combos.
        # All combos use the same date range — only strategy params differ.
        # This eliminates N-1 redundant load_markets() DB queries and
        # prevents Railway proxy timeouts from connection pool exhaustion.
        markets = self.engine.data_provider.load_markets(
            start_date,
            end_date,
            max_markets=max_markets,
            require_ohlcv_data=True,
            min_liquidity=self.engine.config.min_liquidity,
            min_price_levels=self.engine.config.min_price_levels,
        )
        if markets:
            market_ids = [m.id for m in markets]
            try:
                self.engine.data_provider.prefetch_market_data(
                    market_ids=market_ids,
                    start_date=start_date,
                    end_date=end_date,
                    timeframes=[self.engine.config.timeframe],
                    enable_orderbook_prefetch=self.engine.config.enable_orderbook_prefetch,
                )
            except Exception as e:
                logger.warning("grid_search_prefetch_failed", error=str(e))
        logger.info(
            "grid_search_data_preloaded",
            market_count=len(markets),
        )

        all_results = []
        best_score = float("-inf")
        best_params = None
        best_result = None

        # Sequential execution with pre-loaded data.
        # Parallel execution is disabled: with prefetched data backtests
        # are CPU-bound, and ThreadPoolExecutor creates concurrent DB
        # connections that exhaust the pool on Railway.
        for i, combo in enumerate(combinations):
            params = dict(zip(param_names, combo))

            try:
                # Create strategy instance with parameters
                strategy = self._create_strategy_with_params(strategy_class, params)

                # Run backtest with pre-loaded markets (skips load_markets DB query)
                result = self.engine.run_backtest(
                    strategies=[strategy],
                    start_date=start_date,
                    end_date=end_date,
                    initial_capital=initial_capital,
                    markets_override=markets if markets else None,
                    max_markets=max_markets,
                )

                # Calculate objective score
                score = self._calculate_objective(result, objective)

                all_results.append((params, result, score))

                if score > best_score:
                    best_score = score
                    best_params = params
                    best_result = result

                if (i + 1) % 5 == 0 or (i + 1) == len(combinations):
                    logger.info(
                        "grid_search_progress",
                        completed=i + 1,
                        total=len(combinations),
                        best_score=best_score,
                    )

            except Exception as e:
                logger.warning(
                    "grid_search_combination_failed",
                    params=params,
                    error=str(e),
                )
                continue

        logger.info(
            "grid_search_completed",
            best_score=best_score,
            best_params=best_params,
        )

        return OptimizationResult(
            best_params=best_params or {},
            best_score=best_score,
            best_result=best_result or self._create_empty_result(initial_capital, start_date, end_date),
            all_results=all_results,
        )

    def _evaluate_combination(
        self,
        strategy_class: type[BaseStrategy],
        params: dict[str, Any],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
        objective: str,
        max_markets: Optional[int] = None,
    ) -> tuple[BacktestResult, float]:
        """Evaluate a single parameter combination.

        Args:
            strategy_class: Strategy class.
            params: Parameter dictionary.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
            objective: Objective metric.
            max_markets: Limit number of markets to process.

        Returns:
            Tuple of (result, score).
        """
        strategy = self._create_strategy_with_params(strategy_class, params)
        result = self.engine.run_backtest(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            max_markets=max_markets,
        )
        score = self._calculate_objective(result, objective)
        return result, score

    def bayesian_optimization(
        self,
        strategy_class: type[BaseStrategy],
        param_bounds: dict[str, tuple[float, float]],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal = Decimal("10000"),
        objective: str = "sharpe_ratio",
        n_iterations: int = 50,
        random_state: Optional[int] = None,
        max_markets: Optional[int] = None,
    ) -> OptimizationResult:
        """Bayesian optimization using Gaussian Process.

        Args:
            strategy_class: Strategy class to optimize.
            param_bounds: Dictionary of parameter names to (min, max) bounds.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
            objective: Objective metric to optimize.
            n_iterations: Number of optimization iterations.
            random_state: Random seed for reproducibility.

        Returns:
            OptimizationResult with best parameters.
        """
        try:
            from skopt import gp_minimize
            from skopt.space import Real
            from skopt.utils import use_named_args
        except ImportError:
            logger.error(
                "scikit_optimize_not_available",
                message="Install scikit-optimize for Bayesian optimization: pip install scikit-optimize",
            )
            raise ImportError(
                "scikit-optimize is required for Bayesian optimization. "
                "Install with: pip install scikit-optimize"
            )

        # Define search space
        dimensions = []
        param_names = list(param_bounds.keys())

        for param_name in param_names:
            min_val, max_val = param_bounds[param_name]
            dimensions.append(Real(min_val, max_val, name=param_name))

        # Objective function
        @use_named_args(dimensions=dimensions)
        def objective_func(**params):
            try:
                # Convert float params to appropriate types
                typed_params = {}
                for name, value in params.items():
                    # Try to infer type from bounds or use int if looks like integer
                    if isinstance(value, float) and value.is_integer():
                        typed_params[name] = int(value)
                    else:
                        typed_params[name] = value

                strategy = self._create_strategy_with_params(strategy_class, typed_params)

                result = self.engine.run_backtest(
                    strategies=[strategy],
                    start_date=start_date,
                    end_date=end_date,
                    initial_capital=initial_capital,
                    max_markets=max_markets,
                )

                score = self._calculate_objective(result, objective)

                # Return negative score for minimization
                return -score

            except Exception as e:
                logger.warning(
                    "bayesian_optimization_iteration_failed",
                    params=params,
                    error=str(e),
                )
                return float("inf")  # Penalty for failed iterations

        # Run optimization
        logger.info(
            "bayesian_optimization_started",
            n_iterations=n_iterations,
            params=param_names,
        )

        result_opt = gp_minimize(
            func=objective_func,
            dimensions=dimensions,
            n_calls=n_iterations,
            random_state=random_state,
        )

        # Extract best parameters
        best_params = dict(zip(param_names, result_opt.x))
        best_score = -result_opt.fun  # Negate back

        # Run final backtest with best parameters
        best_strategy = self._create_strategy_with_params(strategy_class, best_params)
        best_result = self.engine.run_backtest(
            strategies=[best_strategy],
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            max_markets=max_markets,
        )

        logger.info(
            "bayesian_optimization_completed",
            best_score=best_score,
            best_params=best_params,
        )

        return OptimizationResult(
            best_params=best_params,
            best_score=best_score,
            best_result=best_result,
            all_results=[(best_params, best_result, best_score)],
        )

    def _create_strategy_with_params(
        self, strategy_class: type[BaseStrategy], params: dict[str, Any]
    ) -> BaseStrategy:
        """Create strategy instance with given parameters.

        Args:
            strategy_class: Strategy class.
            params: Parameter dictionary.

        Returns:
            Strategy instance.
        """
        # Try to instantiate with parameters
        try:
            return strategy_class(**params)
        except TypeError:
            # If strategy doesn't accept parameters in __init__,
            # create instance and set attributes
            strategy = strategy_class()
            for key, value in params.items():
                if hasattr(strategy, key):
                    setattr(strategy, key, value)
            return strategy

    def _calculate_objective(
        self, result: BacktestResult, objective: str
    ) -> float:
        """Calculate objective score from backtest result.

        Args:
            result: BacktestResult.
            objective: Objective metric name.

        Returns:
            Objective score.
        """
        # Penalize zero-trade results across ALL objectives.
        # A strategy that doesn't trade has no edge — score it below any
        # trading strategy, even one with negative Sharpe.
        if result.total_trades == 0:
            return float("-inf")

        if objective == "sharpe_ratio":
            return result.sharpe_ratio
        elif objective == "total_return":
            return float(result.total_return)
        elif objective == "total_return_pct":
            return result.total_return_pct
        elif objective == "profit_factor":
            return result.profit_factor
        elif objective == "win_rate":
            return result.win_rate
        elif objective == "calmar_ratio":
            # Calmar = Return / Max Drawdown
            if result.max_drawdown > 0:
                return float(result.total_return / result.max_drawdown)
            return 0.0
        elif objective == "sortino_ratio":
            return result.sortino_ratio
        elif objective == "composite":
            return (
                0.4 * result.sharpe_ratio
                + 0.2 * result.sortino_ratio
                + 0.2 * result.profit_factor
                + 0.1 * result.win_rate
                + 0.1 * max(0.0, 1.0 - result.max_drawdown_pct)
            )
        else:
            logger.warning(
                "unknown_objective",
                objective=objective,
                message="Using sharpe_ratio as default",
            )
            return result.sharpe_ratio

    def run_sensitivity_analysis(
        self,
        strategy_class: type[BaseStrategy],
        default_params: dict[str, Any],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal = Decimal("10000"),
        objective: str = "sharpe_ratio",
        perturbation: float = 0.20,
        max_markets: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        """One-at-a-time parameter sensitivity analysis.

        For each parameter, perturbs it ±perturbation from default while holding
        others fixed. Returns parameters ranked by impact on objective.

        Args:
            strategy_class: Strategy class to analyze.
            default_params: Default parameter values.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
            objective: Objective metric to measure sensitivity against.
            perturbation: Fractional perturbation (0.20 = ±20%).

        Returns:
            List of dicts sorted by absolute impact (descending), each containing:
            - name: parameter name
            - default_value: default value
            - impact: absolute change in objective from best perturbation
            - best_direction: "higher" or "lower"
            - scores: dict mapping perturbation labels to objective scores
        """
        logger.info(
            "sensitivity_analysis_started",
            strategy_class=strategy_class.__name__,
            params=list(default_params.keys()),
            perturbation=perturbation,
        )

        # Pre-load markets and prefetch data ONCE for all perturbations.
        # All runs use the same date range — only one param changes at a time.
        markets = self.engine.data_provider.load_markets(
            start_date,
            end_date,
            max_markets=max_markets,
            require_ohlcv_data=True,
            min_liquidity=self.engine.config.min_liquidity,
            min_price_levels=self.engine.config.min_price_levels,
        )
        markets_arg = markets if markets else None
        if markets:
            market_ids = [m.id for m in markets]
            try:
                self.engine.data_provider.prefetch_market_data(
                    market_ids=market_ids,
                    start_date=start_date,
                    end_date=end_date,
                    timeframes=[self.engine.config.timeframe],
                    enable_orderbook_prefetch=self.engine.config.enable_orderbook_prefetch,
                )
            except Exception as e:
                logger.warning("sensitivity_prefetch_failed", error=str(e))

        # Baseline score
        try:
            strategy = self._create_strategy_with_params(strategy_class, default_params)
            baseline_result = self.engine.run_backtest(
                strategies=[strategy],
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
                markets_override=markets_arg,
                max_markets=max_markets,
            )
            baseline_score = self._calculate_objective(baseline_result, objective)
        except Exception as e:
            logger.error("sensitivity_baseline_failed", error=str(e))
            return []

        results = []

        for param_name, default_value in default_params.items():
            scores = {"default": baseline_score}

            # Skip non-numeric parameters
            if not isinstance(default_value, (int, float)):
                continue

            # Generate perturbed values
            perturbations = {}
            if isinstance(default_value, int):
                lower = max(1, int(default_value * (1.0 - perturbation)))
                upper = int(default_value * (1.0 + perturbation))
                if lower == default_value:
                    lower = max(1, default_value - 1)
                if upper == default_value:
                    upper = default_value + 1
                perturbations = {"lower": lower, "upper": upper}
            else:
                lower = default_value * (1.0 - perturbation)
                upper = default_value * (1.0 + perturbation)
                # Clamp to [0, 1] for values that look like probabilities/rates
                if 0.0 <= default_value <= 1.0:
                    lower = max(0.01, lower)
                    upper = min(0.99, upper)
                perturbations = {"lower": lower, "upper": upper}

            for label, perturbed_value in perturbations.items():
                perturbed_params = {**default_params, param_name: perturbed_value}
                try:
                    strategy = self._create_strategy_with_params(
                        strategy_class, perturbed_params
                    )
                    result = self.engine.run_backtest(
                        strategies=[strategy],
                        start_date=start_date,
                        end_date=end_date,
                        initial_capital=initial_capital,
                        markets_override=markets_arg,
                        max_markets=max_markets,
                    )
                    scores[label] = self._calculate_objective(result, objective)
                except Exception as e:
                    logger.warning(
                        "sensitivity_perturbation_failed",
                        param=param_name,
                        label=label,
                        error=str(e),
                    )
                    scores[label] = baseline_score

            # Calculate impact
            best_label = max(scores, key=lambda k: scores[k])
            worst_label = min(scores, key=lambda k: scores[k])
            impact = abs(scores[best_label] - scores[worst_label])
            best_direction = (
                "higher" if scores.get("upper", baseline_score) > scores.get("lower", baseline_score)
                else "lower"
            )

            results.append({
                "name": param_name,
                "default_value": default_value,
                "impact": impact,
                "best_direction": best_direction,
                "scores": scores,
            })

        # Sort by impact descending
        results.sort(key=lambda x: x["impact"], reverse=True)

        logger.info(
            "sensitivity_analysis_completed",
            top_params=[r["name"] for r in results[:3]],
        )

        return results

    def _create_empty_result(
        self, initial_capital: Decimal, start_date: datetime, end_date: datetime
    ) -> BacktestResult:
        """Create empty backtest result.

        Args:
            initial_capital: Initial capital.
            start_date: Start date.
            end_date: End date.

        Returns:
            Empty BacktestResult.
        """
        from polytrader.backtest.results import BacktestResult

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
            total_gas_fees=Decimal("0"),
            sharpe_ratio=0.0,
            sortino_ratio=0.0,
            max_drawdown=Decimal("0"),
            max_drawdown_pct=0.0,
            profit_factor=0.0,
            average_win=Decimal("0"),
            average_loss=Decimal("0"),
            start_date=start_date,
            end_date=end_date,
        )
