#!/usr/bin/env python3
"""
Sync missing data from Gamma API.

This script re-fetches markets and outcomes that are missing critical fields:
- Markets missing end_date
- Outcomes missing clob_token_id
- Outcomes missing prices (price = 0 or NULL)

Usage:
    python scripts/sync_missing_data.py --markets --outcomes --prices --limit 10000
"""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import requests

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository
from polytrader.data.polymarket.gamma_client import GammaClient
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)


def get_markets_missing_end_date(limit: int = 10000) -> list[dict]:
    """Get markets that are missing end_date.
    
    Args:
        limit: Maximum number of markets to return.
        
    Returns:
        List of market dictionaries with id and slug.
    """
    db = get_database()
    with db.session() as session:
        query = text("""
            SELECT id, slug
            FROM markets
            WHERE end_date IS NULL
            AND status IN ('open', 'resolved', 'closed')
            ORDER BY updated_at DESC
            LIMIT :limit
        """)
        
        result = session.execute(query, {"limit": limit})
        return [{"id": row[0], "slug": row[1]} for row in result]


def get_outcomes_missing_clob_token(limit: int = 10000) -> list[dict]:
    """Get outcomes that are missing clob_token_id.
    
    Args:
        limit: Maximum number of outcomes to return.
        
    Returns:
        List of outcome dictionaries with id and market_id.
    """
    db = get_database()
    with db.session() as session:
        query = text("""
            SELECT o.id, o.market_id, o.name
            FROM outcomes o
            JOIN markets m ON m.id = o.market_id
            WHERE o.clob_token_id IS NULL
            AND m.condition_id IS NOT NULL
            ORDER BY m.updated_at DESC
            LIMIT :limit
        """)
        
        result = session.execute(query, {"limit": limit})
        return [{"id": row[0], "market_id": row[1], "name": row[2]} for row in result]


def get_outcomes_missing_prices(limit: int = 10000) -> list[dict]:
    """Get outcomes that have missing or zero prices.
    
    Args:
        limit: Maximum number of outcomes to return.
        
    Returns:
        List of outcome dictionaries with id, market_id, and name.
    """
    db = get_database()
    with db.session() as session:
        query = text("""
            SELECT o.id, o.market_id, o.name
            FROM outcomes o
            JOIN markets m ON m.id = o.market_id
            WHERE (o.price IS NULL OR o.price = 0)
            AND m.status = 'open'
            AND o.clob_token_id IS NOT NULL
            ORDER BY m.updated_at DESC
            LIMIT :limit
        """)
        
        result = session.execute(query, {"limit": limit})
        return [{"id": row[0], "market_id": row[1], "name": row[2]} for row in result]


def sync_market_end_date(market_info: dict, gamma_client: GammaClient) -> dict:
    """Sync end_date for a single market from Gamma API.
    
    Args:
        market_info: Dictionary with market id and slug.
        gamma_client: Gamma API client.
        
    Returns:
        Result dictionary.
    """
    market_id = market_info["id"]
    slug = market_info.get("slug")
    
    result = {
        "market_id": market_id,
        "success": False,
        "already_has_date": False,
        "not_in_api": False,
        "no_end_date_in_api": False,
        "error": None,
    }
    
    try:
        # Fetch market from API
        market_data = gamma_client.get_market(market_id, use_cache=False)
        
        if not market_data:
            result["not_in_api"] = True
            return result
        
        # Check for end_date in API response
        end_date_str = market_data.get("endDate") or market_data.get("end_date")
        
        if not end_date_str:
            result["no_end_date_in_api"] = True
            return result
        
        # Parse end_date
        from dateutil import parser as date_parser
        try:
            end_date = date_parser.parse(end_date_str)
        except Exception as e:
            result["error"] = f"Failed to parse end_date: {end_date_str}"
            return result
        
        # Update database
        db = get_database()
        with db.session() as session:
            update_query = text("""
                UPDATE markets
                SET end_date = :end_date, updated_at = :updated_at
                WHERE id = :market_id
                AND end_date IS NULL
            """)
            
            rows = session.execute(update_query, {
                "market_id": market_id,
                "end_date": end_date,
                "updated_at": datetime.now(timezone.utc),
            })
            session.commit()
            
            if rows.rowcount > 0:
                result["success"] = True
            else:
                result["already_has_date"] = True
        
        return result
        
    except Exception as e:
        result["error"] = str(e)
        logger.error("market_end_date_sync_failed", market_id=market_id, error=str(e))
        return result


