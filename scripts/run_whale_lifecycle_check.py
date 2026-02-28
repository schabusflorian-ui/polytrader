#!/usr/bin/env python3
"""
Run Whale Lifecycle Check.

This script runs the whale lifecycle manager to:
- Validate whales with sufficient data (5+ trades, 7+ days)
- Remove false positives (quality < 0.25 after 30 days)
- Remove persistent noise (noise tier for 14+ consecutive days)
- Mark inactive whales (no activity for 60+ days)

Usage:
    python scripts/run_whale_lifecycle_check.py

    # Dry run (show what would be done)
    python scripts/run_whale_lifecycle_check.py --dry-run

    # Verbose output
    python scripts/run_whale_lifecycle_check.py --verbose
"""

import argparse
import asyncio
import sys
from pathlib import Path
from datetime import datetime, timezone

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database
from polytrader.core.logging import setup_logging, get_logger
from polytrader.analytics.factors.whale_lifecycle_manager import (
    WhaleLifecycleManager,
    LifecycleCheckResult,
)

logger = get_logger(__name__)


async def get_lifecycle_stats(session) -> dict:
    """Get current whale lifecycle statistics."""
    from sqlalchemy import text

    stats = {}

    # Count by tracking status
    result = await session.execute(text("""
        SELECT tracking_status, COUNT(*) as count
        FROM whale_activity_tiers
        GROUP BY tracking_status
        ORDER BY tracking_status
    """))
    status_counts = {row[0]: row[1] for row in result.fetchall()}
    stats["by_status"] = status_counts
    stats["total"] = sum(status_counts.values())

    # Get recently removed whales
    result = await session.execute(text("""
        SELECT whale_address, removal_reason, updated_at
        FROM whale_activity_tiers
        WHERE tracking_status = 'removed'
        ORDER BY updated_at DESC
        LIMIT 5
    """))
    stats["recently_removed"] = [
        {"address": row[0][:12] + "...", "reason": row[1], "when": str(row[2])[:19]}
        for row in result.fetchall()
    ]

    # Get whales pending validation (have enough data)
    result = await session.execute(text("""
        SELECT COUNT(*)
        FROM whale_activity_tiers wat
        WHERE wat.tracking_status IN ('pending', 'tracking')
          AND EXISTS (
              SELECT 1 FROM whale_derived_trades wdt
              WHERE wdt.whale_address = wat.whale_address
                AND wdt.trade_status = 'closed'
              GROUP BY wdt.whale_address
              HAVING COUNT(*) >= 5
          )
          AND wat.tracking_started_at <= NOW() - INTERVAL '7 days'
    """))
    stats["ready_for_validation"] = result.scalar() or 0

    return stats


