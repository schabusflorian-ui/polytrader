#!/usr/bin/env python3
"""
Ingest historical closed markets from Polymarket Gamma API.

This script fetches markets from 2020-2021 that are already resolved,
enabling immediate factor validation with real outcome data.

Usage:
    # Test with 50 markets
    python scripts/ingest_historical_markets.py --limit 50 --test
    
    # Full ingestion of all historical markets
    python scripts/ingest_historical_markets.py --limit 1000
    
    # Resume from offset
    python scripts/ingest_historical_markets.py --limit 1000 --offset 500
"""

import argparse
import json
import sys
import time
import requests
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Any, Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository

setup_logging()
logger = get_logger(__name__)


def fetch_closed_markets_from_api(
    limit: int = 100,
    offset: int = 0,
    category: Optional[str] = None,
    base_url: str = "https://gamma-api.polymarket.com"
) -> List[Dict[str, Any]]:
    """
    Fetch closed markets from Polymarket /markets API endpoint.
    
    Args:
        limit: Maximum number of markets to fetch
        offset: Starting offset for pagination
        category: Filter by category (optional)
        base_url: API base URL
        
    Returns:
        List of market dictionaries from API
    """
    try:
        params = {
            "closed": "true",
            "limit": limit,
            "offset": offset
        }
        
        if category:
            params["category"] = category
        
        response = requests.get(
            f"{base_url}/markets",
            params=params,
            timeout=30
        )
        
        if response.status_code != 200:
            logger.error("api_request_failed", status=response.status_code, category=category)
            return []
        
        markets = response.json()
        logger.info("api_markets_fetched", count=len(markets), offset=offset, category=category or "all")
        return markets
    
    except Exception as e:
        logger.error("api_fetch_failed", error=str(e), category=category, exc_info=True)
        return []


def parse_market_from_api(market_data: Dict[str, Any]) -> Optional[Market]:
    """
    Parse market data from API response into Market model.

    Uses the numeric ID from the API as the primary key, and stores
    conditionId separately for OHLCV data matching.

    Args:
        market_data: Market dictionary from API

    Returns:
        Market model instance or None if parsing fails
    """
    try:
        # Extract basic fields - use numeric ID as primary key
        api_id = market_data.get('id')
        slug = market_data.get('slug')
        question = market_data.get('question') or market_data.get('title', '')
        condition_id = market_data.get('conditionId') or market_data.get('condition_id')

        if not api_id:
            logger.warning("market_missing_id", slug=slug)
            return None

        # Use the numeric API ID as our primary key
        # This is the correct format expected by the Gamma API for lookups
        market_id = str(api_id)

        # Validate that we're not accidentally using a conditionId
        if market_id.startswith('0x'):
            logger.warning("market_id_is_condition_id", market_id=market_id, slug=slug)
            return None

        # Parse status
        closed = market_data.get('closed', False)
        if closed:
            status = MarketStatus.CLOSED
        else:
            status = MarketStatus.OPEN

        # Parse timestamps
        def parse_timestamp(ts_str: Optional[str]) -> Optional[datetime]:
            if not ts_str:
                return None
            try:
                from dateutil import parser
                return parser.parse(ts_str)
            except:
                return None

        end_date = parse_timestamp(market_data.get('endDate'))
        closed_time = parse_timestamp(market_data.get('closedTime'))

        # Create market model with numeric ID and condition_id stored separately
        market = Market(
            id=market_id,
            slug=slug,
            question=question,
            description=market_data.get('description'),
            category=market_data.get('category'),
            status=status,
            market_type=MarketType.BINARY,  # Most markets are binary
            start_date=parse_timestamp(market_data.get('startDate')),
            end_date=end_date or closed_time,
            resolution_date=closed_time,
            resolved_outcome_id=None,  # Will be filled by backfill script
            volume_total=Decimal(str(market_data.get('volume', 0))),
            volume_24h=Decimal(str(market_data.get('volume24hr', 0))),
            liquidity=Decimal(str(market_data.get('liquidity', 0))),
            condition_id=condition_id,  # Store conditionId for OHLCV matching
        )

        return market
    
    except Exception as e:
        logger.error(
            "market_parse_failed",
            api_id=market_data.get('id'),
            error=str(e),
            exc_info=True
        )
        return None


