"""
Bet Results API endpoints.

Provides win/loss tracking and performance analysis by strategy/category.
"""

from datetime import datetime, timedelta
from typing import Optional, Any

from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.expert_models import BetResultModel

logger = get_logger(__name__)
router = APIRouter(prefix="/analytics/bet-results", tags=["bet-results"])


class BetResult(BaseModel):
    """Individual bet result."""
    bet_id: str
    market_id: str
    outcome_id: Optional[str]
    bet_size: float
    bet_price: float
    outcome: bool  # True = won, False = lost
    profit_loss: float
    realized_return: Optional[float]
    category: Optional[str]
    strategy_name: Optional[str]
    bet_timestamp: datetime
    resolution_timestamp: datetime
    days_to_resolution: Optional[int]


class BetPerformanceSummary(BaseModel):
    """Summary of bet performance."""
    total_bets: int
    winning_bets: int
    losing_bets: int
    win_rate: float
    total_profit: float
    total_loss: float
    net_profit: float
    roi: float
    profit_factor: float
    avg_win_size: float
    avg_loss_size: float
    by_strategy: dict[str, dict[str, Any]]
    by_category: dict[str, dict[str, Any]]


@router.get("/summary", response_model=BetPerformanceSummary)
async def get_bet_performance_summary(
    strategy_name: Optional[str] = Query(None, description="Filter by strategy"),
    category: Optional[str] = Query(None, description="Filter by category"),
    days_back: int = Query(30, ge=1, le=365, description="Days to analyze"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get bet performance summary.
    
    Shows overall win rate, P&L, ROI, and profit factor.
    """
    try:
        cutoff = datetime.utcnow() - timedelta(days=days_back)
        
        query = select(BetResultModel).filter(BetResultModel.resolution_timestamp >= cutoff)
        if strategy_name:
            query = query.filter(BetResultModel.strategy_name == strategy_name)
        if category:
            query = query.filter(BetResultModel.category == category)
        
        result = await session.execute(query)
        bet_results = result.scalars().all()
        
        if not bet_results:
            return BetPerformanceSummary(
                total_bets=0,
                winning_bets=0,
                losing_bets=0,
                win_rate=0.0,
                total_profit=0.0,
                total_loss=0.0,
                net_profit=0.0,
                roi=0.0,
                profit_factor=0.0,
                avg_win_size=0.0,
                avg_loss_size=0.0,
                by_strategy={},
                by_category={},
            )
        
        # Calculate summary stats
        total_bets = len(bet_results)
        winning_bets = sum(1 for r in bet_results if r.outcome)
        losing_bets = total_bets - winning_bets
        win_rate = winning_bets / total_bets if total_bets > 0 else 0.0
        
        total_profit = sum(float(r.profit_loss) for r in bet_results if r.profit_loss > 0)
        total_loss = abs(sum(float(r.profit_loss) for r in bet_results if r.profit_loss < 0))
        net_profit = total_profit - total_loss
        
        total_invested = sum(float(r.bet_size) for r in bet_results)
        roi = (net_profit / total_invested * 100) if total_invested > 0 else 0.0
        
        profit_factor = (total_profit / total_loss) if total_loss > 0 else 0.0
        
        wins = [float(r.profit_loss) for r in bet_results if r.profit_loss > 0]
        losses = [float(r.profit_loss) for r in bet_results if r.profit_loss < 0]
        avg_win_size = (sum(wins) / len(wins)) if wins else 0.0
        avg_loss_size = (sum(losses) / len(losses)) if losses else 0.0
        
        # Group by strategy
        by_strategy = {}
        for record in bet_results:
            strat = record.strategy_name or "Unknown"
            if strat not in by_strategy:
                by_strategy[strat] = {
                    "total_bets": 0,
                    "wins": 0,
                    "losses": 0,
                    "net_profit": 0.0,
                }
            by_strategy[strat]["total_bets"] += 1
            if record.outcome:
                by_strategy[strat]["wins"] += 1
            else:
                by_strategy[strat]["losses"] += 1
            by_strategy[strat]["net_profit"] += float(record.profit_loss)
        
        for strat in by_strategy:
            total = by_strategy[strat]["total_bets"]
            by_strategy[strat]["win_rate"] = by_strategy[strat]["wins"] / total if total > 0 else 0.0
        
        # Group by category
        by_category = {}
        for record in bet_results:
            cat = record.category or "Unknown"
            if cat not in by_category:
                by_category[cat] = {
                    "total_bets": 0,
                    "wins": 0,
                    "losses": 0,
                    "net_profit": 0.0,
                }
            by_category[cat]["total_bets"] += 1
            if record.outcome:
                by_category[cat]["wins"] += 1
            else:
                by_category[cat]["losses"] += 1
            by_category[cat]["net_profit"] += float(record.profit_loss)
        
        for cat in by_category:
            total = by_category[cat]["total_bets"]
            by_category[cat]["win_rate"] = by_category[cat]["wins"] / total if total > 0 else 0.0
        
        return BetPerformanceSummary(
            total_bets=total_bets,
            winning_bets=winning_bets,
            losing_bets=losing_bets,
            win_rate=win_rate,
            total_profit=total_profit,
            total_loss=total_loss,
            net_profit=net_profit,
            roi=roi,
            profit_factor=profit_factor,
            avg_win_size=avg_win_size,
            avg_loss_size=avg_loss_size,
            by_strategy=by_strategy,
            by_category=by_category,
        )
        
    except Exception as e:
        logger.error("get_bet_performance_summary_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get bet performance: {str(e)}")


@router.get("/recent", response_model=list[BetResult])
async def get_recent_bets(
    limit: int = Query(100, ge=1, le=500, description="Maximum results"),
    strategy_name: Optional[str] = Query(None, description="Filter by strategy"),
    winning_only: bool = Query(False, description="Show only winning bets"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get recent bet results.
    
    Shows individual bet outcomes for detailed analysis.
    """
    try:
        query = select(BetResultModel).order_by(BetResultModel.resolution_timestamp.desc())
        
        if strategy_name:
            query = query.filter(BetResultModel.strategy_name == strategy_name)
        if winning_only:
            query = query.filter(BetResultModel.outcome == True)
        
        query = query.limit(limit)
        
        result = await session.execute(query)
        records = result.scalars().all()
        
        return [
            BetResult(
                bet_id=r.bet_id,
                market_id=r.market_id,
                outcome_id=r.outcome_id,
                bet_size=float(r.bet_size),
                bet_price=float(r.bet_price),
                outcome=r.outcome,
                profit_loss=float(r.profit_loss),
                realized_return=float(r.realized_return) if r.realized_return else None,
                category=r.category,
                strategy_name=r.strategy_name,
                bet_timestamp=r.bet_timestamp,
                resolution_timestamp=r.resolution_timestamp,
                days_to_resolution=r.days_to_resolution,
            )
            for r in records
        ]
        
    except Exception as e:
        logger.error("get_recent_bets_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get recent bets: {str(e)}")


@router.get("/history", response_model=list[dict[str, Any]])
async def get_bet_performance_history(
    strategy_name: Optional[str] = Query(None, description="Filter by strategy"),
    days_back: int = Query(30, ge=1, le=365, description="Days to analyze"),
    interval: str = Query("day", description="Aggregation interval (day/week)"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get bet performance history over time.
    
    Shows cumulative P&L and win rate trends.
    """
    try:
        cutoff = datetime.utcnow() - timedelta(days=days_back)
        
        query = select(BetResultModel).filter(BetResultModel.resolution_timestamp >= cutoff)
        if strategy_name:
            query = query.filter(BetResultModel.strategy_name == strategy_name)
        
        query = query.order_by(BetResultModel.resolution_timestamp)
        
        result = await session.execute(query)
        records = result.scalars().all()
        
        if not records:
            return []
        
        # Group by time interval
        from collections import defaultdict
        grouped = defaultdict(list)
        
        for record in records:
            if interval == "week":
                key = record.resolution_timestamp.strftime("%Y-W%U")
            else:  # day
                key = record.resolution_timestamp.strftime("%Y-%m-%d")
            grouped[key].append(record)
        
        # Calculate stats per interval
        cumulative_pnl = 0.0
        history = []
        
        for key in sorted(grouped.keys()):
            records_in_interval = grouped[key]
            count = len(records_in_interval)
            wins = sum(1 for r in records_in_interval if r.outcome)
            
            interval_pnl = sum(float(r.profit_loss) for r in records_in_interval)
            cumulative_pnl += interval_pnl
            
            history.append({
                "date": key,
                "count": count,
                "wins": wins,
                "losses": count - wins,
                "win_rate": wins / count if count > 0 else 0.0,
                "interval_pnl": interval_pnl,
                "cumulative_pnl": cumulative_pnl,
            })
        
        return history
        
    except Exception as e:
        logger.error("get_bet_performance_history_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get bet performance history: {str(e)}")
