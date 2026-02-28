#!/usr/bin/env python3
"""
Backfill market resolution data from Polymarket Gamma API.

Fetches closed/resolved markets and updates database with resolution information.
This enables immediate factor validation using historical outcome data.

Usage:
    # Test with 10 markets
    python scripts/backfill_market_resolutions.py --limit 10 --test
    
    # Full backfill
    python scripts/backfill_market_resolutions.py --limit 5000
    
    # Resume from offset
    python scripts/backfill_market_resolutions.py --limit 5000 --offset 1000
"""

import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.core.models_polymarket import MarketStatus
from polytrader.data.polymarket import GammaClient
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository

setup_logging()
logger = get_logger(__name__)


def backfill_resolutions(
    limit: int = 5000,
    offset: int = 0,
    test_mode: bool = False,
    rate_limit_delay: float = 0.5
) -> dict:
    """
    Backfill market resolutions from Polymarket API.
    
    Uses /markets endpoint with closed=true to get historical resolutions.
    Identifies winners from outcomePrices field (price ≈ 1.0 = winner).
    
    Args:
        limit: Maximum number of markets to process
        offset: Starting offset for pagination
        test_mode: If True, only update database in test mode (rollback)
        rate_limit_delay: Delay between API calls (seconds)
        
    Returns:
        Statistics dictionary
    """
    import json
    import requests
    from decimal import Decimal
    
    db = get_database()
    
    stats = {
        "markets_checked": 0,
        "markets_resolved": 0,
        "markets_already_resolved": 0,
        "markets_not_in_db": 0,
        "api_errors": 0,
        "outcomes_updated": 0,
        "no_winner_identifiable": 0,
    }
    
    try:
        logger.info(
            "starting_resolution_backfill",
            limit=limit,
            offset=offset,
            test_mode=test_mode
        )
        
        # Fetch closed markets from /markets API endpoint
        base_url = "https://gamma-api.polymarket.com"
        batch_size = 100
        current_offset = offset
        
        while stats["markets_checked"] < limit:
            batch_limit = min(batch_size, limit - stats["markets_checked"])
            
            logger.info(
                "fetching_batch",
                offset=current_offset,
                limit=batch_limit
            )
            
            try:
                # Query /markets endpoint directly (not /events)
                response = requests.get(
                    f"{base_url}/markets",
                    params={
                        "closed": "true",
                        "limit": batch_limit,
                        "offset": current_offset
                    },
                    timeout=30
                )
                
                if response.status_code != 200:
                    logger.error("api_request_failed", status=response.status_code)
                    break
                
                markets_data = response.json()
                
                if not markets_data:
                    logger.info("no_more_markets_from_api")
                    break
                
                logger.info("batch_fetched", count=len(markets_data))
                
                # Process each market
                with db.session() as session:
                    market_repo = MarketRepository(session)
                    outcome_repo = OutcomeRepository(session)
                    
                    for market_data in markets_data:
                        stats["markets_checked"] += 1
                        
                        try:
                            market_id = market_data.get('id')
                            if not market_id:
                                continue
                            
                            # Get market from database (try by ID first, then by slug)
                            db_market = market_repo.get(market_id)
                            
                            if not db_market:
                                # Try matching by slug as fallback
                                slug = market_data.get('slug')
                                if slug:
                                    db_market = market_repo.get_by_slug(slug)
                                    if db_market:
                                        logger.debug(
                                            "market_matched_by_slug",
                                            market_id=market_id,
                                            slug=slug,
                                            db_market_id=db_market.id
                                        )
                            
                            if not db_market:
                                stats["markets_not_in_db"] += 1
                                logger.debug(
                                    "market_not_in_database",
                                    market_id=market_id
                                )
                                continue
                            
                            # Skip if already resolved in database
                            if db_market.resolved_outcome_id:
                                stats["markets_already_resolved"] += 1
                                logger.debug(
                                    "market_already_resolved",
                                    market_id=market_id
                                )
                                continue
                            
                            # Extract resolution data from API response
                            closed = market_data.get('closed')
                            closed_time = market_data.get('closedTime')
                            outcomes_data = market_data.get('outcomes')
                            prices_data = market_data.get('outcomePrices')
                            
                            if not (closed and outcomes_data and prices_data):
                                logger.debug(
                                    "market_missing_resolution_data",
                                    market_id=market_id
                                )
                                continue
                            
                            # Parse outcomes and prices
                            try:
                                outcomes = json.loads(outcomes_data) if isinstance(outcomes_data, str) else outcomes_data
                                prices = json.loads(prices_data) if isinstance(prices_data, str) else prices_data
                            except:
                                logger.warning(
                                    "failed_to_parse_outcomes",
                                    market_id=market_id
                                )
                                continue
                            
                            if not (isinstance(outcomes, list) and isinstance(prices, list)):
                                continue
                            
                            if len(outcomes) != len(prices):
                                logger.warning(
                                    "outcomes_prices_length_mismatch",
                                    market_id=market_id
                                )
                                continue
                            
                            # Find winner (outcome with price ≈ 1.0)
                            winner_name = None
                            winner_price = 0.0
                            
                            for outcome_name, price in zip(outcomes, prices):
                                try:
                                    price_val = float(price) if isinstance(price, str) else price
                                    if price_val >= 0.99:  # Winner threshold
                                        winner_name = outcome_name
                                        winner_price = price_val
                                        break
                                except:
                                    continue
                            
                            if not winner_name:
                                stats["no_winner_identifiable"] += 1
                                logger.debug(
                                    "no_winner_found",
                                    market_id=market_id,
                                    prices=prices
                                )
                                continue
                            
                            # Find corresponding outcome in database
                            all_outcomes = outcome_repo.get_by_market(market_id)
                            winning_outcome = None
                            
                            for outcome in all_outcomes:
                                if outcome.name and outcome.name.lower() == winner_name.lower():
                                    winning_outcome = outcome
                                    break
                            
                            if not winning_outcome:
                                logger.warning(
                                    "winning_outcome_not_in_db",
                                    market_id=market_id,
                                    winner_name=winner_name
                                )
                                continue
                            
                            # Update market with resolution data
                            db_market.status = "resolved"
                            db_market.resolved_outcome_id = winning_outcome.id
                            
                            # Parse closed time
                            if closed_time:
                                from dateutil import parser as date_parser
                                try:
                                    db_market.resolution_date = date_parser.parse(closed_time)
                                except:
                                    db_market.resolution_date = datetime.now(timezone.utc)
                            else:
                                db_market.resolution_date = datetime.now(timezone.utc)
                            
                            market_repo.update(db_market)
                            
                            # Update outcomes
                            winning_outcome.is_winning = True
                            winning_outcome.resolved_price = Decimal(str(winner_price))
                            outcome_repo.update(winning_outcome)
                            stats["outcomes_updated"] += 1
                            
                            # Mark losing outcomes
                            for outcome in all_outcomes:
                                if outcome.id != winning_outcome.id:
                                    outcome.is_winning = False
                                    outcome.resolved_price = Decimal("0.0")
                                    outcome_repo.update(outcome)
                                    stats["outcomes_updated"] += 1
                            
                            stats["markets_resolved"] += 1
                            
                            logger.info(
                                "market_resolution_backfilled",
                                market_id=market_id,
                                question=db_market.question[:60],
                                winner=winner_name
                            )
                            
                        except Exception as e:
                            stats["api_errors"] += 1
                            logger.error(
                                "market_processing_failed",
                                market_id=market_data.get('id', 'unknown'),
                                error=str(e)
                            )
                            continue
                    
                    # Commit batch (unless test mode)
                    if test_mode:
                        logger.info("test_mode_rollback")
                        session.rollback()
                    else:
                        session.commit()
                        logger.info(
                            "batch_committed",
                            markets_resolved=stats["markets_resolved"]
                        )
                
                # Rate limiting
                time.sleep(rate_limit_delay)
                
                # Move to next batch
                current_offset += batch_limit
                
                # Progress report every 100 markets
                if stats["markets_checked"] % 100 == 0:
                    logger.info(
                        "backfill_progress",
                        checked=stats["markets_checked"],
                        resolved=stats["markets_resolved"],
                        already_resolved=stats["markets_already_resolved"]
                    )
                
            except Exception as e:
                logger.error(
                    "batch_fetch_failed",
                    offset=current_offset,
                    error=str(e)
                )
                # Continue with next batch
                current_offset += batch_limit
                continue
        
        logger.info(
            "backfill_completed",
            **stats
        )
        
    except Exception as e:
        logger.error(
            "backfill_failed",
            error=str(e),
            exc_info=True
        )
        raise
    
    return stats


