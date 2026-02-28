#!/usr/bin/env python3
"""
Systematic Parameter Optimization Pipeline.

Optimizes strategy parameters using grid search or Bayesian optimization
with walk-forward validation to prevent overfitting.

Usage:
    # Grid search optimization
    python scripts/backtest/run_parameter_optimization.py --strategy time_decay_strategy --method grid
    
    # Bayesian optimization
    python scripts/backtest/run_parameter_optimization.py --strategy time_decay_strategy --method bayesian --iterations 50
    
    # Optimize all strategies
    python scripts/backtest/run_parameter_optimization.py --all
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from polytrader.backtest.engine import BacktestConfig
from polytrader.backtest.optimization import ParameterOptimizer, OptimizationResult
from polytrader.backtest.walk_forward import WalkForwardAnalyzer
from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

setup_logging()
logger = get_logger(__name__)


# Parameter spaces for each strategy type
PARAMETER_SPACES = {
    # Agent 02 - Sentiment strategies
    "sentiment_mean_reversion_enhanced": {
        "grid": {
            "lookback_period": [10, 20, 30],
            "std_multiplier": [1.5, 2.0, 2.5],
            "min_z_score": [1.5, 2.0, 2.5],
        },
        "bayesian": {
            "lookback_period": (10, 50),
            "std_multiplier": (1.0, 3.0),
            "min_z_score": (1.0, 3.0),
        },
    },
    "contrarian_enhanced": {
        "grid": {
            "sentiment_threshold": [0.7, 0.8, 0.9],
            "volume_confirmation": [1.5, 2.0, 2.5],
        },
        "bayesian": {
            "sentiment_threshold": (0.6, 0.95),
            "volume_confirmation": (1.0, 3.0),
        },
    },
    
    # Agent 03 - Arbitrage strategies
    "statistical_arbitrage": {
        "grid": {
            "overpricing_threshold": [0.01, 0.02, 0.03],
            "underpricing_threshold": [0.01, 0.02, 0.03],
        },
        "bayesian": {
            "overpricing_threshold": (0.005, 0.05),
            "underpricing_threshold": (0.005, 0.05),
        },
    },
    
    # Agent 05 - Timing strategies
    "time_decay_strategy": {
        "grid": {
            "min_signal_strength": [0.5, 0.6, 0.7],
            "min_time_to_close_hours": [1.0, 2.0, 4.0],
            "early_entry_days": [3.0, 5.0, 7.0],
            "time_decay_threshold": [0.5, 0.6, 0.7],
        },
        "bayesian": {
            "min_signal_strength": (0.4, 0.8),
            "min_time_to_close_hours": (0.5, 8.0),
            "early_entry_days": (1.0, 14.0),
            "time_decay_threshold": (0.4, 0.8),
        },
    },
    "optimal_timing_strategy": {
        "grid": {
            "min_signal_strength": [0.5, 0.6, 0.7],
            "min_timing_quality": [0.5, 0.6, 0.7],
            "min_expected_return": [0.03, 0.05, 0.08],
            "max_hold_days": [3.0, 5.0, 7.0],
        },
        "bayesian": {
            "min_signal_strength": (0.4, 0.8),
            "min_timing_quality": (0.4, 0.8),
            "min_expected_return": (0.01, 0.15),
            "max_hold_days": (1.0, 14.0),
        },
    },
    
    # Agent 06 - Market Making
    "spread_capture_strategy": {
        "grid": {
            "min_spread": [0.01, 0.02, 0.03],
            "max_inventory": [0.1, 0.2, 0.3],
        },
        "bayesian": {
            "min_spread": (0.005, 0.05),
            "max_inventory": (0.05, 0.5),
        },
    },
    
    # Agent 07 - Efficiency
    "market_efficiency_strategy": {
        "grid": {
            "efficiency_threshold": [0.3, 0.5, 0.7],
            "min_edge": [0.02, 0.05, 0.08],
        },
        "bayesian": {
            "efficiency_threshold": (0.2, 0.8),
            "min_edge": (0.01, 0.15),
        },
    },
    
    # Agent 08 - Tail Risk
    "tail_risk_optionality": {
        "grid": {
            "tail_probability_threshold": [0.05, 0.10, 0.15],
            "optionality_multiplier": [8.0, 10.0, 12.0],
        },
        "bayesian": {
            "tail_probability_threshold": (0.03, 0.20),
            "optionality_multiplier": (5.0, 20.0),
        },
    },
    
    # Agent 09 - Systematic
    "systematic_risk_parity": {
        "grid": {
            "risk_budget": [0.01, 0.02, 0.03],
            "rebalance_threshold": [0.05, 0.10, 0.15],
        },
        "bayesian": {
            "risk_budget": (0.005, 0.05),
            "rebalance_threshold": (0.03, 0.20),
        },
    },
    
    # Agent 10 - Technical
    "technical_pattern_recognition": {
        "grid": {
            "macd_fast": [8, 12, 16],
            "macd_slow": [20, 26, 32],
            "adx_threshold": [20, 25, 30],
        },
        "bayesian": {
            "macd_fast": (5, 20),
            "macd_slow": (15, 40),
            "adx_threshold": (15, 35),
        },
    },
}


@dataclass
class OptimizationRun:
    """Result from a single optimization run."""
    strategy_name: str
    method: str
    best_params: dict
    best_score: float
    objective: str
    train_sharpe: float
    validation_sharpe: float
    overfitting_risk: str
    recommendation: str


@dataclass
class OptimizationReport:
    """Complete optimization report."""
    report_date: str
    strategies_optimized: int
    results: list[dict]
    summary: dict


def get_strategy_class(strategy_name: str) -> type[BaseStrategy]:
    """Get strategy class by name from registry."""
    registry = get_default_registry()
    metadata = registry.get(strategy_name)
    if not metadata:
        raise ValueError(f"Strategy '{strategy_name}' not found in registry")
    return metadata.strategy_class


def optimize_strategy(
    strategy_name: str,
    method: str = "grid",
    objective: str = "sharpe_ratio",
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    initial_capital: float = 10000,
    bayesian_iterations: int = 50,
) -> OptimizationRun:
    """Optimize a single strategy's parameters.
    
    Args:
        strategy_name: Name of strategy to optimize.
        method: Optimization method ('grid' or 'bayesian').
        objective: Objective metric to optimize.
        start_date: Optimization start date.
        end_date: Optimization end date.
        initial_capital: Initial capital.
        bayesian_iterations: Number of iterations for Bayesian optimization.
        
    Returns:
        OptimizationRun with results.
    """
    # Use default date range if not provided
    if end_date is None:
        end_date = datetime(2026, 1, 29)  # Latest data
    if start_date is None:
        start_date = end_date - timedelta(days=14)
    
    print(f"\n  Optimizing: {strategy_name}")
    print(f"    Method: {method}")
    print(f"    Objective: {objective}")
    print(f"    Period: {start_date.date()} to {end_date.date()}")
    
    # Get parameter space
    if strategy_name not in PARAMETER_SPACES:
        print(f"    WARNING: No parameter space defined for {strategy_name}")
        print(f"    Using default parameters")
        return OptimizationRun(
            strategy_name=strategy_name,
            method=method,
            best_params={},
            best_score=0.0,
            objective=objective,
            train_sharpe=0.0,
            validation_sharpe=0.0,
            overfitting_risk="unknown",
            recommendation="No parameter space defined",
        )
    
    param_space = PARAMETER_SPACES[strategy_name][method]
    
    try:
        strategy_class = get_strategy_class(strategy_name)
        
        config = BacktestConfig()
        optimizer = ParameterOptimizer(config=config)
        
        # Split data: 70% optimization, 30% validation
        opt_days = int((end_date - start_date).days * 0.7)
        opt_end = start_date + timedelta(days=opt_days)
        val_start = opt_end
        val_end = end_date
        
        print(f"    Optimization: {start_date.date()} to {opt_end.date()}")
        print(f"    Validation:   {val_start.date()} to {val_end.date()}")
        
        # Run optimization
        if method == "grid":
            result = optimizer.grid_search(
                strategy_class=strategy_class,
                param_grid=param_space,
                start_date=start_date,
                end_date=opt_end,
                initial_capital=Decimal(str(initial_capital)),
                objective=objective,
            )
        else:  # bayesian
            result = optimizer.bayesian_optimization(
                strategy_class=strategy_class,
                param_bounds=param_space,
                start_date=start_date,
                end_date=opt_end,
                initial_capital=Decimal(str(initial_capital)),
                objective=objective,
                n_iterations=bayesian_iterations,
            )
        
        train_sharpe = result.best_result.sharpe_ratio if result.best_result else 0.0
        
        # Validate on holdout set
        print(f"    Best params: {result.best_params}")
        print(f"    Train Sharpe: {train_sharpe:.2f}")
        
        # Create strategy with best params and validate
        from polytrader.backtest.engine import BacktestEngine
        
        engine = BacktestEngine(config=config)
        
        try:
            best_strategy = strategy_class(**result.best_params)
        except TypeError:
            best_strategy = strategy_class()
            for key, value in result.best_params.items():
                if hasattr(best_strategy, key):
                    setattr(best_strategy, key, value)
        
        val_result = engine.run_backtest(
            strategies=[best_strategy],
            start_date=val_start,
            end_date=val_end,
            initial_capital=Decimal(str(initial_capital)),
        )
        
        validation_sharpe = val_result.sharpe_ratio
        print(f"    Validation Sharpe: {validation_sharpe:.2f}")
        
        # Assess overfitting risk
        if train_sharpe > 0 and validation_sharpe > 0:
            overfit_ratio = train_sharpe / validation_sharpe
            if overfit_ratio > 2.0:
                overfitting_risk = "high"
            elif overfit_ratio > 1.5:
                overfitting_risk = "moderate"
            else:
                overfitting_risk = "low"
        elif train_sharpe > 0 and validation_sharpe <= 0:
            overfitting_risk = "high"
        else:
            overfitting_risk = "unknown"
        
        # Generate recommendation
        if overfitting_risk == "high":
            recommendation = "CAUTION: High overfitting risk - use conservative parameters"
        elif overfitting_risk == "moderate":
            recommendation = "Review parameters - moderate overfitting detected"
        elif validation_sharpe >= 0.5:
            recommendation = "DEPLOY: Good out-of-sample performance"
        elif validation_sharpe > 0:
            recommendation = "ACCEPTABLE: Marginal out-of-sample performance"
        else:
            recommendation = "REJECT: Negative out-of-sample performance"
        
        print(f"    Overfitting Risk: {overfitting_risk}")
        print(f"    Recommendation: {recommendation}")
        
        return OptimizationRun(
            strategy_name=strategy_name,
            method=method,
            best_params=result.best_params,
            best_score=result.best_score,
            objective=objective,
            train_sharpe=train_sharpe,
            validation_sharpe=validation_sharpe,
            overfitting_risk=overfitting_risk,
            recommendation=recommendation,
        )
        
    except Exception as e:
        logger.warning(
            "optimization_failed",
            strategy=strategy_name,
            error=str(e),
        )
        print(f"    ERROR: {e}")
        return OptimizationRun(
            strategy_name=strategy_name,
            method=method,
            best_params={},
            best_score=0.0,
            objective=objective,
            train_sharpe=0.0,
            validation_sharpe=0.0,
            overfitting_risk="error",
            recommendation=f"Optimization failed: {e}",
        )


def run_optimization_campaign(
    strategies: list[str],
    method: str = "grid",
    objective: str = "sharpe_ratio",
    days: int = 14,
    initial_capital: float = 10000,
    bayesian_iterations: int = 50,
    output_path: Optional[str] = None,
) -> OptimizationReport:
    """Run optimization campaign on multiple strategies.
    
    Args:
        strategies: List of strategy names.
        method: Optimization method.
        objective: Objective metric.
        days: Days of data to use.
        initial_capital: Initial capital.
        bayesian_iterations: Iterations for Bayesian method.
        output_path: Output JSON path.
        
    Returns:
        OptimizationReport with all results.
    """
    end_date = datetime(2026, 1, 29)
    start_date = end_date - timedelta(days=days)
    
    print("\n" + "=" * 80)
    print("PARAMETER OPTIMIZATION CAMPAIGN")
    print("=" * 80)
    print(f"\nMethod: {method}")
    print(f"Objective: {objective}")
    print(f"Period: {start_date.date()} to {end_date.date()}")
    print(f"Strategies: {len(strategies)}")
    
    results = []
    
    for strategy_name in strategies:
        result = optimize_strategy(
            strategy_name=strategy_name,
            method=method,
            objective=objective,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            bayesian_iterations=bayesian_iterations,
        )
        results.append(asdict(result))
    
    # Generate summary
    successful = [r for r in results if r["overfitting_risk"] != "error"]
    deployable = [r for r in successful if "DEPLOY" in r["recommendation"]]
    
    summary = {
        "total_strategies": len(strategies),
        "successful_optimizations": len(successful),
        "deployable_strategies": len(deployable),
        "avg_train_sharpe": sum(r["train_sharpe"] for r in successful) / max(len(successful), 1),
        "avg_validation_sharpe": sum(r["validation_sharpe"] for r in successful) / max(len(successful), 1),
    }
    
    report = OptimizationReport(
        report_date=datetime.now(timezone.utc).isoformat(),
        strategies_optimized=len(strategies),
        results=results,
        summary=summary,
    )
    
    # Print summary
    print("\n" + "=" * 80)
    print("OPTIMIZATION RESULTS")
    print("=" * 80)
    
    print(f"\n📊 SUMMARY")
    print(f"  Strategies Optimized: {summary['total_strategies']}")
    print(f"  Successful: {summary['successful_optimizations']}")
    print(f"  Deployable: {summary['deployable_strategies']}")
    print(f"  Avg Train Sharpe: {summary['avg_train_sharpe']:.2f}")
    print(f"  Avg Validation Sharpe: {summary['avg_validation_sharpe']:.2f}")
    
    print(f"\n📋 BEST PARAMETERS BY STRATEGY")
    print("-" * 80)
    
    for r in sorted(results, key=lambda x: x["validation_sharpe"], reverse=True):
        status = "✓" if "DEPLOY" in r["recommendation"] else "⚠" if r["overfitting_risk"] != "error" else "✗"
        print(f"\n{status} {r['strategy_name']}")
        print(f"    Train Sharpe: {r['train_sharpe']:.2f} | Val Sharpe: {r['validation_sharpe']:.2f}")
        print(f"    Overfit Risk: {r['overfitting_risk']}")
        if r["best_params"]:
            params_str = ", ".join(f"{k}={v}" for k, v in list(r["best_params"].items())[:3])
            print(f"    Best Params: {params_str}")
    
    print("\n" + "=" * 80)
    
    if output_path:
        with open(output_path, 'w') as f:
            json.dump(asdict(report), f, indent=2, default=str)
        print(f"\nReport saved to: {output_path}")
    
    return report


def main():
    parser = argparse.ArgumentParser(
        description="Run parameter optimization on trading strategies",
    )
    parser.add_argument(
        "--strategy",
        type=str,
        help="Strategy name to optimize",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Optimize all strategies with defined parameter spaces",
    )
    parser.add_argument(
        "--method",
        type=str,
        choices=["grid", "bayesian"],
        default="grid",
        help="Optimization method (default: grid)",
    )
    parser.add_argument(
        "--objective",
        type=str,
        choices=["sharpe_ratio", "total_return", "profit_factor", "sortino_ratio"],
        default="sharpe_ratio",
        help="Objective metric to optimize (default: sharpe_ratio)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=14,
        help="Days of data to use (default: 14)",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=10000,
        help="Initial capital (default: 10000)",
    )
    parser.add_argument(
        "--iterations",
        type=int,
        default=50,
        help="Bayesian optimization iterations (default: 50)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="reports/parameter_optimization.json",
        help="Output JSON file path",
    )
    
    args = parser.parse_args()
    
    if args.all:
        strategies = list(PARAMETER_SPACES.keys())
    elif args.strategy:
        strategies = [args.strategy]
    else:
        print("Error: Specify --strategy <name> or --all")
        sys.exit(1)
    
    run_optimization_campaign(
        strategies=strategies,
        method=args.method,
        objective=args.objective,
        days=args.days,
        initial_capital=args.capital,
        bayesian_iterations=args.iterations,
        output_path=args.output,
    )


if __name__ == "__main__":
    main()