def sync_outcome_clob_token(outcome_info: dict, gamma_client: GammaClient) -> dict:
    """Sync clob_token_id for outcomes from Gamma API.
    
    Args:
        outcome_info: Dictionary with outcome id and market_id.
        gamma_client: Gamma API client.
        
    Returns:
        Result dictionary.
    """
    outcome_id = outcome_info["id"]
    market_id = outcome_info["market_id"]
    outcome_name = outcome_info.get("name")
    
    result = {
        "outcome_id": outcome_id,
        "market_id": market_id,
        "success": False,
        "already_has_token": False,
        "not_in_api": False,
        "no_token_in_api": False,
        "error": None,
    }
    
    try:
        # Fetch outcomes from API
        outcomes_data = gamma_client.get_market_outcomes(market_id)
        
        if not outcomes_data:
            result["not_in_api"] = True
            return result
        
        # Find matching outcome by name
        clob_token_id = None
        for api_outcome in outcomes_data:
            api_name = api_outcome.get("name", "")
            if outcome_name and api_name.lower() == outcome_name.lower():
                clob_token_id = api_outcome.get("clobTokenId")
                break
        
        if not clob_token_id:
            result["no_token_in_api"] = True
            return result
        
        # Update database
        db = get_database()
        with db.session() as session:
            update_query = text("""
                UPDATE outcomes
                SET clob_token_id = :clob_token_id, updated_at = :updated_at
                WHERE id = :outcome_id
                AND clob_token_id IS NULL
            """)
            
            rows = session.execute(update_query, {
                "outcome_id": outcome_id,
                "clob_token_id": clob_token_id,
                "updated_at": datetime.now(timezone.utc),
            })
            session.commit()
            
            if rows.rowcount > 0:
                result["success"] = True
            else:
                result["already_has_token"] = True
        
        return result
        
    except Exception as e:
        result["error"] = str(e)
        logger.error("outcome_clob_token_sync_failed", outcome_id=outcome_id, error=str(e))
        return result


def sync_outcome_price(outcome_info: dict, gamma_client: GammaClient) -> dict:
    """Sync price for an outcome from Gamma API.
    
    Args:
        outcome_info: Dictionary with outcome id and market_id.
        gamma_client: Gamma API client.
        
    Returns:
        Result dictionary.
    """
    from decimal import Decimal
    
    outcome_id = outcome_info["id"]
    market_id = outcome_info["market_id"]
    outcome_name = outcome_info.get("name")
    
    result = {
        "outcome_id": outcome_id,
        "market_id": market_id,
        "success": False,
        "already_has_price": False,
        "not_in_api": False,
        "no_price_in_api": False,
        "error": None,
    }
    
    try:
        # Fetch outcomes from API
        outcomes_data = gamma_client.get_market_outcomes(market_id)
        
        if not outcomes_data:
            result["not_in_api"] = True
            return result
        
        # Find matching outcome by name
        price = None
        for api_outcome in outcomes_data:
            api_name = api_outcome.get("name", "")
            if outcome_name and api_name.lower() == outcome_name.lower():
                price_val = api_outcome.get("price")
                if price_val is not None and price_val > 0:
                    price = price_val
                break
        
        if price is None or price == 0:
            result["no_price_in_api"] = True
            return result
        
        # Update database
        db = get_database()
        with db.session() as session:
            update_query = text("""
                UPDATE outcomes
                SET price = :price, updated_at = :updated_at
                WHERE id = :outcome_id
                AND (price IS NULL OR price = 0)
            """)
            
            rows = session.execute(update_query, {
                "outcome_id": outcome_id,
                "price": Decimal(str(price)),
                "updated_at": datetime.now(timezone.utc),
            })
            session.commit()
            
            if rows.rowcount > 0:
                result["success"] = True
            else:
                result["already_has_price"] = True
        
        return result
        
    except Exception as e:
        result["error"] = str(e)
        logger.error("outcome_price_sync_failed", outcome_id=outcome_id, error=str(e))
        return result


