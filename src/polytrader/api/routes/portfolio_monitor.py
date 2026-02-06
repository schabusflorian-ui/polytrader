"""
Portfolio Monitor API endpoints.

Provides real-time portfolio tracking with positions and correlations.
"""

from datetime import datetime, timedelta
from typing import Optional, Any

from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.expert_models import ActivePositionModel, PortfolioCorrelationModel

logger = get_logger(__name__)
router = APIRouter(prefix="/analytics/portfolio", tags=["portfolio"])


async def get_session():
    """Dependency to get async database session."""
    db = get_database()
    async with db.async_session() as session:
        yield session


class ActivePosition(BaseModel):
    """Active position details."""
    position_id: str
    market_id: str
    outcome_id: Optional[str]
    position_size: float
    entry_price: float
    current_price: Optional[float]
    unrealized_pnl: Optional[float]
    position_std: Optional[float]
    category: Optional[str]
    strategy_name: Optional[str]
    opened_at: datetime
    last_updated: datetime


class PortfolioSummary(BaseModel):
    """Portfolio summary metrics."""
    total_positions: int
    total_position_value: float
    total_unrealized_pnl: float
    by_strategy: dict[str, dict[str, Any]]
    by_category: dict[str, dict[str, Any]]
    largest_positions: list[dict[str, Any]]
    most_correlated_pairs: list[dict[str, Any]]


class PositionCorrelation(BaseModel):
    """Correlation between two positions."""
    position_id_1: str
    position_id_2: str
    correlation: float
    calculation_timestamp: datetime
    lookback_hours: int
    n_observations: int
    p_value: Optional[float]
    is_significant: Optional[bool]


