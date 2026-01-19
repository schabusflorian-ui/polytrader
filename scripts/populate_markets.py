#!/usr/bin/env python3
"""
Market population script.

Discovers and syncs diverse markets from Polymarket Gamma API to populate the database.
Designed to collect different market types for comprehensive system testing.

Usage:
    python scripts/populate_markets.py [--categories <cat1,cat2>] [--status <open|closed|resolved>] [--limit <n>] [--target-markets <n>] [--batch-size <n>]
"""

from __future__ import annotations

import argparse
import json
import time
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Optional

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.models_polymarket import MarketType
from polytrader.data.ingestion import MarketDiscoveryService
from polytrader.data.polymarket import GammaClient
from polytrader.data.storage import MarketRepository, OutcomeRepository, get_database

setup_logging()
logger = get_logger(__name__)

# Priority categories for diverse market collection
PRIORITY_CATEGORIES = [
    "politics",
    "sports",
    "crypto",
    "business",
    "tech",
    "entertainment",
    "economics",
    "elections",
    "trump",
    "biden",
    "nfl",
    "nba",
    "cryptocurrency",
]


def get_diversity_stats(database) -> dict:
    """Get current diversity statistics from database.

    Args:
        database: Database instance.

    Returns:
        Dictionary with diversity statistics.
    """
    stats = {
        "markets_by_category": defaultdict(int),
        "markets_by_type": defaultdict(int),
        "markets_by_status": defaultdict(int),
        "outcome_counts": defaultdict(int),
        "total_markets": 0,
        "total_outcomes": 0,
    }

    with database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        markets = market_repo.list_open(limit=10000)
        stats["total_markets"] = len(markets)

        for market in markets:
            # Category distribution
            category = market.category or "uncategorized"
            stats["markets_by_category"][category] += 1

            # Type distribution
            market_type = market.market_type or "unknown"
            stats["markets_by_type"][market_type] += 1

            # Status distribution
            status = market.status or "unknown"
            stats["markets_by_status"][status] += 1

            # Outcome counts
            outcomes = outcome_repo.get_by_market(market.id)
            outcome_count = len(outcomes)
            stats["outcome_counts"][outcome_count] += 1
            stats["total_outcomes"] += outcome_count

    return stats


def discover_diverse_markets(
    status: str = "open",
    categories: Optional[list[str]] = None,
    target_markets: int = 150,
    batch_size: int = 20,
    limit_per_category: int = 50,
    rate_limit_delay: float = 0.5,
    progress_file: Optional[Path] = None,
) -> dict:
    """Discover diverse markets across categories and types with progress tracking.

    Args:
        status: Market status filter ('open', 'closed', 'resolved').
        categories: List of categories to fetch (None = priority categories).
        target_markets: Target total number of markets to discover.
        batch_size: Number of markets to process before saving progress.
        limit_per_category: Maximum markets per category.
        rate_limit_delay: Delay between API calls (seconds).
        progress_file: Path to save progress (optional).

    Returns:
        Dictionary with statistics about discovered markets.
    """
    discovery_service = MarketDiscoveryService()
    gamma_client = GammaClient()
    database = get_database()

    # Load progress if resuming
    progress_data = {}
    if progress_file and progress_file.exists():
        try:
            with open(progress_file, "r") as f:
                progress_data = json.load(f)
            logger.info("progress_loaded", file=str(progress_file))
        except Exception as e:
            logger.warning("progress_load_failed", error=str(e))

    processed_categories = set(progress_data.get("processed_categories", []))
    processed_statuses = set(progress_data.get("processed_statuses", []))

    total_synced = progress_data.get("total_synced", 0)
    batch_count = progress_data.get("batch_count", 0)

    stats = {
        "total_synced": total_synced,
        "by_category": defaultdict(int),
        "by_type": defaultdict(int),
        "by_status": defaultdict(int),
        "outcome_counts": defaultdict(int),
    }

    try:
        # Get initial diversity stats
        initial_stats = get_diversity_stats(database)
        total_synced = initial_stats["total_markets"]

        # Get all categories if not specified
        if categories is None:
            logger.info("fetching_categories")
            try:
                categories_data = gamma_client.get_categories()
                all_categories = [
                    cat.get("name") or cat.get("slug")
                    for cat in categories_data
                    if cat.get("name") or cat.get("slug")
                ]

                # Prioritize important categories, then include others
                categories = []
                for cat in PRIORITY_CATEGORIES:
                    if cat in all_categories:
                        categories.append(cat)

                # Add remaining categories
                for cat in all_categories:
                    if cat not in categories:
                        categories.append(cat)

                # Limit to 15 categories for efficiency
                categories = categories[:15]
                logger.info("categories_fetched", count=len(categories), selected=categories[:10])
            except Exception as e:
                logger.warning("categories_fetch_failed", error=str(e))
                categories = PRIORITY_CATEGORIES[:10]

        logger.info(
            "discovery_started",
            status=status,
            categories=len(categories),
            target_markets=target_markets,
            current_markets=total_synced,
        )

        # Discover markets by category
        for category in categories:
            if not category:
                continue

            # Skip if already processed and we have enough markets
            if total_synced >= target_markets:
                logger.info("target_reached", total_synced=total_synced, target=target_markets)
                break

            if category in processed_categories:
                logger.debug("category_already_processed", category=category)
                continue

            try:
                logger.info(
                    "discovering_category",
                    category=category,
                    progress=f"{total_synced}/{target_markets}",
                )

                # Rate limiting
                time.sleep(rate_limit_delay)

                synced_count = discovery_service.discover_markets(
                    status=status,
                    category=category,
                    limit=limit_per_category,
                    incremental=True,
                )

                total_synced += synced_count
                stats["by_category"][category] += synced_count
                processed_categories.add(category)

                logger.info(
                    "category_discovered",
                    category=category,
                    synced_count=synced_count,
                    total_synced=total_synced,
                )

                # Save progress every batch
                batch_count += 1
                if batch_count >= batch_size:
                    _save_progress(
                        progress_file,
                        {
                            "total_synced": total_synced,
                            "processed_categories": list(processed_categories),
                            "processed_statuses": list(processed_statuses),
                            "batch_count": 0,
                        },
                    )
                    batch_count = 0
                    logger.info("progress_saved", total_synced=total_synced)

            except Exception as e:
                logger.error(
                    "category_discovery_failed",
                    category=category,
                    error=str(e),
                    exc_info=True,
                )
                continue

        # Fetch markets with different statuses for diversity (if target not reached)
        if total_synced < target_markets and status == "open":
            for alt_status in ["closed", "resolved"]:
                if total_synced >= target_markets:
                    break

                if alt_status in processed_statuses:
                    continue

                try:
                    logger.info(
                        "discovering_alternative_status",
                        status=alt_status,
                        progress=f"{total_synced}/{target_markets}",
                    )
                    time.sleep(rate_limit_delay)

                    synced_count = discovery_service.discover_markets(
                        status=alt_status,
                        category=None,
                        limit=50,
                        incremental=True,
                    )

                    total_synced += synced_count
                    stats["by_status"][alt_status] += synced_count
                    processed_statuses.add(alt_status)

                    logger.info(
                        "alternative_status_discovered",
                        status=alt_status,
                        synced_count=synced_count,
                        total_synced=total_synced,
                    )
                except Exception as e:
                    logger.error(
                        "alternative_status_discovery_failed",
                        status=alt_status,
                        error=str(e),
                        exc_info=True,
                    )

        # Get final diversity stats
        final_stats = get_diversity_stats(database)
        stats.update(final_stats)
        stats["total_synced"] = final_stats["total_markets"]

        logger.info(
            "discovery_completed",
            total_synced=stats["total_synced"],
            total_outcomes=stats["total_outcomes"],
            categories=len(stats["by_category"]),
        )

        # Save final progress
        if progress_file:
            _save_progress(
                progress_file,
                {
                    "total_synced": stats["total_synced"],
                    "processed_categories": list(processed_categories),
                    "processed_statuses": list(processed_statuses),
                    "batch_count": batch_count,
                },
            )

        return stats

    finally:
        discovery_service.close()
        gamma_client.close()


