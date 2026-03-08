#!/usr/bin/env python3
"""
Calculate flow metrics from OHLCV data (when orderbook/trades unavailable).

This is a pragmatic solution that infers flow from price-volume dynamics:
- Price increases + high volume → Buy pressure
- Price decreases + high volume → Sell pressure  
- Uses OHLCV bars which are already collected (23k+ bars available)

Populates: market_flow_metrics table for use by FactorCalculator
"""

import argparse
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

# Add project root and src to path (for get_database, polytrader)
_project_root = Path(__file__).resolve().parent.parent.parent
_src = _project_root / "src"
sys.path.insert(0, str(_project_root))
sys.path.insert(0, str(_src))

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import OHLCVBarModel, MarketModel
from polytrader.data.storage.trader_models import MarketFlowMetricsModel

logger = get_logger(__name__)


def round_to_interval(dt: datetime, interval_minutes: int = 5) -> datetime:
    """Round datetime down to interval boundary.

    Args:
        dt: Datetime to round
        interval_minutes: Interval size in minutes (default: 5)

    Returns:
        Datetime rounded down to nearest interval boundary

    Example:
        >>> round_to_interval(datetime(2026, 2, 24, 10, 23, 45), 5)
        datetime(2026, 2, 24, 10, 20, 0)  # Rounded down to 10:20:00
    """
    total_minutes = dt.hour * 60 + dt.minute
    rounded_minutes = (total_minutes // interval_minutes) * interval_minutes
    return dt.replace(
        hour=rounded_minutes // 60,
        minute=rounded_minutes % 60,
        second=0,
        microsecond=0
    )


async def calculate_flow_from_ohlcv(
    market_id: str,
    outcome_id: str,
    session,
    interval_minutes: int = 5,
    lookback_hours: int = 1
) -> Optional[dict]:
    """Calculate flow metrics from OHLCV bars.
    
    Args:
        market_id: Market ID
        outcome_id: Outcome ID
        session: Database session
        interval_minutes: Time interval (default: 5)
        lookback_hours: Lookback period (default: 1)
        
    Returns:
        Flow metrics dictionary or None
    """
    start_time = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
    
    # Get OHLCV bars for the period
    query = (
        select(OHLCVBarModel)
        .where(
            OHLCVBarModel.market_id == market_id,
            OHLCVBarModel.outcome_id == outcome_id,
            OHLCVBarModel.timestamp >= start_time
        )
        .order_by(OHLCVBarModel.timestamp.asc())
    )
    
    result = await session.execute(query)
    bars = result.scalars().all()
    
    if len(bars) < 2:
        return None
    
    # Calculate price-volume based flow metrics
    buy_volume = 0.0
    sell_volume = 0.0
    total_volume = 0.0
    
    for i in range(1, len(bars)):
        prev_bar = bars[i-1]
        curr_bar = bars[i]
        
        # Price change
        price_change = float(curr_bar.close - prev_bar.close)
        bar_volume = float(curr_bar.volume)
        
        total_volume += bar_volume
        
        # Infer buy/sell pressure from price movement
        # Clamp ratio to [0, 1] to prevent negative volumes in prediction markets
        # where price swings can exceed 100% of previous close
        price_ratio = min(abs(price_change) / float(prev_bar.close), 1.0) if prev_bar.close > 0 else 0.0

        if price_change > 0:
            # Price up → more buying
            buy_volume += bar_volume * (0.5 + price_ratio * 0.5)
            sell_volume += bar_volume * (0.5 - price_ratio * 0.5)
        elif price_change < 0:
            # Price down → more selling
            sell_volume += bar_volume * (0.5 + price_ratio * 0.5)
            buy_volume += bar_volume * (0.5 - price_ratio * 0.5)
        else:
            # No change → split evenly
            buy_volume += bar_volume * 0.5
            sell_volume += bar_volume * 0.5
    
    # Calculate flow imbalance (-1 to 1)
    if (buy_volume + sell_volume) > 0:
        flow_imbalance = (buy_volume - sell_volume) / (buy_volume + sell_volume)
        flow_imbalance = max(-1.0, min(1.0, flow_imbalance))  # Defense in depth
    else:
        flow_imbalance = 0.0
    
    # Calculate price velocity (rate of change)
    first_price = float(bars[0].close)
    last_price = float(bars[-1].close)
    if first_price > 0:
        price_change_pct = ((last_price - first_price) / first_price) * 100
    else:
        price_change_pct = 0.0
    
    # Estimate whale activity (markets with high volume + price impact)
    avg_volume = total_volume / len(bars)
    volume_spike = any(float(bar.volume) > avg_volume * 2 for bar in bars)
    
    # Simple whale heuristic: if volume spikes with price movement, likely whale
    whale_probability = 0.0
    if volume_spike and abs(price_change_pct) > 2.0:
        whale_probability = min(abs(price_change_pct) / 10.0, 1.0)
    
    # Estimate whale flow (weighted by probability)
    whale_buy_volume = buy_volume * whale_probability
    whale_sell_volume = sell_volume * whale_probability
    whale_net_flow = whale_buy_volume - whale_sell_volume
    
    if (whale_buy_volume + whale_sell_volume) > 0:
        whale_imbalance = whale_net_flow / (whale_buy_volume + whale_sell_volume)
        whale_imbalance = max(-1.0, min(1.0, whale_imbalance))  # Defense in depth
    else:
        whale_imbalance = 0.0
    
    # Round timestamp to interval boundary to prevent duplicates
    # BUG FIX: Previously used datetime.now() without rounding, causing 33x data bloat
    # See: docs/bugs/BUG_MARKET_FLOW_METRICS_DATA_BLOAT.md
    rounded_timestamp = round_to_interval(
        datetime.now(timezone.utc),
        interval_minutes
    ).replace(tzinfo=None)

    return {
        "market_id": market_id,
        "outcome_id": outcome_id,
        "timestamp": rounded_timestamp,
        "buy_volume": buy_volume,
        "sell_volume": sell_volume,
        "total_volume": total_volume,
        "net_flow": buy_volume - sell_volume,
        "flow_imbalance": flow_imbalance,
        "whale_buy_volume": whale_buy_volume,
        "whale_sell_volume": whale_sell_volume,
        "whale_net_flow": whale_net_flow,
        "whale_imbalance": whale_imbalance,
        "orderbook_imbalance": flow_imbalance,  # Same as flow for OHLCV-based
        "bid_depth": buy_volume,  # Proxy
        "ask_depth": sell_volume,  # Proxy
        "spread_bps": 0,  # Not available from OHLCV
        "price_impact_1k": 0.0,  # Not available
        "price_impact_10k": 0.0,  # Not available
        "interval_minutes": interval_minutes,
    }


async def calculate_flow_metrics_for_all(
    top_n: int = 100,
    interval_minutes: int = 5,
    lookback_hours: int = 1,
    dry_run: bool = False
) -> dict:
    """Calculate flow metrics for top N markets using OHLCV data.
    
    Args:
        top_n: Number of top markets to process
        interval_minutes: Time interval
        lookback_hours: Lookback period
        dry_run: If True, don't write to database
        
    Returns:
        Statistics dictionary
    """
    stats = {
        "markets_processed": 0,
        "metrics_calculated": 0,
        "errors": 0,
    }
    
    db = get_database()
    # Naive UTC for asyncpg/PostgreSQL compatibility; still correct for "24h ago"
    cutoff_24h = (datetime.now(timezone.utc) - timedelta(hours=24)).replace(tzinfo=None)
    
    async with db.async_session() as session:
        # Get top N markets by volume that have OHLCV data (bound cutoff works for PG and SQLite)
        query = text("""
            WITH top_markets AS (
                SELECT m.id, m.volume_24h,
                       ROW_NUMBER() OVER (ORDER BY m.volume_24h DESC) AS rn
                FROM markets m
                JOIN ohlcv_bars ob ON m.id = ob.market_id AND ob.timestamp >= :cutoff_24h
                WHERE m.status = 'open' AND m.volume_24h > 0
                GROUP BY m.id, m.volume_24h
            )
            SELECT DISTINCT m.id, o.id AS outcome_id, m.volume_24h
            FROM top_markets m
            JOIN outcomes o ON o.market_id = m.id
            JOIN ohlcv_bars ob ON m.id = ob.market_id AND o.id = ob.outcome_id
              AND ob.timestamp >= :cutoff_24h
            WHERE m.rn <= :limit
            ORDER BY m.volume_24h DESC, m.id, o.id
        """)
        
        result = await session.execute(
            query, {"limit": top_n, "cutoff_24h": cutoff_24h}
        )
        market_outcomes = result.fetchall()
        
        logger.info(
            "calculating_flow_metrics_from_ohlcv",
            market_count=len(market_outcomes),
            interval_minutes=interval_minutes,
            lookback_hours=lookback_hours
        )
        
        # Collect all metrics first, then batch-insert
        all_metrics = []
        for row in market_outcomes:
            market_id, outcome_id, _volume = row

            try:
                metrics = await calculate_flow_from_ohlcv(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    session=session,
                    interval_minutes=interval_minutes,
                    lookback_hours=lookback_hours
                )

                if metrics:
                    metrics["created_at"] = datetime.now(timezone.utc).replace(tzinfo=None)
                    all_metrics.append(metrics)
                    stats["metrics_calculated"] += 1

            except Exception as e:
                logger.warning(
                    "flow_calculation_failed",
                    market_id=market_id,
                    error=str(e)
                )
                stats["errors"] += 1

            stats["markets_processed"] += 1

        # Ensure unique index exists for ON CONFLICT (required by PostgreSQL).
        # Migration 017 only created regular indexes; the unique index was only
        # in bootstrap scripts which may not have run.
        await session.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_flow_market_outcome_time "
            "ON market_flow_metrics (market_id, outcome_id, timestamp)"
        ))
        await session.commit()

        # Batch upsert: multi-row INSERT ... ON CONFLICT
        # Reduces ~280 individual SQL round-trips to ~6, cutting WAL overhead.
        # Batch size 50 keeps each INSERT under ~1000 params to avoid
        # triggering PostgreSQL statement logging on Railway.
        if not dry_run and all_metrics:
            BATCH_SIZE = 50
            for i in range(0, len(all_metrics), BATCH_SIZE):
                batch = all_metrics[i:i + BATCH_SIZE]
                stmt = pg_insert(MarketFlowMetricsModel).values(batch)
                stmt = stmt.on_conflict_do_update(
                    index_elements=["market_id", "outcome_id", "timestamp"],
                    set_={
                        "buy_volume": stmt.excluded.buy_volume,
                        "sell_volume": stmt.excluded.sell_volume,
                        "total_volume": stmt.excluded.total_volume,
                        "net_flow": stmt.excluded.net_flow,
                        "flow_imbalance": stmt.excluded.flow_imbalance,
                        "whale_buy_volume": stmt.excluded.whale_buy_volume,
                        "whale_sell_volume": stmt.excluded.whale_sell_volume,
                        "whale_net_flow": stmt.excluded.whale_net_flow,
                        "whale_imbalance": stmt.excluded.whale_imbalance,
                        "orderbook_imbalance": stmt.excluded.orderbook_imbalance,
                        "bid_depth": stmt.excluded.bid_depth,
                        "ask_depth": stmt.excluded.ask_depth,
                        "spread_bps": stmt.excluded.spread_bps,
                    },
                )
                await session.execute(stmt)
            await session.commit()

            logger.info(
                "flow_metrics_batch_upsert",
                rows=len(all_metrics),
                batches=(len(all_metrics) + BATCH_SIZE - 1) // BATCH_SIZE,
            )
    
    logger.info(
        "flow_metrics_calculation_complete",
        **stats
    )
    
    return stats


