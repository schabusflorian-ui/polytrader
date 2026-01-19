"""
CLV (Closing Line Value) Tracking API endpoints.

Provides edge verification metrics using Ed Thorp's methodology.
Tracks whether you're consistently getting good prices.
"""

from datetime import datetime, timedelta
from typing import Optional, Any

from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.expert_models import BetCLVTrackingModel

logger = get_logger(__name__)
router = APIRouter(prefix="/analytics/clv", tags=["clv"])


class CLVMetrics(BaseModel):
    """CLV tracking metrics."""
    bet_id: str
    market_id: str
    outcome_id: Optional[str]
    bet_price: float
    closing_price: float
    bet_size: float
    side: str
    clv: float
    clv_percentage: float
    clv_dollars: float
    positive_clv: bool
    category: Optional[str]
    strategy_name: Optional[str]
    timestamp: datetime


class CLVSummary(BaseModel):
    """Summary of CLV performance."""
    total_bets: int
    positive_clv_count: int
    negative_clv_count: int
    positive_clv_rate: float
    avg_clv: float
    avg_clv_percentage: float
    total_clv_dollars: float
    by_strategy: dict[str, dict[str, Any]]
    by_category: dict[str, dict[str, Any]]


@router.get("/summary", response_model=CLVSummary)
async def get_clv_summary(
    strategy_name: Optional[str] = Query(None, description="Filter by strategy"),
    days_back: int = Query(30, ge=1, le=365, description="Days to analyze"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get CLV summary statistics.
    
    CLV (Closing Line Value) is the gold standard for measuring betting edge.
    Positive CLV means you consistently get better prices than the closing line.
    """
    try:
        cutoff = datetime.utcnow() - timedelta(days=days_back)
        
        # Build base query
        query = select(BetCLVTrackingModel).filter(BetCLVTrackingModel.timestamp >= cutoff)
        if strategy_name:
            query = query.filter(BetCLVTrackingModel.strategy_name == strategy_name)
        
        result = await session.execute(query)
        clv_records = result.scalars().all()
        
        if not clv_records:
            return CLVSummary(
                total_bets=0,
                positive_clv_count=0,
                negative_clv_count=0,
                positive_clv_rate=0.0,
                avg_clv=0.0,
                avg_clv_percentage=0.0,
                total_clv_dollars=0.0,
                by_strategy={},
                by_category={},
            )
        
        # Calculate summary stats
        total_bets = len(clv_records)
        positive_count = sum(1 for r in clv_records if r.positive_clv)
        negative_count = total_bets - positive_count
        
        avg_clv = sum(float(r.clv) for r in clv_records) / total_bets
        avg_clv_pct = sum(float(r.clv_percentage) for r in clv_records) / total_bets
        total_clv_dollars = sum(float(r.clv_dollars) for r in clv_records)
        
        # Group by strategy
        by_strategy = {}
        for record in clv_records:
            strat = record.strategy_name or "Unknown"
            if strat not in by_strategy:
                by_strategy[strat] = {
                    "count": 0,
                    "positive_clv": 0,
                    "avg_clv": 0.0,
                    "total_clv_dollars": 0.0,
                }
            by_strategy[strat]["count"] += 1
            if record.positive_clv:
                by_strategy[strat]["positive_clv"] += 1
            by_strategy[strat]["avg_clv"] += float(record.clv)
            by_strategy[strat]["total_clv_dollars"] += float(record.clv_dollars)
        
        # Calculate averages
        for strat in by_strategy:
            count = by_strategy[strat]["count"]
            by_strategy[strat]["avg_clv"] /= count
            by_strategy[strat]["positive_clv_rate"] = by_strategy[strat]["positive_clv"] / count
        
        # Group by category
        by_category = {}
        for record in clv_records:
            cat = record.category or "Unknown"
            if cat not in by_category:
                by_category[cat] = {
                    "count": 0,
                    "positive_clv": 0,
                    "avg_clv": 0.0,
                    "total_clv_dollars": 0.0,
                }
            by_category[cat]["count"] += 1
            if record.positive_clv:
                by_category[cat]["positive_clv"] += 1
            by_category[cat]["avg_clv"] += float(record.clv)
            by_category[cat]["total_clv_dollars"] += float(record.clv_dollars)
        
        for cat in by_category:
            count = by_category[cat]["count"]
            by_category[cat]["avg_clv"] /= count
            by_category[cat]["positive_clv_rate"] = by_category[cat]["positive_clv"] / count
        
        return CLVSummary(
            total_bets=total_bets,
            positive_clv_count=positive_count,
            negative_clv_count=negative_count,
            positive_clv_rate=positive_count / total_bets if total_bets > 0 else 0.0,
            avg_clv=avg_clv,
            avg_clv_percentage=avg_clv_pct,
            total_clv_dollars=total_clv_dollars,
            by_strategy=by_strategy,
            by_category=by_category,
        )
        
    except Exception as e:
        logger.error("get_clv_summary_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get CLV summary: {str(e)}")


@router.get("/recent", response_model=list[CLVMetrics])
async def get_recent_clv(
    limit: int = Query(100, ge=1, le=500, description="Maximum results"),
    strategy_name: Optional[str] = Query(None, description="Filter by strategy"),
    positive_only: bool = Query(False, description="Show only positive CLV"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get recent CLV tracking records.
    
    Shows individual bet CLV measurements for detailed analysis.
    """
    try:
        query = select(BetCLVTrackingModel).order_by(BetCLVTrackingModel.timestamp.desc())
        
        if strategy_name:
            query = query.filter(BetCLVTrackingModel.strategy_name == strategy_name)
        if positive_only:
            query = query.filter(BetCLVTrackingModel.positive_clv == True)
        
        query = query.limit(limit)
        
        result = await session.execute(query)
        records = result.scalars().all()
        
        return [
            CLVMetrics(
                bet_id=r.bet_id,
                market_id=r.market_id,
                outcome_id=r.outcome_id,
                bet_price=float(r.bet_price),
                closing_price=float(r.closing_price),
                bet_size=float(r.bet_size),
                side=r.side,
                clv=float(r.clv),
                clv_percentage=float(r.clv_percentage),
                clv_dollars=float(r.clv_dollars),
                positive_clv=r.positive_clv,
                category=r.category,
                strategy_name=r.strategy_name,
                timestamp=r.timestamp,
            )
            for r in records
        ]
        
    except Exception as e:
        logger.error("get_recent_clv_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get recent CLV: {str(e)}")


@router.get("/history", response_model=list[dict[str, Any]])
async def get_clv_history(
    strategy_name: Optional[str] = Query(None, description="Filter by strategy"),
    days_back: int = Query(30, ge=1, le=365, description="Days to analyze"),
    interval: str = Query("day", description="Aggregation interval (day/week)"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get CLV history over time.
    
    Shows trend of CLV performance for identifying improvement or degradation.
    """
    try:
        cutoff = datetime.utcnow() - timedelta(days=days_back)
        
        query = select(BetCLVTrackingModel).filter(BetCLVTrackingModel.timestamp >= cutoff)
        if strategy_name:
            query = query.filter(BetCLVTrackingModel.strategy_name == strategy_name)
        
        result = await session.execute(query)
        records = result.scalars().all()
        
        if not records:
            return []
        
        # Group by time interval
        from collections import defaultdict
        grouped = defaultdict(list)
        
        for record in records:
            if interval == "week":
                # Get ISO week
                key = record.timestamp.strftime("%Y-W%U")
            else:  # day
                key = record.timestamp.strftime("%Y-%m-%d")
            grouped[key].append(record)
        
        # Calculate stats per interval
        history = []
        for key in sorted(grouped.keys()):
            records_in_interval = grouped[key]
            count = len(records_in_interval)
            positive = sum(1 for r in records_in_interval if r.positive_clv)
            
            history.append({
                "date": key,
                "count": count,
                "positive_clv_count": positive,
                "positive_clv_rate": positive / count if count > 0 else 0.0,
                "avg_clv": sum(float(r.clv) for r in records_in_interval) / count,
                "avg_clv_percentage": sum(float(r.clv_percentage) for r in records_in_interval) / count,
                "total_clv_dollars": sum(float(r.clv_dollars) for r in records_in_interval),
            })
        
        return history
        
    except Exception as e:
        logger.error("get_clv_history_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get CLV history: {str(e)}")
