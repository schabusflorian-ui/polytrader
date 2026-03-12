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
from polytrader.data.storage.expert_models import PortfolioCorrelationModel
from polytrader.data.storage.models import MarketModel, PositionModel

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
        query = (
            select(PositionModel, MarketModel.category)
            .outerjoin(MarketModel, PositionModel.market_id == MarketModel.id)
            .filter(PositionModel.quantity > 0)
        )

        if strategy_name:
            query = query.filter(PositionModel.strategy_id == strategy_name)
        if category:
            query = query.filter(MarketModel.category == category)

        query = query.order_by(PositionModel.quantity.desc())

        result = await session.execute(query)
        rows = result.all()
        positions = [row[0] for row in rows]
        cat_map = {row[0].id: row[1] for row in rows}

        def _pnl(p) -> Optional[float]:
            if p.entry_price is None or p.current_price is None:
                return None
            qty = float(p.outcome_token_quantity or p.quantity or 0)
            return qty * (float(p.current_price) - float(p.entry_price))

        def _size(p) -> float:
            qty = float(p.outcome_token_quantity or p.quantity or 0)
            return qty * float(p.entry_price or 0)

        return [
            ActivePosition(
                position_id=str(p.id),
                market_id=p.market_id,
                outcome_id=p.outcome_id,
                position_size=_size(p),
                entry_price=float(p.entry_price or 0),
                current_price=float(p.current_price) if p.current_price else None,
                unrealized_pnl=_pnl(p),
                position_std=None,
                category=cat_map.get(p.id),
                strategy_name=p.strategy_id,
                opened_at=p.updated_at,
                last_updated=p.updated_at,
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
        # Read from real positions table (active positions only: quantity > 0)
        # JOIN markets to get category data
        result = await session.execute(
            select(PositionModel, MarketModel.category)
            .outerjoin(MarketModel, PositionModel.market_id == MarketModel.id)
            .filter(PositionModel.quantity > 0)
        )
        rows = result.all()
        positions = [row[0] for row in rows]
        category_by_position_id = {row[0].id: row[1] for row in rows}

        def _pnl(p) -> float:
            if p.entry_price is None or p.current_price is None:
                return 0.0
            qty = float(p.outcome_token_quantity or p.quantity or 0)
            return qty * (float(p.current_price) - float(p.entry_price))

        def _size(p) -> float:
            qty = float(p.outcome_token_quantity or p.quantity or 0)
            return qty * float(p.entry_price or 0)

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
        total_value = sum(_size(p) for p in positions)
        total_unrealized = sum(_pnl(p) for p in positions)

        # Group by strategy_id
        by_strategy = {}
        for pos in positions:
            strat = pos.strategy_id or "Unknown"
            if strat not in by_strategy:
                by_strategy[strat] = {"count": 0, "total_value": 0.0, "unrealized_pnl": 0.0}
            by_strategy[strat]["count"] += 1
            by_strategy[strat]["total_value"] += _size(pos)
            by_strategy[strat]["unrealized_pnl"] += _pnl(pos)

        # Group by category (from market JOIN)
        by_category: dict = {}
        for pos in positions:
            cat = category_by_position_id.get(pos.id) or "Unknown"
            if cat not in by_category:
                by_category[cat] = {"count": 0, "total_value": 0.0, "unrealized_pnl": 0.0}
            by_category[cat]["count"] += 1
            by_category[cat]["total_value"] += _size(pos)
            by_category[cat]["unrealized_pnl"] += _pnl(pos)

        # Get largest positions
        largest = sorted(positions, key=_size, reverse=True)[:5]
        largest_positions = [
            {
                "position_id": str(p.id),
                "market_id": p.market_id,
                "size": _size(p),
                "unrealized_pnl": _pnl(p),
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
