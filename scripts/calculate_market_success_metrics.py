#!/usr/bin/env python3
"""
Calculate market success metrics from historical data.

Populates market_success_metrics table with:
- Market profitability (Sharpe ratio)
- Trader participation (whale count, trader distribution)
- Historical edge statistics

Uses existing market_metrics and trader_market_activity data.
"""

import argparse
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional
import math

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select, text
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)


async def calculate_sharpe_ratio(
    session,
    market_id: str,
    outcome_id: str,
    lookback_days: int = 30
) -> Optional[float]:
    """Calculate Sharpe ratio from historical returns.
    
    Uses OHLCV data to calculate daily returns and compute Sharpe ratio.
    """
    try:
        # Get historical prices
        query = text("""
            SELECT close, timestamp
            FROM ohlcv_bars
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
              AND timestamp > NOW() - INTERVAL ':days days'
            ORDER BY timestamp ASC
        """)
        
        result = await session.execute(
            query,
            {"market_id": market_id, "outcome_id": outcome_id, "days": lookback_days}
        )
        prices = result.fetchall()
        
        if len(prices) < 2:
            return None
        
        # Calculate daily returns
        returns = []
        for i in range(1, len(prices)):
            prev_price = float(prices[i-1][0])
            curr_price = float(prices[i][0])
            
            if prev_price > 0:
                ret = (curr_price - prev_price) / prev_price
                returns.append(ret)
        
        if len(returns) < 2:
            return None
        
        # Calculate Sharpe ratio
        avg_return = sum(returns) / len(returns)
        variance = sum((r - avg_return) ** 2 for r in returns) / len(returns)
        std_dev = math.sqrt(variance) if variance > 0 else 0
        
        if std_dev == 0:
            return 0.0
        
        # Annualize (assuming daily returns)
        sharpe = (avg_return / std_dev) * math.sqrt(365)
        
        return sharpe
        
    except Exception as e:
        logger.warning("sharpe_calculation_failed", market_id=market_id, error=str(e))
        return None


async def calculate_market_success_metrics_for_all(
    top_n: int = 100,
    lookback_days: int = 30,
    dry_run: bool = False
) -> dict:
    """Calculate success metrics for top N markets.
    
    Args:
        top_n: Number of top markets to process
        lookback_days: Days of history to analyze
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
    
    async with db.async_session() as session:
        # Get top N markets with OHLCV data
        query = text("""
            SELECT DISTINCT m.id, o.id as outcome_id, m.category
            FROM markets m
            JOIN outcomes o ON m.id = o.market_id
            JOIN ohlcv_bars ob ON m.id = ob.market_id AND o.id = ob.outcome_id
            WHERE m.status = 'open'
              AND m.volume_24h > 0
              AND ob.timestamp > NOW() - INTERVAL '7 days'
            ORDER BY m.volume_24h DESC
            LIMIT :limit
        """)
        
        result = await session.execute(query, {"limit": top_n})
        markets = result.fetchall()
        
        logger.info(
            "calculating_market_success_metrics",
            market_count=len(markets),
            lookback_days=lookback_days
        )
        
        for row in markets:
            market_id, outcome_id, category = row
            
            try:
                # Calculate Sharpe ratio
                sharpe_ratio = await calculate_sharpe_ratio(
                    session, market_id, outcome_id, lookback_days
                )
                
                # Get trader participation stats
                trader_query = text("""
                    SELECT 
                        COUNT(*) as total_traders,
                        COUNT(*) FILTER (WHERE tp.trader_tier = 'whale') as whale_count,
                        AVG(tma.total_volume) as avg_volume_per_trader
                    FROM trader_market_activity tma
                    JOIN trader_profiles tp ON tma.trader_id = tp.trader_id
                    WHERE tma.market_id = :market_id
                """)
                
                trader_result = await session.execute(trader_query, {"market_id": market_id})
                trader_stats = trader_result.fetchone()
                
                total_traders = trader_stats[0] or 0
                whale_count = trader_stats[1] or 0
                avg_volume_per_trader = float(trader_stats[2] or 0)
                
                # Get average market metrics (edge, win rate proxy)
                metrics_query = text("""
                    SELECT 
                        AVG(edge) as avg_edge,
                        AVG(kelly_fraction) as avg_kelly
                    FROM market_metrics
                    WHERE market_id = :market_id
                      AND timestamp > NOW() - INTERVAL ':days days'
                """)
                
                metrics_result = await session.execute(
                    metrics_query,
                    {"market_id": market_id, "days": lookback_days}
                )
                metrics_row = metrics_result.fetchone()
                
                avg_edge = float(metrics_row[0]) if metrics_row and metrics_row[0] else None
                avg_kelly = float(metrics_row[1]) if metrics_row and metrics_row[1] else None
                
                # Estimate win rate from edge (rough approximation)
                # If edge > 0, assume win rate > 0.5
                win_rate_estimate = (0.5 + (avg_edge * 0.5)) if avg_edge else None
                
                # Store in market_success_metrics
                if not dry_run:
                    insert_query = text("""
                        INSERT INTO market_success_metrics
                        (market_id, sharpe_ratio, total_traders, whale_count,
                         avg_volume_per_trader, win_rate_all_traders, created_at, updated_at)
                        VALUES
                        (:market_id, :sharpe_ratio, :total_traders, :whale_count,
                         :avg_volume, :win_rate, NOW(), NOW())
                        ON CONFLICT (market_id)
                        DO UPDATE SET
                            sharpe_ratio = EXCLUDED.sharpe_ratio,
                            total_traders = EXCLUDED.total_traders,
                            whale_count = EXCLUDED.whale_count,
                            avg_volume_per_trader = EXCLUDED.avg_volume_per_trader,
                            win_rate_all_traders = EXCLUDED.win_rate_all_traders,
                            updated_at = NOW()
                    """)
                    
                    await session.execute(insert_query, {
                        "market_id": market_id,
                        "sharpe_ratio": sharpe_ratio,
                        "total_traders": total_traders,
                        "whale_count": whale_count,
                        "avg_volume": avg_volume_per_trader,
                        "win_rate": win_rate_estimate,
                    })
                
                stats["metrics_calculated"] += 1
                
            except Exception as e:
                logger.warning(
                    "market_success_calculation_failed",
                    market_id=market_id,
                    error=str(e)
                )
                stats["errors"] += 1
            
            stats["markets_processed"] += 1
        
        if not dry_run:
            await session.commit()
    
    logger.info("market_success_metrics_complete", **stats)
    
    return stats


def main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Calculate market success metrics")
    parser.add_argument("--top-n", type=int, default=100, help="Number of markets")
    parser.add_argument("--lookback", type=int, default=30, help="Days of history")
    parser.add_argument("--dry-run", action="store_true", help="Don't write to database")
    
    args = parser.parse_args()
    
    stats = asyncio.run(
        calculate_market_success_metrics_for_all(
            top_n=args.top_n,
            lookback_days=args.lookback,
            dry_run=args.dry_run
        )
    )
    
    print(f"\n{'='*70}")
    print("Market Success Metrics Calculation Complete")
    print(f"{'='*70}")
    print(f"Markets processed: {stats['markets_processed']}")
    print(f"Metrics calculated: {stats['metrics_calculated']}")
    print(f"Errors: {stats['errors']}")
    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()