def sync_missing_market_data(
    limit: int = 10000,
    workers: int = 10,
    rate_limit_delay: float = 0.2,
) -> dict:
    """Sync missing end_date for markets.
    
    Args:
        limit: Maximum number of markets to process.
        workers: Number of parallel workers.
        rate_limit_delay: Delay between API calls (seconds).
        
    Returns:
        Statistics dictionary.
    """
    stats = {
        "markets_checked": 0,
        "markets_updated": 0,
        "already_has_date": 0,
        "not_in_api": 0,
        "no_end_date_in_api": 0,
        "errors": 0,
        "start_time": datetime.now(timezone.utc),
    }
    
    try:
        logger.info("starting_market_end_date_sync", limit=limit, workers=workers)
        
        # Get markets needing end_date
        markets = get_markets_missing_end_date(limit=limit)
        
        if not markets:
            logger.info("no_markets_needing_end_date_sync")
            return stats
        
        logger.info("markets_to_sync", count=len(markets))
        
        # Create Gamma client
        gamma_client = GammaClient()
        
        try:
            # Process markets in parallel
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = {
                    executor.submit(sync_market_end_date, market, gamma_client): market
                    for market in markets
                }
                
                for future in as_completed(futures):
                    stats["markets_checked"] += 1
                    
                    try:
                        result = future.result()
                        
                        if result["success"]:
                            stats["markets_updated"] += 1
                        elif result["already_has_date"]:
                            stats["already_has_date"] += 1
                        elif result["not_in_api"]:
                            stats["not_in_api"] += 1
                        elif result["no_end_date_in_api"]:
                            stats["no_end_date_in_api"] += 1
                        else:
                            stats["errors"] += 1
                        
                        # Rate limiting
                        time.sleep(rate_limit_delay)
                        
                        # Progress logging
                        if stats["markets_checked"] % 100 == 0:
                            logger.info(
                                "market_sync_progress",
                                checked=stats["markets_checked"],
                                updated=stats["markets_updated"],
                            )
                    
                    except Exception as e:
                        stats["errors"] += 1
                        logger.error("future_result_error", error=str(e))
        
        finally:
            gamma_client.close()
        
        stats["end_time"] = datetime.now(timezone.utc)
        stats["duration_seconds"] = (stats["end_time"] - stats["start_time"]).total_seconds()
        
        logger.info("market_end_date_sync_completed", **stats)
        
    except Exception as e:
        logger.error("market_sync_failed", error=str(e), exc_info=True)
        raise
    
    return stats


