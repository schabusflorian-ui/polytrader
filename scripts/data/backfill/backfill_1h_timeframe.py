#!/usr/bin/env python3
"""
Focused 1h Timeframe Backfill

Focuses on collecting 1h timeframe data for markets that already have some OHLCV data.
This is critical for backtesting as many strategies require 1h timeframe.

Usage:
    # Backfill 1h data for all markets with existing data
    python scripts/backfill_1h_timeframe.py --days 90
    
    # Backfill 1h data for markets with >=100 bars in other timeframes
    python scripts/backfill_1h_timeframe.py --days 90 --min-bars 100
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.types import Timeframe
from polytrader.data.ingestion import BackfillService
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)


class OneHourTimeframeBackfill:
    """Focused backfill for 1h timeframe data."""
    
    def __init__(
        self,
        days: int = 90,
        workers: int = 10,
        rate_limit_delay: float = 0.1,
        min_bars: int = 1,
    ):
        """Initialize 1h timeframe backfill service.
        
        Args:
            days: Number of days of historical data to collect.
            workers: Number of parallel workers.
            rate_limit_delay: Delay between API calls (seconds).
            min_bars: Minimum bars in other timeframes to include market.
        """
        self.days = days
        self.workers = workers
        self.rate_limit_delay = rate_limit_delay
        self.min_bars = min_bars
        
        self.database = get_database()
        self.backfill_service = BackfillService()
        
        self.stats = {
            "markets_processed": 0,
            "markets_successful": 0,
            "markets_failed": 0,
            "markets_skipped": 0,
            "bars_collected": 0,
            "start_time": datetime.now(timezone.utc),
        }
    
    def get_markets_for_1h_backfill(
        self,
        limit: Optional[int] = None,
    ) -> List[Dict]:
        """Get markets that need 1h timeframe data.
        
        Args:
            limit: Maximum number of markets to process.
            
        Returns:
            List of market dictionaries with identifiers.
        """
        with self.database.session() as session:
            # Set longer timeout for this query (5 minutes)
            session.execute(text("SET statement_timeout = '300000'"))  # 5 minutes in milliseconds
            
            # Optimized query: Use EXISTS subquery instead of JOIN to avoid large scans
            # Get markets that have OHLCV data but limited 1h data
            query = text("""
                WITH market_bar_counts AS (
                    SELECT 
                        m.id as market_id,
                        COUNT(DISTINCT CASE WHEN b.timeframe = '1h' THEN b.id END) as existing_1h_bars,
                        COUNT(DISTINCT CASE WHEN b.timeframe != '1h' THEN b.id END) as other_timeframe_bars,
                        MAX(b.timestamp) as latest_bar
                    FROM markets m
                    INNER JOIN ohlcv_bars b ON m.id = b.market_id
                    WHERE EXISTS (
                        SELECT 1 FROM outcomes o 
                        WHERE o.market_id = m.id 
                        AND o.clob_token_id IS NOT NULL
                    )
                    AND m.question IS NOT NULL
                    AND m.status = 'open'
                    GROUP BY m.id
                    HAVING COUNT(DISTINCT CASE WHEN b.timeframe != '1h' THEN b.id END) >= :min_bars
                )
                SELECT market_id, existing_1h_bars, other_timeframe_bars, latest_bar
                FROM market_bar_counts
                ORDER BY 
                    existing_1h_bars ASC,  -- Prioritize markets with no 1h data
                    other_timeframe_bars DESC  -- Then by data availability
                LIMIT :limit
            """)
            
            # Use reasonable limit to avoid timeouts
            effective_limit = min(limit or 10000, 10000)  # Cap at 10k to prevent timeouts
            
            results = session.execute(
                query,
                {"min_bars": self.min_bars, "limit": effective_limit}
            ).fetchall()
            
            # Reset timeout to default
            session.execute(text("SET statement_timeout = DEFAULT"))
            
            # Get outcomes for each market
            markets_data = []
            for row in results:
                market_id, existing_1h, other_tf, latest_bar = row
                
                # Get outcomes with token IDs
                outcomes = session.execute(text("""
                    SELECT id, clob_token_id
                    FROM outcomes
                    WHERE market_id = :market_id
                    AND clob_token_id IS NOT NULL
                """), {"market_id": market_id}).fetchall()
                
                token_ids = [outcome[1] for outcome in outcomes if outcome[1]]
                
                if token_ids:
                    markets_data.append({
                        "market_id": market_id,
                        "token_ids": token_ids,
                        "existing_1h_bars": existing_1h or 0,
                        "other_timeframe_bars": other_tf or 0,
                        "latest_bar": latest_bar,
                    })
            
            logger.info("markets_selected_for_1h_backfill", count=len(markets_data))
            return markets_data
    
    async def backfill_market_1h(
        self,
        market: Dict,
        start_date: datetime,
        end_date: datetime,
    ) -> Dict:
        """Backfill 1h timeframe data for a market.
        
        Args:
            market: Market dictionary.
            start_date: Start date for backfill.
            end_date: End date for backfill.
            
        Returns:
            Result dictionary.
        """
        market_id = market["market_id"]
        token_ids = market.get("token_ids", [])
        
        result = {
            "market_id": market_id,
            "success": False,
            "bars": 0,
        }
        
        if not token_ids:
            return result
        
        # Try each token ID (outcome)
        total_bars = 0
        
        for token_id in token_ids:
            try:
                # Get database outcome ID
                with self.database.session() as session:
                    from polytrader.data.storage import OutcomeRepository
                    outcome_repo = OutcomeRepository(session)
                    outcome = outcome_repo.get_by_clob_token_id(token_id, market_id)
                    db_outcome_id = outcome.id if outcome else None
                
                if not db_outcome_id:
                    continue
                
                # Try prices-history first
                bars = self.backfill_service.backfill_ohlcv_from_api(
                    market_id=market_id,
                    outcome_id=token_id,  # CLOB token ID for API
                    timeframe=Timeframe.HOUR_1,
                    start_date=start_date,
                    end_date=end_date,
                    rate_limit_delay=self.rate_limit_delay,
                    db_outcome_id=db_outcome_id,  # Database outcome.id
                )
                
                if bars > 0:
                    total_bars += bars
                    continue
                
                # Fallback to trades API
                bars = self.backfill_service.backfill_from_trades(
                    market_id=market_id,
                    outcome_id=token_id,
                    timeframe=Timeframe.HOUR_1,
                    start_date=start_date,
                    end_date=end_date,
                    rate_limit_delay=self.rate_limit_delay,
                )
                
                if bars > 0:
                    total_bars += bars
                    continue
                
            except Exception as e:
                logger.error(
                    "outcome_1h_backfill_failed",
                    market_id=market_id,
                    token_id=token_id,
                    error=str(e),
                )
        
        if total_bars > 0:
            result["success"] = True
            result["bars"] = total_bars
            self.stats["markets_successful"] += 1
            self.stats["bars_collected"] += total_bars
        else:
            # Check if market already has 1h data
            if market.get("existing_1h_bars", 0) > 0:
                self.stats["markets_skipped"] += 1
            else:
                self.stats["markets_failed"] += 1
        
        return result
    
    async def process_batch(
        self,
        markets: List[Dict],
        start_date: datetime,
        end_date: datetime,
    ) -> List[Dict]:
        """Process a batch of markets in parallel.
        
        Args:
            markets: List of market dictionaries.
            start_date: Start date for data range.
            end_date: End date for data range.
            
        Returns:
            List of result dictionaries.
        """
        semaphore = asyncio.Semaphore(self.workers)
        
        async def process_with_semaphore(market: Dict) -> Dict:
            async with semaphore:
                # backfill_market_1h is async, so await it directly (not via to_thread)
                return await self.backfill_market_1h(
                    market,
                    start_date,
                    end_date,
                )
        
        tasks = [process_with_semaphore(m) for m in markets]
        results = await asyncio.gather(*tasks)
        return list(results)
    
    async def run(
        self,
        limit: Optional[int] = None,
        batch_size: int = 100,
        max_runtime_hours: Optional[float] = None,
    ) -> Dict:
        """Run 1h timeframe backfill.
        
        Args:
            limit: Maximum number of markets to process per cycle.
            batch_size: Markets to process per batch.
            max_runtime_hours: Maximum runtime in hours (None = no limit).
            
        Returns:
            Statistics dictionary.
        """
        logger.info("starting_1h_timeframe_backfill", days=self.days, min_bars=self.min_bars, max_runtime_hours=max_runtime_hours)
        
        # Calculate date range
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=self.days)
        
        # Calculate end time if runtime limit specified
        end_time = None
        if max_runtime_hours:
            end_time = self.stats["start_time"] + timedelta(hours=max_runtime_hours)
        
        cycle = 0
        processed_market_ids = set()  # Track processed markets to avoid duplicates
        
        while True:
            cycle += 1
            
            # Check if we've exceeded runtime
            if end_time and datetime.now(timezone.utc) >= end_time:
                logger.info("max_runtime_reached", cycles=cycle, **self.stats)
                break
            
            # Get markets (re-query each cycle to get newly discovered markets)
            markets = self.get_markets_for_1h_backfill(limit=limit)
            
            # Filter out already processed markets
            markets = [m for m in markets if m["market_id"] not in processed_market_ids]
            
            if not markets:
                logger.info("no_new_markets_for_1h_backfill", cycle=cycle, waiting_minutes=5)
                # Wait before re-querying
                await asyncio.sleep(300)  # 5 minutes
                continue
            
            total_markets = len(markets)
            logger.info("cycle_start", cycle=cycle, markets_in_cycle=total_markets, **self.stats)
            
            # Process in batches
            total_batches = (total_markets + batch_size - 1) // batch_size
            
            for batch_num in range(total_batches):
                # Check runtime limit before each batch
                if end_time and datetime.now(timezone.utc) >= end_time:
                    logger.info("max_runtime_reached_during_batch", cycle=cycle, batch=batch_num, **self.stats)
                    break
                
                batch_start = batch_num * batch_size
                batch_end = min(batch_start + batch_size, total_markets)
                batch_markets = markets[batch_start:batch_end]
                
                logger.info(
                    "processing_batch",
                    cycle=cycle,
                    batch_num=batch_num + 1,
                    total_batches=total_batches,
                    batch_size=len(batch_markets),
                    markets_processed=self.stats["markets_processed"],
                )
                
                # Process batch
                results = await self.process_batch(batch_markets, start_date, end_date)
                
                # Update statistics and track processed markets
                for result in results:
                    self.stats["markets_processed"] += 1
                    processed_market_ids.add(result.get("market_id"))
                
                # Log batch progress
                batch_successful = sum(1 for r in results if r.get("success"))
                batch_bars = sum(r.get("bars", 0) for r in results)
                
                logger.info(
                    "batch_completed",
                    cycle=cycle,
                    batch_num=batch_num + 1,
                    successful=batch_successful,
                    failed=len(batch_markets) - batch_successful,
                    bars=batch_bars,
                )
            
            # Log cycle completion
            elapsed = (datetime.now(timezone.utc) - self.stats["start_time"]).total_seconds()
            logger.info(
                "cycle_completed",
                cycle=cycle,
                elapsed_hours=elapsed / 3600,
                **self.stats
            )
            
            # If no runtime limit, continue indefinitely
            if not max_runtime_hours:
                await asyncio.sleep(60)  # Brief pause between cycles
        
        # Final statistics
        elapsed = (datetime.now(timezone.utc) - self.stats["start_time"]).total_seconds()
        self.stats["elapsed_seconds"] = elapsed
        self.stats["cycles"] = cycle
        
        logger.info("1h_timeframe_backfill_completed", **self.stats)
        return self.stats


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Focused backfill for 1h timeframe data"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=90,
        help="Number of days of historical data to collect (default: 90)",
    )
    parser.add_argument(
        "--min-bars",
        type=int,
        default=1,
        help="Minimum bars in other timeframes to include market (default: 1)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Maximum number of markets to process",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=10,
        help="Number of parallel workers (default: 10)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Markets to process per batch (default: 100)",
    )
    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=0.1,
        help="Delay between API calls in seconds (default: 0.1)",
    )
    parser.add_argument(
        "--max-runtime-hours",
        type=float,
        default=12.0,
        help="Maximum runtime in hours (default: 12.0, 0 = no limit)",
    )
    
    args = parser.parse_args()
    
    backfill = OneHourTimeframeBackfill(
        days=args.days,
        workers=args.workers,
        rate_limit_delay=args.rate_limit_delay,
        min_bars=args.min_bars,
    )
    
    try:
        max_runtime = args.max_runtime_hours if args.max_runtime_hours > 0 else None
        stats = await backfill.run(
            limit=args.limit,
            batch_size=args.batch_size,
            max_runtime_hours=max_runtime,
        )
        
        print("\n" + "=" * 60)
        print("1H TIMEFRAME BACKFILL SUMMARY")
        print("=" * 60)
        print(f"Markets Processed: {stats['markets_processed']:,}")
        print(f"Markets Successful: {stats['markets_successful']:,}")
        print(f"Markets Failed: {stats['markets_failed']:,}")
        print(f"Markets Skipped: {stats['markets_skipped']:,}")
        print(f"Bars Collected: {stats['bars_collected']:,}")
        print(f"Elapsed Time: {stats.get('elapsed_seconds', 0):.1f} seconds")
        print("=" * 60 + "\n")
        
    finally:
        backfill.backfill_service.close()


if __name__ == "__main__":
    asyncio.run(main())
