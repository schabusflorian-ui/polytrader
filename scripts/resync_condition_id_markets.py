#!/usr/bin/env python3
"""
Migration script to fix markets with condition_id stored as primary key.

This script:
1. Finds all markets where id LIKE '0x%' (condition_id stored as primary key)
2. Looks up each market on Gamma API by slug to get the correct numeric ID
3. Inserts new row with numeric id, updates all FK references, deletes old row (no FK violation)

Usage:
    # Dry run (count records, no changes)
    python scripts/resync_condition_id_markets.py --dry-run

    # Migrate a single market for testing
    python scripts/resync_condition_id_markets.py --test-single

    # Full migration (with confirmation)
    python scripts/resync_condition_id_markets.py --migrate

    # Resume from specific offset
    python scripts/resync_condition_id_markets.py --migrate --offset 1000

Verification after migration:
    SELECT COUNT(*) FROM markets WHERE id LIKE '0x%';  -- expect 0 (or only skipped)
    Spot-check: a few migrated slugs have numeric id and condition_id set.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import text

# Add project root to path
sys.path.insert(0, str(__file__).rsplit("/scripts/", 1)[0] + "/src")

from polytrader.core.logging import get_logger
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.data.storage import get_database

logger = get_logger(__name__)


@dataclass
class MigrationStats:
    """Statistics from migration run."""

    total_to_migrate: int = 0
    migrated: int = 0
    skipped_no_slug: int = 0
    skipped_not_found: int = 0
    skipped_duplicate: int = 0
    errors: int = 0
    elapsed_seconds: float = 0.0


# Tables with FK references to markets.id (must match market_repository._TABLES_WITH_MARKET_ID_FK).
# Missing tables are skipped per env via try/except in migrate_single_market.
FK_TABLES = [
    ("outcomes", "market_id"),
    ("orderbook_snapshots", "market_id"),
    ("ohlcv_bars", "market_id"),
    ("orders", "market_id"),
    ("positions", "market_id"),
    ("trades", "market_id"),
    ("signals", "market_id"),
    ("strategy_results", "market_id"),
    ("strategy_executions", "market_id"),
    ("kelly_bet_sizing_history", "market_id"),
    ("market_metrics", "market_id"),
    ("unified_signals", "market_id"),
    ("news_events", "market_id"),
    ("social_sentiment", "market_id"),
    ("cross_platform_prices", "polymarket_market_id"),
    ("market_intelligence", "market_id"),
    ("trading_opportunities", "market_id"),
    ("risk_controls", "market_id"),
    ("trader_market_activity", "market_id"),
    ("market_success_metrics", "market_id"),
    ("market_flow_metrics", "market_id"),
    ("cross_market_correlations", "market_id_1"),
    ("cross_market_correlations", "market_id_2"),
    ("whale_alerts", "market_id"),
    ("bet_clv_tracking", "market_id"),
    ("bet_results", "market_id"),
    ("strategy_predictions", "market_id"),
    ("active_positions", "market_id"),
]


async def get_condition_id_markets(
    db, limit: int = 100, offset: int = 0
) -> list[tuple[str, str, str]]:
    """Get markets with condition_id as primary key.

    Returns:
        List of (id, condition_id, slug) tuples.
    """
    async with db.async_session() as session:
        result = await session.execute(
            text("""
                SELECT id, condition_id, slug
                FROM markets
                WHERE id LIKE '0x%'
                ORDER BY created_at
                LIMIT :limit OFFSET :offset
            """),
            {"limit": limit, "offset": offset},
        )
        return [(row[0], row[1], row[2]) for row in result.fetchall()]


async def count_condition_id_markets(db) -> dict:
    """Count markets with condition_id as primary key."""
    async with db.async_session() as session:
        # Total count
        result = await session.execute(
            text("SELECT COUNT(*) FROM markets WHERE id LIKE '0x%'")
        )
        total = result.scalar()

        # Count with slugs
        result = await session.execute(
            text("""
                SELECT COUNT(*) FROM markets
                WHERE id LIKE '0x%' AND slug IS NOT NULL AND slug != ''
            """)
        )
        with_slug = result.scalar()

        # Count by status
        result = await session.execute(
            text("""
                SELECT status, COUNT(*) as cnt
                FROM markets
                WHERE id LIKE '0x%'
                GROUP BY status
            """)
        )
        by_status = {row[0]: row[1] for row in result.fetchall()}

        return {
            "total": total,
            "with_slug": with_slug,
            "without_slug": total - with_slug,
            "by_status": by_status,
        }


async def check_numeric_id_exists(db, numeric_id: str) -> bool:
    """Check if a numeric ID already exists in the markets table."""
    async with db.async_session() as session:
        result = await session.execute(
            text("SELECT 1 FROM markets WHERE id = :id LIMIT 1"),
            {"id": numeric_id},
        )
        return result.scalar() is not None


async def migrate_single_market(
    db,
    gamma_client: GammaClient,
    old_id: str,
    condition_id: str,
    slug: str,
    dry_run: bool = False,
) -> dict:
    """Migrate a single market from condition_id to numeric ID.

    Migration strategy (temp slug approach to handle FK constraints):
    1. Create new market with temp slug (avoids unique constraint)
    2. Update all FK references to point to new market
    3. Delete old market (no cascade since FKs now point to new market)
    4. Update new market's slug to original

    Args:
        db: Database instance.
        gamma_client: Gamma API client.
        old_id: Current market ID (condition_id format).
        condition_id: The condition ID.
        slug: Market slug for API lookup.
        dry_run: If True, don't make changes.

    Returns:
        Dict with status and details.
    """
    # Skip if no slug
    if not slug:
        return {"status": "skipped", "reason": "no_slug", "old_id": old_id}

    # Look up market by slug
    market_data = gamma_client.get_market_by_slug(slug, use_cache=False)
    if not market_data:
        return {"status": "skipped", "reason": "not_found", "old_id": old_id, "slug": slug}

    numeric_id = str(market_data.get("id"))
    api_condition_id = market_data.get("conditionId", "")

    # Skip if the API returned a condition_id format (shouldn't happen)
    if numeric_id.startswith("0x"):
        return {
            "status": "skipped",
            "reason": "api_returned_condition_id",
            "old_id": old_id,
            "api_id": numeric_id,
        }

    # Check if numeric ID already exists (would be a duplicate)
    if await check_numeric_id_exists(db, numeric_id):
        return {
            "status": "skipped",
            "reason": "duplicate",
            "old_id": old_id,
            "numeric_id": numeric_id,
            "slug": slug,
        }

    if dry_run:
        return {
            "status": "would_migrate",
            "old_id": old_id,
            "new_id": numeric_id,
            "condition_id": api_condition_id,
            "slug": slug,
        }

    # Perform migration using temp slug strategy
    temp_slug = f"__temp__{slug}"

    async with db.async_session() as session:
        async with session.begin():
            # Step 1: Create new market with temp slug (avoids unique constraint)
            await session.execute(
                text("""
                    INSERT INTO markets (
                        id, slug, question, description, category, status,
                        market_type, start_date, end_date, resolution_date,
                        resolved_outcome_id, volume_total, volume_24h, liquidity,
                        condition_id, created_at, updated_at
                    )
                    SELECT
                        :new_id, :temp_slug, question, description, category, status,
                        market_type, start_date, end_date, resolution_date,
                        resolved_outcome_id, volume_total, volume_24h, liquidity,
                        :condition_id, created_at, NOW()
                    FROM markets WHERE id = :old_id
                """),
                {
                    "new_id": numeric_id,
                    "temp_slug": temp_slug,
                    "condition_id": api_condition_id,
                    "old_id": old_id,
                },
            )

            # Step 2: Update FK references to point to new market
            for table, column in FK_TABLES:
                try:
                    await session.execute(
                        text(f"UPDATE {table} SET {column} = :new_id WHERE {column} = :old_id"),
                        {"new_id": numeric_id, "old_id": old_id},
                    )
                except Exception as e:
                    # Table might not exist or have no matching rows - that's OK
                    logger.debug(
                        "fk_update_skipped",
                        table=table,
                        error=str(e),
                    )

            # Step 3: Delete old market (no cascade since FKs now point to new market)
            await session.execute(
                text("DELETE FROM markets WHERE id = :old_id"),
                {"old_id": old_id},
            )

            # Step 4: Update new market's slug to original
            await session.execute(
                text("UPDATE markets SET slug = :slug WHERE id = :new_id"),
                {"slug": slug, "new_id": numeric_id},
            )

    return {
        "status": "migrated",
        "old_id": old_id,
        "new_id": numeric_id,
        "condition_id": api_condition_id,
        "slug": slug,
    }


async def run_dry_run(db) -> MigrationStats:
    """Run dry run to count and analyze markets to migrate."""
    print("\n=== DRY RUN ===\n")

    counts = await count_condition_id_markets(db)
    print(f"Total markets with condition_id as primary key: {counts['total']}")
    print(f"  - With slug (can migrate): {counts['with_slug']}")
    print(f"  - Without slug (cannot migrate): {counts['without_slug']}")
    print(f"\nBy status:")
    for status, count in counts["by_status"].items():
        print(f"  - {status}: {count}")

    stats = MigrationStats(
        total_to_migrate=counts["with_slug"],
        skipped_no_slug=counts["without_slug"],
    )

    # Sample a few to verify slug lookups work
    print("\n--- Testing sample lookups ---")
    gamma_client = GammaClient()
    try:
        markets = await get_condition_id_markets(db, limit=5)
        for old_id, condition_id, slug in markets:
            result = await migrate_single_market(
                db, gamma_client, old_id, condition_id, slug, dry_run=True
            )
            print(f"  {slug[:50]}... -> {result['status']}")
            if result["status"] == "would_migrate":
                print(f"    old: {result['old_id'][:30]}... -> new: {result['new_id']}")
    finally:
        gamma_client.close()

    return stats


async def run_test_single(db) -> None:
    """Test migration with a single market."""
    print("\n=== TEST SINGLE MARKET ===\n")

    markets = await get_condition_id_markets(db, limit=1)
    if not markets:
        print("No markets to migrate!")
        return

    old_id, condition_id, slug = markets[0]
    print(f"Testing migration of:")
    print(f"  ID: {old_id}")
    print(f"  Condition ID: {condition_id}")
    print(f"  Slug: {slug}")
    print()

    gamma_client = GammaClient()
    try:
        # First do a dry run
        result = await migrate_single_market(
            db, gamma_client, old_id, condition_id, slug, dry_run=True
        )
        print(f"Dry run result: {result}")

        if result["status"] != "would_migrate":
            print(f"Cannot migrate: {result['reason']}")
            return

        # Ask for confirmation
        confirm = input("\nProceed with actual migration? [y/N]: ")
        if confirm.lower() != "y":
            print("Aborted.")
            return

        # Actually migrate
        result = await migrate_single_market(
            db, gamma_client, old_id, condition_id, slug, dry_run=False
        )
        print(f"Migration result: {result}")

        # Verify
        async with db.async_session() as session:
            verify = await session.execute(
                text("SELECT id, condition_id, slug FROM markets WHERE slug = :slug"),
                {"slug": slug},
            )
            row = verify.fetchone()
            print(f"\nVerification:")
            print(f"  New ID: {row[0]}")
            print(f"  Condition ID: {row[1]}")
            print(f"  Slug: {row[2]}")

    finally:
        gamma_client.close()


async def run_migration(
    db,
    batch_size: int = 50,
    offset: int = 0,
    delay_between_batches: float = 1.0,
) -> MigrationStats:
    """Run full migration."""
    print("\n=== FULL MIGRATION ===\n")

    counts = await count_condition_id_markets(db)
    total = counts["total"]
    print(f"Total markets to migrate: {total}")
    print(f"Starting from offset: {offset}")
    print()

    confirm = input("Proceed with migration? [y/N]: ")
    if confirm.lower() != "y":
        print("Aborted.")
        return MigrationStats()

    stats = MigrationStats(total_to_migrate=total)
    start_time = time.time()

    gamma_client = GammaClient()
    try:
        current_offset = offset
        while True:
            markets = await get_condition_id_markets(db, limit=batch_size, offset=current_offset)
            if not markets:
                break

            print(f"\nProcessing batch at offset {current_offset} ({len(markets)} markets)...")

            for old_id, condition_id, slug in markets:
                try:
                    result = await migrate_single_market(
                        db, gamma_client, old_id, condition_id, slug, dry_run=False
                    )

                    if result["status"] == "migrated":
                        stats.migrated += 1
                        if stats.migrated % 100 == 0:
                            elapsed = time.time() - start_time
                            rate = stats.migrated / elapsed if elapsed > 0 else 0
                            print(
                                f"  Progress: {stats.migrated}/{total} migrated "
                                f"({rate:.1f}/sec)"
                            )
                    elif result["status"] == "skipped":
                        reason = result.get("reason", "unknown")
                        if reason == "no_slug":
                            stats.skipped_no_slug += 1
                        elif reason == "not_found":
                            stats.skipped_not_found += 1
                        elif reason == "duplicate":
                            stats.skipped_duplicate += 1
                            logger.warning(
                                "duplicate_found",
                                old_id=old_id[:30],
                                numeric_id=result.get("numeric_id"),
                                slug=slug[:50] if slug else None,
                            )

                except Exception as e:
                    stats.errors += 1
                    logger.error(
                        "migration_error",
                        old_id=old_id[:30],
                        error=str(e),
                        exc_info=True,
                    )

            current_offset += len(markets)

            # Check if there are more to process
            remaining = await count_condition_id_markets(db)
            if remaining["total"] == 0:
                break

            # Rate limiting delay
            await asyncio.sleep(delay_between_batches)

    finally:
        gamma_client.close()

    stats.elapsed_seconds = time.time() - start_time
    return stats


def print_stats(stats: MigrationStats) -> None:
    """Print migration statistics."""
    print("\n=== MIGRATION STATISTICS ===")
    print(f"Total to migrate: {stats.total_to_migrate}")
    print(f"Successfully migrated: {stats.migrated}")
    print(f"Skipped (no slug): {stats.skipped_no_slug}")
    print(f"Skipped (not found): {stats.skipped_not_found}")
    print(f"Skipped (duplicate): {stats.skipped_duplicate}")
    print(f"Errors: {stats.errors}")
    if stats.elapsed_seconds > 0:
        print(f"Elapsed time: {stats.elapsed_seconds:.1f} seconds")
        rate = stats.migrated / stats.elapsed_seconds if stats.elapsed_seconds > 0 else 0
        print(f"Migration rate: {rate:.1f} markets/sec")


async def main():
    parser = argparse.ArgumentParser(description="Migrate condition_id markets to numeric IDs")
    parser.add_argument("--dry-run", action="store_true", help="Count records without making changes")
    parser.add_argument("--test-single", action="store_true", help="Test migration with a single market")
    parser.add_argument("--migrate", action="store_true", help="Run full migration")
    parser.add_argument("--batch-size", type=int, default=50, help="Batch size for migration")
    parser.add_argument("--offset", type=int, default=0, help="Starting offset")
    parser.add_argument("--delay", type=float, default=1.0, help="Delay between batches (seconds)")

    args = parser.parse_args()

    if not any([args.dry_run, args.test_single, args.migrate]):
        parser.print_help()
        print("\nPlease specify one of: --dry-run, --test-single, or --migrate")
        sys.exit(1)

    db = get_database()

    try:
        if args.dry_run:
            stats = await run_dry_run(db)
            print_stats(stats)
        elif args.test_single:
            await run_test_single(db)
        elif args.migrate:
            stats = await run_migration(
                db,
                batch_size=args.batch_size,
                offset=args.offset,
                delay_between_batches=args.delay,
            )
            print_stats(stats)
    finally:
        pass  # Database cleanup handled by context manager


if __name__ == "__main__":
    asyncio.run(main())
