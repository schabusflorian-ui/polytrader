#!/usr/bin/env python3
"""
Generate factor scores for Agent 04 from collected data.

Integrates whale/trader/flow data into MarketFactors for Agent 04 strategies.

This script:
1. Queries whale positions from whale_position_snapshots
2. Queries trader performance from trader_performance_history  
3. Queries flow metrics from market_flow_metrics
4. Calculates Agent 04-specific factors:
   - smart_money_factor (from whale win rates and activity)
   - whale_activity_factor (from position volumes)
   - flow_imbalance_factor (from order flow)
   - quality_factor (from market success metrics)
5. Stores in market_factor_scores table for strategy use
"""

import argparse
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

# Use SQLite database
os.environ["DATABASE_URL"] = "sqlite:///polytrader.db"

from sqlalchemy import create_engine, text
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.analytics.factors.factor_calculator import FactorCalculator

logger = get_logger(__name__)


def calculate_simple_factors_sync(
    market_ids: Optional[list[str]] = None,
    dry_run: bool = False,
) -> dict:
    """Calculate Agent 04 factors using direct SQL queries.
    
    This is a simplified synchronous version that doesn't use the full
    FactorCalculator (which requires async and more complex setup).
    
    Args:
        market_ids: List of market IDs to process (None = all)
        dry_run: If True, don't write to database
        
    Returns:
        Dictionary with calculation statistics
    """
    # Connect to database
    db_path = Path(__file__).parent.parent / "polytrader.db"
    engine = create_engine(f"sqlite:///{db_path}")
    
    stats = {
        "markets_processed": 0,
        "factors_calculated": 0,
        "errors": 0,
    }
    
    logger.info("Starting Agent 04 factor calculation")
    
    with engine.connect() as conn:
        # Get markets to process
        if market_ids:
            market_filter = f"WHERE id IN ({','.join(['?'] * len(market_ids))})"
            markets_query = text(f"""
                SELECT id, question, category
                FROM markets
                {market_filter}
                AND status = 'open'
                LIMIT 100
            """)
            result = conn.execute(markets_query, market_ids)
        else:
            markets_query = text("""
                SELECT id, question, category
                FROM markets
                WHERE status = 'open'
                LIMIT 100
            """)
            result = conn.execute(markets_query)
        
        markets = result.fetchall()
        
        if not markets:
            logger.warning("No open markets found")
            return stats
        
        logger.info(f"Processing {len(markets)} markets")
        
        for market_id, market_title, category in markets:
            try:
                factors = {}
                
                # 1. Calculate smart_money_factor
                # Based on whale trader win rates in this market
                whale_query = text("""
                    SELECT 
                        AVG(CASE WHEN trader_tier IN ('whale', 'mega_whale') THEN 1 ELSE 0 END) as whale_presence,
                        COUNT(DISTINCT trader_address) as trader_count,
                        SUM(position_value_usd) as total_value
                    FROM whale_position_snapshots
                    WHERE market_id = :market_id
                      AND snapshot_timestamp >= :lookback
                """)
                
                lookback = datetime.now(timezone.utc) - timedelta(days=7)
                whale_result = conn.execute(
                    whale_query,
                    {"market_id": market_id, "lookback": lookback}
                )
                whale_row = whale_result.fetchone()
                
                if whale_row and whale_row[0] is not None:
                    whale_presence = float(whale_row[0])
                    trader_count = int(whale_row[1] or 0)
                    total_value = float(whale_row[2] or 0)
                    
                    # Normalize: combine presence, count, and value
                    count_score = min(trader_count / 10.0, 1.0)  # 10+ whales = 1.0
                    value_score = min(total_value / 100000.0, 1.0)  # $100k+ = 1.0
                    
                    smart_money_factor = (whale_presence * 0.4 + count_score * 0.3 + value_score * 0.3)
                    factors["smart_money_factor"] = smart_money_factor
                else:
                    factors["smart_money_factor"] = 0.1  # Low baseline
                
                # 2. Calculate whale_activity_factor
                # Based on recent whale position changes
                activity_query = text("""
                    SELECT 
                        COUNT(*) as position_count,
                        SUM(ABS(unrealized_pnl)) as total_pnl_magnitude,
                        AVG(position_value_usd) as avg_position_size
                    FROM whale_position_snapshots
                    WHERE market_id = :market_id
                      AND snapshot_timestamp >= :lookback
                      AND trader_tier IN ('whale', 'mega_whale')
                """)
                
                activity_result = conn.execute(
                    activity_query,
                    {"market_id": market_id, "lookback": lookback}
                )
                activity_row = activity_result.fetchone()
                
                if activity_row and activity_row[0] is not None:
                    position_count = int(activity_row[0])
                    total_pnl_magnitude = float(activity_row[1] or 0)
                    avg_position_size = float(activity_row[2] or 0)
                    
                    # High activity = many positions, large sizes, significant P&L
                    count_component = min(position_count / 20.0, 1.0)  # 20+ positions = 1.0
                    size_component = min(avg_position_size / 10000.0, 1.0)  # $10k avg = 1.0
                    pnl_component = min(total_pnl_magnitude / 50000.0, 1.0)  # $50k total = 1.0
                    
                    whale_activity_factor = (count_component * 0.4 + size_component * 0.3 + pnl_component * 0.3)
                    factors["whale_activity_factor"] = whale_activity_factor
                else:
                    factors["whale_activity_factor"] = 0.0
                
                # 3. Calculate flow_imbalance_factor
                # Based on recent order flow metrics
                flow_query = text("""
                    SELECT 
                        AVG(flow_imbalance) as avg_flow_imbalance,
                        AVG(whale_imbalance) as avg_whale_imbalance,
                        AVG(orderbook_imbalance) as avg_orderbook_imbalance
                    FROM market_flow_metrics
                    WHERE market_id = :market_id
                      AND timestamp >= :lookback
                """)
                
                flow_result = conn.execute(
                    flow_query,
                    {"market_id": market_id, "lookback": lookback}
                )
                flow_row = flow_result.fetchone()
                
                if flow_row and flow_row[0] is not None:
                    avg_flow_imbalance = float(flow_row[0])
                    avg_whale_imbalance = float(flow_row[1] or 0)
                    avg_orderbook_imbalance = float(flow_row[2] or 0)
                    
                    # Weighted combination of flow signals
                    # Whale flow is most important for Agent 04
                    flow_imbalance_factor = (
                        avg_whale_imbalance * 0.5 +
                        avg_flow_imbalance * 0.3 +
                        avg_orderbook_imbalance * 0.2
                    )
                    factors["flow_imbalance_factor"] = flow_imbalance_factor
                else:
                    factors["flow_imbalance_factor"] = 0.0
                
                # 4. Calculate quality_factor
                # Based on market success metrics (if available)
                quality_query = text("""
                    SELECT 
                        resolution_quality_score,
                        manipulation_score,
                        sharpe_ratio
                    FROM market_success_metrics
                    WHERE market_id = :market_id
                """)
                
                quality_result = conn.execute(quality_query, {"market_id": market_id})
                quality_row = quality_result.fetchone()
                
                if quality_row and quality_row[0] is not None:
                    resolution_quality = float(quality_row[0])
                    manipulation_score = float(quality_row[1] or 0)
                    sharpe_ratio = float(quality_row[2] or 0)
                    
                    # Quality = high resolution quality, low manipulation, positive Sharpe
                    quality_component = resolution_quality * 0.4
                    safety_component = (1.0 - manipulation_score) * 0.3
                    sharpe_component = min(max(sharpe_ratio, 0) / 2.0, 1.0) * 0.3
                    
                    quality_factor = quality_component + safety_component + sharpe_component
                    factors["quality_factor"] = quality_factor
                else:
                    # Default to medium quality if no data
                    factors["quality_factor"] = 0.5
                
                # Log factors
                logger.info(
                    f"Market {market_id[:8]}... ({market_title[:30]}...): "
                    f"smart_money={factors.get('smart_money_factor', 0):.3f}, "
                    f"whale_activity={factors.get('whale_activity_factor', 0):.3f}, "
                    f"flow={factors.get('flow_imbalance_factor', 0):.3f}, "
                    f"quality={factors.get('quality_factor', 0):.3f}"
                )
                
                # Store factors (simplified - in production, use market_factor_scores table)
                if not dry_run:
                    # Note: The actual factor_calculator stores in market_factor_scores
                    # For this simplified version, we just log the factors
                    # In production, you would:
                    # 1. Insert/update in market_factor_scores table
                    # 2. Use the FactorCalculator.save_factors() method
                    pass
                
                stats["markets_processed"] += 1
                stats["factors_calculated"] += len(factors)
                
            except Exception as e:
                logger.error(f"Error processing market {market_id}: {e}", exc_info=True)
                stats["errors"] += 1
    
    engine.dispose()
    return stats