def calculate_flow_metrics(
    markets: Optional[list[str]] = None,
    interval_minutes: int = 5,
    lookback_hours: int = 1,
    dry_run: bool = False,
) -> dict:
    """Synchronous wrapper for flow metrics calculation.
    
    This is called by the whale tracking service which uses sync APIs.
    """
    return asyncio.run(
        calculate_flow_metrics_for_all(
            top_n=100 if not markets else len(markets),
            interval_minutes=interval_minutes,
            lookback_hours=lookback_hours,
            dry_run=dry_run
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Calculate flow metrics from OHLCV data")
    parser.add_argument("--top-n", type=int, default=100, help="Number of top markets to process")
    parser.add_argument("--interval", type=int, default=5, help="Time interval in minutes")
    parser.add_argument("--lookback", type=int, default=1, help="Lookback period in hours")
    parser.add_argument("--dry-run", action="store_true", help="Don't write to database")
    
    args = parser.parse_args()
    
    stats = asyncio.run(
        calculate_flow_metrics_for_all(
            top_n=args.top_n,
            interval_minutes=args.interval,
            lookback_hours=args.lookback,
            dry_run=args.dry_run
        )
    )
    
    print(f"\n{'='*70}")
    print("Flow Metrics Calculation Complete")
    print(f"{'='*70}")
    print(f"Markets processed: {stats['markets_processed']}")
    print(f"Metrics calculated: {stats['metrics_calculated']}")
    print(f"Errors: {stats['errors']}")
    print(f"{'='*70}\n")
