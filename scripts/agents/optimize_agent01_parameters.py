#!/usr/bin/env python3
"""
Parameter Optimization for Agent 01 Strategies.

Uses walk-forward validation to find optimal parameters:
1. Split data into training and validation periods
2. Optimize parameters on training period
3. Validate on out-of-sample period
4. Roll forward and repeat
5. Aggregate results to find robust parameters
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Any, Tuple
import json

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pandas as pd
import numpy as np
from itertools import product

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.repositories import MarketRepository, OHLCVBarRepository
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.momentum_value_strategy import MomentumValueStrategy
from polytrader.signals.polymarket.strategies.mean_reversion_value_strategy import MeanReversionValueStrategy
from polytrader.signals.polymarket.strategies.time_decay_value_strategy import TimeDecayValueStrategy

setup_logging()
logger = get_logger(__name__)


class ParameterOptimizer:
    """Optimize strategy parameters using walk-forward validation."""
    
    def __init__(
        self,
        strategy_name: str,
        train_period_days: int = 60,
        test_period_days: int = 30,
        min_signals: int = 10,
    ):
        """Initialize optimizer.
        
        Args:
            strategy_name: Name of strategy to optimize.
            train_period_days: Training period length.
            test_period_days: Testing period length.
            min_signals: Minimum signals required per period.
        """
        self.strategy_name = strategy_name
        self.train_period_days = train_period_days
        self.test_period_days = test_period_days
        self.min_signals = min_signals
        
        self.database = get_database()
        self.market_repo = MarketRepository(self.database)
        self.ohlcv_repo = OHLCVBarRepository(self.database)
    
    def define_parameter_grid(self, strategy_name: str) -> Dict[str, List[Any]]:
        """Define parameter grid for optimization.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Dictionary of parameter names to lists of values.
        """
        if strategy_name == "value_based_market_selection":
            return {
                "margin_of_safety": [0.15, 0.20, 0.25, 0.30],
                "min_edge_threshold": [0.03, 0.05, 0.07, 0.10],
                "min_confidence": [0.65, 0.70, 0.75],
            }
        
        elif strategy_name == "momentum_value_strategy":
            return {
                "min_momentum_strength": [0.01, 0.02, 0.03],
                "min_momentum_consistency": [0.6, 0.7, 0.8],
                "min_volume_confirmation": [1.2, 1.5, 2.0],
                "min_edge_threshold": [0.03, 0.05, 0.07],
            }
        
        elif strategy_name == "mean_reversion_value_strategy":
            return {
                "min_deviation_zscore": [1.5, 2.0, 2.5],
                "max_volume_spike": [2.0, 2.5, 3.0],
                "mean_reversion_pct": [0.6, 0.8, 1.0],
                "min_edge_threshold": [0.03, 0.05, 0.07],
            }
        
        elif strategy_name == "time_decay_value_strategy":
            return {
                "max_time_to_close_hours": [12.0, 24.0, 48.0],
                "min_stability_score": [0.6, 0.7, 0.8],
                "min_trend_strength": [0.01, 0.02, 0.03],
                "min_edge_threshold": [0.03, 0.05, 0.07],
            }
        
        else:
            raise ValueError(f"Unknown strategy: {strategy_name}")
    
    def create_strategy_instance(self, strategy_name: str, params: Dict[str, Any]):
        """Create strategy instance with parameters.
        
        Args:
            strategy_name: Strategy name.
            params: Parameter values.
        
        Returns:
            Strategy instance.
        """
        if strategy_name == "value_based_market_selection":
            return ValueBasedMarketSelection(**params)
        
        elif strategy_name == "momentum_value_strategy":
            return MomentumValueStrategy(**params)
        
        elif strategy_name == "mean_reversion_value_strategy":
            return MeanReversionValueStrategy(**params)
        
        elif strategy_name == "time_decay_value_strategy":
            return TimeDecayValueStrategy(**params)
        
        else:
            raise ValueError(f"Unknown strategy: {strategy_name}")
    
    def backtest_parameters(
        self,
        strategy_name: str,
        params: Dict[str, Any],
        start_date: datetime,
        end_date: datetime,
    ) -> Dict[str, float]:
        """Backtest strategy with parameters.
        
        Args:
            strategy_name: Strategy name.
            params: Parameter values.
            start_date: Start date.
            end_date: End date.
        
        Returns:
            Performance metrics dictionary.
        """
        strategy = self.create_strategy_instance(strategy_name, params)
        
        # Get markets in period
        with self.database.session() as session:
            from polytrader.data.storage.models import MarketModel
            from sqlalchemy import and_
            
            markets = session.query(MarketModel).filter(
                and_(
                    MarketModel.created_at >= start_date,
                    MarketModel.created_at <= end_date,
                    MarketModel.status.in_(["open", "closed"]),
                )
            ).all()
        
        # Run strategy on each market
        signals = []
        for market in markets:
            try:
                # Get OHLCV data
                ohlcv_data = self.ohlcv_repo.get_recent(
                    market_id=market.id,
                    outcome_id=None,
                    limit=100,
                )
                
                if ohlcv_data.empty:
                    continue
                
                # Prepare market data
                from polytrader.signals.polymarket.strategies.market_data import MarketData
                from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
                
                market_data = MarketData(
                    market=market,
                    outcomes=market.outcomes,
                    ohlcv=ohlcv_data,
                )
                
                context = StrategyContext()
                
                # Run strategy
                result = strategy.analyze(market, market_data, context)
                
                if result.signals:
                    signals.extend(result.signals)
                    
            except Exception as e:
                logger.warning(
                    "backtest_market_failed",
                    market_id=market.id,
                    error=str(e),
                )
                continue
        
        # Calculate metrics
        if len(signals) < self.min_signals:
            return {
                "total_signals": len(signals),
                "sharpe_ratio": -999.0,
                "win_rate": 0.0,
                "avg_edge": 0.0,
                "avg_confidence": 0.0,
            }
        
        # Extract metrics
        edges = [s.metadata.get("edge", 0.0) for s in signals]
        confidences = [s.metadata.get("confidence", 0.0) for s in signals]
        
        return {
            "total_signals": len(signals),
            "sharpe_ratio": np.mean(edges) / (np.std(edges) + 1e-6) if edges else 0.0,
            "win_rate": sum(1 for e in edges if e > 0) / len(edges) if edges else 0.0,
            "avg_edge": np.mean(edges) if edges else 0.0,
            "avg_confidence": np.mean(confidences) if confidences else 0.0,
        }
    
    def walk_forward_optimize(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> Dict[str, Any]:
        """Run walk-forward optimization.
        
        Args:
            start_date: Overall start date.
            end_date: Overall end date.
        
        Returns:
            Optimization results with best parameters.
        """
        param_grid = self.define_parameter_grid(self.strategy_name)
        
        # Generate all parameter combinations
        param_names = list(param_grid.keys())
        param_values = list(param_grid.values())
        param_combinations = list(product(*param_values))
        
        print(f"\n{'='*70}")
        print(f"WALK-FORWARD OPTIMIZATION: {self.strategy_name}")
        print(f"{'='*70}")
        print(f"Parameter grid: {len(param_combinations)} combinations")
        print(f"Train period: {self.train_period_days} days")
        print(f"Test period: {self.test_period_days} days")
        print(f"{'='*70}\n")
        
        # Walk forward
        current_date = start_date
        fold_results = []
        
        fold_num = 0
        while current_date + timedelta(days=self.train_period_days + self.test_period_days) <= end_date:
            fold_num += 1
            train_start = current_date
            train_end = current_date + timedelta(days=self.train_period_days)
            test_start = train_end
            test_end = test_start + timedelta(days=self.test_period_days)
            
            print(f"\nFold {fold_num}:")
            print(f"  Train: {train_start.date()} to {train_end.date()}")
            print(f"  Test:  {test_start.date()} to {test_end.date()}")
            
            # Optimize on train period
            best_params = None
            best_train_sharpe = -999.0
            
            for param_combo in param_combinations:
                params = dict(zip(param_names, param_combo))
                
                # Backtest on train
                train_metrics = self.backtest_parameters(
                    self.strategy_name,
                    params,
                    train_start,
                    train_end,
                )
                
                if train_metrics["sharpe_ratio"] > best_train_sharpe:
                    best_train_sharpe = train_metrics["sharpe_ratio"]
                    best_params = params
            
            if best_params is None:
                print("  ❌ No valid parameters found")
                current_date = test_end
                continue
            
            # Validate on test period
            test_metrics = self.backtest_parameters(
                self.strategy_name,
                best_params,
                test_start,
                test_end,
            )
            
            print(f"  ✅ Best params: {best_params}")
            print(f"     Train Sharpe: {best_train_sharpe:.3f}")
            print(f"     Test Sharpe:  {test_metrics['sharpe_ratio']:.3f}")
            print(f"     Test Signals: {test_metrics['total_signals']}")
            print(f"     Test Edge:    {test_metrics['avg_edge']:.4f}")
            
            fold_results.append({
                "fold": fold_num,
                "train_start": train_start.isoformat(),
                "train_end": train_end.isoformat(),
                "test_start": test_start.isoformat(),
                "test_end": test_end.isoformat(),
                "best_params": best_params,
                "train_sharpe": best_train_sharpe,
                "test_metrics": test_metrics,
            })
            
            # Roll forward
            current_date = test_end
        
        # Aggregate results to find robust parameters
        if not fold_results:
            print("\n❌ No folds completed")
            return {}
        
        # Find most common best parameters
        param_counts = {}
        for result in fold_results:
            params_tuple = tuple(sorted(result["best_params"].items()))
            param_counts[params_tuple] = param_counts.get(params_tuple, 0) + 1
        
        most_common_params = max(param_counts, key=param_counts.get)
        best_params = dict(most_common_params)
        
        # Calculate aggregate performance
        test_sharpes = [r["test_metrics"]["sharpe_ratio"] for r in fold_results]
        test_edges = [r["test_metrics"]["avg_edge"] for r in fold_results]
        
        print(f"\n{'='*70}")
        print("OPTIMIZATION COMPLETE")
        print(f"{'='*70}")
        print(f"Total folds: {len(fold_results)}")
        print(f"\nMost robust parameters (appeared in {param_counts[most_common_params]}/{len(fold_results)} folds):")
        for key, value in best_params.items():
            print(f"  {key}: {value}")
        print(f"\nAggregate performance:")
        print(f"  Avg test Sharpe: {np.mean(test_sharpes):.3f}")
        print(f"  Std test Sharpe: {np.std(test_sharpes):.3f}")
        print(f"  Avg test edge:   {np.mean(test_edges):.4f}")
        print(f"{'='*70}\n")
        
        return {
            "strategy_name": self.strategy_name,
            "best_params": best_params,
            "fold_results": fold_results,
            "aggregate_metrics": {
                "avg_test_sharpe": float(np.mean(test_sharpes)),
                "std_test_sharpe": float(np.std(test_sharpes)),
                "avg_test_edge": float(np.mean(test_edges)),
                "num_folds": len(fold_results),
                "param_stability": param_counts[most_common_params] / len(fold_results),
            },
        }


def main():
    """Run parameter optimization for all Agent 01 strategies."""
    
    # Define optimization period (last 6 months)
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=180)
    
    strategies = [
        "value_based_market_selection",
        "momentum_value_strategy",
        "mean_reversion_value_strategy",
        "time_decay_value_strategy",
    ]
    
    all_results = {}
    
    for strategy_name in strategies:
        optimizer = ParameterOptimizer(
            strategy_name=strategy_name,
            train_period_days=60,
            test_period_days=30,
            min_signals=10,
        )
        
        try:
            results = optimizer.walk_forward_optimize(start_date, end_date)
            all_results[strategy_name] = results
        except Exception as e:
            logger.error(
                "optimization_failed",
                strategy=strategy_name,
                error=str(e),
                exc_info=True,
            )
            print(f"\n❌ Optimization failed for {strategy_name}: {str(e)}\n")
    
    # Save results
    output_file = Path(__file__).parent / "optimization_results.json"
    with open(output_file, "w") as f:
        json.dump(all_results, f, indent=2, default=str)
    
    print(f"\n✅ Results saved to: {output_file}\n")


if __name__ == "__main__":
    main()