def sync_missing_outcome_data(
    limit: int = 10000,
    workers: int = 10,
    rate_limit_delay: float = 0.2,
) -> dict:
    """Sync missing clob_token_id for outcomes.
    
    Args:
        limit: Maximum number of outcomes to process.
        workers: Number of parallel workers.
        rate_limit_delay: Delay between API calls (seconds).
        
    Returns:
        Statistics dictionary.
    """
    stats = {
        "outcomes_checked": 0,
        "outcomes_updated": 0,
        "already_has_token": 0,
        "not_in_api": 0,
        "no_token_in_api": 0,
        "errors": 0,
        "start_time": datetime.now(timezone.utc),
    }
    
    try:
        logger.info("starting_outcome_clob_token_sync", limit=limit, workers=workers)
        
        # Get outcomes needing clob_token_id
        outcomes = get_outcomes_missing_clob_token(limit=limit)
        
        if not outcomes:
            logger.info("no_outcomes_needing_clob_token_sync")
            return stats
        
        logger.info("outcomes_to_sync", count=len(outcomes))
        
        # Create Gamma client
        gamma_client = GammaClient()
        
        try:
            # Process outcomes in parallel (grouped by market to reduce API calls)
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = {
                    executor.submit(sync_outcome_clob_token, outcome, gamma_client): outcome
                    for outcome in outcomes
                }
                
                for future in as_completed(futures):
                    stats["outcomes_checked"] += 1
                    
                    try:
                        result = future.result()
                        
                        if result["success"]:
                            stats["outcomes_updated"] += 1
                        elif result["already_has_token"]:
                            stats["already_has_token"] += 1
                        elif result["not_in_api"]:
                            stats["not_in_api"] += 1
                        elif result["no_token_in_api"]:
                            stats["no_token_in_api"] += 1
                        else:
                            stats["errors"] += 1
                        
                        # Rate limiting
                        time.sleep(rate_limit_delay)
                        
                        # Progress logging
                        if stats["outcomes_checked"] % 100 == 0:
                            logger.info(
                                "outcome_sync_progress",
                                checked=stats["outcomes_checked"],
                                updated=stats["outcomes_updated"],
                            )
                    
                    except Exception as e:
                        stats["errors"] += 1
                        logger.error("future_result_error", error=str(e))
        
        finally:
            gamma_client.close()
        
        stats["end_time"] = datetime.now(timezone.utc)
        stats["duration_seconds"] = (stats["end_time"] - stats["start_time"]).total_seconds()
        
        logger.info("outcome_clob_token_sync_completed", **stats)
        
    except Exception as e:
        logger.error("outcome_sync_failed", error=str(e), exc_info=True)
        raise
    
    return stats


def sync_missing_outcome_prices(
    limit: int = 10000,
    workers: int = 10,
    rate_limit_delay: float = 0.2,
) -> dict:
    """Sync missing prices for outcomes.
    
    Args:
        limit: Maximum number of outcomes to process.
        workers: Number of parallel workers.
        rate_limit_delay: Delay between API calls (seconds).
        
    Returns:
        Statistics dictionary.
    """
    stats = {
        "outcomes_checked": 0,
        "outcomes_updated": 0,
        "already_has_price": 0,
        "not_in_api": 0,
        "no_price_in_api": 0,
        "errors": 0,
        "start_time": datetime.now(timezone.utc),
    }
    
    try:
        logger.info("starting_outcome_price_sync", limit=limit, workers=workers)
        
        # Get outcomes needing prices
        outcomes = get_outcomes_missing_prices(limit=limit)
        
        if not outcomes:
            logger.info("no_outcomes_needing_price_sync")
            return stats
        
        logger.info("outcomes_to_sync_prices", count=len(outcomes))
        
        # Create Gamma client
        gamma_client = GammaClient()
        
        try:
            # Process outcomes in parallel
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = {
                    executor.submit(sync_outcome_price, outcome, gamma_client): outcome
                    for outcome in outcomes
                }
                
                for future in as_completed(futures):
                    stats["outcomes_checked"] += 1
                    
                    try:
                        result = future.result()
                        
                        if result["success"]:
                            stats["outcomes_updated"] += 1
                        elif result["already_has_price"]:
                            stats["already_has_price"] += 1
                        elif result["not_in_api"]:
                            stats["not_in_api"] += 1
                        elif result["no_price_in_api"]:
                            stats["no_price_in_api"] += 1
                        else:
                            stats["errors"] += 1
                        
                        # Rate limiting
                        time.sleep(rate_limit_delay)
                        
                        # Progress logging
                        if stats["outcomes_checked"] % 100 == 0:
                            logger.info(
                                "price_sync_progress",
                                checked=stats["outcomes_checked"],
                                updated=stats["outcomes_updated"],
                            )
                    
                    except Exception as e:
                        stats["errors"] += 1
                        logger.error("future_result_error", error=str(e))
        
        finally:
            gamma_client.close()
        
        stats["end_time"] = datetime.now(timezone.utc)
        stats["duration_seconds"] = (stats["end_time"] - stats["start_time"]).total_seconds()
        
        logger.info("outcome_price_sync_completed", **stats)
        
    except Exception as e:
        logger.error("price_sync_failed", error=str(e), exc_info=True)
        raise
    
    return stats


