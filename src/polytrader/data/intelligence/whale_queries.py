"""
Shared whale activity queries for the Intelligence Service.

Used by both IntelligenceCollector and IntelligenceAnalyzer to avoid
duplicating per-market whale position queries.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.intelligence.models import WhaleActivity

logger = get_logger(__name__)


async def get_whale_activity_for_market(
    session: AsyncSession,
    market_id: str,
) -> Optional[WhaleActivity]:
    """Query whale activity for a specific market.

    Queries whale_position_snapshots (migration 026d) joined with
    trader_profiles to compute per-market whale presence and flow.
    Uses idx_whale_snapshots_market(market_id, snapshot_timestamp DESC).

    Args:
        session: Async database session.
        market_id: Market ID to query whale activity for.

    Returns:
        WhaleActivity for the market, or None if no whale positions found.
    """
    # Count distinct whales and aggregate position data for this market.
    # whale_position_snapshots.market_id stores condition_id (hex),
    # while the intelligence service uses numeric market_id.
    # JOIN through markets table to translate.
    query = text("""
        SELECT
            COUNT(DISTINCT wps.whale_address) as whale_count,
            SUM(wps.position_value_usd) as total_volume,
            AVG(wps.position_value_usd / NULLIF(tp.total_volume_traded, 0)) as avg_conviction
        FROM whale_position_snapshots wps
        JOIN markets m ON m.condition_id = wps.market_id
        JOIN trader_profiles tp ON tp.trader_id = wps.whale_address
        WHERE m.id = :market_id
          AND tp.trader_tier = 'whale'
          AND wps.snapshot_timestamp > NOW() - INTERVAL '24 hours'
          AND wps.position_value_usd > 1000
    """)

    result = await session.execute(query, {"market_id": market_id})
    row = result.fetchone()

    if not row or row.whale_count == 0:
        return None

    # Determine whale direction from flow in this market
    flow_query = text("""
        SELECT
            SUM(CASE WHEN wps.unrealized_pnl > 0 THEN wps.position_value_usd ELSE 0 END) as buy_volume,
            SUM(CASE WHEN wps.unrealized_pnl < 0 THEN wps.position_value_usd ELSE 0 END) as sell_volume
        FROM whale_position_snapshots wps
        JOIN markets m ON m.condition_id = wps.market_id
        JOIN trader_profiles tp ON tp.trader_id = wps.whale_address
        WHERE m.id = :market_id
          AND tp.trader_tier = 'whale'
          AND wps.snapshot_timestamp > NOW() - INTERVAL '24 hours'
    """)

    flow_result = await session.execute(flow_query, {"market_id": market_id})
    flow_row = flow_result.fetchone()

    buy_vol = float(flow_row.buy_volume or 0)
    sell_vol = float(flow_row.sell_volume or 0)
    net_flow = Decimal(str(buy_vol - sell_vol))

    # Determine direction
    whale_direction = None
    if buy_vol > sell_vol * 1.5:
        whale_direction = "BUY"
    elif sell_vol > buy_vol * 1.5:
        whale_direction = "SELL"
    elif abs(buy_vol - sell_vol) > 1000:
        whale_direction = "MIXED"

    return WhaleActivity(
        active_whale_count=int(row.whale_count),
        total_whale_volume=Decimal(str(row.total_volume or 0)),
        net_whale_flow_24h=net_flow,
        whale_direction=whale_direction,
        top_whale_conviction=float(row.avg_conviction or 0) if row.avg_conviction else None,
        timestamp=datetime.now(timezone.utc),
    )