def _save_progress(progress_file: Optional[Path], data: dict) -> None:
    """Save progress to file.

    Args:
        progress_file: Path to progress file.
        data: Progress data to save.
    """
    if not progress_file:
        return

    try:
        progress_file.parent.mkdir(parents=True, exist_ok=True)
        with open(progress_file, "w") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        logger.warning("progress_save_failed", error=str(e))


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Discover and populate diverse markets from Polymarket Gamma API"
    )
    parser.add_argument(
        "--categories",
        type=str,
        help="Comma-separated list of categories (e.g., 'politics,sports,crypto')",
    )
    parser.add_argument(
        "--status",
        type=str,
        default="open",
        choices=["open", "closed", "resolved"],
        help="Market status filter",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Maximum markets per category",
    )
    parser.add_argument(
        "--target-markets",
        type=int,
        default=150,
        help="Target total number of markets to discover",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=20,
        help="Number of markets to process before saving progress",
    )
    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=0.5,
        help="Delay between API calls (seconds)",
    )
    parser.add_argument(
        "--progress-file",
        type=str,
        help="Path to progress file for resumability",
    )

    args = parser.parse_args()

    # Parse categories
    categories = None
    if args.categories:
        categories = [c.strip() for c in args.categories.split(",")]

    # Parse progress file
    progress_file = None
    if args.progress_file:
        progress_file = Path(args.progress_file)

    # Discover markets
    stats = discover_diverse_markets(
        status=args.status,
        categories=categories,
        target_markets=args.target_markets,
        batch_size=args.batch_size,
        limit_per_category=args.limit,
        rate_limit_delay=args.rate_limit_delay,
        progress_file=progress_file,
    )

    # Print summary
    print("\n" + "=" * 70)
    print("MARKET DISCOVERY SUMMARY")
    print("=" * 70)
    print(f"Total Markets: {stats['total_synced']}")
    print(f"Total Outcomes: {stats['total_outcomes']}")
    print(f"\nBy Category (top 10):")
    for category, count in sorted(stats["by_category"].items(), key=lambda x: -x[1])[:10]:
        print(f"  {category}: {count}")
    print(f"\nBy Type:")
    for market_type, count in sorted(stats["by_type"].items(), key=lambda x: -x[1]):
        print(f"  {market_type}: {count}")
    print(f"\nBy Status:")
    for status, count in sorted(stats["by_status"].items(), key=lambda x: -x[1]):
        print(f"  {status}: {count}")
    print(f"\nOutcome Distribution:")
    for outcome_count, market_count in sorted(stats["outcome_counts"].items()):
        print(f"  {outcome_count} outcomes: {market_count} markets")
    print("=" * 70 + "\n")

    logger.info("script_completed", stats=stats)


if __name__ == "__main__":
    main()
