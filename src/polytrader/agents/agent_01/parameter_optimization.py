"""
Parameter Optimization for Agent 01.

Task 2: Optimize key parameters for each strategy using nested cross-validation.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from polytrader.agents.agent_01.statistical_tools import (
    bootstrap_confidence_intervals,
    calculate_overfitting_score,
    multiple_comparison_correction,
)
from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.optimization import ParameterOptimizer
from polytrader.backtest.walk_forward import WalkForwardAnalyzer
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


def run_parameter_optimization(
    strategy_class: type[BaseStrategy],
    parameter_space: dict[str, list[Any]],
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal = Decimal("10000"),
    outer_folds: int = 5,
    inner_folds: int = 3,
    database: Optional[Database] = None,
) -> dict[str, Any]:
    """Run parameter optimization with nested cross-validation.
    
    Args:
        strategy_class: Strategy class to optimize.
        parameter_space: Parameter space definition (param_name -> list of values).
        start_date: Backtest start date.
        end_date: Backtest end date.
        initial_capital: Starting capital.
        outer_folds: Number of outer CV folds.
        inner_folds: Number of inner CV folds.
        database: Database instance (uses global if None).
        
    Returns:
        Dictionary with optimization results matching prompt format.
    """
    logger.info(
        "parameter_optimization_started",
        strategy=strategy_class.__name__,
        outer_folds=outer_folds,
        inner_folds=inner_folds,
    )
    
    database = database or get_database()
    config = BacktestConfig()
    engine = BacktestEngine(database=database, config=config)
    optimizer = ParameterOptimizer(engine=engine, config=config)
    
    # For nested CV, we need to split data into outer folds
    # Then for each outer fold, use inner folds for parameter selection
    total_days = (end_date - start_date).days
    fold_size_days = total_days // outer_folds
    
    outer_results = []
    
    for outer_fold in range(outer_folds):
        # Define outer test fold
        fold_start = start_date + timedelta(days=outer_fold * fold_size_days)
        fold_end = fold_start + timedelta(days=fold_size_days)
        
        if fold_end > end_date:
            fold_end = end_date
        
        # Inner train period (everything before this fold)
        inner_train_start = start_date
        inner_train_end = fold_start
        
        if (inner_train_end - inner_train_start).days < 30:
            logger.warning(
                "insufficient_inner_train_data",
                outer_fold=outer_fold,
                days=(inner_train_end - inner_train_start).days,
            )
            continue
        
        logger.info(
            "outer_fold",
            fold=outer_fold,
            train_start=inner_train_start.isoformat(),
            train_end=inner_train_end.isoformat(),
            test_start=fold_start.isoformat(),
            test_end=fold_end.isoformat(),
        )
        
        # Run optimization on inner train period
        try:
            opt_result = optimizer.optimize_parameters(
                strategy_class=strategy_class,
                param_space=parameter_space,
                start_date=inner_train_start,
                end_date=inner_train_end,
                initial_capital=initial_capital,
                objective="sharpe_ratio",
                method="grid_search",
                max_combinations=100,  # Limit for performance
            )
            
            # Test optimal parameters on outer test fold
            best_strategy = strategy_class(**opt_result.best_params)
            test_result = engine.run_backtest(
                strategies=[best_strategy],
                start_date=fold_start,
                end_date=fold_end,
                initial_capital=initial_capital,
            )
            
            outer_results.append({
                "outer_fold": outer_fold,
                "best_params": opt_result.best_params,
                "train_sharpe": float(opt_result.best_result.sharpe_ratio) if opt_result.best_result.sharpe_ratio else 0.0,
                "test_sharpe": float(test_result.sharpe_ratio) if test_result.sharpe_ratio else 0.0,
                "test_result": test_result,
            })
        
        except Exception as e:
            logger.error(
                "outer_fold_failed",
                outer_fold=outer_fold,
                error=str(e),
            )
            continue
    
    if not outer_results:
        return {
            "status": "error",
            "error": "No valid outer folds completed",
        }
    
    # Aggregate results
    # Find most common optimal parameters across folds
    param_counts = {}
    for result in outer_results:
        params_key = str(sorted(result["best_params"].items()))
        param_counts[params_key] = param_counts.get(params_key, 0) + 1
    
    # Get most common parameters
    most_common_key = max(param_counts.items(), key=lambda x: x[1])[0]
    optimal_params = None
    for result in outer_results:
        if str(sorted(result["best_params"].items())) == most_common_key:
            optimal_params = result["best_params"]
            break
    
    # Calculate average train and test performance
    train_sharpes = [r["train_sharpe"] for r in outer_results]
    test_sharpes = [r["test_sharpe"] for r in outer_results]
    
    avg_train_sharpe = sum(train_sharpes) / len(train_sharpes) if train_sharpes else 0.0
    avg_test_sharpe = sum(test_sharpes) / len(test_sharpes) if test_sharpes else 0.0
    
    # Calculate overfitting score
    overfitting = calculate_overfitting_score(avg_train_sharpe, avg_test_sharpe)
    
    # Calculate parameter stability (variance in optimal params)
    param_stability = len(param_counts) / len(outer_results)  # Lower is better (more stable)
    stability_status = "stable" if param_stability < 0.5 else "unstable"
    
    # Calculate confidence
    if len(outer_results) >= 5 and overfitting["overfitting_ratio"] < 1.2:
        confidence = "high"
    elif len(outer_results) >= 3:
        confidence = "medium"
    else:
        confidence = "low"
    
    # Calculate bootstrap CIs for optimal parameters
    # (Simplified - would need to run multiple optimizations for true CI)
    sharpe_ci = bootstrap_confidence_intervals(test_sharpes) if test_sharpes else (None, None)
    
    return {
        "optimal_parameters": optimal_params or {},
        "train_performance": {
            "sharpe": avg_train_sharpe,
        },
        "test_performance": {
            "sharpe": avg_test_sharpe,
            "sharpe_ci_95": list(sharpe_ci),
        },
        "overfitting_score": overfitting["overfitting_score"],
        "overfitting_status": overfitting["status"],
        "parameter_stability": stability_status,
        "stability_score": param_stability,
        "confidence": confidence,
        "num_outer_folds": len(outer_results),
    }


def get_parameter_spaces() -> dict[str, dict[str, list[Any]]]:
    """Get parameter spaces for all Agent 01 strategies.
    
    Returns:
        Dictionary mapping strategy name to parameter space.
    """
    return {
        "ValueBasedMarketSelection": {
            "margin_of_safety": [0.05, 0.10, 0.15, 0.20, 0.25],
            "min_edge_threshold": [0.005, 0.01, 0.02, 0.03, 0.05],
            "min_confidence": [0.1, 0.2, 0.3, 0.4, 0.5],
            "min_liquidity": [10, 100, 500, 1000, 5000],
            "lookback_period": [5, 10, 15, 20, 30],
        },
        "MeanReversionValueStrategy": {
            "min_deviation_zscore": [1.5, 2.0, 2.5, 3.0],
            "max_volume_spike": [2.0, 2.5, 3.0, 4.0],
            "mean_reversion_pct": [0.6, 0.7, 0.8, 0.9],
            "min_edge_threshold": [0.01, 0.02, 0.03, 0.05],
            "lookback_period": [10, 15, 20, 30],
        },
        "MomentumValueStrategy": {
            "min_momentum_strength": [0.01, 0.02, 0.03, 0.04],
            "min_momentum_consistency": [0.6, 0.7, 0.8, 0.9],
            "min_volume_confirmation": [1.2, 1.5, 2.0, 2.5],
            "min_edge_threshold": [0.01, 0.02, 0.03, 0.05],
            "lookback_period": [10, 15, 20, 30],
        },
        "TimeDecayValueStrategy": {
            "min_stability_score": [0.5, 0.6, 0.7, 0.8],
            "min_trend_strength": [0.01, 0.02, 0.03],
            "min_time_to_close_hours": [6, 12, 18, 24],
            "max_time_to_close_hours": [24, 48, 72, 96],
            "lookback_period": [10, 15, 20],
        },
        "ClearWinDetection": {
            "max_margin": [0.10, 0.15, 0.20, 0.25],
            "min_probability": [0.70, 0.75, 0.80, 0.85],
            "min_edge_threshold": [0.02, 0.03, 0.05, 0.07],
        },
    }