def parse_outcomes_from_api(
    market_data: Dict[str, Any],
    market_id: str
) -> List[Outcome]:
    """
    Parse outcomes from API market data.

    Args:
        market_data: Market dictionary from API
        market_id: Numeric market ID in our database

    Returns:
        List of Outcome models
    """
    outcomes = []

    try:
        # Extract outcomes, prices, and token IDs
        outcomes_raw = market_data.get('outcomes')
        prices_raw = market_data.get('outcomePrices')
        clob_token_ids_raw = market_data.get('clobTokenIds')

        if not outcomes_raw or not prices_raw:
            logger.debug("market_missing_outcomes", market_id=market_id)
            return []

        # Parse JSON if needed
        outcomes_list = json.loads(outcomes_raw) if isinstance(outcomes_raw, str) else outcomes_raw
        prices_list = json.loads(prices_raw) if isinstance(prices_raw, str) else prices_raw
        clob_token_ids = []
        if clob_token_ids_raw:
            clob_token_ids = json.loads(clob_token_ids_raw) if isinstance(clob_token_ids_raw, str) else clob_token_ids_raw

        if not isinstance(outcomes_list, list) or not isinstance(prices_list, list):
            return []

        # Create outcome models
        for i, (outcome_name, price) in enumerate(zip(outcomes_list, prices_list)):
            if not outcome_name or not isinstance(outcome_name, str):
                continue

            # Parse price
            try:
                price_val = float(price) if isinstance(price, str) else price
            except:
                price_val = 0.0

            # Get clobTokenId if available (use as outcome ID for better matching)
            clob_token_id = clob_token_ids[i] if i < len(clob_token_ids) else None
            outcome_id = clob_token_id if clob_token_id else f"{market_id}-outcome-{i}"

            outcome = Outcome(
                id=outcome_id,
                market_id=market_id,
                name=outcome_name.strip(),
                clob_token_id=clob_token_id,
                price=Decimal(str(price_val)),
                resolved_price=None,  # Will be filled by backfill script
                is_winning=None,  # Will be filled by backfill script
            )
            outcomes.append(outcome)

        return outcomes
    
    except Exception as e:
        logger.error(
            "outcomes_parse_failed",
            market_id=market_id,
            error=str(e),
            exc_info=True
        )
        return []


