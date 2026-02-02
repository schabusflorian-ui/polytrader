"""
Execution Reality Check for Agent 01.

Task 6: Test strategies with realistic execution assumptions.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


def run_execution_analysis(
    strategies: list[BaseStrategy],
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal = Decimal("10000"),
    database: Optional[Database] = None,
) -> dict[str, Any]:
    """Run execution reality check analysis.
    
    Args:
        strategies: List of strategies to analyze.
        start_date: Backtest start date.
        end_date: Backtest end date.
        initial_capital: Starting capital.
        database: Database instance (uses global if None).
        
    Returns:
        Dictionary with execution analysis results matching prompt format.
    """
    logger.info(
        "execution_analysis_started",
        strategy_count=len(strategies),
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
    )
    
    database = database or get_database()
    
    results = {}
    
    for strategy in strategies:
        strategy_name = strategy.name
        logger.info("analyzing_execution", strategy=strategy_name)
        
        # Run ideal backtest (no costs/slippage)
        ideal_config = BacktestConfig(
            enable_slippage=False,
            enable_fees=False,
            enable_gas_fees=False,
        )
        ideal_engine = BacktestEngine(database=database, config=ideal_config)
        
        try:
            ideal_result = ideal_engine.run_backtest(
                strategies=[strategy],
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
            )
        except Exception as e:
            logger.error("ideal_backtest_failed", strategy=strategy_name, error=str(e))
            continue
        
        # Run realistic backtest (with costs/slippage)
        realistic_config = BacktestConfig(
            slippage_bps=10,  # 0.1% slippage
            fee_rate=Decimal("0.025"),  # 2.5% fee
            gas_fee_per_trade=Decimal("0.05"),  # $0.05 gas
            enable_slippage=True,
            enable_fees=True,
            enable_gas_fees=True,
        )
        realistic_engine = BacktestEngine(database=database, config=realistic_config)
        
        try:
            realistic_result = realistic_engine.run_backtest(
                strategies=[strategy],
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
            )
        except Exception as e:
            logger.error("realistic_backtest_failed", strategy=strategy_name, error=str(e))
            continue
        
        # Calculate metrics
        ideal_sharpe = float(ideal_result.sharpe_ratio) if ideal_result.sharpe_ratio else 0.0
        realistic_sharpe = float(realistic_result.sharpe_ratio) if realistic_result.sharpe_ratio else 0.0
        
        ideal_return = float(ideal_result.total_return_pct) if ideal_result.total_return_pct else 0.0
        realistic_return = float(realistic_result.total_return_pct) if realistic_result.total_return_pct else 0.0
        
        performance_degradation = (
            ((ideal_return - realistic_return) / abs(ideal_return) * 100)
            if ideal_return != 0 else 0.0
        )
        
        # Calculate average cost per trade
        total_trades = realistic_result.total_trades
        if total_trades > 0 and realistic_result.trades:
            total_costs = sum(
                float(t.fee or Decimal("0")) + float(t.gas_fee or Decimal("0"))
                for t in realistic_result.trades
            )
            avg_cost_per_trade = total_costs / total_trades if total_trades > 0 else 0.0
        else:
            avg_cost_per_trade = 0.0
        
        # Estimate breakeven edge threshold
        # Breakeven = cost_per_trade / avg_trade_size
        # Simplified: assume avg trade size is 10% of capital
        avg_trade_size = float(initial_capital) * 0.10
        breakeven_edge = (avg_cost_per_trade / avg_trade_size * 100) if avg_trade_size > 0 else 0.0
        
        # Count trades below breakeven
        trades_below_breakeven = 0
        if realistic_result.trades:
            for trade in realistic_result.trades:
                # Estimate edge from trade (simplified)
                if trade.entry_price and trade.exit_price:
                    # Very simplified edge calculation
                    edge_pct = abs(float(trade.exit_price - trade.entry_price) / float(trade.entry_price) * 100)
                    if edge_pct < breakeven_edge:
                        trades_below_breakeven += 1
        
        trades_below_breakeven_pct = (
            (trades_below_breakeven / total_trades * 100)
            if total_trades > 0 else 0.0
        )
        
        # Generate recommendation
        if breakeven_edge > 0.02:  # 2%
            recommendation = (
                f"{trades_below_breakeven_pct:.1f}% of trades have edge < breakeven, "
                f"consider raising min_edge_threshold to {breakeven_edge:.3f}"
            )
        else:
            recommendation = "Current min_edge_threshold is sufficient"
        
        results[strategy_name] = {
            "ideal_performance": {
                "sharpe": ideal_sharpe,
                "total_return": ideal_return,
            },
            "realistic_performance": {
                "sharpe": realistic_sharpe,
                "total_return": realistic_return,
            },
            "performance_degradation": performance_degradation,
            "breakeven_edge": breakeven_edge,
            "trades_below_breakeven": trades_below_breakeven_pct,
            "avg_cost_per_trade": avg_cost_per_trade,
            "recommendation": recommendation,
        }
        
        logger.info(
            "execution_analyzed",
            strategy=strategy_name,
            ideal_sharpe=ideal_sharpe,
            realistic_sharpe=realistic_sharpe,
            degradation=performance_degradation,
        )
    
    return {
        "execution_reality": results,
    }
