"""
Backtest Visualization API endpoints.

Provides access to historical backtest results, equity curves, performance metrics,
and walk-forward analysis.
"""

from datetime import datetime, timedelta
from typing import Optional, Any

from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.backtest_models import BacktestResultModel

logger = get_logger(__name__)


async def get_session():
    """Dependency to get async database session."""
    db = get_database()
    async with db.async_session() as session:
        yield session
router = APIRouter(prefix="/analytics/backtest", tags=["backtest"])


class BacktestSummary(BaseModel):
    """Summary of a backtest result."""
    id: str
    strategy_name: str
    start_date: datetime
    end_date: datetime
    initial_capital: float
    final_equity: float
    total_return_pct: float
    sharpe_ratio: float
    max_drawdown_pct: float
    total_trades: int
    win_rate: float
    created_at: datetime


class BacktestDetail(BaseModel):
    """Detailed backtest result."""
    id: str
    strategy_name: str
    start_date: datetime
    end_date: datetime
    config: dict[str, Any] = {}

    # Performance metrics
    initial_capital: float
    final_equity: Optional[float] = None
    total_return_pct: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    sortino_ratio: Optional[float] = None
    max_drawdown_pct: Optional[float] = None
    calmar_ratio: Optional[float] = None

    # Trade statistics
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: Optional[float] = None
    profit_factor: Optional[float] = None

    # Risk metrics
    var_95: Optional[float] = None
    cvar_95: Optional[float] = None

    # Trades from relationship
    trades: list[dict[str, Any]] = []

    created_at: datetime


@router.get("/results", response_model=list[BacktestSummary])
async def list_backtest_results(
    strategy_name: Optional[str] = Query(None, description="Filter by strategy"),
    limit: int = Query(50, ge=1, le=200, description="Maximum results"),
    session: AsyncSession = Depends(get_session),
):
    """
    List historical backtest results.
    
    Returns summary information for all backtests, optionally filtered by strategy.
    """
    try:
        # Build query
        query = select(BacktestResultModel).order_by(BacktestResultModel.created_at.desc())
        
        if strategy_name:
            query = query.filter(BacktestResultModel.strategy_name == strategy_name)
        
        query = query.limit(limit)
        
        # Execute
        result = await session.execute(query)
        backtests = result.scalars().all()
        
        return [
            BacktestSummary(
                id=str(bt.id),
                strategy_name=bt.strategy_name,
                start_date=bt.start_date,
                end_date=bt.end_date,
                initial_capital=float(bt.initial_capital),
                final_equity=float(bt.final_equity),
                total_return_pct=bt.total_return_pct,
                sharpe_ratio=bt.sharpe_ratio,
                max_drawdown_pct=bt.max_drawdown_pct,
                total_trades=bt.total_trades,
                win_rate=bt.win_rate,
                created_at=bt.created_at,
            )
            for bt in backtests
        ]
        
    except Exception as e:
        logger.error("list_backtest_results_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to list backtest results: {str(e)}"
        )