async def run_lifecycle_check(dry_run: bool = False, verbose: bool = False) -> dict:
    """Run the whale lifecycle check.

    Args:
        dry_run: If True, show what would be done without making changes.
        verbose: If True, show detailed per-whale results.

    Returns:
        Statistics dictionary.
    """
    database = get_database()

    stats = {
        "start_time": datetime.now(timezone.utc).isoformat(),
        "dry_run": dry_run,
        "pre_check": {},
        "post_check": {},
        "results": [],
    }

    try:
        async with database.async_session() as session:
            # Get pre-check stats
            stats["pre_check"] = await get_lifecycle_stats(session)

            print(f"\n{'='*70}")
            print("WHALE LIFECYCLE CHECK")
            print(f"{'='*70}")
            print(f"\nPre-check Statistics:")
            print(f"  Total whales: {stats['pre_check']['total']}")
            for status, count in stats["pre_check"]["by_status"].items():
                print(f"    - {status}: {count}")
            print(f"  Ready for validation: {stats['pre_check']['ready_for_validation']}")

            if stats["pre_check"]["recently_removed"]:
                print(f"\nRecently removed whales:")
                for r in stats["pre_check"]["recently_removed"]:
                    print(f"    {r['address']} | {r['reason']} | {r['when']}")

            if dry_run:
                print(f"\n[DRY RUN] Would check {stats['pre_check']['total']} whales")
                # Still run the checks but don't commit
                manager = WhaleLifecycleManager(session)

                # We can't easily do a dry run with the current implementation
                # so we just report what's ready for action
                print(f"\n{'='*70}")
                print("DRY RUN - WHALES READY FOR ACTION")
                print(f"{'='*70}")

                # Get whales that might be validated
                from sqlalchemy import text
                result = await session.execute(text("""
                    SELECT
                        wat.whale_address,
                        wat.tracking_status,
                        wat.tracking_started_at,
                        wat.last_activity_timestamp,
                        COUNT(wdt.id) FILTER (WHERE wdt.trade_status = 'closed') as closed_trades
                    FROM whale_activity_tiers wat
                    LEFT JOIN whale_derived_trades wdt ON wat.whale_address = wdt.whale_address
                    WHERE wat.tracking_status IN ('pending', 'tracking', 'validated')
                    GROUP BY wat.whale_address, wat.tracking_status, wat.tracking_started_at, wat.last_activity_timestamp
                    ORDER BY wat.tracking_started_at ASC
                    LIMIT 20
                """))

                now = datetime.now(timezone.utc)
                for row in result.fetchall():
                    addr = row[0][:12] + "..."
                    status = row[1]
                    started = row[2]
                    last_activity = row[3]
                    closed_trades = row[4] or 0

                    days_tracked = (now - started).days if started else 0
                    days_inactive = (now - last_activity).days if last_activity else days_tracked

                    can_validate = closed_trades >= 5 and days_tracked >= 7
                    might_remove = days_tracked >= 30
                    might_inactive = days_inactive >= 60

                    action = "none"
                    if might_inactive:
                        action = "INACTIVE"
                    elif can_validate and status != "validated":
                        action = "VALIDATE"
                    elif might_remove:
                        action = "CHECK_QUALITY"

                    if verbose or action != "none":
                        print(f"  {addr} | {status:10} | {closed_trades:3} trades | {days_tracked:3}d tracked | {days_inactive:3}d inactive | -> {action}")

                return stats

            # Run actual lifecycle check
            print(f"\n{'='*70}")
            print("RUNNING LIFECYCLE CHECK")
            print(f"{'='*70}")

            manager = WhaleLifecycleManager(session)
            results = await manager.run_lifecycle_check()

            # Process results
            actions = {"validated": 0, "removed": 0, "marked_inactive": 0, "none": 0}
            for result in results:
                actions[result.action_taken] = actions.get(result.action_taken, 0) + 1

                if verbose or result.action_taken != "none":
                    addr = result.whale_address[:12] + "..."
                    print(f"  {addr} | {result.previous_status:10} -> {result.new_status:10} | {result.action_taken}")
                    if result.reason:
                        print(f"              Reason: {result.reason}")

            stats["results"] = [
                {
                    "address": r.whale_address[:12] + "...",
                    "action": r.action_taken,
                    "reason": r.reason,
                }
                for r in results
                if r.action_taken != "none"
            ]

            print(f"\n{'='*70}")
            print("LIFECYCLE CHECK RESULTS")
            print(f"{'='*70}")
            print(f"\nSummary:")
            print(f"  Total checked: {len(results)}")
            print(f"  Validated: {actions['validated']}")
            print(f"  Removed: {actions['removed']}")
            print(f"  Marked inactive: {actions['marked_inactive']}")
            print(f"  No action: {actions['none']}")

            # Get post-check stats
            stats["post_check"] = await get_lifecycle_stats(session)

            print(f"\nPost-check Statistics:")
            print(f"  Total whales: {stats['post_check']['total']}")
            for status, count in stats["post_check"]["by_status"].items():
                print(f"    - {status}: {count}")

    except Exception as e:
        logger.error("lifecycle_check_failed", error=str(e))
        raise

    stats["end_time"] = datetime.now(timezone.utc).isoformat()
    return stats


def main():
    parser = argparse.ArgumentParser(
        description="Run whale lifecycle check (false positive removal)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be done without making changes",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show detailed per-whale results",
    )

    args = parser.parse_args()

    setup_logging()

    stats = asyncio.run(run_lifecycle_check(
        dry_run=args.dry_run,
        verbose=args.verbose,
    ))

    if not args.dry_run:
        removed_count = len([r for r in stats.get("results", []) if r["action"] == "removed"])
        validated_count = len([r for r in stats.get("results", []) if r["action"] == "validated"])
        print(f"\nDone! Validated: {validated_count}, Removed: {removed_count}")


if __name__ == "__main__":
    main()
