#!/usr/bin/env python3
"""
Initialize Curated Whales into Tracking System.

This script loads all whales from curated_whales.py into the whale_activity_tiers
table so they can be actively monitored.

Usage:
    python scripts/initialize_curated_whales.py

    # Dry run (show what would be done)
    python scripts/initialize_curated_whales.py --dry-run
"""

import argparse
import asyncio
import sys
from pathlib import Path

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database
from polytrader.core.logging import setup_logging, get_logger
from polytrader.analytics.factors.whale_activity_tracker import WhaleActivityTracker
from polytrader.analytics.factors.curated_whales import (
    get_all_whale_addresses,
    get_whale_info,
    KNOWN_WHALES,
    HIGH_PERFORMERS,
)

logger = get_logger(__name__)


async def show_curated_whales():
    """Display all curated whales."""
    all_addresses = get_all_whale_addresses()

    print(f"\n{'='*70}")
    print("CURATED WHALES")
    print(f"{'='*70}")
    print(f"\nTotal curated whales: {len(all_addresses)}")
    print(f"  - KNOWN_WHALES: {len(KNOWN_WHALES)}")
    print(f"  - HIGH_PERFORMERS: {len(HIGH_PERFORMERS)}")

    print(f"\n{'='*70}")
    print("WHALE LIST")
    print(f"{'='*70}")

    for i, address in enumerate(all_addresses, 1):
        info = get_whale_info(address)
        name = info.name if info else "Unknown"
        volume = info.estimated_volume if info else 0
        print(f"{i:2}. {address[:12]}... | {name[:40]:<40} | Vol: ${volume:,.0f}")


async def get_current_tracking_stats(session) -> dict:
    """Get current tracking statistics from database."""
    from sqlalchemy import text

    stats = {}

    # Total tracked whales
    result = await session.execute(text("""
        SELECT COUNT(*) FROM whale_activity_tiers
        WHERE tracking_status IN ('tracking', 'validated', 'pending')
    """))
    stats["tracked_whales"] = result.scalar()

    # By tier
    result = await session.execute(text("""
        SELECT current_tier, COUNT(*) as count
        FROM whale_activity_tiers
        WHERE tracking_status IN ('tracking', 'validated', 'pending')
        GROUP BY current_tier
        ORDER BY current_tier
    """))
    tier_counts = {row[0]: row[1] for row in result.fetchall()}
    stats["tier_1_hot"] = tier_counts.get(1, 0)
    stats["tier_2_warm"] = tier_counts.get(2, 0)
    stats["tier_3_cold"] = tier_counts.get(3, 0)

    # Get addresses already tracked
    result = await session.execute(text("""
        SELECT whale_address FROM whale_activity_tiers
        WHERE tracking_status IN ('tracking', 'validated', 'pending')
    """))
    stats["tracked_addresses"] = {row[0] for row in result.fetchall()}

    return stats


async def run_initialization(dry_run: bool = False) -> dict:
    """Run the whale initialization process.

    Args:
        dry_run: If True, show what would be done without making changes.

    Returns:
        Statistics dictionary.
    """
    database = get_database()

    stats = {
        "dry_run": dry_run,
        "curated_whales": [],
        "pre_init": {},
        "post_init": {},
    }

    try:
        async with database.async_session() as session:
            # Get pre-initialization stats
            stats["pre_init"] = await get_current_tracking_stats(session)

            # Get curated whales
            all_curated = get_all_whale_addresses()
            already_tracked = stats["pre_init"]["tracked_addresses"]

            to_add = [addr for addr in all_curated if addr not in already_tracked]
            already_in = [addr for addr in all_curated if addr in already_tracked]

            print(f"\n{'='*70}")
            print("WHALE INITIALIZATION")
            print(f"{'='*70}")
            print(f"\nPre-initialization Statistics:")
            print(f"  Currently tracked whales: {stats['pre_init']['tracked_whales']}")
            print(f"    - Tier 1 (HOT): {stats['pre_init']['tier_1_hot']}")
            print(f"    - Tier 2 (WARM): {stats['pre_init']['tier_2_warm']}")
            print(f"    - Tier 3 (COLD): {stats['pre_init']['tier_3_cold']}")

            print(f"\nCurated Whales:")
            print(f"  Total in curated list: {len(all_curated)}")
            print(f"  Already tracked: {len(already_in)}")
            print(f"  Need to add: {len(to_add)}")

            if to_add:
                print(f"\n{'='*70}")
                print("WHALES TO ADD")
                print(f"{'='*70}")
                for addr in to_add:
                    info = get_whale_info(addr)
                    name = info.name if info else "Unknown"
                    print(f"  + {addr[:12]}... | {name[:50]}")

            if dry_run:
                print(f"\n[DRY RUN] Would add {len(to_add)} whales to tracking")
                stats["whales_to_add"] = len(to_add)
                return stats

            # Initialize the tracker
            tracker = WhaleActivityTracker(session)
            await tracker.initialize_from_database()

            # Add curated whales
            result = await tracker.initialize_curated_whales()

            # Get post-initialization stats
            stats["post_init"] = await get_current_tracking_stats(session)

            print(f"\n{'='*70}")
            print("INITIALIZATION RESULTS")
            print(f"{'='*70}")
            print(f"\nAdded: {result['added']} whales")
            print(f"Skipped (already tracked): {result['skipped']} whales")
            print(f"Total now tracked: {result['total_tracked']} whales")

            print(f"\nPost-initialization Statistics:")
            print(f"  Total tracked whales: {stats['post_init']['tracked_whales']}")
            print(f"    - Tier 1 (HOT): {stats['post_init']['tier_1_hot']}")
            print(f"    - Tier 2 (WARM): {stats['post_init']['tier_2_warm']}")
            print(f"    - Tier 3 (COLD): {stats['post_init']['tier_3_cold']}")

            stats["result"] = result

    except Exception as e:
        logger.error("initialization_failed", error=str(e))
        raise

    return stats


def main():
    parser = argparse.ArgumentParser(
        description="Initialize curated whales into tracking system"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be done without making changes",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Just list curated whales without initializing",
    )

    args = parser.parse_args()

    setup_logging()

    if args.list:
        asyncio.run(show_curated_whales())
    else:
        stats = asyncio.run(run_initialization(dry_run=args.dry_run))

        if not args.dry_run and "result" in stats:
            print(f"\nDone! All {stats['result']['total_tracked']} curated whales are now in the tracking system.")


if __name__ == "__main__":
    main()