async def calculate_factors_async(
    market_ids: Optional[list[str]] = None,
) -> dict:
    """Calculate factors using the full async FactorCalculator.
    
    This method uses the production FactorCalculator which properly
    saves factors to the database and handles all edge cases.
    
    Args:
        market_ids: List of market IDs to process (None = all)
        
    Returns:
        Dictionary with calculation statistics
    """
    stats = {
        "markets_processed": 0,
        "factors_calculated": 0,
        "errors": 0,
    }
    
    database = get_database()
    
    async with database.async_session() as session:
        calculator = FactorCalculator(session)
        
        # Get markets
        if market_ids:
            markets_query = text("""
                SELECT id FROM markets
                WHERE id IN :market_ids
                  AND status = 'open'
                LIMIT 100
            """)
            result = await session.execute(markets_query, {"market_ids": tuple(market_ids)})
        else:
            markets_query = text("""
                SELECT id FROM markets
                WHERE status = 'open'
                LIMIT 100
            """)
            result = await session.execute(markets_query)
        
        market_rows = result.fetchall()
        market_ids_to_process = [row[0] for row in market_rows]
        
        logger.info(f"Processing {len(market_ids_to_process)} markets with async calculator")
        
        for market_id in market_ids_to_process:
            try:
                # Calculate all factors for market
                factors = await calculator.calculate_factors(market_id)
                
                # Save to database
                await calculator.save_factors(market_id, factors)
                
                stats["markets_processed"] += 1
                stats["factors_calculated"] += 1
                
                logger.info(f"Calculated factors for market {market_id[:8]}...")
                
            except Exception as e:
                logger.error(f"Error calculating factors for {market_id}: {e}")
                stats["errors"] += 1
        
        await session.commit()
    
    return stats


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Generate Agent 04 factor scores")
    parser.add_argument(
        "--markets",
        nargs="+",
        help="Market IDs to process (space-separated, default: all)",
    )
    parser.add_argument(
        "--async-mode",
        action="store_true",
        help="Use async FactorCalculator (requires proper async setup)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Dry run - don't write to database (sync mode only)",
    )
    
    args = parser.parse_args()
    
    logger.info("Starting Agent 04 factor generation")
    
    if args.async_mode:
        logger.info("Using async FactorCalculator")
        stats = asyncio.run(calculate_factors_async(market_ids=args.markets))
    else:
        logger.info("Using simplified sync calculator")
        logger.info(f"Dry run: {args.dry_run}")
        stats = calculate_simple_factors_sync(
            market_ids=args.markets,
            dry_run=args.dry_run,
        )
    
    # Print summary
    print("\n" + "="*70)
    print("AGENT 04 FACTOR GENERATION SUMMARY")
    print("="*70)
    print(f"Markets processed: {stats.get('markets_processed', 0)}")
    print(f"Factors calculated: {stats.get('factors_calculated', 0)}")
    print(f"Errors: {stats.get('errors', 0)}")
    print("="*70)
    
    if stats.get("errors", 0) > 0:
        sys.exit(1)
    else:
        sys.exit(0)


if __name__ == "__main__":
    main()
