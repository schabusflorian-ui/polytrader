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

# Disable SQLAlchemy echo for backtests — echo=True in dev mode generates
# millions of log lines that dominate runtime via I/O.
import os as _os
_os.environ["ENVIRONMENT"] = "production"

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
            "min_signal_strength": [0.3, 0.5, 0.7],
            "min_time_to_close_hours": [1.0, 4.0, 12.0],
            "early_entry_days": [14.0, 30.0, 60.0],
            "time_decay_threshold": [0.4, 0.6, 0.8],
        },
        "bayesian": {
            "min_signal_strength": (0.2, 0.8),
            "min_time_to_close_hours": (0.5, 24.0),
            "early_entry_days": (7.0, 90.0),
            "time_decay_threshold": (0.3, 0.9),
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

    # --- Tier 3: Previously missing parameter spaces ---

    # Agent 01 - Momentum Value
    "momentum_value_strategy": {
        "grid": {
            "min_momentum_strength": [0.010, 0.015, 0.025],
            "min_momentum_consistency": [0.5, 0.6, 0.7],
            "min_volume_confirmation": [1.0, 1.2, 1.5],
            "min_edge_threshold": [0.02, 0.03, 0.05],
            "lookback_period": [5, 10, 15],
            # min_confidence ranked #2 in sensitivity (impact=0.70, best=higher)
            # was missing from original grid — added 2026-03-05
            "min_confidence": [0.5, 0.6, 0.7],
        },
        "bayesian": {
            "min_momentum_strength": (0.005, 0.04),
            "min_momentum_consistency": (0.4, 0.8),
            "min_volume_confirmation": (0.8, 2.0),
            "min_edge_threshold": (0.01, 0.08),
            "lookback_period": (3, 20),
            "min_confidence": (0.4, 0.8),
        },
    },

    # Agent 01 - Mean Reversion Value
    "mean_reversion_value_strategy": {
        "grid": {
            "min_deviation_zscore": [1.5, 2.0, 2.5],
            "max_volume_spike": [2.0, 2.5, 3.0],
            "mean_reversion_pct": [0.6, 0.8, 0.9],
            "min_edge_threshold": [2.0, 3.0, 5.0],
            "lookback_period": [5, 10, 15],
        },
        "bayesian": {
            "min_deviation_zscore": (1.0, 3.5),
            "max_volume_spike": (1.5, 4.0),
            "mean_reversion_pct": (0.5, 1.0),
            "min_edge_threshold": (1.0, 8.0),
            "lookback_period": (3, 20),
        },
    },

    # Agent 01 - Time Decay Value
    "time_decay_value_strategy": {
        "grid": {
            "max_time_to_close_hours": [12.0, 24.0, 48.0],
            "min_time_to_close_hours": [0.5, 1.0, 2.0],
            "min_stability_score": [0.5, 0.7, 0.8],
            "min_trend_strength": [0.01, 0.02, 0.03],
            "lookback_period": [8, 15, 20],
        },
        "bayesian": {
            "max_time_to_close_hours": (6.0, 72.0),
            "min_time_to_close_hours": (0.25, 4.0),
            "min_stability_score": (0.3, 0.9),
            "min_trend_strength": (0.005, 0.05),
            "lookback_period": (5, 25),
        },
    },

    # Agent 02 - Sentiment Divergence
    "sentiment_divergence_strategy": {
        "grid": {
            "divergence_threshold": [0.2, 0.3, 0.4],
            "min_confidence": [0.6, 0.7, 0.8],
            "lookback_hours": [12, 24, 48],
        },
        "bayesian": {
            "divergence_threshold": (0.1, 0.6),
            "min_confidence": (0.5, 0.9),
            "lookback_hours": (6, 72),
        },
    },

    # Agent 03 - Correlation Arbitrage
    "correlation_arbitrage_strategy": {
        "grid": {
            "mispricing_threshold": [0.03, 0.05, 0.08],
            "min_correlation": [0.2, 0.3, 0.5],
            "max_time_to_close_hours": [72, 168, 336],
        },
        "bayesian": {
            "mispricing_threshold": (0.01, 0.15),
            "min_correlation": (0.1, 0.7),
            "max_time_to_close_hours": (24, 504),
        },
    },

    # Agent 04 - Whale Following
    "whale_following_strategy": {
        "grid": {
            "min_whale_win_rate": [0.55, 0.60, 0.70],
            "min_composite_score": [0.5, 0.7, 0.8],
            "min_whale_activity": [0.2, 0.3, 0.4],
            "min_smart_money": [0.3, 0.4, 0.5],
        },
        "bayesian": {
            "min_whale_win_rate": (0.50, 0.80),
            "min_composite_score": (0.4, 0.9),
            "min_whale_activity": (0.1, 0.6),
            "min_smart_money": (0.2, 0.7),
        },
    },

    # Agent 06 - Orderflow
    "orderflow_strategy": {
        "grid": {
            "min_imbalance_ratio": [1.2, 1.5, 2.0],
            "min_informed_score": [0.3, 0.4, 0.6],
            "min_signal_strength": [0.15, 0.2, 0.3],
            "max_toxicity_for_entry": [0.3, 0.4, 0.5],
        },
        "bayesian": {
            "min_imbalance_ratio": (1.0, 3.0),
            "min_informed_score": (0.2, 0.7),
            "min_signal_strength": (0.1, 0.5),
            "max_toxicity_for_entry": (0.2, 0.6),
        },
    },

    # Agent 09 - Regime Adaptive Systematic
    "regime_adaptive_systematic": {
        "grid": {
            "high_vol_threshold": [0.03, 0.05, 0.08],
            "high_vol_confidence_scale": [0.4, 0.6, 0.8],
            "trend_strength_threshold": [0.3, 0.5, 0.7],
            "min_abs_return_for_signal": [0.01, 0.015, 0.025],
            "max_sharpe_for_strength": [1.5, 2.0, 3.0],
        },
        "bayesian": {
            "high_vol_threshold": (0.02, 0.10),
            "high_vol_confidence_scale": (0.3, 0.9),
            "trend_strength_threshold": (0.2, 0.8),
            "min_abs_return_for_signal": (0.005, 0.04),
            "max_sharpe_for_strength": (1.0, 4.0),
        },
    },

    # Agent 09 - Thorp Quantitative (Kelly-style)
    "thorp_quantitative": {
        "grid": {
            "kelly_fraction": [0.15, 0.25, 0.35],
            "max_edge_for_cap": [0.10, 0.15, 0.25],
            "min_abs_return_for_signal": [0.002, 0.01, 0.02],
            "max_strength": [0.5, 0.65, 0.8],
            "lookback_bars": [10, 20, 30],
        },
        "bayesian": {
            "kelly_fraction": (0.05, 0.50),
            "max_edge_for_cap": (0.05, 0.30),
            "min_abs_return_for_signal": (0.001, 0.03),
            "max_strength": (0.3, 0.9),
            "lookback_bars": (5, 40),
        },
    },

    # Agent 01 - Value Based Market Selection
    "value_based_market_selection": {
        "grid": {
            "margin_of_safety": [0.10, 0.15, 0.25],
            "min_edge_threshold": [0.03, 0.05, 0.08],
            "min_confidence": [0.4, 0.5, 0.65],
            "lookback_period": [5, 10, 15],
        },
        "bayesian": {
            "margin_of_safety": (0.05, 0.35),
            "min_edge_threshold": (0.01, 0.12),
            "min_confidence": (0.3, 0.8),
            "lookback_period": (3, 20),
        },
    },

    # Agent 01 - Clear Win Detection
    "clear_win_detection": {
        "grid": {
            "max_margin": [0.40, 0.60, 0.80],
            "min_probability": [0.70, 0.75, 0.85],
            "min_edge_threshold": [0.03, 0.05, 0.08],
        },
        "bayesian": {
            "max_margin": (0.30, 0.90),
            "min_probability": (0.60, 0.90),
            "min_edge_threshold": (0.01, 0.12),
        },
    },

    # Agent 08 - Favorite Overpricing
    "favorite_overpricing": {
        "grid": {
            "favorite_overpricing_threshold": [0.82, 0.88, 0.93],
            "min_underdog_price": [0.03, 0.05, 0.08],
            "max_underdog_price": [0.15, 0.20, 0.30],
            "base_strength": [0.3, 0.4, 0.5],
        },
        "bayesian": {
            "favorite_overpricing_threshold": (0.75, 0.95),
            "min_underdog_price": (0.02, 0.12),
            "max_underdog_price": (0.10, 0.40),
            "base_strength": (0.2, 0.7),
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
        end_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    if start_date is None:
        start_date = end_date - timedelta(days=90)
    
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
    end_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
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


def run_pipeline_baseline(
    strategy_name: str, days: int, capital: float,
    max_markets: Optional[int] = None,
    end_date: Optional[datetime] = None,
) -> None:
    """Run baseline measurement using the optimization pipeline."""
    from polytrader.backtest.strategy_optimization_pipeline import (
        StrategyOptimizationPipeline,
    )

    end_date = end_date or datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    start_date = end_date - timedelta(days=days)

    print(f"\n{'=' * 70}")
    print(f"BASELINE: {strategy_name}")
    print(f"{'=' * 70}")
    print(f"  Period: {start_date.date()} to {end_date.date()}")
    if max_markets:
        print(f"  Max markets: {max_markets}")

    pipeline = StrategyOptimizationPipeline(max_markets=max_markets)
    result = pipeline.measure_baseline(
        strategy_name=strategy_name,
        start_date=start_date,
        end_date=end_date,
        initial_capital=Decimal(str(capital)),
    )

    print(f"  Sharpe:       {result.sharpe_ratio:.3f}")
    print(f"  Sortino:      {result.sortino_ratio:.3f}")
    print(f"  Return:       {result.total_return_pct:.2f}%")
    print(f"  Max DD:       {result.max_drawdown_pct:.2f}%")
    print(f"  Win Rate:     {result.win_rate:.2f}")
    print(f"  Profit Factor:{result.profit_factor:.2f}")
    print(f"  Trades:       {result.total_trades}")

    report = pipeline.generate_report(strategy_name, baseline=result)
    print(f"\n  Report saved: reports/optimization/{strategy_name}.json")


def run_pipeline_sensitivity(
    strategy_name: str, days: int, capital: float, objective: str,
    max_markets: Optional[int] = None,
    end_date: Optional[datetime] = None,
) -> None:
    """Run sensitivity analysis using the optimization pipeline."""
    from polytrader.backtest.strategy_optimization_pipeline import (
        StrategyOptimizationPipeline,
    )

    end_date = end_date or datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    start_date = end_date - timedelta(days=days)

    if strategy_name not in PARAMETER_SPACES:
        print(f"ERROR: No parameter space defined for {strategy_name}")
        sys.exit(1)

    print(f"\n{'=' * 70}")
    print(f"SENSITIVITY: {strategy_name}")
    print(f"{'=' * 70}")
    print(f"  Period: {start_date.date()} to {end_date.date()}")
    print(f"  Objective: {objective}")

    pipeline = StrategyOptimizationPipeline(max_markets=max_markets)

    # Measure baseline first
    baseline = pipeline.measure_baseline(
        strategy_name=strategy_name,
        start_date=start_date,
        end_date=end_date,
        initial_capital=Decimal(str(capital)),
    )
    print(f"  Baseline Sharpe: {baseline.sharpe_ratio:.3f}")

    param_space = PARAMETER_SPACES[strategy_name]["grid"]
    sensitivity = pipeline.run_sensitivity(
        strategy_name=strategy_name,
        param_space=param_space,
        start_date=start_date,
        end_date=end_date,
        initial_capital=Decimal(str(capital)),
        objective=objective,
    )

    print(f"\n  Parameter Sensitivity Ranking:")
    print(f"  {'Param':<30} {'Impact':>8}  {'Direction':>10}  Scores")
    print(f"  {'-' * 75}")
    for r in sensitivity.rankings:
        scores_str = ", ".join(f"{k}={v:.3f}" for k, v in r["scores"].items())
        print(
            f"  {r['name']:<30} {r['impact']:>8.4f}  {r['best_direction']:>10}  {scores_str}"
        )

    report = pipeline.generate_report(
        strategy_name, baseline=baseline, sensitivity=sensitivity
    )
    print(f"\n  Report saved: reports/optimization/{strategy_name}.json")


def run_pipeline_full(
    strategy_name: str,
    days: int,
    capital: float,
    objective: str,
    method: str,
    iterations: int,
    max_markets: Optional[int] = None,
    end_date: Optional[datetime] = None,
    train_days: int = 30,
    test_days: int = 7,
) -> None:
    """Run full optimization + validation pipeline.

    Flow: baseline -> sensitivity -> auto-reduce grid -> optimize -> validate -> report.
    Sensitivity analysis ranks parameters by impact, then only the top 3
    are used for grid search, reducing combinations from 3^N to 3^3 = 27.
    """
    from polytrader.backtest.strategy_optimization_pipeline import (
        StrategyOptimizationPipeline,
    )

    end_date = end_date or datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    start_date = end_date - timedelta(days=days)

    if strategy_name not in PARAMETER_SPACES:
        print(f"ERROR: No parameter space defined for {strategy_name}")
        sys.exit(1)

    print(f"\n{'=' * 70}")
    print(f"FULL OPTIMIZATION: {strategy_name}")
    print(f"{'=' * 70}")
    print(f"  Period: {start_date.date()} to {end_date.date()}")
    if max_markets:
        print(f"  Max markets: {max_markets}")

    pipeline = StrategyOptimizationPipeline(max_markets=max_markets)

    # Step 1: Baseline
    print(f"\n--- Step 1: Baseline (1 backtest) ---")
    baseline = pipeline.measure_baseline(
        strategy_name=strategy_name,
        start_date=start_date,
        end_date=end_date,
        initial_capital=Decimal(str(capital)),
    )
    print(f"  Sharpe: {baseline.sharpe_ratio:.3f}, Trades: {baseline.total_trades}")

    # Step 2: Sensitivity analysis
    print(f"\n--- Step 2: Sensitivity Analysis ---")
    full_param_space = PARAMETER_SPACES[strategy_name]["grid"]
    n_sensitivity = 1 + 2 * len(full_param_space)  # baseline + 2 perturbations per param
    print(f"  Params: {list(full_param_space.keys())}")
    print(f"  Backtests: ~{n_sensitivity}")

    sensitivity = pipeline.run_sensitivity(
        strategy_name=strategy_name,
        param_space=full_param_space,
        start_date=start_date,
        end_date=end_date,
        initial_capital=Decimal(str(capital)),
        objective=objective,
    )

    print(f"\n  Sensitivity Ranking:")
    for r in sensitivity.rankings:
        print(f"    {r['name']:<30} impact={r['impact']:.4f}  best={r['best_direction']}")

    # Step 3: Auto-reduce grid to top 3 params
    print(f"\n--- Step 3: Grid Reduction ---")
    reduced_space = pipeline.reduce_param_space(full_param_space, sensitivity, top_k=3)
    from itertools import product as _product
    n_combos = 1
    for v in reduced_space.values():
        n_combos *= len(v)
    print(f"  Reduced: {list(full_param_space.keys())} -> {list(reduced_space.keys())}")
    print(f"  Grid combinations: {n_combos}")

    # Step 4: Optimize on first 80%
    print(f"\n--- Step 4: Grid Search ({n_combos} backtests) ---")
    opt_days = int(days * 0.8)
    opt_end = start_date + timedelta(days=opt_days)
    print(f"  Optimization period: {start_date.date()} to {opt_end.date()}")

    optimization = pipeline.optimize(
        strategy_name=strategy_name,
        param_space=reduced_space,
        start_date=start_date,
        end_date=opt_end,
        initial_capital=Decimal(str(capital)),
        objective=objective,
        method=method,
        bayesian_iterations=iterations,
    )
    print(f"  Best params: {optimization.best_params}")
    print(f"  Best score:  {optimization.best_score:.3f}")

    # Step 5: Validate
    print(f"\n--- Step 5: Walk-Forward Validation ---")
    validation = pipeline.validate(
        strategy_name=strategy_name,
        best_params=optimization.best_params,
        start_date=start_date,
        end_date=end_date,
        initial_capital=Decimal(str(capital)),
        train_days=train_days,
        test_days=test_days,
    )
    print(f"  Passed:            {validation.passed}")
    print(f"  Holdout Sharpe:    {validation.holdout_sharpe:.3f}")
    print(f"  Overfitting Score: {validation.overfitting_score:.2f}")
    print(f"  Consistency Score: {validation.consistency_score:.2f}")
    if validation.rejection_reasons:
        print(f"  Rejection reasons:")
        for reason in validation.rejection_reasons:
            print(f"    - {reason}")

    # Step 6: Generate report
    report = pipeline.generate_report(
        strategy_name,
        baseline=baseline,
        sensitivity=sensitivity,
        optimization=optimization,
        validation=validation,
    )
    print(f"\n  Recommendation: {report.recommendation}")
    print(f"  Report saved: reports/optimization/{strategy_name}.json")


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
        choices=["grid", "bayesian", "auto"],
        default="grid",
        help="Optimization method (default: grid)",
    )
    parser.add_argument(
        "--objective",
        type=str,
        choices=[
            "sharpe_ratio", "total_return", "profit_factor",
            "sortino_ratio", "composite",
        ],
        default="sharpe_ratio",
        help="Objective metric to optimize (default: sharpe_ratio)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=90,
        help="Days of data to use (default: 90)",
    )
    parser.add_argument(
        "--end-date",
        type=str,
        default=None,
        help="End date for backtest period YYYY-MM-DD (default: today)",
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

    # Pipeline mode flags
    parser.add_argument(
        "--baseline",
        action="store_true",
        help="Run baseline measurement only (requires --strategy)",
    )
    parser.add_argument(
        "--sensitivity",
        action="store_true",
        help="Run sensitivity analysis (requires --strategy)",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Run full optimize + validate pipeline (requires --strategy)",
    )
    parser.add_argument(
        "--max-markets",
        type=int,
        default=None,
        help="Limit number of markets to process (for faster testing)",
    )
    parser.add_argument(
        "--train-days",
        type=int,
        default=30,
        help="Walk-forward training window in days (default: 30)",
    )
    parser.add_argument(
        "--test-days",
        type=int,
        default=7,
        help="Walk-forward test window in days (default: 7)",
    )

    args = parser.parse_args()

    # Pipeline modes (require --strategy)
    # Parse end date (default to today if not specified)
    end = (
        datetime.strptime(args.end_date, "%Y-%m-%d")
        if args.end_date
        else datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    )

    # Validate train_days < total days
    if hasattr(args, "train_days") and args.train_days >= args.days:
        print(f"WARNING: train_days ({args.train_days}) >= total days ({args.days}), "
              f"reducing train_days to {max(7, args.days // 3)}")
        args.train_days = max(7, args.days // 3)

    if args.baseline:
        if not args.strategy:
            print("Error: --baseline requires --strategy")
            sys.exit(1)
        run_pipeline_baseline(args.strategy, args.days, args.capital, args.max_markets, end)
        return

    if args.sensitivity:
        if not args.strategy:
            print("Error: --sensitivity requires --strategy")
            sys.exit(1)
        run_pipeline_sensitivity(
            args.strategy, args.days, args.capital, args.objective, args.max_markets, end
        )
        return

    if args.validate:
        if not args.strategy:
            print("Error: --validate requires --strategy")
            sys.exit(1)
        run_pipeline_full(
            args.strategy, args.days, args.capital, args.objective,
            args.method, args.iterations, args.max_markets, end,
            args.train_days, args.test_days,
        )
        return

    # Legacy campaign mode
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
