#!/usr/bin/env python3
"""
Multi-Source Historical Data Collection

Collects OHLCV data using multiple sources with fallback strategy:
1. Try /prices-history first (fastest, if available)
2. Fallback to Trades API (build OHLCV from trades)
3. Use CLOB trades endpoint (if available)

Usage:
    # Collect for all markets in database
    python scripts/collect_historical_data_multi_source.py --all --days 90
    
    # Collect for specific markets
    python scripts/collect_historical_data_multi_source.py --market-ids market1 market2 --days 90
    
    # Collect with prioritization
    python scripts/collect_historical_data_multi_source.py --prioritize --days 90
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


class MultiSourceDataCollector:
    """Collect OHLCV data using multiple sources with fallback."""
    
    def __init__(
        self,
        days: int = 90,
        workers: int = 10,
        rate_limit_delay: float = 0.1,
    ):
        """Initialize multi-source collector.
        
        Args:
            days: Number of days of historical data to collect.
            workers: Number of parallel workers.
            rate_limit_delay: Delay between API calls (seconds).
        """
        self.days = days
        self.workers = workers
        self.rate_limit_delay = rate_limit_delay
        
        self.database = get_database()
        self.backfill_service = BackfillService()
        
        self.stats = {
            "markets_processed": 0,
            "markets_successful": 0,
            "markets_failed": 0,
            "prices_history_success": 0,
            "trades_api_success": 0,
            "clob_trades_success": 0,
            "no_data_available": 0,
            "bars_collected": 0,
            "start_time": datetime.now(timezone.utc),
        }
    
    def collect_for_market(
        self,
        market_id: str,
        token_ids: List[str],
        start_date: datetime,
        end_date: datetime,
    ) -> Dict:
        """Collect data for a market using multi-source fallback.
        
        Args:
            market_id: Market ID.
            token_ids: List of CLOB token IDs for outcomes.
            start_date: Start date for data range.
            end_date: End date for data range.
            
        Returns:
            Result dictionary with collection details.
        """
        result = {
            "market_id": market_id,
            "success": False,
            "source": None,
            "bars": 0,
            "error": None,
        }
        
        if not token_ids:
            result["error"] = "no_token_ids"
            return result
        
        # Try each token ID (outcome)
        total_bars = 0
        successful_outcomes = 0
        
        for token_id in token_ids:
            try:
                # Priority 1: Try /prices-history first
                bars = self.backfill_service.backfill_ohlcv_from_api(
                    market_id=market_id,
                    outcome_id=token_id,
                    timeframe=Timeframe.HOUR_1,
                    start_date=start_date,
                    end_date=end_date,
                    rate_limit_delay=self.rate_limit_delay,
                )
                
                if bars > 0:
                    total_bars += bars
                    successful_outcomes += 1
                    result["source"] = "prices_history"
                    self.stats["prices_history_success"] += 1
                    continue
                
                # Priority 2: Fallback to Trades API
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
                    successful_outcomes += 1
                    if result["source"] != "prices_history":
                        result["source"] = "trades_api"
                    self.stats["trades_api_success"] += 1
                    continue
                
                # Priority 3: Try CLOB trades endpoint (if available)
                try:
                    trades = self.backfill_service.clob_client.get_market_trades(
                        condition_id=market_id,
                        token_id=token_id,
                        limit=1000,
                        offset=0,
                        status="CONFIRMED",
                    )
                    
                    if trades and len(trades) > 0:
                        # Build OHLCV from CLOB trades
                        # Convert trades to format expected by OHLCVBuilder
                        trade_data = []
                        for trade in trades:
                            match_time = trade.get("match_time") or trade.get("matchTime")
                            price = trade.get("price")
                            size = trade.get("size")
                            
                            if match_time and price:
                                trade_data.append({
                                    "timestamp": match_time,
                                    "price": price,
                                    "size": size or 0,
                                })
                        
                        if trade_data:
                            bars = self.backfill_service.ohlcv_builder.build_from_trades(
                                trades=trade_data,
                                market_id=market_id,
                                outcome_id=token_id,
                                timeframe=Timeframe.HOUR_1,
                                start_date=start_date,
                                end_date=end_date,
                            )
                            
                            if bars:
                                # Save to database
                                with self.backfill_service.database.session() as session:
                                    from polytrader.data.storage import OHLCVBarRepository
                                    bar_repo = OHLCVBarRepository(session)
                                    bar_repo.bulk_create(bars)
                                    session.commit()
                                
                                total_bars += len(bars)
                                successful_outcomes += 1
                                if result["source"] not in ["prices_history", "trades_api"]:
                                    result["source"] = "clob_trades"
                                self.stats["clob_trades_success"] += 1
                                continue
                
                except Exception as e:
                    # CLOB trades may require auth or not be available
                    logger.debug("clob_trades_unavailable", market_id=market_id, error=str(e))
                
            except Exception as e:
                logger.error(
                    "outcome_collection_failed",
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
            result["error"] = "no_data_available"
            self.stats["no_data_available"] += 1
        
        return result
    
    def get_markets_to_collect(
        self,
        market_ids: Optional[List[str]] = None,
        prioritize: bool = False,
        limit: Optional[int] = None,
    ) -> List[Dict]:
        """Get markets to collect data for.
        
        Args:
            market_ids: Specific market IDs to collect (if provided).
            prioritize: Whether to prioritize markets with trading activity.
            limit: Maximum number of markets to collect.
            
        Returns:
            List of market dictionaries with identifiers.
        """
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            
            if market_ids:
                # Specific markets
                markets_data = []
                for market_id in market_ids:
                    market = market_repo.get(market_id)
                    if market:
                        outcomes = outcome_repo.get_by_market(market_id)
                        token_ids = [
                            o.clob_token_id for o in outcomes
                            if o.clob_token_id
                        ]
                        markets_data.append({
                            "market_id": market_id,
                            "token_ids": token_ids,
                        })
                return markets_data
            
            # Get all markets or prioritized subset
            if prioritize:
                # Prioritize markets WITHOUT OHLCV data (need data collection)
                query = text("""
                    SELECT m.id
                    FROM markets m
                    LEFT JOIN ohlcv_bars b ON m.id = b.market_id
                    WHERE m.status = 'open'
                    AND b.id IS NULL  -- No OHLCV data yet
                    AND EXISTS (
                        SELECT 1 FROM outcomes o 
                        WHERE o.market_id = m.id 
                        AND o.clob_token_id IS NOT NULL
                    )
                    LIMIT :limit
                """)
                market_ids_list = session.execute(
                    query,
                    {"limit": limit or 100000}
                ).fetchall()
                market_ids_list = [row[0] for row in market_ids_list]
            else:
                # All markets WITHOUT OHLCV data
                query = text("""
                    SELECT DISTINCT m.id
                    FROM markets m
                    LEFT JOIN ohlcv_bars b ON m.id = b.market_id
                    WHERE b.id IS NULL  -- No OHLCV data yet
                    AND EXISTS (
                        SELECT 1 FROM outcomes o 
                        WHERE o.market_id = m.id 
                        AND o.clob_token_id IS NOT NULL
                    )
                    LIMIT :limit
                """)
                market_ids_list = session.execute(
                    query,
                    {"limit": limit or 100000}
                ).fetchall()
                market_ids_list = [row[0] for row in market_ids_list]
            
            # Get outcomes for each market
            markets_data = []
            for market_id in market_ids_list:
                outcomes = outcome_repo.get_by_market(market_id)
                token_ids = [
                    o.clob_token_id for o in outcomes
                    if o.clob_token_id
                ]
                if token_ids:  # Only include markets with token IDs
                    markets_data.append({
                        "market_id": market_id,
                        "token_ids": token_ids,
                    })
            
            return markets_data
    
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
                return await asyncio.to_thread(
                    self.collect_for_market,
                    market["market_id"],
                    market["token_ids"],
                    start_date,
                    end_date,
                )
        
        tasks = [process_with_semaphore(m) for m in markets]
        results = await asyncio.gather(*tasks)
        return list(results)
    
    async def run(
        self,
        market_ids: Optional[List[str]] = None,
        prioritize: bool = False,
        limit: Optional[int] = None,
        batch_size: int = 100,
        max_runtime_hours: Optional[float] = None,
    ) -> Dict:
        """Run multi-source data collection.
        
        Args:
            market_ids: Specific market IDs to collect (if provided).
            prioritize: Whether to prioritize markets with trading activity.
            limit: Maximum number of markets to collect per cycle.
            batch_size: Markets to process per batch.
            max_runtime_hours: Maximum runtime in hours (None = no limit).
            
        Returns:
            Final statistics dictionary.
        """
        # Calculate date range
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=self.days)
        
        # Calculate end time if runtime limit specified
        end_time = None
        if max_runtime_hours:
            end_time = self.stats["start_time"] + timedelta(hours=max_runtime_hours)
        
        logger.info(
            "multi_source_collection_started",
            days=self.days,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            prioritize=prioritize,
            limit=limit,
            workers=self.workers,
            max_runtime_hours=max_runtime_hours,
        )
        
        cycle = 0
        processed_market_ids = set()  # Track processed markets
        
        while True:
            cycle += 1
            
            # Check if we've exceeded runtime
            if end_time and datetime.now(timezone.utc) >= end_time:
                logger.info("max_runtime_reached", cycles=cycle, **self.stats)
                break
            
            # Get markets to collect (re-query each cycle)
            markets = self.get_markets_to_collect(
                market_ids=market_ids,
                prioritize=prioritize,
                limit=limit,
            )
            
            # Filter out already processed markets (unless specific market_ids provided)
            if not market_ids:
                markets = [m for m in markets if m["market_id"] not in processed_market_ids]
            
            total_markets = len(markets)
            logger.info("cycle_start", cycle=cycle, markets_in_cycle=total_markets, **self.stats)
            
            if not markets:
                logger.info("no_new_markets_to_collect", cycle=cycle, waiting_minutes=5)
                # Wait before re-querying
                await asyncio.sleep(300)  # 5 minutes
                continue
            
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
                    if result.get("success"):
                        self.stats["markets_successful"] += 1
                    else:
                        self.stats["markets_failed"] += 1
                    if result.get("market_id"):
                        processed_market_ids.add(result["market_id"])
                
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
        
        logger.info(
            "multi_source_collection_completed",
            **self.stats,
        )
        
        return self.stats


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Collect historical data using multiple sources with fallback"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=90,
        help="Number of days of historical data to collect (default: 90)",
    )
    parser.add_argument(
        "--market-ids",
        type=str,
        nargs="+",
        help="Specific market IDs to collect (optional)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Collect for all markets in database",
    )
    parser.add_argument(
        "--prioritize",
        action="store_true",
        help="Prioritize markets with trading activity",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Maximum number of markets to collect",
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
    
    collector = MultiSourceDataCollector(
        days=args.days,
        workers=args.workers,
        rate_limit_delay=args.rate_limit_delay,
    )
    
    try:
        max_runtime = args.max_runtime_hours if args.max_runtime_hours > 0 else None
        stats = await collector.run(
            market_ids=args.market_ids if args.market_ids else None,
            prioritize=args.prioritize or args.all,
            limit=args.limit,
            batch_size=args.batch_size,
            max_runtime_hours=max_runtime,
        )
        
        print("\n" + "=" * 60)
        print("MULTI-SOURCE DATA COLLECTION SUMMARY")
        print("=" * 60)
        print(f"Markets Processed: {stats['markets_processed']:,}")
        print(f"Markets Successful: {stats['markets_successful']:,}")
        print(f"Markets Failed: {stats['markets_failed']:,}")
        print(f"No Data Available: {stats['no_data_available']:,}")
        print()
        print("Success by Source:")
        print(f"  /prices-history: {stats['prices_history_success']:,}")
        print(f"  Trades API: {stats['trades_api_success']:,}")
        print(f"  CLOB Trades: {stats['clob_trades_success']:,}")
        print()
        print(f"Total Bars Collected: {stats['bars_collected']:,}")
        print(f"Elapsed Time: {stats.get('elapsed_seconds', 0):.1f} seconds")
        print("=" * 60 + "\n")
        
    finally:
        collector.backfill_service.close()


if __name__ == "__main__":
    asyncio.run(main())