@router.get("/results/{backtest_id}", response_model=BacktestDetail)
async def get_backtest_detail(
    backtest_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Get detailed results for a specific backtest.
    
    Includes equity curve, trade history, and comprehensive performance metrics.
    """
    try:
        query = select(BacktestResultModel).filter(BacktestResultModel.id == backtest_id)
        result = await session.execute(query)
        backtest = result.scalars().first()
        
        if not backtest:
            raise HTTPException(status_code=404, detail=f"Backtest {backtest_id} not found")
        
        return BacktestDetail(
            id=str(backtest.id),
            strategy_name=backtest.strategy_name,
            start_date=backtest.start_date,
            end_date=backtest.end_date,
            config=backtest.parameters or {},
            initial_capital=float(backtest.initial_capital),
            final_equity=float(backtest.final_equity) if backtest.final_equity else None,
            total_return_pct=float(backtest.total_return_pct) if backtest.total_return_pct else None,
            sharpe_ratio=float(backtest.sharpe_ratio) if backtest.sharpe_ratio else None,
            sortino_ratio=float(backtest.sortino_ratio) if backtest.sortino_ratio else None,
            max_drawdown_pct=float(backtest.max_drawdown_pct) if backtest.max_drawdown_pct else None,
            calmar_ratio=float(backtest.calmar_ratio) if backtest.calmar_ratio else None,
            total_trades=backtest.total_trades or 0,
            winning_trades=backtest.winning_trades or 0,
            losing_trades=backtest.losing_trades or 0,
            win_rate=float(backtest.win_rate) if backtest.win_rate else None,
            profit_factor=float(backtest.profit_factor) if backtest.profit_factor else None,
            var_95=float(backtest.var_95) if backtest.var_95 else None,
            cvar_95=float(backtest.cvar_95) if backtest.cvar_95 else None,
            trades=[
                {
                    "trade_id": t.trade_id,
                    "market_id": t.market_id,
                    "entry_time": t.entry_time.isoformat() if t.entry_time else None,
                    "exit_time": t.exit_time.isoformat() if t.exit_time else None,
                    "side": t.side,
                    "pnl": float(t.pnl) if t.pnl else None,
                    "is_winning": t.is_winning,
                }
                for t in (backtest.trades or [])
            ],
            created_at=backtest.created_at,
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_backtest_detail_failed", backtest_id=backtest_id, error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get backtest detail: {str(e)}"
        )


@router.get("/comparison")
async def compare_backtests(
    backtest_ids: str = Query(..., description="Comma-separated backtest IDs"),
    session: AsyncSession = Depends(get_session),
):
    """
    Compare multiple backtest results side-by-side.
    
    Returns a comparison of key metrics across selected backtests.
    """
    try:
        ids = [bid.strip() for bid in backtest_ids.split(',') if bid.strip()]
        
        if len(ids) < 2:
            raise HTTPException(status_code=400, detail="At least 2 backtests required for comparison")
        
        # Fetch all backtests
        query = select(BacktestResultModel).filter(BacktestResultModel.id.in_(ids))
        result = await session.execute(query)
        backtests = result.scalars().all()
        
        if len(backtests) != len(ids):
            raise HTTPException(status_code=404, detail="One or more backtests not found")
        
        # Build comparison
        comparison = {
            "backtests": [
                {
                    "id": str(bt.id),
                    "strategy_name": bt.strategy_name,
                    "period": f"{bt.start_date.date()} to {bt.end_date.date()}",
                    "total_return_pct": bt.total_return_pct,
                    "sharpe_ratio": bt.sharpe_ratio,
                    "max_drawdown_pct": bt.max_drawdown_pct,
                    "win_rate": bt.win_rate,
                    "total_trades": bt.total_trades,
                    "profit_factor": bt.profit_factor,
                }
                for bt in backtests
            ],
            "winner": {
                "by_return": max(backtests, key=lambda x: x.total_return_pct).strategy_name,
                "by_sharpe": max(backtests, key=lambda x: x.sharpe_ratio).strategy_name,
                "by_drawdown": min(backtests, key=lambda x: x.max_drawdown_pct).strategy_name,
            }
        }
        
        return comparison
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("compare_backtests_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to compare backtests: {str(e)}"
        )


@router.get("/metrics/historical")
async def get_historical_metrics(
    strategy_name: str = Query(..., description="Strategy name"),
    metric: str = Query("sharpe_ratio", description="Metric to track"),
    limit: int = Query(20, ge=1, le=100, description="Number of results"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get historical progression of a specific metric across backtests.
    
    Useful for tracking strategy performance over time.
    """
    try:
        # Valid metrics
        valid_metrics = {
            "sharpe_ratio", "sortino_ratio", "max_drawdown_pct",
            "win_rate", "profit_factor", "total_return_pct"
        }
        
        if metric not in valid_metrics:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid metric. Choose from: {', '.join(valid_metrics)}"
            )
        
        # Fetch backtests for strategy
        query = (
            select(BacktestResultModel)
            .filter(BacktestResultModel.strategy_name == strategy_name)
            .order_by(BacktestResultModel.created_at.desc())
            .limit(limit)
        )
        
        result = await session.execute(query)
        backtests = result.scalars().all()
        
        if not backtests:
            raise HTTPException(
                status_code=404,
                detail=f"No backtests found for strategy '{strategy_name}'"
            )
        
        # Extract metric over time
        historical_data = [
            {
                "date": bt.created_at.isoformat(),
                "backtest_id": str(bt.id),
                "value": getattr(bt, metric),
            }
            for bt in reversed(backtests)  # Oldest to newest
        ]
        
        return {
            "strategy": strategy_name,
            "metric": metric,
            "data": historical_data,
            "latest_value": getattr(backtests[0], metric),
            "average": sum(d["value"] for d in historical_data) / len(historical_data),
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_historical_metrics_failed", strategy=strategy_name, metric=metric, error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get historical metrics: {str(e)}"
        )
