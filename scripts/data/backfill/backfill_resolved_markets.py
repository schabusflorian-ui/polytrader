#!/usr/bin/env python3
"""
Dedicated Historical Backfill for Resolved Markets

This script specifically targets resolved markets to collect historical OHLCV data.
Designed to scale from 10,000 to 50,000+ markets efficiently.

**⚠️ IMPORTANT API LIMITATION**:
The Polymarket CLOB API `/prices-history` endpoint does NOT return historical data
for resolved markets (empirically observed, not officially documented). This script
will process markets but will likely return 0 bars for all resolved markets.

**Why Resolved Markets?**
- Resolved markets provide ground truth for backtesting
- Historical patterns help calibrate strategies (especially Agent 01)
- Complete market lifecycle data improves model accuracy

**Alternative**: Use real-time collection for active markets, which DOES work.

**Scalability Features**:
- Batch processing with configurable batch sizes
- Parallel workers for concurrent API calls
- Progress tracking and resume capability
- Incremental processing (skip markets with existing data)
- Rate limiting to respect API limits
- Error handling with retry logic

Usage:
    # Backfill all resolved markets (90 days history)
    python scripts/backfill_resolved_markets.py --days 90
    
    # Intermediate goal: 10,000 markets
    python scripts/backfill_resolved_markets.py --days 90 --limit 10000 --workers 10
    
    # Long-term goal: 50,000 markets (run in batches)
    python scripts/backfill_resolved_markets.py --days 90 --limit 50000 --workers 20 --batch-size 1000
    
    # Incremental (only markets without data)
    python scripts/backfill_resolved_markets.py --days 90 --incremental
    
    # Resume from checkpoint
    python scripts/backfill_resolved_markets.py --days 90 --resume-from checkpoint.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.types import Timeframe
from polytrader.data.ingestion import BackfillService
from polytrader.data.storage import get_database, MarketRepository
from polytrader.data.storage.models import MarketModel
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)


class ResolvedMarketBackfill:
    """
    Dedicated backfill service for resolved markets.
    
    Designed to handle large-scale backfills (10K-50K markets) efficiently.
    """
    
    def __init__(
        self,
        days: int = 90,
        workers: int = 10,
        batch_size: int = 100,
        incremental: bool = False,
        rate_limit_delay: float = 0.5,
    ):
        """
        Initialize resolved market backfill.
        
        Args:
            days: Number of days of historical data to collect
            workers: Number of parallel workers
            batch_size: Markets to process per batch
            incremental: Only process markets without existing data
            rate_limit_delay: Delay between API calls (seconds)
        """
        self.days = days
        self.workers = workers
        self.batch_size = batch_size
        self.incremental = incremental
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
        
        # Early warning detection
        self.zero_bar_count = 0  # Track consecutive markets with 0 bars
        self.early_warning_threshold = 50  # Warn after 50 consecutive 0-bar markets
        
        # Checkpoint tracking
        self.checkpoint_file = Path("logs/resolved_backfill_checkpoint.json")
        self.processed_market_ids: Set[str] = set()
    
    def load_checkpoint(self) -> None:
        """Load checkpoint to resume from previous run."""
        if self.checkpoint_file.exists():
            try:
                with open(self.checkpoint_file, "r") as f:
                    checkpoint = json.load(f)
                    self.processed_market_ids = set(checkpoint.get("processed_market_ids", []))
                    self.stats.update(checkpoint.get("stats", {}))
                    logger.info(
                        "checkpoint_loaded",
                        processed_count=len(self.processed_market_ids),
                        stats=self.stats,
                    )
            except Exception as e:
                logger.warning("checkpoint_load_failed", error=str(e))
    
    def save_checkpoint(self) -> None:
        """Save checkpoint for resume capability."""
        try:
            self.checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
            # Convert datetime objects to ISO strings for JSON serialization
            stats_copy = self.stats.copy()
            if "start_time" in stats_copy and isinstance(stats_copy["start_time"], datetime):
                stats_copy["start_time"] = stats_copy["start_time"].isoformat()
            checkpoint = {
                "processed_market_ids": list(self.processed_market_ids),
                "stats": stats_copy,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            with open(self.checkpoint_file, "w") as f:
                json.dump(checkpoint, f, indent=2)
        except Exception as e:
            logger.warning("checkpoint_save_failed", error=str(e))
    
    def get_resolved_markets(
        self,
        limit: Optional[int] = None,
        offset: int = 0,
        prioritize_with_data: bool = True,
    ) -> List[str]:
        """
        Get resolved markets from database, prioritizing those likely to have historical data.
        
        Prioritization strategy:
        1. Recent resolutions (last 90 days) - more likely to have data
        2. High volume markets (>1000) - more likely to have trading history
        3. Markets with resolution_date set - indicates active market lifecycle
        
        Args:
            limit: Maximum number of markets to return
            offset: Offset for pagination
            prioritize_with_data: If True, prioritize markets likely to have data
            
        Returns:
            List of market IDs (strings)
        """
        with self.database.session() as session:
            from sqlalchemy import select, desc, nullslast, and_, func
            
            if prioritize_with_data:
                # Prioritize markets more likely to have historical data using raw SQL
                # This is more reliable than complex SQLAlchemy case statements
                query = text("""
                    SELECT m.id
                    FROM markets m
                    WHERE m.status = 'resolved'
                    ORDER BY 
                        CASE 
                            WHEN m.resolution_date >= NOW() - INTERVAL '90 days' THEN 1
                            ELSE 2
                        END,
                        CASE 
                            WHEN m.volume_total > 1000 THEN 1
                            ELSE 2
                        END,
                        m.resolution_date DESC NULLS LAST,
                        m.volume_total DESC,
                        m.id
                    LIMIT :limit
                    OFFSET :offset
                """)
                result = session.execute(query, {"limit": limit or 100000, "offset": offset})
                market_ids = [str(row[0]) for row in result]
            else:
                # Simple ordering (for testing or when prioritization not needed)
                query = (
                    select(MarketModel.id)
                    .where(MarketModel.status == 'resolved')
                    .order_by(
                        nullslast(desc(MarketModel.resolution_date)),
                        desc(MarketModel.volume_total),
                        MarketModel.id
                    )
                    .limit(limit or 100000)
                    .offset(offset)
                )
                result = session.execute(query)
                market_ids = [str(row[0]) for row in result]
            
            logger.info(
                "resolved_markets_fetched",
                count=len(market_ids),
                limit=limit,
                offset=offset,
                prioritized=prioritize_with_data,
            )
            
            return market_ids
    
    def has_existing_data(self, market_id: str) -> bool:
        """
        Check if market already has OHLCV data.
        
        Args:
            market_id: Market ID to check
            
        Returns:
            True if market has existing data
        """
        with self.database.session() as session:
            query = text("""
                SELECT COUNT(*) > 0
                FROM ohlcv_bars
                WHERE market_id = :market_id
                LIMIT 1
            """)
            result = session.execute(query, {"market_id": market_id}).scalar()
            return bool(result)
    
    def process_market(
        self,
        market_id: str,
        start_date: datetime,
        end_date: datetime,
    ) -> Dict:
        """
        Process a single resolved market.
        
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
        
        # Skip if already processed (checkpoint)
        if market_id in self.processed_market_ids:
            result["skipped"] = True
            result["success"] = True
            self.stats["markets_skipped"] += 1
            return result
        
        # Skip if incremental and already has data
        if self.incremental and self.has_existing_data(market_id):
            result["skipped"] = True
            result["success"] = True
            self.stats["markets_skipped"] += 1
            logger.debug("market_skipped_has_data", market_id=market_id)
            return result
        
        try:
            # Get market question for logging (optional)
            question = "N/A"
            try:
                with self.database.session() as session:
                    market_repo = MarketRepository(session)
                    market = market_repo.get(market_id)
                    if market and market.question:
                        question = market.question[:60]
            except Exception:
                pass  # Question is optional for logging
            
            logger.info(
                "backfilling_resolved_market",
                market_id=market_id,
                question=question,
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
            )
            
            # Backfill OHLCV data for all outcomes
            ohlcv_results = self.backfill_service.backfill_market_all_outcomes(
                market_id=market_id,
                timeframe=Timeframe.HOUR_1,  # 1-hour bars for historical data
                start_date=start_date,
                end_date=end_date,
                rate_limit_delay=self.rate_limit_delay,
            )
            
            total_bars = sum(ohlcv_results.values())
            result["bars"] = total_bars
            result["success"] = True
            
            self.stats["bars_backfilled"] += total_bars
            self.stats["markets_successful"] += 1
            
            # Early warning detection for API limitation
            if total_bars == 0:
                self.zero_bar_count += 1
                if self.zero_bar_count >= self.early_warning_threshold:
                    logger.warning(
                        "api_limitation_detected",
                        message="API appears to not return data for resolved markets",
                        consecutive_zero_bars=self.zero_bar_count,
                        recommendation="Consider stopping backfill - API limitation detected",
                        docs="See OFFICIAL_API_DOCUMENTATION_VERIFICATION.md",
                    )
            else:
                self.zero_bar_count = 0  # Reset counter if we get data
            
            logger.info(
                "resolved_market_backfilled",
                market_id=market_id,
                bars=total_bars,
                outcomes=len(ohlcv_results),
                consecutive_zero_bars=self.zero_bar_count if total_bars == 0 else 0,
            )
            
        except Exception as e:
            result["error"] = str(e)
            result["success"] = False
            self.stats["markets_failed"] += 1
            self.stats["errors"].append({
                "market_id": str(market_id),  # Ensure it's a string for JSON serialization
                "error": str(e),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
            
            logger.error(
                "resolved_market_backfill_failed",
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
        # Create semaphore to limit concurrent workers
        semaphore = asyncio.Semaphore(self.workers)
        
        async def process_with_semaphore(market_id: str) -> Dict:
            async with semaphore:
                # Run in thread pool (process_market is synchronous)
                return await asyncio.to_thread(
                    self.process_market,
                    market_id,
                    start_date,
                    end_date,
                )
        
        # Process all markets in batch
        tasks = [process_with_semaphore(mid) for mid in market_ids]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Handle exceptions
        processed_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                market_id = market_ids[i] if i < len(market_ids) else "unknown"
                logger.error(
                    "batch_processing_exception",
                    market_id=market_id,
                    error=str(result),
                )
                processed_results.append({
                    "market_id": market_id,
                    "success": False,
                    "error": str(result),
                })
            else:
                processed_results.append(result)
        
        return processed_results
    
    async def run(
        self,
        limit: Optional[int] = None,
        resume_from: Optional[str] = None,
    ) -> Dict:
        """
        Run the backfill process.
        
        Args:
            limit: Maximum number of markets to process
            resume_from: Path to checkpoint file to resume from
            
        Returns:
            Final statistics
        """
        # Load checkpoint if resuming
        if resume_from:
            self.checkpoint_file = Path(resume_from)
            self.load_checkpoint()
        elif self.checkpoint_file.exists():
            # Auto-resume from default checkpoint
            self.load_checkpoint()
        
        # Calculate date range
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=self.days)
        
        logger.info(
            "resolved_backfill_started",
            days=self.days,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            limit=limit,
            workers=self.workers,
            batch_size=self.batch_size,
            incremental=self.incremental,
            processed_already=len(self.processed_market_ids),
        )
        
        # Warning about known API limitation
        logger.warning(
            "api_limitation_warning",
            message="Polymarket API may not return data for resolved markets",
            note="This is an empirically observed limitation, not officially documented",
            recommendation="Monitor for 0 bars - if consistent, API limitation confirmed",
            docs="See OFFICIAL_API_DOCUMENTATION_VERIFICATION.md and BACKFILL_ANALYSIS.md",
        )
        
        # Get resolved markets (returns list of market IDs)
        resolved_market_ids = self.get_resolved_markets(limit=limit)
        self.stats["markets_total"] = len(resolved_market_ids)
        
        # Filter out already processed markets
        if self.processed_market_ids:
            resolved_market_ids = [
                mid for mid in resolved_market_ids
                if mid not in self.processed_market_ids
            ]
            logger.info(
                "markets_filtered_by_checkpoint",
                remaining=len(resolved_market_ids),
                skipped=len(self.processed_market_ids),
            )
        
        if not resolved_market_ids:
            logger.info("no_markets_to_process")
            return self.stats
        
        # Process in batches
        total_batches = (len(resolved_market_ids) + self.batch_size - 1) // self.batch_size
        
        for batch_num in range(total_batches):
            batch_start = batch_num * self.batch_size
            batch_end = min(batch_start + self.batch_size, len(resolved_market_ids))
            batch_market_ids = resolved_market_ids[batch_start:batch_end]
            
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
                if result.get("success"):
                    # Ensure market_id is a string for checkpoint serialization
                    market_id_str = str(result["market_id"])
                    self.processed_market_ids.add(market_id_str)
                
                # Save checkpoint every 100 markets
                if self.stats["markets_processed"] % 100 == 0:
                    self.save_checkpoint()
            
            # Log batch progress
            batch_successful = sum(1 for r in results if r.get("success"))
            batch_bars = sum(r.get("bars", 0) for r in results)
            
            logger.info(
                "batch_completed",
                batch_num=batch_num + 1,
                successful=batch_successful,
                failed=len(batch_market_ids) - batch_successful,
                bars=batch_bars,
                total_bars=self.stats["bars_backfilled"],
            )
            
            # Save checkpoint after each batch
            self.save_checkpoint()
            
            # Rate limiting between batches
            if batch_num < total_batches - 1:
                await asyncio.sleep(1.0)
        
        # Final checkpoint save
        self.save_checkpoint()
        
        # Calculate final statistics
        start_time = self.stats["start_time"]
        if isinstance(start_time, str):
            start_time = datetime.fromisoformat(start_time)
        elapsed = datetime.now(timezone.utc) - start_time
        self.stats["elapsed_seconds"] = elapsed.total_seconds()
        self.stats["markets_per_second"] = (
            self.stats["markets_processed"] / elapsed.total_seconds()
            if elapsed.total_seconds() > 0
            else 0
        )
        
        logger.info(
            "resolved_backfill_completed",
            **self.stats,
        )
        
        return self.stats
    
    def close(self) -> None:
        """Close resources."""
        self.backfill_service.close()


def print_summary(stats: Dict) -> None:
    """Print summary statistics."""
    print("\n" + "=" * 70)
    print("RESOLVED MARKETS BACKFILL SUMMARY")
    print("=" * 70)
    print(f"Total Markets:        {stats['markets_total']:,}")
    print(f"Processed:           {stats['markets_processed']:,}")
    print(f"Successful:          {stats['markets_successful']:,}")
    print(f"Failed:              {stats['markets_failed']:,}")
    print(f"Skipped:             {stats['markets_skipped']:,}")
    print(f"Bars Backfilled:     {stats['bars_backfilled']:,}")
    print(f"Elapsed Time:        {stats.get('elapsed_seconds', 0):.1f} seconds")
    print(f"Processing Rate:     {stats.get('markets_per_second', 0):.2f} markets/sec")
    print("=" * 70)
    
    if stats["errors"]:
        print(f"\nErrors: {len(stats['errors'])}")
        for error in stats["errors"][:10]:  # Show first 10 errors
            print(f"  - {error['market_id']}: {error['error']}")
        if len(stats["errors"]) > 10:
            print(f"  ... and {len(stats['errors']) - 10} more errors")
    print()


async def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Backfill historical data for resolved markets",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    
    parser.add_argument(
        "--days",
        type=int,
        default=90,
        help="Number of days of historical data to collect (default: 90). Can go back years if needed.",
    )
    
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of markets to process (default: all resolved markets)",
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
        help="Only process markets without existing data",
    )
    
    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=0.5,
        help="Delay between API calls in seconds (default: 0.5)",
    )
    
    parser.add_argument(
        "--resume-from",
        type=str,
        default=None,
        help="Path to checkpoint file to resume from",
    )
    
    parser.add_argument(
        "--no-checkpoint",
        action="store_true",
        help="Don't use checkpoint (start fresh)",
    )
    
    args = parser.parse_args()
    
    # Create backfill instance
    backfill = ResolvedMarketBackfill(
        days=args.days,
        workers=args.workers,
        batch_size=args.batch_size,
        incremental=args.incremental,
        rate_limit_delay=args.rate_limit_delay,
    )
    
    if args.no_checkpoint:
        backfill.checkpoint_file = None
    
    try:
        # Run backfill
        stats = await backfill.run(
            limit=args.limit,
            resume_from=args.resume_from,
        )
        
        # Print summary
        print_summary(stats)
        
        # Exit code based on results
        if stats["markets_failed"] > 0:
            return 1  # Some failures
        elif stats["markets_successful"] == 0:
            return 2  # No successful backfills
        else:
            return 0  # Success
        
    except KeyboardInterrupt:
        logger.info("backfill_interrupted_by_user")
        backfill.save_checkpoint()
        print("\n⚠️  Backfill interrupted. Checkpoint saved. Use --resume-from to continue.")
        return 130
    except Exception as e:
        logger.error("backfill_failed", error=str(e), exc_info=True)
        backfill.save_checkpoint()
        return 1
    finally:
        backfill.close()


if __name__ == "__main__":
    try:
        exit_code = asyncio.run(main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nStopped by user")
        sys.exit(130)
