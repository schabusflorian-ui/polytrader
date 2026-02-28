#!/usr/bin/env python3
"""
Backfill Historical Data for Markets with Trading Activity

This script targets markets that have trading activity (have real-time OHLCV data),
which have a 100% API success rate for historical backfill.

Based on testing:
- Markets with trading activity: 100% API success rate
- Random markets: 0% success rate
- Strategy: Focus on markets we know have trading activity

Usage:
    # Backfill all markets with trading activity (90 days)
    python scripts/backfill_markets_with_trading_activity.py --days 90
    
    # Backfill with limit
    python scripts/backfill_markets_with_trading_activity.py --days 90 --limit 10000
    
    # Incremental (only markets missing data)
    python scripts/backfill_markets_with_trading_activity.py --days 90 --incremental
    
    # High priority only (markets with >50 bars)
    python scripts/backfill_markets_with_trading_activity.py --days 90 --min-bars 50
"""

from __future__ import annotations

import argparse
import asyncio
import json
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
from polytrader.data.storage import get_database
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)


class TradingActivityBackfill:
    """
    Backfill service for markets with known trading activity.
    
    Targets markets that have real-time OHLCV data, which have 100% API success rate.
    """
    
    def __init__(
        self,
        days: int = 90,
        workers: int = 10,
        batch_size: int = 100,
        incremental: bool = False,
        min_bars: int = 1,
        rate_limit_delay: float = 0.1,
    ):
        """
        Initialize backfill service.
        
        Args:
            days: Number of days of historical data to collect
            workers: Number of parallel workers
            batch_size: Markets to process per batch
            incremental: Only process markets without existing historical data
            min_bars: Minimum bars from real-time collection to include
            rate_limit_delay: Delay between API calls (seconds)
        """
        self.days = days
        self.workers = workers
        self.batch_size = batch_size
        self.incremental = incremental
        self.min_bars = min_bars
        self.rate_limit_delay = rate_limit_delay
        
        self.database = get_database()
        self.backfill_service = BackfillService()
        
        # Statistics
        self.stats = {
            "markets_total": 0,
            "markets_processed": 0,
            "markets_successful": 0,
            "markets_failed": 0,
            "markets_skipped": 0,
            "bars_backfilled": 0,
            "start_time": datetime.now(timezone.utc),
            "errors": [],
        }
    
    def get_markets_with_trading_activity(
        self,
        limit: Optional[int] = None,
        min_bars: int = 1,
    ) -> List[str]:
        """
        Get markets that have trading activity (have real-time OHLCV data).
        
        Args:
            limit: Maximum number of markets to return
            min_bars: Minimum number of bars to consider as "trading activity"
            
        Returns:
            List of market IDs
        """
        with self.database.session() as session:
            # Set longer timeout for this query (5 minutes)
            session.execute(text("SET statement_timeout = '300000'"))  # 5 minutes in milliseconds
            
            # Optimized query: Use sample-based approach to avoid full table scan
            # First get a sample of markets with bars, then filter
            query = text("""
                WITH market_samples AS (
                    SELECT DISTINCT m.id
                    FROM markets m
                    INNER JOIN ohlcv_bars b ON m.id = b.market_id
                    WHERE m.status = 'open'
                    LIMIT 5000  -- Sample first 5k markets to avoid timeout
                )
                SELECT ms.id, COUNT(b.id) as bar_count
                FROM market_samples ms
                INNER JOIN ohlcv_bars b ON ms.id = b.market_id
                GROUP BY ms.id
                HAVING COUNT(b.id) >= :min_bars
                ORDER BY COUNT(b.id) DESC
                LIMIT :limit
            """)
            
            # Use reasonable limit to avoid timeouts
            effective_limit = min(limit or 5000, 5000)  # Cap at 5k to prevent timeouts
            
            result = session.execute(
                query,
                {"min_bars": min_bars, "limit": effective_limit}
            )
            market_ids = [str(row[0]) for row in result]
            
            # Reset timeout to default
            session.execute(text("SET statement_timeout = DEFAULT"))
            
            logger.info(
                "markets_with_trading_activity_found",
                count=len(market_ids),
                min_bars=min_bars,
                limit=limit,
            )
            
            return market_ids
    
    def has_existing_historical_data(self, market_id: str, days: int) -> bool:
        """
        Check if market already has historical data for the requested period.
        
        Args:
            market_id: Market ID to check
            days: Number of days to check
            
        Returns:
            True if market has data for the period
        """
        if not self.incremental:
            return False
        
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
        
        with self.database.session() as session:
            query = text("""
                SELECT COUNT(*) > 0
                FROM ohlcv_bars
                WHERE market_id = :market_id
                AND timestamp >= :cutoff_date
                LIMIT 1
            """)
            result = session.execute(
                query,
                {"market_id": market_id, "cutoff_date": cutoff_date}
            ).scalar()
            return bool(result)
    
    def process_market(
        self,
        market_id: str,
        start_date: datetime,
        end_date: datetime,
    ) -> Dict:
        """
        Process a single market.
        
        Args:
            market_id: Market ID string
            start_date: Backfill start date
            end_date: Backfill end date
            
        Returns:
            dict with processing results
        """
        result = {
            "market_id": market_id,
            "bars": 0,
            "success": False,
            "error": None,
            "skipped": False,
        }
        
        # Skip if incremental and already has data
        if self.incremental and self.has_existing_historical_data(market_id, self.days):
            result["skipped"] = True
            result["success"] = True
            self.stats["markets_skipped"] += 1
            logger.debug("market_skipped_has_data", market_id=market_id)
            return result
        
        try:
            # Get market question for logging
            question = "N/A"
            try:
                with self.database.session() as session:
                    from polytrader.data.storage import MarketRepository
                    market_repo = MarketRepository(session)
                    market = market_repo.get(market_id)
                    if market and market.question:
                        question = market.question[:60]
            except Exception:
                pass
            
            logger.info(
                "backfilling_market_with_activity",
                market_id=market_id,
                question=question,
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
            )
            
            # Backfill OHLCV data for all outcomes
            ohlcv_results = self.backfill_service.backfill_market_all_outcomes(
                market_id=market_id,
                timeframe=Timeframe.HOUR_1,  # 1-hour bars
                start_date=start_date,
                end_date=end_date,
                rate_limit_delay=self.rate_limit_delay,
            )
            
            total_bars = sum(ohlcv_results.values())
            result["bars"] = total_bars
            result["success"] = True
            
            self.stats["bars_backfilled"] += total_bars
            self.stats["markets_successful"] += 1
            
            logger.info(
                "market_backfilled",
                market_id=market_id,
                bars=total_bars,
                outcomes=len(ohlcv_results),
            )
            
        except Exception as e:
            result["error"] = str(e)
            result["success"] = False
            self.stats["markets_failed"] += 1
            self.stats["errors"].append({
                "market_id": str(market_id),
                "error": str(e),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
            
            logger.error(
                "market_backfill_failed",
                market_id=market_id,
                error=str(e),
                exc_info=True,
            )
        
        return result
    
    async def process_batch(
        self,
        market_ids: List[str],
        start_date: datetime,
        end_date: datetime,
    ) -> List[Dict]:
        """
        Process a batch of markets in parallel.
        
        Args:
            market_ids: List of market IDs to process
            start_date: Backfill start date
            end_date: Backfill end date
            
        Returns:
            List of processing results
        """
        semaphore = asyncio.Semaphore(self.workers)
        
        async def process_with_semaphore(market_id: str) -> Dict:
            async with semaphore:
                return await asyncio.to_thread(
                    self.process_market,
                    market_id,
                    start_date,
                    end_date,
                )
        
        tasks = [process_with_semaphore(mid) for mid in market_ids]
        results = await asyncio.gather(*tasks)
        return list(results)
    
    async def run(
        self,
        limit: Optional[int] = None,
    ) -> Dict:
        """
        Run the backfill process.
        
        Args:
            limit: Maximum number of markets to process
            
        Returns:
            Final statistics
        """
        # Calculate date range
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=self.days)
        
        logger.info(
            "trading_activity_backfill_started",
            days=self.days,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            limit=limit,
            workers=self.workers,
            batch_size=self.batch_size,
            incremental=self.incremental,
            min_bars=self.min_bars,
        )
        
        # Get markets with trading activity
        market_ids = self.get_markets_with_trading_activity(
            limit=limit,
            min_bars=self.min_bars,
        )
        self.stats["markets_total"] = len(market_ids)
        
        if not market_ids:
            logger.info("no_markets_to_process")
            return self.stats
        
        # Process in batches
        total_batches = (len(market_ids) + self.batch_size - 1) // self.batch_size
        
        for batch_num in range(total_batches):
            batch_start = batch_num * self.batch_size
            batch_end = min(batch_start + self.batch_size, len(market_ids))
            batch_market_ids = market_ids[batch_start:batch_end]
            
            logger.info(
                "processing_batch",
                batch_num=batch_num + 1,
                total_batches=total_batches,
                batch_size=len(batch_market_ids),
                markets_processed=self.stats["markets_processed"],
                markets_total=self.stats["markets_total"],
            )
            
            # Process batch
            results = await self.process_batch(batch_market_ids, start_date, end_date)
            
            # Update statistics
            for result in results:
                self.stats["markets_processed"] += 1
            
            # Log batch progress
            batch_successful = sum(1 for r in results if r.get("success"))
            batch_bars = sum(r.get("bars", 0) for r in results)
            
            logger.info(
                "batch_completed",
                batch_num=batch_num + 1,
                successful=batch_successful,
                failed=len(batch_market_ids) - batch_successful,
                bars=batch_bars,
            )
        
        # Final statistics
        elapsed = (datetime.now(timezone.utc) - self.stats["start_time"]).total_seconds()
        self.stats["elapsed_seconds"] = elapsed
        
        logger.info(
            "trading_activity_backfill_completed",
            **self.stats,
        )
        
        return self.stats


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Backfill historical data for markets with trading activity"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=90,
        help="Number of days of historical data to collect (default: 90)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of markets to process (default: all)",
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
        "--incremental",
        action="store_true",
        help="Only process markets without existing historical data",
    )
    parser.add_argument(
        "--min-bars",
        type=int,
        default=1,
        help="Minimum bars from real-time collection to include (default: 1)",
    )
    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=0.1,
        help="Delay between API calls in seconds (default: 0.1)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="logs/trading_activity_backfill_results.json",
        help="Output file for results JSON (default: logs/trading_activity_backfill_results.json)",
    )
    
    args = parser.parse_args()
    
    # Create backfill service
    backfill = TradingActivityBackfill(
        days=args.days,
        workers=args.workers,
        batch_size=args.batch_size,
        incremental=args.incremental,
        min_bars=args.min_bars,
        rate_limit_delay=args.rate_limit_delay,
    )
    
    # Run backfill
    try:
        stats = await backfill.run(limit=args.limit)
        
        # Save results
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(stats, indent=2, default=str))
        
        # Print summary
        print("\n" + "=" * 60)
        print("BACKFILL SUMMARY")
        print("=" * 60)
        print(f"Markets Total: {stats['markets_total']:,}")
        print(f"Markets Processed: {stats['markets_processed']:,}")
        print(f"Markets Successful: {stats['markets_successful']:,}")
        print(f"Markets Failed: {stats['markets_failed']:,}")
        print(f"Markets Skipped: {stats['markets_skipped']:,}")
        print(f"Bars Backfilled: {stats['bars_backfilled']:,}")
        print(f"Elapsed Time: {stats.get('elapsed_seconds', 0):.1f} seconds")
        print(f"\nResults saved to: {output_path}")
        print("=" * 60 + "\n")
        
    finally:
        backfill.backfill_service.close()


if __name__ == "__main__":
    asyncio.run(main())