@router.get("/positions", response_model=list[ActivePosition])
async def get_active_positions(
    strategy_name: Optional[str] = Query(None, description="Filter by strategy"),
    category: Optional[str] = Query(None, description="Filter by category"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get all active positions.
    
    Shows current portfolio holdings with unrealized P&L.
    """
    try:
        query = select(ActivePositionModel)
        
        if strategy_name:
            query = query.filter(ActivePositionModel.strategy_name == strategy_name)
        if category:
            query = query.filter(ActivePositionModel.category == category)
        
        query = query.order_by(ActivePositionModel.position_size.desc())
        
        result = await session.execute(query)
        positions = result.scalars().all()
        
        return [
            ActivePosition(
                position_id=p.position_id,
                market_id=p.market_id,
                outcome_id=p.outcome_id,
                position_size=float(p.position_size),
                entry_price=float(p.entry_price),
                current_price=float(p.current_price) if p.current_price else None,
                unrealized_pnl=float(p.unrealized_pnl) if p.unrealized_pnl else None,
                position_std=float(p.position_std) if p.position_std else None,
                category=p.category,
                strategy_name=p.strategy_name,
                opened_at=p.opened_at,
                last_updated=p.last_updated,
            )
            for p in positions
        ]
        
    except Exception as e:
        logger.error("get_active_positions_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get active positions: {str(e)}")


@router.get("/summary", response_model=PortfolioSummary)
async def get_portfolio_summary(
    session: AsyncSession = Depends(get_session),
):
    """
    Get portfolio summary with key metrics.
    
    Shows overall portfolio status, grouped by strategy and category.
    """
    try:
        # Get all active positions
        result = await session.execute(select(ActivePositionModel))
        positions = result.scalars().all()
        
        if not positions:
            return PortfolioSummary(
                total_positions=0,
                total_position_value=0.0,
                total_unrealized_pnl=0.0,
                by_strategy={},
                by_category={},
                largest_positions=[],
                most_correlated_pairs=[],
            )
        
        # Calculate summary
        total_positions = len(positions)
        total_value = sum(float(p.position_size) for p in positions)
        total_unrealized = sum(float(p.unrealized_pnl) if p.unrealized_pnl else 0.0 for p in positions)
        
        # Group by strategy
        by_strategy = {}
        for pos in positions:
            strat = pos.strategy_name or "Unknown"
            if strat not in by_strategy:
                by_strategy[strat] = {
                    "count": 0,
                    "total_value": 0.0,
                    "unrealized_pnl": 0.0,
                }
            by_strategy[strat]["count"] += 1
            by_strategy[strat]["total_value"] += float(pos.position_size)
            by_strategy[strat]["unrealized_pnl"] += float(pos.unrealized_pnl) if pos.unrealized_pnl else 0.0
        
        # Group by category
        by_category = {}
        for pos in positions:
            cat = pos.category or "Unknown"
            if cat not in by_category:
                by_category[cat] = {
                    "count": 0,
                    "total_value": 0.0,
                    "unrealized_pnl": 0.0,
                }
            by_category[cat]["count"] += 1
            by_category[cat]["total_value"] += float(pos.position_size)
            by_category[cat]["unrealized_pnl"] += float(pos.unrealized_pnl) if pos.unrealized_pnl else 0.0
        
        # Get largest positions
        largest = sorted(positions, key=lambda p: float(p.position_size), reverse=True)[:5]
        largest_positions = [
            {
                "position_id": p.position_id,
                "market_id": p.market_id,
                "size": float(p.position_size),
                "unrealized_pnl": float(p.unrealized_pnl) if p.unrealized_pnl else 0.0,
            }
            for p in largest
        ]
        
        # Get most correlated pairs
        corr_query = (
            select(PortfolioCorrelationModel)
            .order_by(PortfolioCorrelationModel.correlation.desc())
            .limit(5)
        )
        corr_result = await session.execute(corr_query)
        correlations = corr_result.scalars().all()
        
        most_correlated = [
            {
                "position_1": c.position_id_1,
                "position_2": c.position_id_2,
                "correlation": float(c.correlation),
            }
            for c in correlations
        ]
        
        return PortfolioSummary(
            total_positions=total_positions,
            total_position_value=total_value,
            total_unrealized_pnl=total_unrealized,
            by_strategy=by_strategy,
            by_category=by_category,
            largest_positions=largest_positions,
            most_correlated_pairs=most_correlated,
        )
        
    except Exception as e:
        logger.error("get_portfolio_summary_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get portfolio summary: {str(e)}")


@router.get("/correlations", response_model=list[PositionCorrelation])
async def get_position_correlations(
    position_id: Optional[str] = Query(None, description="Filter by position ID"),
    min_correlation: float = Query(0.5, ge=-1.0, le=1.0, description="Minimum correlation"),
    significant_only: bool = Query(False, description="Show only significant correlations"),
    limit: int = Query(100, ge=1, le=500, description="Maximum results"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get position correlations.
    
    Shows which positions are correlated for risk management.
    """
    try:
        query = select(PortfolioCorrelationModel).order_by(
            PortfolioCorrelationModel.calculation_timestamp.desc()
        )
        
        if position_id:
            from sqlalchemy import or_
            query = query.filter(
                or_(
                    PortfolioCorrelationModel.position_id_1 == position_id,
                    PortfolioCorrelationModel.position_id_2 == position_id,
                )
            )
        
        if significant_only:
            query = query.filter(PortfolioCorrelationModel.is_significant == True)
        
        # Filter by minimum correlation (absolute value)
        from sqlalchemy import func as sqlfunc
        query = query.filter(sqlfunc.abs(PortfolioCorrelationModel.correlation) >= min_correlation)
        
        query = query.limit(limit)
        
        result = await session.execute(query)
        correlations = result.scalars().all()
        
        return [
            PositionCorrelation(
                position_id_1=c.position_id_1,
                position_id_2=c.position_id_2,
                correlation=float(c.correlation),
                calculation_timestamp=c.calculation_timestamp,
                lookback_hours=c.lookback_hours,
                n_observations=c.n_observations,
                p_value=float(c.p_value) if c.p_value else None,
                is_significant=c.is_significant,
            )
            for c in correlations
        ]
        
    except Exception as e:
        logger.error("get_position_correlations_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get correlations: {str(e)}")
