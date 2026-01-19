"""
Data inspection API endpoints.
"""

from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from polytrader.api.models import (
    MarketResponse,
    OrderResponse,
    PositionResponse,
    SignalResponse,
    TradeResponse,
)
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OrderRepository,
    PositionRepository,
    SignalRepository,
    TradeRepository,
    get_database,
)

router = APIRouter()
database: Database = get_database()


@router.get("/markets", response_model=list[MarketResponse])
async def list_markets(
    status: Optional[str] = Query(None, description="Filter by status"),
    category: Optional[str] = Query(None, description="Filter by category"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
):
    """List markets with optional filters."""
    try:
        with database.session() as session:
            repo = MarketRepository(session)
            from sqlalchemy import desc
            from polytrader.data.storage.models import MarketModel

            query = session.query(MarketModel)

            if status:
                query = query.filter(MarketModel.status == status)
            if category:
                query = query.filter(MarketModel.category == category)

            markets = query.order_by(desc(MarketModel.volume_24h)).limit(limit).all()

            results = []
            for market in markets:
                results.append(
                    MarketResponse(
                        id=market.id,
                        slug=market.slug,
                        question=market.question,
                        description=market.description,
                        category=market.category,
                        status=market.status,
                        market_type=market.market_type,
                        start_date=market.start_date,
                        end_date=market.end_date,
                        resolution_date=market.resolution_date,
                        resolved_outcome_id=market.resolved_outcome_id,
                        volume_total=float(market.volume_total) if market.volume_total is not None else None,
                        volume_24h=float(market.volume_24h) if market.volume_24h is not None else None,
                        liquidity=float(market.liquidity) if market.liquidity is not None else None,
                    )
                )

            return results
    except Exception as e:
        from polytrader.core.logging import get_logger
        logger = get_logger(__name__)
        logger.error("list_markets_error", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to list markets: {str(e)}")


@router.get("/markets/{market_id}", response_model=MarketResponse)
async def get_market(market_id: str):
    """Get market details."""
    with database.session() as session:
        repo = MarketRepository(session)
        market = repo.get(market_id)

        if not market:
            raise HTTPException(status_code=404, detail=f"Market '{market_id}' not found")

        return MarketResponse(
            id=market.id,
            slug=market.slug,
            question=market.question,
            description=market.description,
            category=market.category,
            status=market.status,
            market_type=market.market_type,
            start_date=market.start_date,
            end_date=market.end_date,
            resolution_date=market.resolution_date,
            resolved_outcome_id=market.resolved_outcome_id,
            volume_total=float(market.volume_total) if market.volume_total is not None else None,
            volume_24h=float(market.volume_24h) if market.volume_24h is not None else None,
            liquidity=float(market.liquidity) if market.liquidity is not None else None,
        )


@router.get("/signals", response_model=list[SignalResponse])
async def list_signals(
    market_id: Optional[str] = Query(None, description="Filter by market ID"),
    source: Optional[str] = Query(None, description="Filter by signal source (strategy name)"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
    since: Optional[datetime] = Query(None, description="Get signals since this time"),
):
    """List signals with optional filters."""
    with database.session() as session:
        repo = SignalRepository(session)

        # Use since parameter or default to last 24 hours
        since_time = since or (datetime.utcnow() - timedelta(days=1))

        signals = repo.get_recent(
            market_id=market_id,
            limit=limit,
            since=since_time,
        )

        results = []
        for signal in signals:
            # Filter by source if provided
            if source and signal.source != source:
                continue

            import json

            metadata = None
            if signal.signal_metadata:
                try:
                    metadata = json.loads(signal.signal_metadata)
                except Exception:
                    pass

            results.append(
                SignalResponse(
                    id=signal.id,
                    market_id=signal.market_id or "",
                    outcome_id=signal.outcome_id,
                    direction=signal.direction,
                    strength=float(signal.strength),
                    source=signal.source,
                    timestamp=signal.timestamp,
                    metadata=metadata,
                )
            )

        return results


@router.get("/orders", response_model=list[OrderResponse])
async def list_orders(
    market_id: Optional[str] = Query(None, description="Filter by market ID"),
    status: Optional[str] = Query(None, description="Filter by order status"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
):
    """List orders with optional filters."""
    with database.session() as session:
        repo = OrderRepository(session)

        # Get all orders (simplified - in production, add proper query methods)
        from sqlalchemy import desc
        from polytrader.data.storage.models import OrderModel

        query = session.query(OrderModel)

        if market_id:
            query = query.filter(OrderModel.market_id == market_id)
        if status:
            query = query.filter(OrderModel.status == status)

        orders = query.order_by(desc(OrderModel.created_at)).limit(limit).all()

        results = []
        for order in orders:
            results.append(
                OrderResponse(
                    id=order.id,
                    market_id=order.market_id or "",
                    outcome_id=order.outcome_id,
                    side=order.side,
                    order_type=order.order_type,
                    quantity=order.quantity,
                    price=order.price,
                    status=order.status,
                    filled_quantity=order.filled_quantity or 0,
                    timestamp=order.created_at,
                    filled_at=order.filled_at,
                )
            )

        return results


@router.get("/trades", response_model=list[TradeResponse])
async def list_trades(
    market_id: Optional[str] = Query(None, description="Filter by market ID"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
    since: Optional[datetime] = Query(None, description="Get trades since this time"),
):
    """List trades with optional filters."""
    with database.session() as session:
        repo = TradeRepository(session)

        # Get recent trades
        from sqlalchemy import desc
        from polytrader.data.storage.models import TradeModel

        query = session.query(TradeModel)

        if market_id:
            query = query.filter(TradeModel.market_id == market_id)
        if since:
            query = query.filter(TradeModel.timestamp >= since)

        trades = query.order_by(desc(TradeModel.timestamp)).limit(limit).all()

        results = []
        for trade in trades:
            results.append(
                TradeResponse(
                    id=trade.id,
                    order_id=trade.order_id,
                    market_id=trade.market_id or "",
                    outcome_id=trade.outcome_id,
                    side=trade.side,
                    quantity=trade.quantity,
                    price=trade.price,
                    fee=trade.fee or 0,
                    timestamp=trade.timestamp,
                )
            )

        return results


@router.get("/positions", response_model=list[PositionResponse])
async def list_positions():
    """List all positions."""
    with database.session() as session:
        repo = PositionRepository(session)
        from polytrader.data.storage.models import PositionModel

        positions = session.query(PositionModel).all()

        results = []
        for position in positions:
            results.append(
                PositionResponse(
                    id=position.id,
                    market_id=position.market_id or "",
                    outcome_id=position.outcome_id,
                    quantity=position.quantity,
                    entry_price=position.entry_price,
                    current_price=position.current_price,
                    unrealized_pnl=position.unrealized_pnl,
                    realized_pnl=position.realized_pnl,
                    timestamp=position.created_at,
                    updated_at=position.updated_at,
                )
            )

        return results


@router.get("/positions/{position_id}", response_model=PositionResponse)
async def get_position(position_id: str):
    """Get position details."""
    with database.session() as session:
        from polytrader.data.storage.models import PositionModel

        position = session.query(PositionModel).filter(PositionModel.id == position_id).first()

        if not position:
            raise HTTPException(
                status_code=404, detail=f"Position '{position_id}' not found"
            )

        return PositionResponse(
            id=position.id,
            market_id=position.market_id or "",
            outcome_id=position.outcome_id,
            quantity=position.quantity,
            entry_price=position.entry_price,
            current_price=position.current_price,
            unrealized_pnl=position.unrealized_pnl,
            realized_pnl=position.realized_pnl,
            timestamp=position.created_at,
            updated_at=position.updated_at,
        )
