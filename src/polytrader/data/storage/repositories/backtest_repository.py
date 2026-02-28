"""
Repository for backtest results operations.

Provides CRUD operations for storing and querying backtest results.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.data.storage.backtest_models import (
    BacktestResultModel,
    BacktestResultTradeModel,
)

logger = get_logger(__name__)


class BacktestResultRepository:
    """Repository for backtest result operations."""

    def __init__(self, session: Session):
        """Initialize repository.
        
        Args:
            session: SQLAlchemy session.
        """
        self.session = session

    def save_result(
        self,
        agent_name: str,
        strategy_name: str,
        start_date: datetime,
        end_date: datetime,
        metrics: dict,
        parameters: dict,
        validation: Optional[dict] = None,
        factor_analysis: Optional[dict] = None,
        regime_analysis: Optional[dict] = None,
        category_analysis: Optional[dict] = None,
        execution_analysis: Optional[dict] = None,
        learnings: Optional[dict] = None,
        recommendations: Optional[list] = None,
        warnings: Optional[list] = None,
        trades: Optional[list] = None,
        notes: Optional[str] = None,
    ) -> BacktestResultModel:
        """Save a backtest result to the database.
        
        Args:
            agent_name: Name of the agent (e.g., "agent_01_value")
            strategy_name: Strategy name
            start_date: Backtest start date
            end_date: Backtest end date
            metrics: Performance metrics dict
            parameters: Parameters used for this run
            validation: Validation methodology results
            factor_analysis: Factor decomposition results
            regime_analysis: Regime-conditional performance
            category_analysis: Category-specific performance
            execution_analysis: Execution/cost analysis
            learnings: Learnings from this run
            recommendations: Recommended changes
            warnings: Risk warnings
            trades: List of trade records
            notes: Optional notes
            
        Returns:
            Created BacktestResultModel
        """
        # Create the result model
        result = BacktestResultModel(
            agent_name=agent_name,
            strategy_name=strategy_name,
            start_date=start_date,
            end_date=end_date,
            parameters=parameters,
            notes=notes,
        )
        
        # Set performance metrics
        if metrics:
            result.initial_capital = Decimal(str(metrics.get("initial_capital", 10000)))
            result.final_equity = _to_decimal(metrics.get("final_equity"))
            result.total_return_pct = _to_decimal(metrics.get("total_return_pct"))
            result.sharpe_ratio = _to_decimal(metrics.get("sharpe_ratio"))
            result.sortino_ratio = _to_decimal(metrics.get("sortino_ratio"))
            result.max_drawdown_pct = _to_decimal(metrics.get("max_drawdown_pct"))
            result.win_rate = _to_decimal(metrics.get("win_rate"))
            result.profit_factor = _to_decimal(metrics.get("profit_factor"))
            result.calmar_ratio = _to_decimal(metrics.get("calmar_ratio"))
            result.total_trades = metrics.get("total_trades", 0)
            result.winning_trades = metrics.get("winning_trades", 0)
            result.losing_trades = metrics.get("losing_trades", 0)
            result.avg_trade_duration_hours = _to_decimal(metrics.get("avg_trade_duration_hours"))
            result.avg_edge_per_trade = _to_decimal(metrics.get("avg_edge_per_trade"))
            result.var_95 = _to_decimal(metrics.get("var_95"))
            result.cvar_95 = _to_decimal(metrics.get("cvar_95"))
            result.skewness = _to_decimal(metrics.get("skewness"))
            result.kurtosis = _to_decimal(metrics.get("kurtosis"))
            result.resolved_markets_count = metrics.get("resolved_markets_count")
            result.total_markets_analyzed = metrics.get("total_markets_analyzed")
        
        # Set validation results
        if validation:
            result.validation_method = validation.get("method")
            result.train_sharpe = _to_decimal(validation.get("train_sharpe"))
            result.test_sharpe = _to_decimal(validation.get("test_sharpe"))
            result.overfitting_score = _to_decimal(validation.get("overfitting_score"))
            result.param_stability_score = _to_decimal(validation.get("param_stability_score"))
            result.sharpe_ci_lower = _to_decimal(validation.get("sharpe_ci_lower"))
            result.sharpe_ci_upper = _to_decimal(validation.get("sharpe_ci_upper"))
            result.return_ci_lower = _to_decimal(validation.get("return_ci_lower"))
            result.return_ci_upper = _to_decimal(validation.get("return_ci_upper"))
        
        # Set factor analysis
        if factor_analysis:
            result.alpha = _to_decimal(factor_analysis.get("alpha"))
            result.alpha_significant = factor_analysis.get("alpha_significant")
            result.factor_exposures = factor_analysis.get("factor_exposures")
        
        # Set regime analysis
        if regime_analysis:
            result.regime_performance = regime_analysis.get("performance")
            result.regime_robust = regime_analysis.get("robust")
        
        # Set category analysis
        if category_analysis:
            result.category_performance = category_analysis.get("performance")
            result.category_filter = category_analysis.get("filter")
            result.best_categories = category_analysis.get("best_categories")
            result.worst_categories = category_analysis.get("worst_categories")
        
        # Set execution analysis
        if execution_analysis:
            result.gross_sharpe = _to_decimal(execution_analysis.get("gross_sharpe"))
            result.net_sharpe = _to_decimal(execution_analysis.get("net_sharpe"))
            result.avg_cost_per_trade = _to_decimal(execution_analysis.get("avg_cost_per_trade"))
            result.breakeven_edge = _to_decimal(execution_analysis.get("breakeven_edge"))
        
        # Set learnings and recommendations
        result.learnings = learnings
        result.recommendations = recommendations
        result.warnings = warnings
        
        self.session.add(result)
        self.session.flush()  # Get the run_id
        
        # Save trades if provided
        if trades:
            for trade in trades:
                trade_model = BacktestResultTradeModel(
                    backtest_run_id=result.run_id,
                    trade_id=trade.get("trade_id", ""),
                    market_id=trade.get("market_id"),
                    outcome_id=trade.get("outcome_id"),
                    entry_time=trade.get("entry_time"),
                    exit_time=trade.get("exit_time"),
                    entry_price=Decimal(str(trade.get("entry_price", 0))),
                    exit_price=_to_decimal(trade.get("exit_price")),
                    quantity=Decimal(str(trade.get("quantity", 0))),
                    side=trade.get("side", "buy"),
                    pnl=_to_decimal(trade.get("pnl")),
                    fee=_to_decimal(trade.get("fee")),
                    is_winning=trade.get("is_winning"),
                    strategy_name=trade.get("strategy_name"),
                    category=trade.get("category"),
                )
                self.session.add(trade_model)
        
        self.session.commit()
        
        logger.info(
            "backtest_result_saved",
            run_id=str(result.run_id),
            agent=agent_name,
            strategy=strategy_name,
            sharpe=float(result.sharpe_ratio) if result.sharpe_ratio else None,
            total_trades=result.total_trades,
        )
        
        return result

    def get_by_run_id(self, run_id: UUID) -> Optional[BacktestResultModel]:
        """Get backtest result by run ID.
        
        Args:
            run_id: The unique run ID
            
        Returns:
            BacktestResultModel or None
        """
        return self.session.query(BacktestResultModel).filter(
            BacktestResultModel.run_id == run_id
        ).first()

    def get_by_agent(
        self,
        agent_name: str,
        limit: int = 50,
        since: Optional[datetime] = None,
    ) -> list[BacktestResultModel]:
        """Get backtest results for an agent.
        
        Args:
            agent_name: Agent name
            limit: Maximum results
            since: Only results since this date
            
        Returns:
            List of BacktestResultModel
        """
        query = self.session.query(BacktestResultModel).filter(
            BacktestResultModel.agent_name == agent_name
        )
        
        if since:
            query = query.filter(BacktestResultModel.created_at >= since)
        
        return query.order_by(desc(BacktestResultModel.created_at)).limit(limit).all()

    def get_by_strategy(
        self,
        strategy_name: str,
        agent_name: Optional[str] = None,
        limit: int = 50,
    ) -> list[BacktestResultModel]:
        """Get backtest results for a strategy.
        
        Args:
            strategy_name: Strategy name
            agent_name: Optional agent filter
            limit: Maximum results
            
        Returns:
            List of BacktestResultModel
        """
        query = self.session.query(BacktestResultModel).filter(
            BacktestResultModel.strategy_name == strategy_name
        )
        
        if agent_name:
            query = query.filter(BacktestResultModel.agent_name == agent_name)
        
        return query.order_by(desc(BacktestResultModel.created_at)).limit(limit).all()

    def get_best_results(
        self,
        agent_name: Optional[str] = None,
        strategy_name: Optional[str] = None,
        metric: str = "sharpe_ratio",
        min_trades: int = 10,
        limit: int = 10,
    ) -> list[BacktestResultModel]:
        """Get best backtest results by a metric.
        
        Args:
            agent_name: Optional agent filter
            strategy_name: Optional strategy filter
            metric: Metric to rank by (sharpe_ratio, total_return_pct, win_rate)
            min_trades: Minimum trades required
            limit: Maximum results
            
        Returns:
            List of BacktestResultModel sorted by metric
        """
        query = self.session.query(BacktestResultModel).filter(
            BacktestResultModel.total_trades >= min_trades,
            BacktestResultModel.status == "completed",
        )
        
        if agent_name:
            query = query.filter(BacktestResultModel.agent_name == agent_name)
        if strategy_name:
            query = query.filter(BacktestResultModel.strategy_name == strategy_name)
        
        # Order by metric
        metric_col = getattr(BacktestResultModel, metric, BacktestResultModel.sharpe_ratio)
        query = query.order_by(desc(metric_col))
        
        return query.limit(limit).all()

    def get_recent_with_learnings(
        self,
        agent_name: str,
        days: int = 30,
    ) -> list[BacktestResultModel]:
        """Get recent results that have learnings recorded.
        
        Args:
            agent_name: Agent name
            days: Lookback days
            
        Returns:
            List of BacktestResultModel with learnings
        """
        since = datetime.now(timezone.utc) - timedelta(days=days)
        
        return self.session.query(BacktestResultModel).filter(
            BacktestResultModel.agent_name == agent_name,
            BacktestResultModel.created_at >= since,
            BacktestResultModel.learnings.isnot(None),
        ).order_by(desc(BacktestResultModel.created_at)).all()

    def get_parameter_history(
        self,
        agent_name: str,
        strategy_name: str,
        limit: int = 20,
    ) -> list[dict]:
        """Get history of parameter changes for a strategy.
        
        Args:
            agent_name: Agent name
            strategy_name: Strategy name
            limit: Maximum results
            
        Returns:
            List of {parameters, sharpe, date} dicts
        """
        results = self.session.query(BacktestResultModel).filter(
            BacktestResultModel.agent_name == agent_name,
            BacktestResultModel.strategy_name == strategy_name,
            BacktestResultModel.status == "completed",
        ).order_by(desc(BacktestResultModel.created_at)).limit(limit).all()
        
        return [
            {
                "run_id": str(r.run_id),
                "parameters": r.parameters,
                "sharpe_ratio": float(r.sharpe_ratio) if r.sharpe_ratio else None,
                "total_return_pct": float(r.total_return_pct) if r.total_return_pct else None,
                "created_at": r.created_at.isoformat(),
            }
            for r in results
        ]

    def get_summary_stats(
        self,
        agent_name: str,
        days: int = 90,
    ) -> dict:
        """Get summary statistics for an agent's backtests.
        
        Args:
            agent_name: Agent name
            days: Lookback days
            
        Returns:
            Summary statistics dict
        """
        since = datetime.now(timezone.utc) - timedelta(days=days)
        
        results = self.session.query(
            func.count(BacktestResultModel.id).label("total_runs"),
            func.avg(BacktestResultModel.sharpe_ratio).label("avg_sharpe"),
            func.max(BacktestResultModel.sharpe_ratio).label("best_sharpe"),
            func.avg(BacktestResultModel.total_return_pct).label("avg_return"),
            func.avg(BacktestResultModel.max_drawdown_pct).label("avg_drawdown"),
            func.sum(BacktestResultModel.total_trades).label("total_trades"),
        ).filter(
            BacktestResultModel.agent_name == agent_name,
            BacktestResultModel.created_at >= since,
            BacktestResultModel.status == "completed",
        ).first()
        
        return {
            "total_runs": results.total_runs or 0,
            "avg_sharpe": float(results.avg_sharpe) if results.avg_sharpe else None,
            "best_sharpe": float(results.best_sharpe) if results.best_sharpe else None,
            "avg_return_pct": float(results.avg_return) if results.avg_return else None,
            "avg_drawdown_pct": float(results.avg_drawdown) if results.avg_drawdown else None,
            "total_trades_backtested": results.total_trades or 0,
            "period_days": days,
        }


def _to_decimal(value) -> Optional[Decimal]:
    """Convert value to Decimal, handling None."""
    if value is None:
        return None
    return Decimal(str(value))
