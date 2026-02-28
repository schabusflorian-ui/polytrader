"""
Database Recorder for Agent 01.

Wraps BacktestResultRepository to provide convenient methods for saving
and querying backtest results.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.repositories.backtest_repository import BacktestResultRepository
from polytrader.data.storage.backtest_models import BacktestResultModel

logger = get_logger(__name__)


class DatabaseRecorder:
    """Database recorder for Agent 01 backtest results.
    
    Uses context managers for proper session lifecycle management.
    Each operation gets a fresh session that is automatically closed.
    """

    def __init__(self, database: Optional[Database] = None):
        """Initialize database recorder.
        
        Args:
            database: Database instance. If None, uses get_database().
        """
        self.database = database or get_database()
    
    def save_backtest_result(
        self,
        strategy_name: str,
        start_date: datetime,
        end_date: datetime,
        metrics: dict[str, Any],
        parameters: dict[str, Any],
        validation: Optional[dict[str, Any]] = None,
        factor_analysis: Optional[dict[str, Any]] = None,
        regime_analysis: Optional[dict[str, Any]] = None,
        category_analysis: Optional[dict[str, Any]] = None,
        execution_analysis: Optional[dict[str, Any]] = None,
        learnings: Optional[dict[str, Any]] = None,
        recommendations: Optional[list[dict[str, Any]]] = None,
        warnings: Optional[list[str]] = None,
        trades: Optional[list[dict[str, Any]]] = None,
        notes: Optional[str] = None,
    ) -> BacktestResultModel:
        """Save a backtest result to the database.
        
        Args:
            strategy_name: Strategy name.
            start_date: Backtest start date.
            end_date: Backtest end date.
            metrics: Performance metrics dict.
            parameters: Parameters used for this run.
            validation: Validation methodology results.
            factor_analysis: Factor decomposition results.
            regime_analysis: Regime-conditional performance.
            category_analysis: Category-specific performance.
            execution_analysis: Execution/cost analysis.
            learnings: Learnings from this run.
            recommendations: Recommended changes.
            warnings: Risk warnings.
            trades: List of trade records.
            notes: Optional notes.
            
        Returns:
            Created BacktestResultModel.
        """
        with self.database.session() as session:
            repo = BacktestResultRepository(session)
            
            try:
                result = repo.save_result(
                    agent_name="agent_01_value",
                    strategy_name=strategy_name,
                    start_date=start_date,
                    end_date=end_date,
                    metrics=metrics,
                    parameters=parameters,
                    validation=validation,
                    factor_analysis=factor_analysis,
                    regime_analysis=regime_analysis,
                    category_analysis=category_analysis,
                    execution_analysis=execution_analysis,
                    learnings=learnings,
                    recommendations=recommendations,
                    warnings=warnings,
                    trades=trades,
                    notes=notes,
                )
                
                session.commit()
                
                logger.info(
                    "backtest_result_saved",
                    run_id=str(result.run_id),
                    strategy=strategy_name,
                    sharpe=float(result.sharpe_ratio) if result.sharpe_ratio else None,
                )
                
                return result
            except Exception as e:
                session.rollback()
                logger.error("failed_to_save_backtest_result", error=str(e), exc_info=True)
                raise
    
    def query_recent_results(
        self,
        strategy_name: Optional[str] = None,
        days: int = 30,
        limit: int = 50,
    ) -> list[BacktestResultModel]:
        """Get recent backtest results.
        
        Args:
            strategy_name: Optional strategy filter.
            days: Number of days to look back.
            limit: Maximum results to return.
            
        Returns:
            List of BacktestResultModel.
        """
        with self.database.session() as session:
            repo = BacktestResultRepository(session)
            
            since = datetime.now(timezone.utc) - timedelta(days=days)
            
            if strategy_name:
                return repo.get_by_strategy(strategy_name, agent_name="agent_01_value", limit=limit)
            else:
                return repo.get_by_agent("agent_01_value", limit=limit, since=since)
    
    def get_parameter_history(
        self,
        strategy_name: str,
        parameter_name: Optional[str] = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Get parameter evolution history for a strategy.
        
        Args:
            strategy_name: Strategy name.
            parameter_name: Optional specific parameter to track.
            limit: Maximum results to return.
            
        Returns:
            List of parameter history entries with dates and values.
        """
        results = self.query_recent_results(strategy_name=strategy_name, limit=limit)
        
        history = []
        for result in results:
            if not result.parameters:
                continue
            
            entry = {
                "date": result.created_at.isoformat(),
                "run_id": str(result.run_id),
                "parameters": result.parameters,
            }
            
            if parameter_name and parameter_name in result.parameters:
                entry["value"] = result.parameters[parameter_name]
            
            history.append(entry)
        
        return history
    
    def get_summary_stats(
        self,
        strategy_name: Optional[str] = None,
        days: int = 90,
    ) -> dict[str, Any]:
        """Get summary statistics for recent backtests.
        
        Args:
            strategy_name: Optional strategy filter.
            days: Number of days to analyze.
            
        Returns:
            Dictionary with summary statistics.
        """
        results = self.query_recent_results(strategy_name=strategy_name, days=days, limit=1000)
        
        if not results:
            return {
                "total_runs": 0,
                "avg_sharpe": None,
                "best_sharpe": None,
                "avg_return": None,
                "best_return": None,
            }
        
        # Filter to completed results with valid metrics
        valid_results = [
            r for r in results
            if r.status == "completed" and r.sharpe_ratio is not None
        ]
        
        if not valid_results:
            return {
                "total_runs": len(results),
                "avg_sharpe": None,
                "best_sharpe": None,
                "avg_return": None,
                "best_return": None,
            }
        
        sharpe_values = [float(r.sharpe_ratio) for r in valid_results if r.sharpe_ratio]
        return_values = [float(r.total_return_pct) for r in valid_results if r.total_return_pct]
        
        return {
            "total_runs": len(results),
            "valid_runs": len(valid_results),
            "avg_sharpe": sum(sharpe_values) / len(sharpe_values) if sharpe_values else None,
            "best_sharpe": max(sharpe_values) if sharpe_values else None,
            "worst_sharpe": min(sharpe_values) if sharpe_values else None,
            "avg_return": sum(return_values) / len(return_values) if return_values else None,
            "best_return": max(return_values) if return_values else None,
            "worst_return": min(return_values) if return_values else None,
        }
    
    def get_best_results(
        self,
        strategy_name: Optional[str] = None,
        metric: str = "sharpe_ratio",
        min_trades: int = 10,
        limit: int = 10,
    ) -> list[BacktestResultModel]:
        """Get best backtest results by metric.
        
        Args:
            strategy_name: Optional strategy filter.
            metric: Metric to rank by ("sharpe_ratio", "total_return_pct", "win_rate").
            min_trades: Minimum trades required.
            limit: Maximum results to return.
            
        Returns:
            List of BacktestResultModel sorted by metric.
        """
        with self.database.session() as session:
            repo = BacktestResultRepository(session)
            
            return repo.get_best_results(
                agent_name="agent_01_value",
                strategy_name=strategy_name,
                metric=metric,
                min_trades=min_trades,
                limit=limit,
            )
    
    def get_recent_with_learnings(
        self,
        days: int = 30,
    ) -> list[BacktestResultModel]:
        """Get recent results that have learnings recorded.
        
        Args:
            days: Number of days to look back.
            
        Returns:
            List of BacktestResultModel with learnings.
        """
        with self.database.session() as session:
            repo = BacktestResultRepository(session)
            
            return repo.get_recent_with_learnings("agent_01_value", days=days)
