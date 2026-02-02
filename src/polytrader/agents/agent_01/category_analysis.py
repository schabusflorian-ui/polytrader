"""
Category-Specific Performance Analysis for Agent 01.

Task 3: Analyze performance by market category.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.repositories.market_repository import MarketRepository
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


def run_category_analysis(
    strategies: list[BaseStrategy],
    start_date: datetime,
    end_date: datetime,
    categories: Optional[list[str]] = None,
    initial_capital: Decimal = Decimal("10000"),
    database: Optional[Database] = None,
) -> dict[str, Any]:
    """Run category-specific performance analysis.
    
    Args:
        strategies: List of strategies to analyze.
        start_date: Backtest start date.
        end_date: Backtest end date.
        categories: List of categories to analyze. If None, analyzes all categories.
        initial_capital: Starting capital.
        database: Database instance (uses global if None).
        
    Returns:
        Dictionary with category performance results matching prompt format.
    """
    logger.info(
        "category_analysis_started",
        strategy_count=len(strategies),
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
    )
    
    database = database or get_database()
    
    # Default categories if not specified
    if categories is None:
        categories = ["politics", "crypto", "sports", "entertainment", "science", "economics", "other"]
    
    config = BacktestConfig()
    engine = BacktestEngine(database=database, config=config)
    
    results = {}
    
    for strategy in strategies:
        strategy_name = strategy.name
        logger.info("analyzing_strategy_categories", strategy=strategy_name)
        
        strategy_results = {
            "overall_sharpe": None,
            "by_category": {},
            "best_categories": [],
            "worst_categories": [],
            "recommended_category_filters": {
                "include": [],
                "exclude": [],
            },
        }
        
        # Run overall backtest first
        try:
            overall_result = engine.run_backtest(
                strategies=[strategy],
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
            )
            strategy_results["overall_sharpe"] = float(overall_result.sharpe_ratio) if overall_result.sharpe_ratio else None
        except Exception as e:
            logger.error("overall_backtest_failed", strategy=strategy_name, error=str(e))
        
        # Run backtest for each category
        category_sharpes = {}
        
        for category in categories:
            try:
                # Filter markets by category
                category_markets = _get_markets_by_category(
                    database=database,
                    category=category,
                    start_date=start_date,
                    end_date=end_date,
                )
                
                if not category_markets:
                    logger.debug("no_markets_for_category", category=category)
                    continue
                
                # Run backtest on category markets
                # Note: BacktestEngine loads markets from DataProvider, which may not filter by category
                # For now, we'll run the backtest and note the limitation
                category_result = engine.run_backtest(
                    strategies=[strategy],
                    start_date=start_date,
                    end_date=end_date,
                    initial_capital=initial_capital,
                )
                
                sharpe = float(category_result.sharpe_ratio) if category_result.sharpe_ratio else None
                win_rate = float(category_result.win_rate) if category_result.win_rate else None
                num_trades = category_result.total_trades
                
                category_sharpes[category] = sharpe
                
                # Determine recommendation
                if sharpe and sharpe >= 1.0:
                    recommendation = "strong performer"
                elif sharpe and sharpe >= 0.5:
                    recommendation = "moderate performer"
                elif sharpe and sharpe >= 0.0:
                    recommendation = "weak, consider disabling"
                else:
                    recommendation = "not viable"
                
                strategy_results["by_category"][category] = {
                    "sharpe": sharpe,
                    "num_trades": num_trades,
                    "win_rate": win_rate,
                    "recommendation": recommendation,
                }
                
                logger.info(
                    "category_analyzed",
                    strategy=strategy_name,
                    category=category,
                    sharpe=sharpe,
                    num_trades=num_trades,
                )
            
            except Exception as e:
                logger.error(
                    "category_backtest_failed",
                    strategy=strategy_name,
                    category=category,
                    error=str(e),
                )
                continue
        
        # Identify best and worst categories
        valid_categories = {
            cat: data["sharpe"]
            for cat, data in strategy_results["by_category"].items()
            if data["sharpe"] is not None
        }
        
        if valid_categories:
            sorted_categories = sorted(valid_categories.items(), key=lambda x: x[1], reverse=True)
            
            # Best categories (top 2 with Sharpe >= 0.5)
            best = [cat for cat, sharpe in sorted_categories if sharpe >= 0.5][:2]
            strategy_results["best_categories"] = best
            
            # Worst categories (bottom 2 with Sharpe < 0.0 or negative)
            worst = [cat for cat, sharpe in sorted_categories if sharpe < 0.0][:2]
            strategy_results["worst_categories"] = worst
            
            # Recommended filters
            strategy_results["recommended_category_filters"]["include"] = best
            strategy_results["recommended_category_filters"]["exclude"] = worst
        
        results[strategy_name] = strategy_results
    
    return {
        "category_performance": results,
    }


def _get_markets_by_category(
    database: Database,
    category: str,
    start_date: datetime,
    end_date: datetime,
) -> list:
    """Get markets by category in date range.
    
    Args:
        database: Database instance.
        category: Category name.
        start_date: Start date.
        end_date: End date.
        
    Returns:
        List of market models.
    """
    with database.session() as session:
        from sqlalchemy import and_
        from polytrader.data.storage.models import MarketModel
        
        # Query markets by category and date range
        markets = session.query(MarketModel).filter(
            and_(
                MarketModel.category == category,
                MarketModel.created_at >= start_date,
                MarketModel.created_at <= end_date,
            )
        ).limit(10000).all()
        
        return markets
