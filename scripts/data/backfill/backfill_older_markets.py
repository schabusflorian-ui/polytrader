#!/usr/bin/env python3
"""
Backfill Older Historical Markets

Discovers and backfills older markets (2021-2025) with historical data.
Uses multi-source approach: prices-history → trades API → CLOB trades.

Usage:
    # Backfill older markets (2021-2025)
    python scripts/backfill_older_markets.py --years 2021,2022,2023,2024,2025 --days 90
    
    # Backfill specific year
    python scripts/backfill_older_markets.py --years 2023 --days 90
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
from polytrader.data.polymarket import CLOBClient, DataClient, GammaClient
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)


class OlderMarketsBackfill:
    """Backfill older historical markets."""
    
    def __init__(
        self,
        days: int = 90,
        workers: int = 10,
        rate_limit_delay: float = 0.1,
    ):
        """Initialize backfill service.
        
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
        self.gamma_client = GammaClient()
        
        self.stats = {
            "markets_discovered": 0,
            "markets_processed": 0,
            "markets_successful": 0,
            "markets_failed": 0,
            "bars_collected": 0,
            "start_time": datetime.now(timezone.utc),
            "by_year": {},
            "by_source": {"prices_history": 0, "trades_api": 0, "clob_trades": 0},
        }
    
    def discover_markets_by_year(
        self,
        years: List[int],
        limit_per_year: int = 2000,
    ) -> List[Dict]:
        """Discover markets from specific years.
        
        Args:
            years: List of years to discover markets from.
            limit_per_year: Maximum markets per year.
            
        Returns:
            List of market dictionaries with identifiers.
        """
        logger.info("discovering_markets_by_year", years=years, limit_per_year=limit_per_year)
        
        all_markets = []
        
        for year in years:
            start_date = datetime(year, 1, 1)
            end_date = datetime(year, 12, 31, 23, 59, 59)
            
            logger.info("discovering_for_year", year=year, start=start_date.isoformat(), end=end_date.isoformat())
            
            markets = []
            offset = 0
            batch_size = 100
            
            while len(markets) < limit_per_year:
                try:
                    # Discover resolved markets from this year
                    batch = self.gamma_client.get_markets(
                        status="resolved",
                        limit=batch_size,
                        offset=offset,
                    )
                    
                    if not batch:
                        break
                    
                    for market_data in batch:
                        if not isinstance(market_data, dict):
                            continue
                        
                        # Filter by creation date
                        created_at = market_data.get("created_at")
                        if created_at:
                            try:
                                if isinstance(created_at, str):
                                    created_dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                                else:
                                    created_dt = created_at
                                
                                if not (start_date <= created_dt.replace(tzinfo=None) <= end_date):
                                    continue
                            except:
                                continue
                        
                        market_id = market_data.get("id") or market_data.get("event_id")
                        if not market_id:
                            continue
                        
                        # Extract token IDs
                        import json
                        clob_token_ids_raw = market_data.get("clobTokenIds") or market_data.get("clob_token_ids", [])
                        if isinstance(clob_token_ids_raw, str):
                            try:
                                token_ids = json.loads(clob_token_ids_raw)
                            except:
                                token_ids = []
                        else:
                            token_ids = clob_token_ids_raw if isinstance(clob_token_ids_raw, list) else []
                        
                        markets.append({
                            "market_id": market_id,
                            "token_ids": token_ids,
                            "market_data": market_data,
                            "year": year,
                        })
                    
                    offset += len(batch)
                    if len(batch) < batch_size:
                        break
                    
                    time.sleep(0.1)  # Rate limiting
                    
                except Exception as e:
                    logger.error("year_discovery_error", year=year, error=str(e))
                    break
            
            logger.info("year_discovery_complete", year=year, count=len(markets))
            all_markets.extend(markets)
            self.stats["by_year"][year] = len(markets)
        
        self.stats["markets_discovered"] = len(all_markets)
        return all_markets
    
    async def backfill_market_multi_source(
        self,
        market: Dict,
        start_date: datetime,
        end_date: datetime,
    ) -> Dict:
        """Backfill market using multi-source approach.
        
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
            "source": None,
        }
        
        if not token_ids:
            return result
        
        # Try each token ID (outcome)
        total_bars = 0
        
        for token_id in token_ids:
            try:
                # Priority 1: Try /prices-history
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
                    result["source"] = "prices_history"
                    self.stats["by_source"]["prices_history"] += 1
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
                    if result["source"] != "prices_history":
                        result["source"] = "trades_api"
                    self.stats["by_source"]["trades_api"] += 1
                    continue
                
            except Exception as e:
                logger.error("outcome_backfill_failed", market_id=market_id, token_id=token_id, error=str(e))
        
        if total_bars > 0:
            result["success"] = True
            result["bars"] = total_bars
            self.stats["markets_successful"] += 1
            self.stats["bars_collected"] += total_bars
        else:
            self.stats["markets_failed"] += 1
        
        return result
    
    async def run(
        self,
        years: List[int],
        limit_per_year: int = 2000,
        batch_size: int = 100,
        max_runtime_hours: Optional[float] = None,
    ) -> Dict:
        """Run backfill for older markets.
        
        Args:
            years: List of years to process.
            limit_per_year: Maximum markets per year per cycle.
            batch_size: Markets to process per batch.
            max_runtime_hours: Maximum runtime in hours (None = no limit).
            
        Returns:
            Statistics dictionary.
        """
        logger.info("starting_older_markets_backfill", years=years, days=self.days, max_runtime_hours=max_runtime_hours)
        
        # Calculate date range
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=self.days)
        
        # Calculate end time if runtime limit specified
        end_time = None
        if max_runtime_hours:
            end_time = self.stats["start_time"] + timedelta(hours=max_runtime_hours)
        
        cycle = 0
        processed_market_ids = set()  # Track processed markets
        
        while True:
            cycle += 1
            
            # Check if we've exceeded runtime
            if end_time and datetime.now(timezone.utc) >= end_time:
                logger.info("max_runtime_reached", cycles=cycle, **self.stats)
                break
            
            # Discover markets (re-query each cycle)
            markets = self.discover_markets_by_year(years, limit_per_year=limit_per_year)
            
            # Filter out already processed markets
            markets = [m for m in markets if m.get("market_id") not in processed_market_ids]
            
            if not markets:
                logger.info("no_new_markets_discovered", cycle=cycle, waiting_minutes=10)
                # Wait before re-querying
                await asyncio.sleep(600)  # 10 minutes
                continue
            
            logger.info("cycle_start", cycle=cycle, markets_in_cycle=len(markets), **self.stats)
            
            # Process in batches
            total_batches = (len(markets) + batch_size - 1) // batch_size
            
            for batch_num in range(total_batches):
                # Check runtime limit before each batch
                if end_time and datetime.now(timezone.utc) >= end_time:
                    logger.info("max_runtime_reached_during_batch", cycle=cycle, batch=batch_num, **self.stats)
                    break
                
                batch_start = batch_num * batch_size
                batch_end = min(batch_start + batch_size, len(markets))
                batch_markets = markets[batch_start:batch_end]
                
                logger.info(
                    "processing_batch",
                    cycle=cycle,
                    batch_num=batch_num + 1,
                    total_batches=total_batches,
                    batch_size=len(batch_markets),
                )
                
                # Process batch
                tasks = [
                    self.backfill_market_multi_source(market, start_date, end_date)
                    for market in batch_markets
                ]
                results = await asyncio.gather(*tasks)
                
                # Update statistics and track processed markets
                for result in results:
                    self.stats["markets_processed"] += 1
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
        
        self.stats["cycles"] = cycle
        logger.info("older_markets_backfill_completed", **self.stats)
        return self.stats


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Backfill older historical markets"
    )
    parser.add_argument(
        "--years",
        type=str,
        required=True,
        help="Comma-separated list of years (e.g., 2021,2022,2023)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=90,
        help="Number of days of historical data to collect (default: 90)",
    )
    parser.add_argument(
        "--limit-per-year",
        type=int,
        default=2000,
        help="Maximum markets per year (default: 2000)",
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
        "--max-runtime-hours",
        type=float,
        default=12.0,
        help="Maximum runtime in hours (default: 12.0, 0 = no limit)",
    )
    
    args = parser.parse_args()
    
    # Parse years
    years = [int(y.strip()) for y in args.years.split(",")]
    
    backfill = OlderMarketsBackfill(
        days=args.days,
        workers=args.workers,
    )
    
    try:
        max_runtime = args.max_runtime_hours if args.max_runtime_hours > 0 else None
        stats = await backfill.run(
            years=years,
            limit_per_year=args.limit_per_year,
            batch_size=args.batch_size,
            max_runtime_hours=max_runtime,
        )
        
        print("\n" + "=" * 60)
        print("OLDER MARKETS BACKFILL SUMMARY")
        print("=" * 60)
        print(f"Markets Discovered: {stats['markets_discovered']:,}")
        print(f"Markets Processed: {stats['markets_processed']:,}")
        print(f"Markets Successful: {stats['markets_successful']:,}")
        print(f"Markets Failed: {stats['markets_failed']:,}")
        print(f"Bars Collected: {stats['bars_collected']:,}")
        print()
        print("Success by Source:")
        print(f"  /prices-history: {stats['by_source']['prices_history']:,}")
        print(f"  Trades API: {stats['by_source']['trades_api']:,}")
        print(f"  CLOB Trades: {stats['by_source']['clob_trades']:,}")
        print()
        print("Markets by Year:")
        for year, count in sorted(stats['by_year'].items()):
            print(f"  {year}: {count:,}")
        print("=" * 60 + "\n")
        
    finally:
        backfill.backfill_service.close()
        backfill.gamma_client.close()


if __name__ == "__main__":
    asyncio.run(main())
