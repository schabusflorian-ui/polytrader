#!/usr/bin/env python3
"""
Discover Resolved Markets from Gamma API

This script discovers resolved markets from the Polymarket Gamma API and saves them to the database.
Designed to discover 10,000s of resolved markets for historical backfill.

**Why This is Needed**:
- We only have 910 resolved markets in our database
- Polymarket has been operating for years - should have 10,000s of resolved markets
- We need to discover them from the API before we can backfill historical data

Usage:
    # Discover 10,000 resolved markets
    python scripts/discover_resolved_markets.py --limit 10000
    
    # Discover all resolved markets (with pagination)
    python scripts/discover_resolved_markets.py --all
    
    # Discover with category filter
    python scripts/discover_resolved_markets.py --limit 5000 --category politics
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.models_polymarket import MarketStatus
from polytrader.data.ingestion import MarketDiscoveryService
from polytrader.data.polymarket import GammaClient
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)


class ResolvedMarketDiscovery:
    """Discover resolved markets from Gamma API."""
    
    def __init__(self):
        self.database = get_database()
        self.discovery_service = MarketDiscoveryService()
        self.stats = {
            "total_discovered": 0,
            "total_synced": 0,
            "total_skipped": 0,
            "errors": [],
        }
    
    def discover_resolved_markets(
        self,
        limit: Optional[int] = None,
        category: Optional[str] = None,
        batch_size: int = 100,
    ) -> dict:
        """
        Discover resolved markets from Gamma API.
        
        Args:
            limit: Maximum number of markets to discover (None = all)
            category: Category filter (optional)
            batch_size: Markets to fetch per API call
            
        Returns:
            Statistics dictionary
        """
        logger.info(
            "discovering_resolved_markets",
            limit=limit,
            category=category,
            batch_size=batch_size,
        )
        
        offset = 0
        total_discovered = 0
        consecutive_empty = 0  # Track consecutive empty batches
        
        # Check current count
        with self.database.session() as session:
            current_count = session.execute(
                text("SELECT COUNT(*) FROM markets WHERE status = 'resolved'")
            ).scalar()
            logger.info("current_resolved_count", count=current_count)
        
        while True:
            # Check if we've reached the limit
            if limit and total_discovered >= limit:
                logger.info("reached_limit", limit=limit, discovered=total_discovered)
                break
            
            # Calculate how many to fetch in this batch
            remaining = limit - total_discovered if limit else batch_size
            fetch_count = min(batch_size, remaining) if limit else batch_size
            
            try:
                logger.info(
                    "fetching_resolved_batch",
                    offset=offset,
                    limit=fetch_count,
                    category=category,
                    total_discovered=total_discovered,
                )
                
                # Discover markets with status='resolved' using MarketDiscoveryService
                # Note: MarketDiscoveryService doesn't support offset directly, so we need to
                # use the GammaClient directly for pagination
                from polytrader.data.polymarket import GammaClient
                gamma_client = GammaClient()
                
                # Fetch markets from API
                markets_data = gamma_client.get_markets(
                    status="resolved",
                    category=category,
                    limit=fetch_count,
                    offset=offset,
                )
                
                if not markets_data:
                    consecutive_empty += 1
                    if consecutive_empty >= 3:
                        logger.info("reached_end_of_resolved_markets", total=total_discovered, offset=offset)
                        break
                    offset += fetch_count
                    time.sleep(0.5)
                    continue
                
                consecutive_empty = 0  # Reset counter
                
                # Sync markets to database
                synced = 0
                with self.database.session() as session:
                    market_repo = MarketRepository(session)
                    outcome_repo = OutcomeRepository(session)
                    
                    for event_data in markets_data:
                        # Handle both event and market structures
                        event_markets = event_data.get("markets", [])
                        if not event_markets:
                            event_markets = [event_data]
                        
                        for market_data in event_markets:
                            market_id = market_data.get("id") or market_data.get("event_id")
                            if not market_id:
                                continue
                            
                            # Pre-filter: Only process markets that appear to be resolved
                            # Check for resolution indicators before parsing
                            resolved_outcome_id = market_data.get("resolvedOutcomeId") or market_data.get("resolved_outcome_id")
                            resolution_date = market_data.get("resolutionDate") or market_data.get("resolution_date")
                            status = market_data.get("status")
                            resolved_by = market_data.get("resolvedBy")
                            closed = market_data.get("closed", False)
                            closed_time = market_data.get("closedTime")
                            
                            # Skip if not resolved (no resolution indicators and status not "resolved")
                            # Check same indicators as parse_market() does
                            if not status == "resolved" and not resolved_outcome_id and not resolution_date and not resolved_by and not (closed and closed_time):
                                self.stats["total_skipped"] += 1
                                continue
                            
                            # Check if already exists
                            existing = market_repo.get(market_id)
                            if existing:
                                self.stats["total_skipped"] += 1
                                continue
                            
                            try:
                                # Parse and save market
                                market = gamma_client.parse_market(market_data)
                                
                                # Double-check: Only save if actually resolved
                                if market.status != MarketStatus.RESOLVED:
                                    self.stats["total_skipped"] += 1
                                    continue
                                
                                market_repo.get_or_create(market)
                                
                                # Fetch and sync outcomes
                                outcomes_data = gamma_client.get_market_outcomes(market.id)
                                for outcome_data in outcomes_data:
                                    outcome = gamma_client.parse_outcome(outcome_data, market.id)
                                    outcome_repo.get_or_create(outcome)
                                
                                synced += 1
                            except Exception as e:
                                logger.warning(
                                    "market_sync_failed",
                                    market_id=market_id,
                                    error=str(e),
                                )
                                continue
                    
                    session.commit()
                
                self.stats["total_synced"] += synced
                total_discovered += len(markets_data)  # Count what API returned
                
                logger.info(
                    "batch_discovered",
                    api_returned=len(markets_data),
                    synced=synced,
                    skipped=self.stats["total_skipped"],
                    total_discovered=total_discovered,
                    offset=offset,
                )
                
                # If we got fewer markets than requested, we might be near the end
                if len(markets_data) < fetch_count:
                    consecutive_empty += 1
                    if consecutive_empty >= 2:
                        logger.info("reached_end_of_resolved_markets", total=total_discovered, offset=offset)
                        break
                
                # Increment offset for next batch
                offset += fetch_count
                
                # Rate limiting between batches
                time.sleep(0.5)
                
            except Exception as e:
                logger.error(
                    "batch_discovery_failed",
                    offset=offset,
                    error=str(e),
                    exc_info=True,
                )
                self.stats["errors"].append({
                    "offset": offset,
                    "error": str(e),
                })
                consecutive_empty += 1
                if consecutive_empty >= 3:
                    logger.warning("stopping_after_multiple_errors", offset=offset)
                    break
                # Continue with next batch
                offset += fetch_count
                time.sleep(1.0)  # Longer delay on error
                continue
        
        self.stats["total_discovered"] = total_discovered
        
        # Final count
        with self.database.session() as session:
            final_count = session.execute(
                text("SELECT COUNT(*) FROM markets WHERE status = 'resolved'")
            ).scalar()
            logger.info(
                "discovery_complete",
                initial_count=current_count,
                final_count=final_count,
                newly_discovered=final_count - current_count,
                stats=self.stats,
            )
        
        return self.stats


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Discover resolved markets from Gamma API",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of markets to discover (default: all available)",
    )
    
    parser.add_argument(
        "--all",
        action="store_true",
        help="Discover all resolved markets (uses pagination)",
    )
    
    parser.add_argument(
        "--category",
        type=str,
        default=None,
        help="Filter by category (e.g., 'politics', 'sports', 'crypto')",
    )
    
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Markets to fetch per API call (default: 100)",
    )
    
    args = parser.parse_args()
    
    # If --all, set a high limit (or None for unlimited)
    limit = None if args.all else args.limit
    
    discovery = ResolvedMarketDiscovery()
    
    try:
        stats = discovery.discover_resolved_markets(
            limit=limit,
            category=args.category,
            batch_size=args.batch_size,
        )
        
        print("\n" + "=" * 70)
        print("RESOLVED MARKETS DISCOVERY SUMMARY")
        print("=" * 70)
        print(f"Total Discovered:    {stats['total_discovered']:,}")
        print(f"Total Synced:        {stats['total_synced']:,}")
        print(f"Total Skipped:       {stats['total_skipped']:,}")
        print(f"Errors:              {len(stats['errors'])}")
        print("=" * 70)
        
        # Check final count
        db = get_database()
        with db.session() as session:
            final_count = session.execute(
                text("SELECT COUNT(*) FROM markets WHERE status = 'resolved'")
            ).scalar()
            print(f"\nTotal Resolved Markets in DB: {final_count:,}")
        
        if stats['errors']:
            print(f"\nErrors ({len(stats['errors'])}):")
            for error in stats['errors'][:10]:
                print(f"  - Offset {error['offset']}: {error['error']}")
            if len(stats['errors']) > 10:
                print(f"  ... and {len(stats['errors']) - 10} more errors")
        
        print()
        
        return 0 if len(stats['errors']) == 0 else 1
        
    except KeyboardInterrupt:
        logger.info("discovery_interrupted_by_user")
        print("\n⚠️  Discovery interrupted. Progress saved to database.")
        return 130
    except Exception as e:
        logger.error("discovery_failed", error=str(e), exc_info=True)
        return 1


if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nStopped by user")
        sys.exit(130)
