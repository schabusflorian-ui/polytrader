#!/usr/bin/env python3
"""
Parallel resolution backfill for thousands of markets.

This enhanced version processes markets in parallel and handles large datasets efficiently.
"""

import argparse
import json
import sys
import time
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository
from polytrader.data.storage.models import MarketModel, OutcomeModel

setup_logging()
logger = get_logger(__name__)


def fetch_resolution_batch(
    offset: int,
    limit: int = 100,
    base_url: str = "https://gamma-api.polymarket.com"
) -> List[Dict[str, Any]]:
    """
    Fetch a batch of closed markets with resolution data.
    
    Args:
        offset: Starting offset
        limit: Batch size
        base_url: API base URL
        
    Returns:
        List of market dictionaries
    """
    try:
        response = requests.get(
            f"{base_url}/markets",
            params={"closed": "true", "limit": limit, "offset": offset},
            timeout=30
        )
        
        if response.status_code == 200:
            return response.json()
        else:
            logger.warning("api_batch_failed", offset=offset, status=response.status_code)
            return []
    
    except Exception as e:
        logger.error("api_fetch_error", offset=offset, error=str(e))
        return []


def extract_resolution_from_market(market_data: Dict[str, Any]) -> Optional[Tuple[str, str, float]]:
    """
    Extract resolution information from market data.
    
    Args:
        market_data: Market dictionary from API
        
    Returns:
        Tuple of (slug, winner_name, winner_price) or None
    """
    try:
        slug = market_data.get('slug')
        outcomes_data = market_data.get('outcomes')
        prices_data = market_data.get('outcomePrices')
        
        if not (slug and outcomes_data and prices_data):
            return None
        
        # Parse outcomes and prices
        outcomes = json.loads(outcomes_data) if isinstance(outcomes_data, str) else outcomes_data
        prices = json.loads(prices_data) if isinstance(prices_data, str) else prices_data
        
        if not (isinstance(outcomes, list) and isinstance(prices, list)):
            return None
        
        if len(outcomes) != len(prices):
            return None
        
        # Find winner (price ≥ 0.99)
        for outcome_name, price in zip(outcomes, prices):
            try:
                price_val = float(price) if isinstance(price, str) else price
                if price_val >= 0.99:
                    return (slug, outcome_name, price_val)
            except:
                continue
        
        return None
    
    except Exception as e:
        logger.debug("resolution_extraction_failed", error=str(e))
        return None


def process_resolution_batch(
    db,
    resolutions: List[Tuple[str, str, float]]
) -> Dict[str, int]:
    """
    Process a batch of resolutions and update database.
    
    Args:
        db: Database instance
        resolutions: List of (slug, winner_name, winner_price) tuples
        
    Returns:
        Statistics dictionary
    """
    stats = {
        "processed": 0,
        "matched": 0,
        "updated": 0,
        "already_resolved": 0,
        "not_in_db": 0,
        "outcome_not_found": 0
    }
    
    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        
        for slug, winner_name, winner_price in resolutions:
            stats["processed"] += 1
            
            try:
                # Find market by slug
                db_market = market_repo.get_by_slug(slug)
                
                if not db_market:
                    stats["not_in_db"] += 1
                    continue
                
                stats["matched"] += 1
                
                # Skip if already resolved
                if db_market.resolved_outcome_id:
                    stats["already_resolved"] += 1
                    continue
                
                # Find matching outcome
                all_outcomes = outcome_repo.get_by_market(db_market.id)
                winning_outcome = None
                
                for outcome in all_outcomes:
                    if outcome.name and outcome.name.lower() == winner_name.lower():
                        winning_outcome = outcome
                        break
                
                if not winning_outcome:
                    stats["outcome_not_found"] += 1
                    logger.debug(
                        "winning_outcome_not_found",
                        slug=slug,
                        winner=winner_name,
                        available=[(o.name if o.name else "None") for o in all_outcomes]
                    )
                    continue
                
                # Update market resolution
                db_market.status = "resolved"
                db_market.resolved_outcome_id = winning_outcome.id
                if not db_market.resolution_date:
                    db_market.resolution_date = datetime.utcnow()
                
                # Update outcomes
                winning_outcome.is_winning = True
                winning_outcome.resolved_price = Decimal(str(winner_price))
                
                for outcome in all_outcomes:
                    if outcome.id != winning_outcome.id:
                        outcome.is_winning = False
                        outcome.resolved_price = Decimal("0.0")
                
                stats["updated"] += 1
                
                logger.debug(
                    "market_resolution_updated",
                    slug=slug,
                    winner=winner_name
                )
            
            except Exception as e:
                logger.error(
                    "resolution_update_failed",
                    slug=slug,
                    error=str(e)
                )
                continue
        
        session.commit()
    
    return stats


