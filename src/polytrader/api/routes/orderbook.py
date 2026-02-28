"""
Orderbook microstructure analysis API endpoints.

Provides real-time orderbook analytics including:
- Spread analysis
- Depth metrics and imbalances
- Order flow tracking
- Informed trading detection
- Slippage estimates
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from polytrader.api.models import OrderbookSignalsResponse
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer

logger = get_logger(__name__)
router = APIRouter(prefix="/orderbook", tags=["orderbook"])


@router.get("/analysis/{market_id}", response_model=OrderbookSignalsResponse)
async def get_orderbook_analysis(
    market_id: str,
    outcome_id: Optional[str] = Query(None, description="Outcome ID (defaults to primary outcome)"),
):
    """
    Get comprehensive orderbook microstructure analysis for a market.
    
    Returns spread metrics, depth imbalances, flow indicators, informed trading scores,
    and slippage estimates.
    """
    try:
        database = get_database()
        analyzer = OrderbookAnalyzer(database=database)
        
        # If no outcome_id specified, try to get primary outcome
        if not outcome_id:
            # Get market to find primary outcome
            from polytrader.data.storage import MarketRepository
            with database.session() as session:
                market_repo = MarketRepository(session)
                market = market_repo.get(market_id)
                if not market:
                    raise HTTPException(status_code=404, detail=f"Market '{market_id}' not found")
                
                # Try to get first outcome (simplified - could be improved)
                from polytrader.data.storage.models import OutcomeModel
                outcome = session.query(OutcomeModel).filter(
                    OutcomeModel.market_id == market_id
                ).first()
                
                if not outcome:
                    raise HTTPException(
                        status_code=404,
                        detail=f"No outcomes found for market '{market_id}'"
                    )
                outcome_id = outcome.id
        
        # Analyze orderbook
        signals = analyzer.analyze_order_book(market_id, outcome_id)
        
        if not signals:
            raise HTTPException(
                status_code=404,
                detail=f"No orderbook data available for market '{market_id}', outcome '{outcome_id}'"
            )
        
        return OrderbookSignalsResponse(
            market_id=signals.market_id,
            outcome_id=signals.outcome_id,
            timestamp=signals.timestamp,
            spread_pct=signals.spread_pct,
            spread_percentile=signals.spread_percentile,
            imbalance_ratio=signals.imbalance_ratio,
            total_depth=float(signals.total_depth),
            depth_concentration=signals.depth_concentration,
            buy_pressure=signals.buy_pressure,
            sell_pressure=signals.sell_pressure,
            net_flow=signals.net_flow,
            flow_momentum=signals.flow_momentum,
            informed_score=signals.informed_score,
            large_order_count=signals.large_order_count,
            whale_direction=signals.whale_direction,
            slippage_100=float(signals.slippage_100) if signals.slippage_100 else None,
            slippage_1000=float(signals.slippage_1000) if signals.slippage_1000 else None,
            signal_strength=signals.signal_strength,
            confidence=signals.confidence,
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("orderbook_analysis_failed", market_id=market_id, error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to analyze orderbook: {str(e)}"
        )


@router.get("/markets/active")
async def get_markets_with_orderbook_data(
    limit: int = Query(50, ge=1, le=200, description="Maximum number of markets to return"),
):
    """
    Get list of markets with recent orderbook data.
    
    Returns markets that have orderbook snapshots in the last hour.
    """
    try:
        database = get_database()
        
        from datetime import datetime, timedelta, timezone
        from sqlalchemy import desc
        from polytrader.data.storage.models import OrderbookSnapshotModel
        
        with database.session() as session:
            # Get markets with recent orderbook snapshots
            cutoff_time = datetime.now(timezone.utc) - timedelta(hours=1)
            
            recent_snapshots = session.query(
                OrderbookSnapshotModel.market_id,
                OrderbookSnapshotModel.outcome_id
            ).filter(
                OrderbookSnapshotModel.timestamp >= cutoff_time
            ).distinct().limit(limit).all()
            
            markets = [
                {
                    "market_id": snap.market_id,
                    "outcome_id": snap.outcome_id,
                }
                for snap in recent_snapshots
            ]
            
            return {
                "count": len(markets),
                "markets": markets,
            }
            
    except Exception as e:
        logger.error("get_active_orderbook_markets_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get markets with orderbook data: {str(e)}"
        )
