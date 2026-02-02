#!/usr/bin/env python3
"""
Discover new/current markets from Gamma API.

This script discovers open markets and syncs them to the database.
It's designed to run periodically to keep the database up-to-date with new markets.

Usage:
    python scripts/discover_new_markets.py --limit 1000 --incremental
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.ingestion import MarketDiscoveryService

setup_logging()
logger = get_logger(__name__)


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Discover new/current markets from Gamma API"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=1000,
        help="Maximum number of markets to discover (default: 1000). Uses pagination internally."
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Number of markets per API call (default: 100)"
    )
    parser.add_argument(
        "--incremental",
        action="store_true",
        default=True,
        help="Only discover markets not already in database (default: True)"
    )
    parser.add_argument(
        "--status",
        type=str,
        default="open",
        choices=["open", "closed", "resolved"],
        help="Market status to discover (default: open)"
    )
    parser.add_argument(
        "--category",
        type=str,
        default=None,
        help="Category filter (optional)"
    )
    parser.add_argument(
        "--prioritize-date-ranges",
        action="store_true",
        default=True,
        help="Prioritize date ranges with low coverage (default: True)"
    )
    parser.add_argument(
        "--no-prioritize-date-ranges",
        dest="prioritize_date_ranges",
        action="store_false",
        help="Disable date range prioritization"
    )
    parser.add_argument(
        "--prioritize-missing-condition-id",
        action="store_true",
        default=True,
        help="Prioritize markets missing condition_id (default: True)"
    )
    parser.add_argument(
        "--no-prioritize-missing-condition-id",
        dest="prioritize_missing_condition_id",
        action="store_false",
        help="Disable condition_id prioritization"
    )
    
    args = parser.parse_args()
    
    logger.info(
        "starting_market_discovery",
        limit=args.limit,
        incremental=args.incremental,
        status=args.status,
        category=args.category,
        prioritize_date_ranges=args.prioritize_date_ranges,
        prioritize_missing_condition_id=args.prioritize_missing_condition_id,
    )
    
    discovery_service = MarketDiscoveryService()
    
    try:
        count = discovery_service.discover_markets(
            status=args.status,
            category=args.category,
            limit=args.batch_size,  # Batch size per API call
            incremental=args.incremental,
            max_markets=args.limit,  # Total markets to discover (uses pagination)
            offset=0,
            prioritize_date_ranges=args.prioritize_date_ranges,
            prioritize_missing_condition_id=args.prioritize_missing_condition_id,
        )
        
        logger.info(
            "market_discovery_completed",
            markets_discovered=count,
            limit=args.limit
        )
        
        print(f"\n✅ Market Discovery Complete")
        print(f"   Markets discovered: {count}")
        print(f"   Limit: {args.limit}")
        print(f"   Incremental: {args.incremental}")
        print(f"   Date Range Prioritization: {args.prioritize_date_ranges}")
        print(f"   Condition ID Prioritization: {args.prioritize_missing_condition_id}")
        
    except Exception as e:
        logger.error(
            "market_discovery_failed",
            error=str(e),
            exc_info=True
        )
        print(f"\n❌ Market Discovery Failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
