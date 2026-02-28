#!/usr/bin/env python3
"""
Prioritized Historical Market Collection Pipeline

Orchestrates collection of 50,000-100,000 markets with prioritization:
1. Discover markets from all sources
2. Prioritize markets by data availability, volume, recency
3. Collect data using multi-source approach
4. Track progress and success rates

Usage:
    # Collect 50,000 markets
    python scripts/collect_historical_markets_pipeline.py --target-count 50000 --days 90
    
    # Collect with specific prioritization
    python scripts/collect_historical_markets_pipeline.py --target-count 50000 --prioritize-by volume --days 90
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

# Add src and scripts to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).parent))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.ingestion import BackfillService
from polytrader.data.polymarket import CLOBClient, DataClient
from polytrader.data.storage import get_database, MarketRepository
from polytrader.data.storage.identifier_mapper import IdentifierMapper

# Import from scripts directory
from collect_historical_data_multi_source import MultiSourceDataCollector
from discover_historical_markets import HistoricalMarketDiscovery
from test_historical_data_availability import HistoricalDataAvailabilityTester
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)


class HistoricalMarketPipeline:
    """Orchestrates collection of historical markets."""
    
    def __init__(
        self,
        days: int = 90,
        workers: int = 10,
        rate_limit_delay: float = 0.1,
    ):
        """Initialize pipeline.
        
        Args:
            days: Number of days of historical data to collect.
            workers: Number of parallel workers.
            rate_limit_delay: Delay between API calls (seconds).
        """
        self.days = days
        self.workers = workers
        self.rate_limit_delay = rate_limit_delay
        
        self.database = get_database()
        self.discovery = HistoricalMarketDiscovery()
        self.collector = MultiSourceDataCollector(
            days=days,
            workers=workers,
            rate_limit_delay=rate_limit_delay,
        )
        self.tester = HistoricalDataAvailabilityTester()
        
        self.stats = {
            "discovery": {},
            "prioritization": {},
            "collection": {},
            "start_time": datetime.now(timezone.utc),
        }
    
    def discover_markets(
        self,
        target_count: int = 50000,
        categories: Optional[List[str]] = None,
        min_volume: Optional[float] = None,
    ) -> List[Dict]:
        """Discover markets from all sources.
        
        Args:
            target_count: Target number of markets to discover.
            categories: Filter by categories.
            min_volume: Minimum volume threshold.
            
        Returns:
            List of discovered markets.
        """
        logger.info("discovering_markets", target_count=target_count)
        
        results = self.discovery.discover_all_sources(
            target_count=target_count,
            categories=categories,
            min_volume=min_volume,
        )
        
        self.stats["discovery"] = results
        
        logger.info(
            "discovery_complete",
            total_discovered=results.get("total_unique", 0),
            synced=results.get("synced", 0),
        )
        
        # Get discovered markets from database
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            markets = market_repo.list_open(limit=target_count)
            
            # Get token IDs for each market
            markets_data = []
            for market in markets:
                token_ids = self.discovery.identifier_mapper.map_market_to_tokens(market.id)
                if token_ids:
                    markets_data.append({
                        "market_id": market.id,
                        "token_ids": token_ids,
                        "volume_total": float(market.volume_total) if market.volume_total else 0.0,
                        "category": market.category,
                        "created_at": market.created_at.isoformat() if market.created_at else None,
                    })
            
            return markets_data
    
    def test_data_availability(
        self,
        markets: List[Dict],
        sample_size: int = 1000,
    ) -> Dict:
        """Test data availability for a sample of markets.
        
        Args:
            markets: List of market dictionaries.
            sample_size: Number of markets to test.
            
        Returns:
            Test results dictionary.
        """
        logger.info(
            "testing_data_availability",
            sample_size=sample_size,
            total_markets=len(markets),
        )
        
        # Sample markets for testing
        import random
        sample_markets = random.sample(
            markets,
            min(sample_size, len(markets))
        )
        
        # Convert to format expected by tester
        test_markets = []
        for market in sample_markets:
            test_markets.append({
                "market_id": market["market_id"],
                "status": "open",  # Assume open for discovered markets
                "category": market.get("category", "unknown"),
                "volume_total": market.get("volume_total", 0.0),
                "created_at": market.get("created_at"),
                "resolution_date": None,
                "outcome_id": market["token_ids"][0] if market["token_ids"] else None,
                "token_id": market["token_ids"][0] if market["token_ids"] else None,
            })
        
        # Run tests
        results = self.tester.run_tests(
            sample_size=len(test_markets),
            rate_limit_delay=self.rate_limit_delay,
        )
        
        self.stats["prioritization"]["availability_test"] = results
        
        logger.info(
            "availability_test_complete",
            success_rates=results["summary"],
        )
        
        return results
    
    def prioritize_markets(
        self,
        markets: List[Dict],
        prioritize_by: str = "data_availability",
        availability_results: Optional[Dict] = None,
    ) -> List[Dict]:
        """Prioritize markets for collection.
        
        Args:
            markets: List of market dictionaries.
            prioritize_by: Prioritization strategy ('data_availability', 'volume', 'recency').
            availability_results: Results from availability testing.
            
        Returns:
            Prioritized list of markets.
        """
        logger.info("prioritizing_markets", strategy=prioritize_by, count=len(markets))
        
        if prioritize_by == "data_availability" and availability_results:
            # Prioritize by data availability test results
            successful_markets = {
                r["market_id"] for r in availability_results["detailed_results"]
                if r.get("any_source_works", False)
            }
            
            prioritized = []
            for market in markets:
                if market["market_id"] in successful_markets:
                    prioritized.append(market)
            
            # Add remaining markets
            for market in markets:
                if market["market_id"] not in successful_markets:
                    prioritized.append(market)
            
            self.stats["prioritization"]["strategy"] = "data_availability"
            self.stats["prioritization"]["prioritized_count"] = len(prioritized)
            
        elif prioritize_by == "volume":
            # Prioritize by volume
            prioritized = sorted(
                markets,
                key=lambda m: m.get("volume_total", 0.0),
                reverse=True,
            )
            self.stats["prioritization"]["strategy"] = "volume"
            
        elif prioritize_by == "recency":
            # Prioritize by recency (newest first)
            prioritized = sorted(
                markets,
                key=lambda m: m.get("created_at", ""),
                reverse=True,
            )
            self.stats["prioritization"]["strategy"] = "recency"
            
        else:
            # No prioritization
            prioritized = markets
            self.stats["prioritization"]["strategy"] = "none"
        
        logger.info("prioritization_complete", count=len(prioritized))
        return prioritized
    
    async def collect_data(
        self,
        markets: List[Dict],
        batch_size: int = 100,
    ) -> Dict:
        """Collect data for markets.
        
        Args:
            markets: List of prioritized market dictionaries.
            batch_size: Markets to process per batch.
            
        Returns:
            Collection statistics.
        """
        logger.info("starting_data_collection", markets_count=len(markets))
        
        # Use multi-source collector
        stats = await self.collector.run(
            market_ids=[m["market_id"] for m in markets],
            prioritize=False,  # Already prioritized
            limit=None,
            batch_size=batch_size,
        )
        
        self.stats["collection"] = stats
        
        logger.info("data_collection_complete", **stats)
        return stats
    
    async def run_pipeline(
        self,
        target_count: int = 50000,
        test_sample_size: int = 1000,
        prioritize_by: str = "data_availability",
        categories: Optional[List[str]] = None,
        min_volume: Optional[float] = None,
        batch_size: int = 100,
    ) -> Dict:
        """Run complete pipeline.
        
        Args:
            target_count: Target number of markets to collect.
            test_sample_size: Number of markets to test for availability.
            prioritize_by: Prioritization strategy.
            categories: Filter by categories.
            min_volume: Minimum volume threshold.
            batch_size: Markets to process per batch.
            
        Returns:
            Complete pipeline statistics.
        """
        logger.info(
            "pipeline_started",
            target_count=target_count,
            test_sample_size=test_sample_size,
            prioritize_by=prioritize_by,
        )
        
        # Phase 1: Discover markets
        markets = self.discover_markets(
            target_count=target_count,
            categories=categories,
            min_volume=min_volume,
        )
        
        if not markets:
            logger.warning("no_markets_discovered")
            return self.stats
        
        # Phase 2: Test data availability (sample)
        availability_results = None
        if test_sample_size > 0 and prioritize_by == "data_availability":
            availability_results = self.test_data_availability(
                markets=markets,
                sample_size=test_sample_size,
            )
        
        # Phase 3: Prioritize markets
        prioritized_markets = self.prioritize_markets(
            markets=markets,
            prioritize_by=prioritize_by,
            availability_results=availability_results,
        )
        
        # Phase 4: Collect data
        collection_stats = await self.collect_data(
            markets=prioritized_markets,
            batch_size=batch_size,
        )
        
        # Final statistics
        elapsed = (datetime.now(timezone.utc) - self.stats["start_time"]).total_seconds()
        self.stats["elapsed_seconds"] = elapsed
        self.stats["final_market_count"] = len(prioritized_markets)
        
        logger.info(
            "pipeline_completed",
            **self.stats,
        )
        
        return self.stats


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Prioritized historical market collection pipeline"
    )
    parser.add_argument(
        "--target-count",
        type=int,
        default=50000,
        help="Target number of markets to collect (default: 50000)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=90,
        help="Number of days of historical data to collect (default: 90)",
    )
    parser.add_argument(
        "--test-sample-size",
        type=int,
        default=1000,
        help="Number of markets to test for availability (default: 1000)",
    )
    parser.add_argument(
        "--prioritize-by",
        type=str,
        choices=["data_availability", "volume", "recency", "none"],
        default="data_availability",
        help="Prioritization strategy (default: data_availability)",
    )
    parser.add_argument(
        "--categories",
        type=str,
        nargs="+",
        help="Category slugs to filter by",
    )
    parser.add_argument(
        "--min-volume",
        type=float,
        help="Minimum volume threshold",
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
        "--output",
        type=str,
        default="logs/historical_market_pipeline_results.json",
        help="Output file for results JSON",
    )
    
    args = parser.parse_args()
    
    pipeline = HistoricalMarketPipeline(
        days=args.days,
        workers=args.workers,
    )
    
    try:
        results = await pipeline.run_pipeline(
            target_count=args.target_count,
            test_sample_size=args.test_sample_size,
            prioritize_by=args.prioritize_by,
            categories=args.categories,
            min_volume=args.min_volume,
            batch_size=args.batch_size,
        )
        
        # Save results
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(results, indent=2, default=str))
        
        # Print summary
        print("\n" + "=" * 60)
        print("HISTORICAL MARKET COLLECTION PIPELINE SUMMARY")
        print("=" * 60)
        print(f"Discovery:")
        print(f"  Total Discovered: {results['discovery'].get('total_unique', 0):,}")
        print(f"  Synced to Database: {results['discovery'].get('synced', 0):,}")
        print()
        print(f"Collection:")
        print(f"  Markets Processed: {results['collection'].get('markets_processed', 0):,}")
        print(f"  Markets Successful: {results['collection'].get('markets_successful', 0):,}")
        print(f"  Bars Collected: {results['collection'].get('bars_collected', 0):,}")
        print()
        print(f"Elapsed Time: {results.get('elapsed_seconds', 0):.1f} seconds")
        print(f"Results saved to: {output_path}")
        print("=" * 60 + "\n")
        
    finally:
        pipeline.discovery.gamma_client.close()
        pipeline.discovery.clob_client.close()
        pipeline.discovery.data_client.close()
        pipeline.collector.backfill_service.close()
        pipeline.tester.clob_client.close()
        pipeline.tester.data_client.close()


if __name__ == "__main__":
    asyncio.run(main())
