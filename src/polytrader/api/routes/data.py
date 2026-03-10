"""
Data inspection API endpoints.

NOTE: Database operations use asyncio.to_thread() to prevent blocking the event loop.
This is a pragmatic approach until async repository support is fully implemented.
"""

import asyncio
from datetime import datetime, timedelta, timezone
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


def _calculate_unrealized_pnl(position) -> Optional[float]:
    """Calculate unrealized P&L from position data."""
    if position.entry_price is None or position.current_price is None:
        return None
    if position.quantity is None or position.quantity == 0:
        return None

    # Use outcome_token_quantity if available, otherwise use quantity
    qty = position.outcome_token_quantity if position.outcome_token_quantity else position.quantity
    return float(qty) * (float(position.current_price) - float(position.entry_price))


def _get_db() -> Database:
    """Get database instance (deferred to avoid import-time initialization)."""
    return get_database()


def _list_markets_sync(status: Optional[str], category: Optional[str], limit: int) -> list[MarketResponse]:
    """Synchronous helper for listing markets (runs in thread pool)."""
    from sqlalchemy import desc
    from polytrader.data.storage.models import MarketModel
    
    database = _get_db()
    with database.session() as session:
        query = session.query(MarketModel)

        if status:
            query = query.filter(MarketModel.status == status)
        if category:
            query = query.filter(MarketModel.category == category)

        markets = query.order_by(desc(MarketModel.volume_24h)).limit(limit).all()

        return [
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
            for market in markets
        ]