def print_statistics(stats: dict, sync_type: str) -> None:
    """Print sync statistics."""
    print("\n" + "=" * 70)
    print(f"{sync_type.upper()} SYNC STATISTICS")
    print("=" * 70)
    
    if "markets_checked" in stats:
        print(f"Markets Checked:           {stats['markets_checked']:,}")
        print(f"  ✓ Updated:              {stats['markets_updated']:,}")
        print(f"  ⊘ Already Had Date:      {stats['already_has_date']:,}")
        print(f"  ✗ Not in API:            {stats['not_in_api']:,}")
        print(f"  - No End Date in API:    {stats['no_end_date_in_api']:,}")
        print(f"  ✗ Errors:                {stats['errors']:,}")
    elif "already_has_token" in stats:
        print(f"Outcomes Checked:          {stats['outcomes_checked']:,}")
        print(f"  ✓ Updated:              {stats['outcomes_updated']:,}")
        print(f"  ⊘ Already Had Token:     {stats['already_has_token']:,}")
        print(f"  ✗ Not in API:            {stats['not_in_api']:,}")
        print(f"  - No Token in API:       {stats['no_token_in_api']:,}")
        print(f"  ✗ Errors:                {stats['errors']:,}")
    elif "already_has_price" in stats:
        print(f"Outcomes Checked:          {stats['outcomes_checked']:,}")
        print(f"  ✓ Updated:              {stats['outcomes_updated']:,}")
        print(f"  ⊘ Already Had Price:     {stats['already_has_price']:,}")
        print(f"  ✗ Not in API:            {stats['not_in_api']:,}")
        print(f"  - No Price in API:       {stats['no_price_in_api']:,}")
        print(f"  ✗ Errors:                {stats['errors']:,}")
    
    if "duration_seconds" in stats:
        print(f"\nDuration:                  {stats['duration_seconds']:.1f} seconds")
    
    print("=" * 70)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Sync missing data from Gamma API"
    )
    parser.add_argument(
        "--markets",
        action="store_true",
        help="Sync missing end_date for markets"
    )
    parser.add_argument(
        "--outcomes",
        action="store_true",
        help="Sync missing clob_token_id for outcomes"
    )
    parser.add_argument(
        "--prices",
        action="store_true",
        help="Sync missing prices for outcomes"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10000,
        help="Maximum number of items to process (default: 10000)"
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=10,
        help="Number of parallel workers (default: 10)"
    )
    parser.add_argument(
        "--rate-limit",
        type=float,
        default=0.2,
        help="Delay between API calls in seconds (default: 0.2)"
    )
    
    args = parser.parse_args()
    
    # Default to all if none specified
    if not args.markets and not args.outcomes and not args.prices:
        args.markets = True
        args.outcomes = True
        args.prices = True
    
    try:
        total_updated = 0
        
        if args.markets:
            print("\n🔄 Syncing missing end_date for markets...")
            stats = sync_missing_market_data(
                limit=args.limit,
                workers=args.workers,
                rate_limit_delay=args.rate_limit,
            )
            print_statistics(stats, "Market End Date")
            total_updated += stats.get("markets_updated", 0)
        
        if args.outcomes:
            print("\n🔄 Syncing missing clob_token_id for outcomes...")
            stats = sync_missing_outcome_data(
                limit=args.limit,
                workers=args.workers,
                rate_limit_delay=args.rate_limit,
            )
            print_statistics(stats, "Outcome CLOB Token")
            total_updated += stats.get("outcomes_updated", 0)
        
        if args.prices:
            print("\n🔄 Syncing missing prices for outcomes...")
            stats = sync_missing_outcome_prices(
                limit=args.limit,
                workers=args.workers,
                rate_limit_delay=args.rate_limit,
            )
            print_statistics(stats, "Outcome Prices")
            total_updated += stats.get("outcomes_updated", 0)
        
        if total_updated > 0:
            print(f"\n✅ SUCCESS: {total_updated:,} records updated")
        else:
            print("\n⚠️  No records updated (may already be synced)")
        
        return 0
        
    except KeyboardInterrupt:
        print("\nStopped by user")
        return 1
    except Exception as e:
        print(f"\n❌ Error: {e}", file=sys.stderr)
        logger.error("sync_failed", error=str(e), exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
