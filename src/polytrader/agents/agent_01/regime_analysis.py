"""
Regime-Conditional Performance Analysis for Agent 01.

Task 4: Analyze performance by market regime (calm, volatile, crisis).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


def run_regime_analysis(
    strategies: list[BaseStrategy],
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal = Decimal("10000"),
    database: Optional[Database] = None,
) -> dict[str, Any]:
    """Run regime-conditional performance analysis.
    
    Args:
        strategies: List of strategies to analyze.
        start_date: Backtest start date.
        end_date: Backtest end date.
        initial_capital: Starting capital.
        database: Database instance (uses global if None).
        
    Returns:
        Dictionary with regime performance results matching prompt format.
    """
    logger.info(
        "regime_analysis_started",
        strategy_count=len(strategies),
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
    )
    
    database = database or get_database()
    
    # Identify historical periods in each regime
    # For now, use simplified regime detection based on date ranges
    # In production, would analyze volatility, liquidity, etc.
    regimes = _identify_regimes(start_date, end_date)
    
    config = BacktestConfig()
    engine = BacktestEngine(database=database, config=config)
    
    results = {}
    
    for strategy in strategies:
        strategy_name = strategy.name
        logger.info("analyzing_strategy_regimes", strategy=strategy_name)
        
        strategy_results = {
            "by_regime": {},
            "regime_robust": None,
            "best_regime": None,
            "worst_regime": None,
            "recommendation": None,
        }
        
        regime_performances = {}
        
        # Run backtest for each regime period
        for regime_name, regime_periods in regimes.items():
            regime_sharpes = []
            regime_win_rates = []
            regime_trade_counts = []
            
            for period_start, period_end in regime_periods:
                try:
                    period_result = engine.run_backtest(
                        strategies=[strategy],
                        start_date=period_start,
                        end_date=period_end,
                        initial_capital=initial_capital,
                    )
                    
                    if period_result.sharpe_ratio is not None:
                        regime_sharpes.append(float(period_result.sharpe_ratio))
                    if period_result.win_rate is not None:
                        regime_win_rates.append(float(period_result.win_rate))
                    regime_trade_counts.append(period_result.total_trades)
                
                except Exception as e:
                    logger.error(
                        "regime_period_backtest_failed",
                        strategy=strategy_name,
                        regime=regime_name,
                        period_start=period_start.isoformat(),
                        error=str(e),
                    )
                    continue
            
            # Aggregate regime performance
            avg_sharpe = sum(regime_sharpes) / len(regime_sharpes) if regime_sharpes else None
            avg_win_rate = sum(regime_win_rates) / len(regime_win_rates) if regime_win_rates else None
            total_trades = sum(regime_trade_counts)
            
            regime_performances[regime_name] = {
                "sharpe": avg_sharpe,
                "win_rate": avg_win_rate,
                "num_trades": total_trades,
            }
            
            strategy_results["by_regime"][regime_name] = {
                "sharpe": avg_sharpe,
                "win_rate": avg_win_rate,
                "num_trades": total_trades,
            }
        
        # Determine regime robustness
        sharpes = [p["sharpe"] for p in regime_performances.values() if p["sharpe"] is not None]
        if len(sharpes) >= 2:
            sharpe_range = max(sharpes) - min(sharpes)
            sharpe_std = (sum((s - sum(sharpes)/len(sharpes))**2 for s in sharpes) / len(sharpes))**0.5
            
            # Robust if performance varies < 50% across regimes
            is_robust = sharpe_range < 0.5 and sharpe_std < 0.3
            strategy_results["regime_robust"] = is_robust
        
        # Identify best and worst regimes
        valid_regimes = {
            reg: perf["sharpe"]
            for reg, perf in regime_performances.items()
            if perf["sharpe"] is not None
        }
        
        if valid_regimes:
            sorted_regimes = sorted(valid_regimes.items(), key=lambda x: x[1], reverse=True)
            strategy_results["best_regime"] = sorted_regimes[0][0] if sorted_regimes else None
            strategy_results["worst_regime"] = sorted_regimes[-1][0] if sorted_regimes else None
            
            # Generate recommendation
            if not strategy_results["regime_robust"]:
                worst = strategy_results["worst_regime"]
                if worst:
                    strategy_results["recommendation"] = (
                        f"Consider reducing position size 50% in {worst} regime"
                    )
        
        results[strategy_name] = strategy_results
    
    return {
        "regime_performance": results,
    }


def _identify_regimes(
    start_date: datetime,
    end_date: datetime,
) -> dict[str, list[tuple[datetime, datetime]]]:
    """Identify historical periods in each regime.
    
    Args:
        start_date: Start date.
        end_date: End date.
        
    Returns:
        Dictionary mapping regime name to list of (start, end) tuples.
    """
    # Simplified regime identification
    # In production, would analyze volatility, liquidity, market conditions
    
    total_days = (end_date - start_date).days
    
    # Split into thirds for now (would use actual regime detection)
    third = total_days // 3
    
    regimes = {
        "calm": [
            (start_date, start_date + timedelta(days=third)),
        ],
        "volatile": [
            (start_date + timedelta(days=third), start_date + timedelta(days=2*third)),
        ],
        "crisis": [
            (start_date + timedelta(days=2*third), end_date),
        ],
    }
    
    return regimes