def backfill_resolutions_parallel(
    max_api_markets: int = 5000,
    max_workers: int = 5,
    batch_size: int = 100,
    rate_limit_delay: float = 0.5
) -> Dict[str, int]:
    """
    Backfill resolutions using parallel API fetching.
    
    Args:
        max_api_markets: Maximum markets to fetch from API
        max_workers: Number of parallel workers
        batch_size: Batch size for API calls
        rate_limit_delay: Delay between batches (seconds)
        
    Returns:
        Statistics dictionary
    """
    db = get_database()
    
    total_stats = {
        "api_markets_fetched": 0,
        "resolutions_extracted": 0,
        "markets_matched": 0,
        "markets_updated": 0,
        "already_resolved": 0,
        "not_in_db": 0,
        "outcome_not_found": 0
    }
    
    logger.info(
        "parallel_backfill_started",
        max_api_markets=max_api_markets,
        max_workers=max_workers
    )
    
    # Fetch API data in parallel batches
    print("Fetching resolution data from API...")
    print(f"Workers: {max_workers}, Batch Size: {batch_size}")
    print()
    
    all_resolutions = []
    offsets = range(0, max_api_markets, batch_size)
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_offset = {
            executor.submit(fetch_resolution_batch, offset, batch_size): offset
            for offset in offsets
        }
        
        for future in as_completed(future_to_offset):
            offset = future_to_offset[future]
            
            try:
                markets_data = future.result()
                total_stats["api_markets_fetched"] += len(markets_data)
                
                # Extract resolutions from batch
                for market_data in markets_data:
                    resolution = extract_resolution_from_market(market_data)
                    if resolution:
                        all_resolutions.append(resolution)
                        total_stats["resolutions_extracted"] += 1
                
                # Progress update
                if offset % 500 == 0:
                    print(f"  Fetched {total_stats['api_markets_fetched']} markets, "
                          f"extracted {total_stats['resolutions_extracted']} resolutions...")
            
            except Exception as e:
                logger.error("batch_processing_failed", offset=offset, error=str(e))
            
            time.sleep(rate_limit_delay / max_workers)  # Rate limiting
    
    print(f"\n✅ API Fetch Complete:")
    print(f"   Markets fetched: {total_stats['api_markets_fetched']}")
    print(f"   Resolutions extracted: {total_stats['resolutions_extracted']}")
    print()
    
    # Process resolutions in database batches
    print("Updating database with resolutions...")
    db_batch_size = 100
    
    for i in range(0, len(all_resolutions), db_batch_size):
        batch = all_resolutions[i:i + db_batch_size]
        batch_stats = process_resolution_batch(db, batch)
        
        total_stats["markets_matched"] += batch_stats["matched"]
        total_stats["markets_updated"] += batch_stats["updated"]
        total_stats["already_resolved"] += batch_stats["already_resolved"]
        total_stats["not_in_db"] += batch_stats["not_in_db"]
        total_stats["outcome_not_found"] += batch_stats["outcome_not_found"]
        
        # Progress update
        if (i // db_batch_size) % 10 == 0:
            print(f"  Processed {i + len(batch)}/{len(all_resolutions)} resolutions, "
                  f"updated {total_stats['markets_updated']} markets...")
    
    logger.info("parallel_backfill_completed", **total_stats)
    return total_stats


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Parallel resolution backfill for historical markets"
    )
    parser.add_argument(
        "--max-markets",
        type=int,
        default=10000,
        help="Maximum markets to fetch from API (default: 10000)"
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=5,
        help="Number of parallel workers (default: 5)"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="API batch size (default: 100)"
    )
    parser.add_argument(
        "--rate-limit",
        type=float,
        default=0.5,
        help="Rate limit delay in seconds (default: 0.5)"
    )
    
    args = parser.parse_args()
    
    print("=" * 80)
    print("PARALLEL RESOLUTION BACKFILL")
    print("=" * 80)
    print(f"\nMax API Markets: {args.max_markets}")
    print(f"Parallel Workers: {args.workers}")
    print(f"Batch Size: {args.batch_size}")
    print(f"Rate Limit: {args.rate_limit}s")
    print()
    
    start_time = time.time()
    
    try:
        stats = backfill_resolutions_parallel(
            max_api_markets=args.max_markets,
            max_workers=args.workers,
            batch_size=args.batch_size,
            rate_limit_delay=args.rate_limit
        )
        
        elapsed = time.time() - start_time
        
        print("\n" + "=" * 80)
        print("BACKFILL COMPLETE")
        print("=" * 80)
        print(f"API Markets Fetched:    {stats['api_markets_fetched']}")
        print(f"Resolutions Extracted:  {stats['resolutions_extracted']}")
        print(f"Markets Matched:        {stats['markets_matched']}")
        print(f"Markets Updated:        {stats['markets_updated']}")
        print(f"Already Resolved:       {stats['already_resolved']}")
        print(f"Not in Database:        {stats['not_in_db']}")
        print(f"Outcome Not Found:      {stats['outcome_not_found']}")
        print(f"\nElapsed Time: {elapsed:.1f} seconds ({elapsed/60:.1f} minutes)")
        print("=" * 80)
        
        if stats['markets_updated'] > 0:
            print(f"\n✅ Successfully backfilled {stats['markets_updated']} markets!")
            print("\nNext Step: Run comprehensive IC analysis")
            print("  python scripts/calculate_factor_ic_comprehensive.py")
        else:
            print("\n⚠️  No new markets were updated")
        
    except Exception as e:
        print(f"\n❌ Backfill failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
