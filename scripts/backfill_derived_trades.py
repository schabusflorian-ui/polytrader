#!/usr/bin/env python3
"""
Backfill Derived Trades from Whale Position Snapshots.

This script processes all historical whale position snapshots and derives
trade history (entries/exits) from consecutive snapshot comparisons.

Usage:
    # Run full backfill
    python scripts/backfill_derived_trades.py

    # Dry run (show what would be done)
    python scripts/backfill_derived_trades.py --dry-run

    # Backfill specific whale
    python scripts/backfill_derived_trades.py --whale 0x1234...

    # Limit to recent snapshots
    python scripts/backfill_derived_trades.py --days 30
"""

import argparse
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database
from polytrader.core.logging import setup_logging, get_logger
from polytrader.analytics.factors.whale_trade_deriver import WhaleTradeDeriver

logger = get_logger(__name__)


async def get_snapshot_stats(session) -> dict:
    """Get statistics about existing snapshots."""
    from sqlalchemy import text

    stats = {}

    # Total snapshots
    result = await session.execute(text("SELECT COUNT(*) FROM whale_position_snapshots"))
    stats["total_snapshots"] = result.scalar()

    # Unique whales
    result = await session.execute(text("SELECT COUNT(DISTINCT whale_address) FROM whale_position_snapshots"))
    stats["unique_whales"] = result.scalar()

    # Date range
    result = await session.execute(text("""
        SELECT MIN(snapshot_timestamp), MAX(snapshot_timestamp)
        FROM whale_position_snapshots
    """))
    row = result.fetchone()
    stats["first_snapshot"] = row[0]
    stats["last_snapshot"] = row[1]

    # Existing derived trades
    result = await session.execute(text("SELECT COUNT(*) FROM whale_derived_trades"))
    stats["existing_derived_trades"] = result.scalar()

    return stats


async def run_backfill(
    whale_address: str = None,
    days: int = None,
    dry_run: bool = False,
) -> dict:
    """Run the backfill process.

    Args:
        whale_address: Specific whale to process (None for all).
        days: Limit to snapshots from last N days (None for all).
        dry_run: If True, show what would be done without making changes.

    Returns:
        Statistics dictionary.
    """
    database = get_database()

    stats = {
        "start_time": datetime.now(timezone.utc).isoformat(),
        "whale_address": whale_address,
        "days": days,
        "dry_run": dry_run,
        "pre_backfill": {},
        "post_backfill": {},
        "derivation_stats": {},
    }

    try:
        async with database.async_session() as session:
            # Get pre-backfill stats
            stats["pre_backfill"] = await get_snapshot_stats(session)

            print(f"\n{'='*60}")
            print("WHALE TRADE BACKFILL")
            print(f"{'='*60}")
            print(f"\nPre-backfill Statistics:")
            print(f"  Total snapshots: {stats['pre_backfill']['total_snapshots']:,}")
            print(f"  Unique whales: {stats['pre_backfill']['unique_whales']}")
            print(f"  Date range: {stats['pre_backfill']['first_snapshot']} to {stats['pre_backfill']['last_snapshot']}")
            print(f"  Existing derived trades: {stats['pre_backfill']['existing_derived_trades']:,}")

            if dry_run:
                print(f"\n[DRY RUN] Would process all snapshots")
                return stats

            # Create deriver
            deriver = WhaleTradeDeriver(session)

            # Determine which whales to process
            if whale_address:
                whales = [whale_address]
            else:
                from sqlalchemy import text
                query = text("SELECT DISTINCT whale_address FROM whale_position_snapshots")
                result = await session.execute(query)
                whales = [row[0] for row in result.fetchall()]

            print(f"\nProcessing {len(whales)} whales...")

            # Run backfill
            if whale_address:
                # Single whale
                since = datetime.now(timezone.utc) - timedelta(days=days) if days else None
                events = await deriver.derive_trades_for_whale(whale_address, since)
                stats["derivation_stats"] = {
                    "whales_processed": 1,
                    "events_detected": len(events),
                    "trades_opened": sum(1 for e in events if e.event_type == "opened"),
                    "trades_closed": sum(1 for e in events if e.event_type == "closed"),
                    "errors": 0,
                }
            else:
                # All whales
                stats["derivation_stats"] = await deriver.backfill_historical_trades(whales)

            # Get post-backfill stats
            stats["post_backfill"] = await get_snapshot_stats(session)

            print(f"\n{'='*60}")
            print("BACKFILL RESULTS")
            print(f"{'='*60}")
            print(f"\nDerivation Statistics:")
            print(f"  Whales processed: {stats['derivation_stats']['whales_processed']}")
            print(f"  Events detected: {stats['derivation_stats']['events_detected']}")
            print(f"  Trades opened: {stats['derivation_stats']['trades_opened']}")
            print(f"  Trades closed: {stats['derivation_stats']['trades_closed']}")
            print(f"  Errors: {stats['derivation_stats']['errors']}")

            print(f"\nPost-backfill Statistics:")
            print(f"  Derived trades: {stats['post_backfill']['existing_derived_trades']:,}")
            print(f"  New trades: {stats['post_backfill']['existing_derived_trades'] - stats['pre_backfill']['existing_derived_trades']:,}")

    finally:
        # Session cleanup is handled by the context manager
        pass

    stats["end_time"] = datetime.now(timezone.utc).isoformat()
    return stats


async def verify_derivation(session) -> dict:
    """Verify derived trades match snapshots."""
    from sqlalchemy import text

    verification = {}

    # Count snapshots with position changes
    result = await session.execute(text("""
        WITH snapshot_changes AS (
            SELECT
                whale_address,
                market_id,
                outcome_id,
                snapshot_timestamp,
                shares,
                LAG(shares) OVER (
                    PARTITION BY whale_address, market_id, outcome_id
                    ORDER BY snapshot_timestamp
                ) as prev_shares
            FROM whale_position_snapshots
        )
        SELECT COUNT(*) FROM snapshot_changes
        WHERE shares != prev_shares OR (prev_shares IS NULL AND shares > 0)
    """))
    verification["expected_events"] = result.scalar()

    # Count derived trade events
    result = await session.execute(text("SELECT COUNT(*) FROM whale_derived_trades"))
    verification["derived_trades"] = result.scalar()

    # Open vs closed
    result = await session.execute(text("""
        SELECT trade_status, COUNT(*)
        FROM whale_derived_trades
        GROUP BY trade_status
    """))
    for row in result.fetchall():
        verification[f"trades_{row[0]}"] = row[1]

    return verification


def main():
    parser = argparse.ArgumentParser(
        description="Backfill derived trades from whale position snapshots"
    )
    parser.add_argument(
        "--whale",
        type=str,
        help="Specific whale address to process",
    )
    parser.add_argument(
        "--days",
        type=int,
        help="Limit to snapshots from last N days",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be done without making changes",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify derived trades after backfill",
    )

    args = parser.parse_args()

    setup_logging()

    stats = asyncio.run(run_backfill(
        whale_address=args.whale,
        days=args.days,
        dry_run=args.dry_run,
    ))

    if args.verify and not args.dry_run:
        print(f"\n{'='*60}")
        print("VERIFICATION")
        print(f"{'='*60}")

        async def verify():
            database = get_database()
            async with database.async_session() as session:
                return await verify_derivation(session)

        verification = asyncio.run(verify())
        print(f"\nVerification Results:")
        for key, value in verification.items():
            print(f"  {key}: {value:,}")


if __name__ == "__main__":
    main()
