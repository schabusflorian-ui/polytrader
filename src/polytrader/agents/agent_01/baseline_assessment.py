"""
Baseline Performance Assessment for Agent 01.

Task 1: Establish baseline performance for each value strategy with default parameters.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from polytrader.agents.agent_01.data_adapter import SparseDataAdapter
from polytrader.agents.agent_01.statistical_tools import bootstrap_confidence_intervals
from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.results import BacktestResult
from polytrader.backtest.walk_forward import WalkForwardAnalyzer
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


def run_baseline_assessment(
    strategies: list[BaseStrategy],
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal = Decimal("10000"),
    train_period_days: int = 180,  # 6 months
    test_period_days: int = 60,  # 2 months
    database: Optional[Database] = None,
) -> dict[str, Any]:
    """Run baseline performance assessment for strategies.
    
    Args:
        strategies: List of strategies to assess.
        start_date: Backtest start date.
        end_date: Backtest end date.
        initial_capital: Starting capital.
        train_period_days: Training period duration in days.
        test_period_days: Testing period duration in days.
        database: Database instance (uses global if None).
        
    Returns:
        Dictionary with baseline performance results matching prompt format.
    """
    logger.info(
        "baseline_assessment_started",
        strategy_count=len(strategies),
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
    )
    
    database = database or get_database()
    data_adapter = SparseDataAdapter(database)
    
    # Check data availability
    data_availability = data_adapter.check_data_availability(start_date, end_date)
    logger.info("data_availability", **data_availability)
    
    # Initialize backtest engine
    config = BacktestConfig()
    engine = BacktestEngine(database=database, config=config)
    walk_forward = WalkForwardAnalyzer(engine=engine, config=config)
    
    baseline_results = {}
    strategy_ranking = []
    
    # Assess each strategy
    for strategy in strategies:
        strategy_name = strategy.name
        logger.info("assessing_strategy", strategy=strategy_name)
        
        try:
            # Run walk-forward validation
            train_period = timedelta(days=train_period_days)
            test_period = timedelta(days=test_period_days)
            
            wf_result = walk_forward.run_walk_forward(
                strategies=[strategy],
                start_date=start_date,
                end_date=end_date,
                train_period=train_period,
                test_period=test_period,
                initial_capital=initial_capital,
            )
            
            # Extract metrics from test results (out-of-sample)
            test_results = wf_result.test_results
            if not test_results:
                logger.warning("no_test_results", strategy=strategy_name)
                baseline_results[strategy_name] = {
                    "status": "no_data",
                    "error": "No test results generated",
                }
                continue
            
            # Aggregate metrics from all test windows
            metrics = _aggregate_walk_forward_metrics(test_results, initial_capital)
            
            # Calculate bootstrap confidence intervals
            returns = [float(r.total_return_pct) for r in test_results if r.total_return_pct]
            sharpe_ratios = [float(r.sharpe_ratio) for r in test_results if r.sharpe_ratio is not None]
            
            return_ci = bootstrap_confidence_intervals(returns) if returns else (None, None)
            sharpe_ci = bootstrap_confidence_intervals(sharpe_ratios) if sharpe_ratios else (None, None)
            
            # Flag as preliminary if sample size is small
            sample_size = len(test_results)
            is_preliminary = sample_size < 5  # Need at least 5 windows
            
            baseline_results[strategy_name] = {
                "total_return": float(metrics["total_return_pct"]),
                "total_return_ci_95": list(return_ci),
                "sharpe_ratio": float(metrics["sharpe_ratio"]),
                "sharpe_ci_95": list(sharpe_ci),
                "sortino_ratio": float(metrics["sortino_ratio"]) if metrics.get("sortino_ratio") else None,
                "max_drawdown": float(metrics["max_drawdown_pct"]),
                "win_rate": float(metrics["win_rate"]),
                "profit_factor": float(metrics["profit_factor"]) if metrics.get("profit_factor") else None,
                "avg_trade_duration_days": float(metrics["avg_trade_duration_days"]) if metrics.get("avg_trade_duration_days") else None,
                "num_trades": metrics["total_trades"],
                "avg_edge_per_trade": float(metrics["avg_edge_per_trade"]) if metrics.get("avg_edge_per_trade") else None,
                "is_preliminary": is_preliminary,
                "sample_size": sample_size,
                "walk_forward": {
                    "overfitting_score": float(wf_result.overfitting_score),
                    "consistency_score": float(wf_result.consistency_score),
                    "num_windows": len(test_results),
                },
            }
            
            # Add to ranking
            strategy_ranking.append({
                "strategy": strategy_name,
                "sharpe": float(metrics["sharpe_ratio"]),
            })
            
            logger.info(
                "strategy_assessed",
                strategy=strategy_name,
                sharpe=float(metrics["sharpe_ratio"]),
                return_pct=float(metrics["total_return_pct"]),
            )
        
        except Exception as e:
            logger.error(
                "strategy_assessment_failed",
                strategy=strategy_name,
                error=str(e),
                exc_info=True,
            )
            baseline_results[strategy_name] = {
                "status": "error",
                "error": str(e),
            }
    
    # Sort ranking by Sharpe
    strategy_ranking.sort(key=lambda x: x["sharpe"], reverse=True)
    for i, entry in enumerate(strategy_ranking, 1):
        entry["rank"] = i
    
    return {
        "baseline_performance": baseline_results,
        "strategy_ranking": strategy_ranking,
        "data_availability": data_availability,
    }


def _aggregate_walk_forward_metrics(
    test_results: list[BacktestResult],
    initial_capital: Decimal,
) -> dict[str, Any]:
    """Aggregate metrics from multiple walk-forward test windows.
    
    Args:
        test_results: List of BacktestResult from test windows.
        initial_capital: Initial capital for each window.
        
    Returns:
        Aggregated metrics dictionary.
    """
    if not test_results:
        return {}
    
    # Aggregate trades across all windows
    all_trades = []
    total_trades = 0
    winning_trades = 0
    losing_trades = 0
    total_pnl = Decimal("0")
    total_edge = Decimal("0")
    trade_durations = []
    
    for result in test_results:
        if result.trades:
            all_trades.extend(result.trades)
            total_trades += len(result.trades)
            
            for trade in result.trades:
                if trade.pnl:
                    total_pnl += trade.pnl
                    if trade.pnl > 0:
                        winning_trades += 1
                    else:
                        losing_trades += 1
                
                # Edge calculation from trade metadata if available
                if hasattr(trade, "metadata") and trade.metadata:
                    edge_value = trade.metadata.get("edge")
                    if edge_value:
                        try:
                            total_edge += Decimal(str(edge_value))
                        except (ValueError, TypeError):
                            pass
                
                if trade.entry_time and trade.exit_time:
                    duration = (trade.exit_time - trade.entry_time).total_seconds() / 86400  # days
                    trade_durations.append(duration)
    
    # Calculate aggregated metrics
    win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0.0
    
    # Profit factor
    gross_profit = sum(t.pnl for t in all_trades if t.pnl and t.pnl > 0) or Decimal("0")
    gross_loss = abs(sum(t.pnl for t in all_trades if t.pnl and t.pnl < 0) or Decimal("0"))
    profit_factor = float(gross_profit / gross_loss) if gross_loss > 0 else None
    
    # Average trade duration
    avg_trade_duration_days = sum(trade_durations) / len(trade_durations) if trade_durations else None
    
    # Average edge per trade
    avg_edge_per_trade = float(total_edge / total_trades) if total_trades > 0 and total_edge > 0 else None
    
    # Aggregate returns (weighted average by window size)
    total_return = sum(
        float(r.total_return_pct) for r in test_results if r.total_return_pct
    ) / len(test_results) if test_results else 0.0
    
    # Aggregate Sharpe (average)
    sharpe_ratios = [float(r.sharpe_ratio) for r in test_results if r.sharpe_ratio is not None]
    sharpe_ratio = sum(sharpe_ratios) / len(sharpe_ratios) if sharpe_ratios else 0.0
    
    # Aggregate Sortino (average)
    sortino_ratios = [float(r.sortino_ratio) for r in test_results if r.sortino_ratio is not None]
    sortino_ratio = sum(sortino_ratios) / len(sortino_ratios) if sortino_ratios else None
    
    # Max drawdown (worst across all windows)
    max_drawdowns = [float(r.max_drawdown_pct) for r in test_results if r.max_drawdown_pct is not None]
    max_drawdown = max(max_drawdowns) if max_drawdowns else 0.0
    
    return {
        "total_return_pct": total_return,
        "sharpe_ratio": sharpe_ratio,
        "sortino_ratio": sortino_ratio,
        "max_drawdown_pct": max_drawdown,
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "total_trades": total_trades,
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "avg_trade_duration_days": avg_trade_duration_days,
        "avg_edge_per_trade": avg_edge_per_trade,
    }