def ingest_historical_markets(
    limit: int = 1000,
    offset: int = 0,
    test_mode: bool = False,
    rate_limit_delay: float = 0.5,
    categories: Optional[List[str]] = None,
    target_per_category: Optional[int] = None
) -> dict:
    """
    Ingest historical closed markets from API into database.
    
    Args:
        limit: Maximum number of markets to process (total across all categories)
        offset: Starting offset for pagination
        test_mode: If True, rollback at the end (for testing)
        rate_limit_delay: Delay between API calls (seconds)
        categories: List of categories to target (if None, fetch all)
        target_per_category: Target number of markets per category (if specified)
        
    Returns:
        Statistics dictionary
    """
    db = get_database()
    
    stats = {
        "api_markets_fetched": 0,
        "markets_created": 0,
        "markets_updated": 0,
        "markets_skipped": 0,
        "outcomes_created": 0,
        "api_errors": 0,
    }
    
    try:
        logger.info(
            "ingestion_started",
            limit=limit,
            offset=offset,
            test_mode=test_mode,
            categories=categories,
            target_per_category=target_per_category
        )
        
        # If categories specified, fetch per category
        if categories and target_per_category:
            category_stats = {}
            
            for category in categories:
                logger.info("fetching_category", category=category, target=target_per_category)
                category_offset = 0
                category_fetched = 0
                
                while category_fetched < target_per_category:
                    batch_limit = min(100, target_per_category - category_fetched)
                    
                    # Fetch batch for this category
                    markets_data = fetch_closed_markets_from_api(
                        limit=batch_limit,
                        offset=category_offset,
                        category=category
                    )
                    
                    if not markets_data:
                        logger.info("category_exhausted", category=category, fetched=category_fetched)
                        break
                    
                    category_fetched += len(markets_data)
                    stats["api_markets_fetched"] += len(markets_data)
                    
                    # Process batch
                    with db.session() as session:
                        market_repo = MarketRepository(session)
                        outcome_repo = OutcomeRepository(session)
                        
                        for market_data in markets_data:
                            try:
                                market = parse_market_from_api(market_data)
                                if not market:
                                    stats["api_errors"] += 1
                                    continue
                                
                                # Check for existing market BEFORE creating
                                existing_market = market_repo.get(market.id)
                                if existing_market:
                                    stats["markets_skipped"] += 1
                                    logger.debug("market_already_exists", market_id=market.id)
                                    continue
                                
                                # Also check by slug (more robust)
                                if market.slug:
                                    existing_by_slug = market_repo.get_by_slug(market.slug)
                                    if existing_by_slug:
                                        stats["markets_skipped"] += 1
                                        logger.debug("market_slug_exists", slug=market.slug)
                                        continue
                                
                                try:
                                    db_market = market_repo.create(market)
                                    session.flush()
                                    stats["markets_created"] += 1
                                    
                                    outcomes = parse_outcomes_from_api(market_data, market.id)
                                    for outcome in outcomes:
                                        outcome_repo.get_or_create(outcome)
                                        stats["outcomes_created"] += 1
                                    
                                    logger.debug(
                                        "market_ingested",
                                        market_id=market.id,
                                        category=category
                                    )
                                except Exception as db_error:
                                    # Handle database errors (like duplicate key violations)
                                    session.rollback()
                                    stats["markets_skipped"] += 1
                                    logger.warning(
                                        "market_db_error_skipped",
                                        market_id=market.id,
                                        error=str(db_error)[:100]
                                    )
                                    # Re-open transaction for next iteration
                                    continue
                            
                            except Exception as e:
                                stats["api_errors"] += 1
                                logger.error(
                                    "market_ingestion_failed",
                                    market_id=market_data.get('id'),
                                    category=category,
                                    error=str(e)
                                )
                                continue
                        
                        if not test_mode:
                            session.commit()
                        else:
                            session.rollback()
                    
                    category_offset += batch_limit
                    time.sleep(rate_limit_delay)
                    
                    # Check total limit
                    if stats["api_markets_fetched"] >= limit:
                        break
                
                category_stats[category] = category_fetched
                logger.info("category_complete", category=category, fetched=category_fetched)
                
                if stats["api_markets_fetched"] >= limit:
                    break
            
            stats["category_breakdown"] = category_stats
            logger.info("ingestion_completed", **stats)
            return stats
        
        # Otherwise, fetch without category filtering (original logic)
        batch_size = 100
        current_offset = offset
        
        while stats["api_markets_fetched"] < limit:
            batch_limit = min(batch_size, limit - stats["api_markets_fetched"])
            
            logger.info("fetching_batch", offset=current_offset, limit=batch_limit)
            
            # Fetch batch from API
            markets_data = fetch_closed_markets_from_api(
                limit=batch_limit,
                offset=current_offset
            )
            
            if not markets_data:
                logger.info("no_more_markets_from_api")
                break
            
            stats["api_markets_fetched"] += len(markets_data)
            
            # Process batch
            with db.session() as session:
                market_repo = MarketRepository(session)
                outcome_repo = OutcomeRepository(session)
                
                for market_data in markets_data:
                    try:
                        # Parse market
                        market = parse_market_from_api(market_data)
                        if not market:
                            stats["api_errors"] += 1
                            continue
                        
                        # Check if market already exists
                        existing_market = market_repo.get(market.id)
                        if existing_market:
                            stats["markets_skipped"] += 1
                            logger.debug("market_already_exists", market_id=market.id)
                            continue
                        
                        # Also check by slug
                        if market.slug:
                            existing_by_slug = market_repo.get_by_slug(market.slug)
                            if existing_by_slug:
                                stats["markets_skipped"] += 1
                                logger.debug("market_slug_exists", slug=market.slug)
                                continue
                        
                        try:
                            # Create new market
                            db_market = market_repo.create(market)
                            stats["markets_created"] += 1
                            
                            # Flush to ensure market is in DB before adding outcomes
                            session.flush()
                            
                            # Parse and create outcomes
                            outcomes = parse_outcomes_from_api(market_data, market.id)
                            for outcome in outcomes:
                                outcome_repo.get_or_create(outcome)
                                stats["outcomes_created"] += 1
                            
                            logger.info(
                                "market_ingested",
                                market_id=market.id,
                                question=market.question[:60],
                                outcomes_count=len(outcomes)
                            )
                        except Exception as db_error:
                            # Handle database errors gracefully
                            session.rollback()
                            stats["markets_skipped"] += 1
                            logger.warning(
                                "market_db_error_skipped",
                                market_id=market.id,
                                error=str(db_error)[:100]
                            )
                            continue
                    
                    except Exception as e:
                        stats["api_errors"] += 1
                        logger.error(
                            "market_ingestion_failed",
                            market_id=market_data.get('id'),
                            error=str(e),
                            exc_info=True
                        )
                        continue
                
                # Commit or rollback based on test mode
                if test_mode:
                    session.rollback()
                    logger.info("test_mode_rollback")
                else:
                    session.commit()
            
            # Move to next batch
            current_offset += batch_size
            time.sleep(rate_limit_delay)
        
        logger.info("ingestion_completed", **stats)
        return stats
    
    except Exception as e:
        logger.error("ingestion_failed", error=str(e), exc_info=True)
        raise


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Ingest historical closed markets from Polymarket API"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=1000,
        help="Maximum number of markets to ingest (default: 1000)"
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Starting offset for pagination (default: 0)"
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Test mode - rollback changes at the end"
    )
    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=0.5,
        help="Delay between API calls in seconds (default: 0.5)"
    )
    parser.add_argument(
        "--categories",
        type=str,
        help="Comma-separated list of categories to target (e.g., 'politics,crypto,sports')"
    )
    parser.add_argument(
        "--per-category",
        type=int,
        help="Target number of markets per category"
    )
    parser.add_argument(
        "--balanced",
        action="store_true",
        help="Use balanced category sampling (predefined categories)"
    )
    
    args = parser.parse_args()
    
    # Parse categories
    categories = None
    target_per_category = args.per_category
    
    if args.balanced:
        # Predefined balanced category list
        categories = [
            "politics",
            "crypto",
            "sports",
            "business",
            "pop-culture",
            "science",
            "US-current-affairs",
            "world-affairs"
        ]
        if not target_per_category:
            target_per_category = args.limit // len(categories)
    elif args.categories:
        categories = [c.strip() for c in args.categories.split(',')]
        if not target_per_category:
            target_per_category = args.limit // len(categories)
    
    print("=" * 80)
    print("HISTORICAL MARKET INGESTION")
    print("=" * 80)
    print(f"\nLimit: {args.limit}")
    print(f"Offset: {args.offset}")
    print(f"Test Mode: {args.test}")
    print(f"Rate Limit Delay: {args.rate_limit_delay}s")
    
    if categories:
        print(f"Categories: {', '.join(categories)}")
        print(f"Target per category: {target_per_category}")
    else:
        print("Mode: All categories (no filtering)")
    
    print()
    
    try:
        stats = ingest_historical_markets(
            limit=args.limit,
            offset=args.offset,
            test_mode=args.test,
            rate_limit_delay=args.rate_limit_delay,
            categories=categories,
            target_per_category=target_per_category
        )
        
        print("\n" + "=" * 80)
        print("INGESTION COMPLETE")
        print("=" * 80)
        print(f"API Markets Fetched: {stats['api_markets_fetched']}")
        print(f"Markets Created:     {stats['markets_created']}")
        print(f"Markets Updated:     {stats['markets_updated']}")
        print(f"Markets Skipped:     {stats['markets_skipped']}")
        print(f"Outcomes Created:    {stats['outcomes_created']}")
        print(f"API Errors:          {stats['api_errors']}")
        
        if 'category_breakdown' in stats:
            print("\nCategory Breakdown:")
            for category, count in stats['category_breakdown'].items():
                print(f"  {category:<25} {count:>5} markets")
        
        print("=" * 80)
        
        if args.test:
            print("\n⚠️  TEST MODE - Changes were rolled back")
        else:
            print("\n✅ Markets ingested successfully")
            print("\nNext Step: Run resolution backfill")
            print("  python scripts/backfill_market_resolutions.py")
        
    except Exception as e:
        print(f"\n❌ Ingestion failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