def print_statistics(stats: dict) -> None:
    """Print backfill statistics with detailed data collection verification."""
    print("\n" + "=" * 70)
    print("RESOLUTION BACKFILL STATISTICS")
    print("=" * 70)
    
    print("DATA COLLECTION VERIFICATION:")
    print("-" * 70)
    print(f"Markets Checked:           {stats['markets_checked']:,}")
    print(f"  ✓ New Resolutions:      {stats['markets_resolved']:,}")
    print(f"  ⊘ Already Resolved:      {stats['markets_already_resolved']:,}")
    print(f"  ✗ Not in Database:       {stats['markets_not_in_db']:,}")
    print(f"  ? No Winner Found:       {stats['no_winner_identifiable']:,}")
    print()
    print(f"Outcomes Updated:          {stats['outcomes_updated']:,}")
    print(f"API Errors:                {stats['api_errors']:,}")
    
    # Calculate success rate
    if stats['markets_checked'] > 0:
        success_rate = (stats['markets_resolved'] / stats['markets_checked']) * 100
        print(f"Success Rate:              {success_rate:.1f}%")
    
    print("=" * 70)
    
    # Recommendations
    total_resolved = stats['markets_resolved'] + stats['markets_already_resolved']
    
    print("\nFACTOR VALIDATION READINESS:")
    print("-" * 70)
    
    if total_resolved >= 500:
        print(f"✅ EXCELLENT: {total_resolved} resolved markets")
        print("   Ready for robust factor validation!")
    elif total_resolved >= 100:
        print(f"✅ SUFFICIENT: {total_resolved} resolved markets")
        print("   Ready for basic factor validation")
    elif total_resolved >= 30:
        print(f"⚠️  MINIMAL: {total_resolved} resolved markets")
        print("   Can calculate IC but sample size is small")
    else:
        print(f"❌ INSUFFICIENT: {total_resolved} resolved markets")
        print("   Need at least 30 for IC calculation")
    
    print("=" * 70)
    
    # Data collection assessment
    print("\nDATA COLLECTION ASSESSMENT:")
    print("-" * 70)
    
    if stats['markets_resolved'] > 0:
        print(f"✅ SUCCESS: {stats['markets_resolved']:,} new resolutions collected")
        print(f"   - {stats['outcomes_updated']:,} outcomes updated")
        print()
        print("💡 Next Step:")
        print("   Run factor validation to calculate IC:")
        print("   python scripts/calculate_factor_ic.py")
    elif stats['markets_already_resolved'] > 0:
        print(f"⚠️  NO NEW DATA: All checked markets were already resolved")
        print(f"   - {stats['markets_already_resolved']:,} markets already had resolutions")
        print("   - Consider checking different offset ranges")
    elif stats['markets_not_in_db'] > 0:
        print(f"⚠️  MARKETS NOT IN DATABASE: {stats['markets_not_in_db']:,} markets")
        print("   - Run market discovery first:")
        print("   python scripts/discover_new_markets.py --status resolved")
    else:
        print("❌ NO DATA COLLECTED")
        print("   - No markets were resolved")
        print("   - Check API connectivity and market data availability")
    
    print("=" * 70)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Backfill market resolution data from Polymarket API"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=5000,
        help="Maximum number of markets to check (default: 5000)"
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
        help="Test mode: rollback changes instead of committing"
    )
    parser.add_argument(
        "--rate-limit",
        type=float,
        default=0.5,
        help="Delay between API calls in seconds (default: 0.5)"
    )
    
    args = parser.parse_args()
    
    try:
        # Run backfill
        stats = backfill_resolutions(
            limit=args.limit,
            offset=args.offset,
            test_mode=args.test,
            rate_limit_delay=args.rate_limit
        )
        
        # Print statistics
        print_statistics(stats)
        
        # Exit code based on data collection
        if stats['api_errors'] > 0:
            return 1
        elif stats['markets_resolved'] == 0:
            return 2  # No new data collected
        else:
            return 0
        
    except KeyboardInterrupt:
        print("\nStopped by user")
        logger.info("backfill_interrupted")
        return 1
    except Exception as e:
        print(f"\n❌ Error: {e}", file=sys.stderr)
        logger.error("backfill_failed", error=str(e), exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