@router.get("/markets", response_model=list[MarketResponse])
async def list_markets(
    status: Optional[str] = Query(None, description="Filter by status"),
    category: Optional[str] = Query(None, description="Filter by category"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
):
    """List markets with optional filters."""
    try:
        return await asyncio.to_thread(_list_markets_sync, status, category, limit)
    except Exception as e:
        from polytrader.core.logging import get_logger
        logger = get_logger(__name__)
        logger.error("list_markets_error", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to list markets: {str(e)}")


def _get_market_sync(market_id: str) -> Optional[MarketResponse]:
    """Synchronous helper for getting a market (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        repo = MarketRepository(session)
        market = repo.get(market_id)

        if not market:
            return None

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


@router.get("/markets/{market_id}", response_model=MarketResponse)
async def get_market(market_id: str):
    """Get market details."""
    result = await asyncio.to_thread(_get_market_sync, market_id)
    
    if not result:
        raise HTTPException(status_code=404, detail=f"Market '{market_id}' not found")

    return result


def _list_signals_sync(
    market_id: Optional[str], source: Optional[str], limit: int, since_time: datetime
) -> list[SignalResponse]:
    """Synchronous helper for listing signals (runs in thread pool)."""
    import json
    
    database = _get_db()
    with database.session() as session:
        repo = SignalRepository(session)

        signals = repo.get_recent(
            market_id=market_id,
            limit=limit,
            since=since_time,
        )

        results = []
        for signal in signals:
            # Filter by source if provided (should be in SQL but repo doesn't support it)
            if source and signal.source != source:
                continue

            metadata = None
            if signal.signal_metadata:
                try:
                    metadata = json.loads(signal.signal_metadata)
                except (json.JSONDecodeError, TypeError) as e:
                    # Malformed or non-JSON metadata - log and continue with None
                    pass  # Debug logging avoided to reduce noise in high-frequency path

            # direction is stored as int (1/-1/0) but SignalResponse expects str
            direction_int = signal.direction
            if isinstance(direction_int, int):
                direction_str = {1: "LONG", -1: "SHORT", 0: "NEUTRAL"}.get(direction_int, str(direction_int))
            else:
                direction_str = str(direction_int)

            results.append(
                SignalResponse(
                    id=signal.id,
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    direction=direction_str,
                    strength=float(signal.strength),
                    source=signal.source,
                    timestamp=signal.timestamp,
                    metadata=metadata,
                )
            )

        return results


@router.get("/signals", response_model=list[SignalResponse])
async def list_signals(
    market_id: Optional[str] = Query(None, description="Filter by market ID"),
    source: Optional[str] = Query(None, description="Filter by signal source (strategy name)"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
    since: Optional[datetime] = Query(None, description="Get signals since this time"),
):
    """List signals with optional filters."""
    since_time = since or (datetime.now(timezone.utc) - timedelta(days=1))
    return await asyncio.to_thread(_list_signals_sync, market_id, source, limit, since_time)


def _list_orders_sync(market_id: Optional[str], status: Optional[str], limit: int) -> list[OrderResponse]:
    """Synchronous helper for listing orders (runs in thread pool)."""
    from sqlalchemy import desc
    from polytrader.data.storage.models import OrderModel

    database = _get_db()
    with database.session() as session:
        query = session.query(OrderModel)

        if market_id:
            query = query.filter(OrderModel.market_id == market_id)
        if status:
            query = query.filter(OrderModel.status == status)

        orders = query.order_by(desc(OrderModel.created_at)).limit(limit).all()

        return [
            OrderResponse(
                id=order.id,
                market_id=order.market_id,
                outcome_id=order.outcome_id,
                side=order.side,
                order_type=order.order_type,
                quantity=order.quantity,
                price=order.price,
                status=order.status,
                filled_quantity=order.filled_quantity or 0,
                error_message=getattr(order, "error_message", None),
                timestamp=order.created_at,
                filled_at=getattr(order, 'filled_at', None),
            )
            for order in orders
        ]


@router.get("/orders", response_model=list[OrderResponse])
async def list_orders(
    market_id: Optional[str] = Query(None, description="Filter by market ID"),
    status: Optional[str] = Query(None, description="Filter by order status"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
):
    """List orders with optional filters."""
    return await asyncio.to_thread(_list_orders_sync, market_id, status, limit)


def _order_rejection_summary_sync(hours: int) -> dict:
    """Synchronous helper for order rejection summary."""
    from sqlalchemy import func
    from polytrader.data.storage.models import OrderModel

    database = _get_db()
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    with database.session() as session:
        # Total orders by status
        status_counts = (
            session.query(OrderModel.status, func.count())
            .filter(OrderModel.created_at >= since)
            .group_by(OrderModel.status)
            .all()
        )
        by_status = {status: count for status, count in status_counts}
        total = sum(by_status.values())
        rejected = by_status.get("REJECTED", 0)

        # Rejection reasons (group by error_message)
        reason_counts = (
            session.query(OrderModel.error_message, func.count())
            .filter(OrderModel.created_at >= since, OrderModel.status == "REJECTED")
            .group_by(OrderModel.error_message)
            .order_by(func.count().desc())
            .all()
        )
        rejection_reasons = {
            (reason or "unknown"): count for reason, count in reason_counts
        }

        return {
            "total_orders": total,
            "by_status": by_status,
            "rejection_reasons": rejection_reasons,
            "rejection_rate_pct": round(rejected / total * 100, 1) if total > 0 else 0.0,
            "period_hours": hours,
        }


@router.get("/orders/rejection-summary")
async def order_rejection_summary(
    hours: int = Query(24, ge=1, le=168, description="Lookback period in hours"),
):
    """Get summary of order rejections with grouped error reasons."""
    return await asyncio.to_thread(_order_rejection_summary_sync, hours)


def _list_trades_sync(market_id: Optional[str], limit: int, since: Optional[datetime]) -> list[TradeResponse]:
    """Synchronous helper for listing trades (runs in thread pool)."""
    from sqlalchemy import desc
    from polytrader.data.storage.models import TradeModel

    database = _get_db()
    with database.session() as session:
        query = session.query(TradeModel)

        if market_id:
            query = query.filter(TradeModel.market_id == market_id)
        if since:
            query = query.filter(TradeModel.timestamp >= since)

        trades = query.order_by(desc(TradeModel.timestamp)).limit(limit).all()

        return [
            TradeResponse(
                id=trade.id,
                order_id=trade.order_id,
                market_id=trade.market_id,
                outcome_id=trade.outcome_id,
                side=trade.side,
                quantity=trade.quantity,
                price=trade.price,
                fee=trade.fee or 0,
                timestamp=trade.timestamp,
            )
            for trade in trades
        ]


@router.get("/trades", response_model=list[TradeResponse])
async def list_trades(
    market_id: Optional[str] = Query(None, description="Filter by market ID"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
    since: Optional[datetime] = Query(None, description="Get trades since this time"),
):
    """List trades with optional filters."""
    return await asyncio.to_thread(_list_trades_sync, market_id, limit, since)


def _list_positions_sync(limit: int = 1000) -> list[PositionResponse]:
    """Synchronous helper for listing positions (runs in thread pool)."""
    from polytrader.data.storage.models import PositionModel

    database = _get_db()
    with database.session() as session:
        # Add limit to prevent loading all positions
        positions = session.query(PositionModel).limit(limit).all()

        return [
            PositionResponse(
                id=str(position.id),
                market_id=position.market_id,
                outcome_id=position.outcome_id,
                quantity=position.quantity or 0,
                entry_price=position.entry_price or 0,
                current_price=position.current_price,
                unrealized_pnl=_calculate_unrealized_pnl(position),
                realized_pnl=None,  # Not tracked in current model
                timestamp=position.updated_at,
                updated_at=position.updated_at,
            )
            for position in positions
        ]


@router.get("/positions", response_model=list[PositionResponse])
async def list_positions(
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
):
    """List all positions with pagination."""
    return await asyncio.to_thread(_list_positions_sync, limit)


def _get_position_sync(position_id: str) -> Optional[PositionResponse]:
    """Synchronous helper for getting a position (runs in thread pool)."""
    from polytrader.data.storage.models import PositionModel

    database = _get_db()
    with database.session() as session:
        position = session.query(PositionModel).filter(PositionModel.id == position_id).first()

        if not position:
            return None

        return PositionResponse(
            id=str(position.id),
            market_id=position.market_id,
            outcome_id=position.outcome_id,
            quantity=position.quantity or 0,
            entry_price=position.entry_price or 0,
            current_price=position.current_price,
            unrealized_pnl=_calculate_unrealized_pnl(position),
            realized_pnl=None,  # Not tracked in current model
            timestamp=position.updated_at,
            updated_at=position.updated_at,
        )


@router.get("/positions/{position_id}", response_model=PositionResponse)
async def get_position(position_id: str):
    """Get position details."""
    result = await asyncio.to_thread(_get_position_sync, position_id)
    
    if not result:
        raise HTTPException(
            status_code=404, detail=f"Position '{position_id}' not found"
        )

    return result
