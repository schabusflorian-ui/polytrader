#!/usr/bin/env python3
"""
Hourly New Market Discovery Script

Proactively discovers all new markets from Gamma API, even before they have trades.
Complements the trade-based discovery in collect_trades_to_db.py.

Usage:
    python3 scripts/discover_new_markets_hourly.py [--limit LIMIT] [--categories CATS]

Examples:
    python3 scripts/discover_new_markets_hourly.py
    python3 scripts/discover_new_markets_hourly.py --limit 1000
    python3 scripts/discover_new_markets_hourly.py --categories "Politics,Sports"
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database, MarketRepository
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.data.ingestion.market_discovery import MarketDiscoveryService

logger = get_logger(__name__)


def discover_new_markets(
    limit: int = 1000,
    categories: Optional[List[str]] = None
) -> Dict[str, int]:
    """
    Discover new markets from Gamma API.
    
    Args:
        limit: Maximum number of markets to fetch from API
        categories: Optional list of categories to focus on
        
    Returns:
        Dictionary with discovery statistics
    """
    stats = {
        "api_markets_fetched": 0,
        "existing_markets": 0,
        "new_markets_discovered": 0,
        "markets_synced": 0,
        "errors": 0,
    }
    
    db = get_database()
    gamma_client = GammaClient()
    
    try:
        logger.info("starting_discovery", limit=limit, categories=categories)
        
        # Get existing market IDs from database
        logger.info("fetching_existing_markets")
        with db.session() as session:
            market_repo = MarketRepository(session)
            # Get all markets (use very high limit since list_open doesn't have no-limit option)
            existing_markets = market_repo.list_open(limit=100000)
            existing_market_ids = {m.id for m in existing_markets}
            stats["existing_markets"] = len(existing_market_ids)
        
        logger.info(
            "existing_markets_loaded",
            count=len(existing_market_ids)
        )
        
        # Fetch markets from Gamma API
        logger.info("fetching_markets_from_api", limit=limit)
        
        if categories:
            # Fetch by category
            markets_data = []
            for category in categories:
                logger.info("fetching_category", category=category)
                data = gamma_client.get_markets(
                    limit=limit // len(categories),
                    status='open'  # Only open markets
                )
                markets_data.extend(data)
        else:
            # Fetch all open markets
            markets_data = gamma_client.get_markets(
                limit=limit,
                status='open'  # Only open markets
            )
        
        logger.info("markets_data_fetched", count=len(markets_data))
        
        # Parse market data into Market objects
        api_markets = []
        for market_data in markets_data:
            try:
                # Gamma API returns events, extract market from event
                event_markets = market_data.get("markets", [])
                if not event_markets:
                    # If no markets in event, treat event as market
                    event_markets = [market_data]
                
                for market_dict in event_markets:
                    market = gamma_client.parse_market(market_dict)
                    api_markets.append(market)
            except Exception as e:
                logger.warning("market_parse_failed", error=str(e))
                continue
        
        stats["api_markets_fetched"] = len(api_markets)
        logger.info("markets_parsed", count=len(api_markets))
        
        # Find new markets (not in database)
        new_markets = [
            market for market in api_markets
            if market.id not in existing_market_ids
        ]
        
        stats["new_markets_discovered"] = len(new_markets)
        logger.info("new_markets_found", count=len(new_markets))
        
        if not new_markets:
            logger.info("no_new_markets")
            return stats
        
        # Sync new markets to database
        logger.info("syncing_new_markets", count=len(new_markets))
        
        with db.session() as session:
            discovery_service = MarketDiscoveryService(session)
            
            for i, market in enumerate(new_markets, 1):
                try:
                    logger.info(
                        "syncing_market",
                        market_id=market.id,
                        question=market.question[:50] if market.question else "N/A",
                        progress=f"{i}/{len(new_markets)}"
                    )
                    
                    # Sync market and its outcomes
                    discovery_service.sync_market(market)
                    stats["markets_synced"] += 1
                    
                    if i % 10 == 0:
                        logger.info("sync_progress", synced=i, total=len(new_markets))
                        session.commit()  # Commit periodically
                    
                except Exception as e:
                    logger.error(
                        "market_sync_failed",
                        market_id=market.id,
                        error=str(e)
                    )
                    stats["errors"] += 1
                    continue
            
            # Final commit
            session.commit()
            logger.info("sync_complete", **stats)
        
        return stats
        
    except Exception as e:
        logger.error("discovery_failed", error=str(e), exc_info=True)
        stats["errors"] += 1
        return stats


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Discover new markets from Gamma API",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s
  %(prog)s --limit 500
  %(prog)s --categories "Politics,Sports,Crypto"
  
This script complements trade-based discovery by proactively finding
all new markets, even those without trades yet.
        """
    )
    
    parser.add_argument(
        "--limit",
        type=int,
        default=1000,
        help="Maximum number of markets to fetch from API (default: 1000)"
    )
    
    parser.add_argument(
        "--categories",
        type=str,
        help="Comma-separated list of categories to focus on (optional)"
    )
    
    args = parser.parse_args()
    
    # Parse categories
    categories = None
    if args.categories:
        categories = [cat.strip() for cat in args.categories.split(",")]
    
    print("=" * 70)
    print("HOURLY NEW MARKET DISCOVERY")
    print("=" * 70)
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Limit: {args.limit}")
    print(f"Categories: {categories or 'All'}")
    print("=" * 70)
    print()
    
    # Run discovery
    stats = discover_new_markets(limit=args.limit, categories=categories)
    
    # Print results
    print()
    print("=" * 70)
    print("DISCOVERY COMPLETE")
    print("=" * 70)
    print(f"API Markets Fetched: {stats['api_markets_fetched']:,}")
    print(f"Existing Markets in DB: {stats['existing_markets']:,}")
    print(f"New Markets Discovered: {stats['new_markets_discovered']:,}")
    print(f"Markets Synced: {stats['markets_synced']:,}")
    print(f"Errors: {stats['errors']}")
    print("=" * 70)
    
    if stats['new_markets_discovered'] > 0:
        print()
        print(f"✅ {stats['markets_synced']} new markets added to database!")
    else:
        print()
        print("✅ No new markets found (database is up to date)")
    
    # Exit with error code if there were errors
    if stats['errors'] > 0:
        sys.exit(1)
    
    sys.exit(0)


if __name__ == "__main__":
    main()
