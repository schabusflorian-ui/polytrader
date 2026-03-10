#!/usr/bin/env python3
"""
Comprehensive cleanup script for invalid market IDs in the database.

This script handles three types of invalid market IDs:
1. Condition IDs (0x...) - Old imports used condition_id as primary key
2. Slug-style IDs (will-donald-trump-...) - Legacy Polymarket format from 2020-2021
3. Old numeric IDs that return 404 - Markets deleted/deprecated on Polymarket

For migrateable markets (have slug, API returns valid numeric ID):
- Updates market.id to correct numeric ID
- Updates all FK references in related tables

For unmigrateable markets:
- If has positions/trades: Mark with resolved_outcome_id='LEGACY_UNMIGRATEABLE'
- If orphaned (no related records): Delete

Usage:
    # Dry run - show counts and sample markets
    python scripts/cleanup_invalid_markets.py --dry-run

    # Test with a single market
    python scripts/cleanup_invalid_markets.py --test-single

    # Full cleanup (with confirmation prompts)
    python scripts/cleanup_invalid_markets.py --cleanup

    # Also verify numeric IDs against API (slower, includes 404 check)
    python scripts/cleanup_invalid_markets.py --cleanup --verify-api

    # Resume from specific offset
    python scripts/cleanup_invalid_markets.py --cleanup --offset 1000
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy import text

# Add project root to path
sys.path.insert(0, str(__file__).rsplit("/scripts/", 1)[0] + "/src")

from polytrader.core.exceptions import DataError, DataNotFoundError
from polytrader.core.logging import get_logger
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.data.storage import get_database

logger = get_logger(__name__)

LEGACY_MARKER = "LEGACY_UNMIGRATEABLE"

# Tables with FK references to markets.id that need updating
FK_TABLES = [
    ("outcomes", "market_id"),
    ("orderbook_snapshots", "market_id"),
    ("ohlcv_bars", "market_id"),
    ("positions", "market_id"),
    ("market_intelligence", "market_id"),
    ("intelligence_history", "market_id"),
    ("market_quality_scores", "market_id"),
    ("trading_opportunities", "market_id"),
    ("intelligence_alerts", "market_id"),
    ("market_lifecycle_state", "market_id"),
]

# Tables to check for related records before deletion
# If a market has any of these, mark as legacy instead of deleting
RELATED_TABLES = [
    ("positions", "market_id"),
    ("trades", "market_id"),
    ("ohlcv_bars", "market_id"),  # Preserve markets with OHLCV data for backtesting
]


@dataclass
class CleanupStats:
    """Statistics from cleanup run."""

    # Counts by type
    condition_id_count: int = 0
    slug_id_count: int = 0
    api_404_count: int = 0

    # Results
    migrated: int = 0
    marked_legacy: int = 0
    deleted: int = 0
    skipped_no_slug: int = 0
    skipped_not_found: int = 0
    skipped_duplicate: int = 0
    skipped_api_invalid: int = 0
    skipped_lock_timeout: int = 0
    errors: int = 0

    elapsed_seconds: float = 0.0

    # Sample data for reporting
    samples: dict = field(default_factory=dict)


async def count_invalid_markets(db) -> dict:
    """Count markets with invalid IDs by type."""
    async with db.async_session() as session:
        # Type 1: Condition IDs (0x...)
        result = await session.execute(
            text("SELECT COUNT(*) FROM markets WHERE id LIKE '0x%'")
        )
        condition_id_count = result.scalar()

        # Type 2: Slug-style IDs (contains hyphens, mostly non-numeric)
        # Pattern: has hyphens and doesn't start with a digit
        result = await session.execute(
            text("""
                SELECT COUNT(*) FROM markets
                WHERE id LIKE '%-%'
                AND id NOT LIKE '0x%'
            """)
        )
        slug_id_count = result.scalar()

        # Count with slugs (can attempt migration)
        result = await session.execute(
            text("""
                SELECT COUNT(*) FROM markets
                WHERE (id LIKE '0x%' OR id LIKE '%-%')
                AND slug IS NOT NULL AND slug != ''
            """)
        )
        with_slug = result.scalar()

        # Count by status for invalid IDs
        result = await session.execute(
            text("""
                SELECT status, COUNT(*) as cnt
                FROM markets
                WHERE id LIKE '0x%' OR id LIKE '%-%'
                GROUP BY status
            """)
        )
        by_status = {row[0]: row[1] for row in result.fetchall()}

        # Total pending resolution checks
        result = await session.execute(
            text("""
                SELECT COUNT(*) FROM markets
                WHERE status IN ('closed', 'resolved')
                AND resolved_outcome_id IS NULL
            """)
        )
        pending_resolution = result.scalar()

        return {
            "condition_id_count": condition_id_count,
            "slug_id_count": slug_id_count,
            "total_invalid": condition_id_count + slug_id_count,
            "with_slug": with_slug,
            "without_slug": (condition_id_count + slug_id_count) - with_slug,
            "by_status": by_status,
            "pending_resolution": pending_resolution,
        }


async def get_invalid_markets(
    db, limit: int = 100, offset: int = 0
) -> list[tuple[str, str, str]]:
    """Get markets with invalid IDs.

    Returns:
        List of (id, condition_id, slug) tuples.
    """
    async with db.async_session() as session:
        result = await session.execute(
            text("""
                SELECT id, condition_id, slug
                FROM markets
                WHERE (id LIKE '0x%' OR id LIKE '%-%')
                AND (resolved_outcome_id IS NULL OR resolved_outcome_id != 'LEGACY_UNMIGRATEABLE')
                ORDER BY created_at
                LIMIT :limit OFFSET :offset
            """),
            {"limit": limit, "offset": offset},
        )
        return [(row[0], row[1], row[2]) for row in result.fetchall()]


async def get_sample_invalid_markets(db, limit: int = 5) -> dict:
    """Get sample invalid markets for display."""
    async with db.async_session() as session:
        # Sample condition IDs
        result = await session.execute(
            text("""
                SELECT id, slug FROM markets
                WHERE id LIKE '0x%'
                LIMIT :limit
            """),
            {"limit": limit},
        )
        condition_samples = [(row[0][:40] + "...", row[1]) for row in result.fetchall()]

        # Sample slug IDs
        result = await session.execute(
            text("""
                SELECT id, slug FROM markets
                WHERE id LIKE '%-%' AND id NOT LIKE '0x%'
                LIMIT :limit
            """),
            {"limit": limit},
        )
        slug_samples = [(row[0][:60] + "..." if len(row[0]) > 60 else row[0], row[1]) for row in result.fetchall()]

        return {
            "condition_ids": condition_samples,
            "slug_ids": slug_samples,
        }


async def check_numeric_id_exists(db, numeric_id: str) -> bool:
    """Check if a numeric ID already exists in the markets table."""
    async with db.async_session() as session:
        result = await session.execute(
            text("SELECT 1 FROM markets WHERE id = :id LIMIT 1"),
            {"id": numeric_id},
        )
        return result.scalar() is not None


async def has_related_records(session, table: str, market_id: str) -> bool:
    """Check if a market has related records in a table."""
    try:
        result = await session.execute(
            text(f"SELECT 1 FROM {table} WHERE market_id = :id LIMIT 1"),
            {"id": market_id},
        )
        return result.scalar() is not None
    except Exception:
        # Table might not exist
        return False


async def migrate_market_id(
    db,
    old_id: str,
    new_id: str,
    new_condition_id: str,
    slug: str,
) -> None:
    """Migrate a market from old ID to new numeric ID.

    Uses temp slug strategy to handle unique constraint on slug.
    """
    temp_slug = f"__temp__{slug}" if slug else f"__temp__{old_id[:20]}"

    async with db.async_session() as session:
        async with session.begin():
            # Fast-fail if rows are locked by production services
            await session.execute(text("SET LOCAL lock_timeout = '3000'"))

            # Step 1: Create new market with temp slug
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
                    "new_id": new_id,
                    "temp_slug": temp_slug,
                    "condition_id": new_condition_id,
                    "old_id": old_id,
                },
            )

            # Step 2: Update FK references to point to new market
            for table, column in FK_TABLES:
                try:
                    await session.execute(
                        text(f"UPDATE {table} SET {column} = :new_id WHERE {column} = :old_id"),
                        {"new_id": new_id, "old_id": old_id},
                    )
                except Exception as e:
                    # Table might not exist or have no matching rows
                    logger.debug("fk_update_skipped", table=table, error=str(e))

            # Step 3: Delete old market
            await session.execute(
                text("DELETE FROM markets WHERE id = :old_id"),
                {"old_id": old_id},
            )

            # Step 4: Update new market's slug to original
            if slug:
                await session.execute(
                    text("UPDATE markets SET slug = :slug WHERE id = :new_id"),
                    {"slug": slug, "new_id": new_id},
                )


async def mark_as_legacy(db, market_id: str) -> None:
    """Mark a market as legacy/unmigrateable."""
    async with db.async_session() as session:
        async with session.begin():
            await session.execute(text("SET LOCAL lock_timeout = '3000'"))
            await session.execute(
                text("""
                    UPDATE markets
                    SET resolved_outcome_id = :marker,
                        status = 'resolved'
                    WHERE id = :id
                """),
                {"marker": LEGACY_MARKER, "id": market_id},
            )


async def delete_market(db, market_id: str) -> None:
    """Delete a market and its related records via cascade."""
    async with db.async_session() as session:
        async with session.begin():
            await session.execute(text("SET LOCAL lock_timeout = '3000'"))
            await session.execute(
                text("DELETE FROM markets WHERE id = :id"),
                {"id": market_id},
            )


async def process_single_market(
    db,
    gamma_client: GammaClient,
    old_id: str,
    condition_id: str,
    slug: str,
    dry_run: bool = False,
) -> dict:
    """Process a single invalid market.

    Returns:
        Dict with status and details.
    """
    # Fast path: check if a numeric market with the same slug already exists in DB.
    # This avoids an API call for the ~90% of hex markets that were already
    # canonicalized (numeric row exists, hex row is just a leftover).
    if slug:
        async with db.async_session() as session:
            result = await session.execute(
                text(
                    "SELECT id FROM markets WHERE slug = :slug AND id NOT LIKE '0x%' AND id NOT LIKE '%-%' LIMIT 1"
                ),
                {"slug": slug},
            )
            existing_numeric = result.scalar()

        if existing_numeric:
            if dry_run:
                return {
                    "status": "would_delete",
                    "reason": "duplicate",
                    "old_id": old_id,
                    "numeric_id": existing_numeric,
                    "slug": slug,
                }
            try:
                await delete_market(db, old_id)
            except Exception as e:
                if "lock timeout" in str(e).lower() or "LockNotAvailable" in str(e):
                    return {"status": "skipped", "reason": "lock_timeout", "old_id": old_id}
                raise
            return {
                "status": "deleted",
                "reason": "duplicate",
                "old_id": old_id,
                "numeric_id": existing_numeric,
                "slug": slug,
            }

    # Slow path: look up numeric ID via Gamma API
    if slug:
        try:
            market_data = gamma_client.get_market_by_slug(slug, use_cache=False)
            if market_data:
                numeric_id = str(market_data.get("id", ""))

                # Skip if API returned invalid format
                if numeric_id.startswith("0x") or "-" in numeric_id:
                    return {
                        "status": "skipped",
                        "reason": "api_invalid",
                        "old_id": old_id,
                        "api_id": numeric_id,
                    }

                # Check for duplicates - if numeric ID already exists, delete the invalid one
                if await check_numeric_id_exists(db, numeric_id):
                    if dry_run:
                        return {
                            "status": "would_delete",
                            "reason": "duplicate",
                            "old_id": old_id,
                            "numeric_id": numeric_id,
                            "slug": slug,
                        }
                    # Delete the market with invalid ID since we already have the canonical version
                    await delete_market(db, old_id)
                    return {
                        "status": "deleted",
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
                        "slug": slug,
                    }

                # Perform migration
                api_condition_id = market_data.get("conditionId", condition_id or "")
                try:
                    await migrate_market_id(db, old_id, numeric_id, api_condition_id, slug)
                    return {
                        "status": "migrated",
                        "old_id": old_id,
                        "new_id": numeric_id,
                        "slug": slug,
                    }
                except Exception as migrate_error:
                    err_str = str(migrate_error).lower()
                    # Handle race condition: numeric ID was inserted between check and migrate
                    if "duplicate key" in err_str or "UniqueViolation" in str(migrate_error):
                        logger.info(
                            "duplicate_detected_during_migration",
                            old_id=old_id[:30],
                            numeric_id=numeric_id,
                            slug=slug,
                        )
                        # Delete the hex-ID market since the canonical version now exists
                        await delete_market(db, old_id)
                        return {
                            "status": "deleted",
                            "reason": "duplicate_race",
                            "old_id": old_id,
                            "numeric_id": numeric_id,
                            "slug": slug,
                        }
                    # Handle lock timeout — skip and retry on next run
                    if "lock timeout" in err_str or "LockNotAvailable" in str(migrate_error):
                        logger.info(
                            "migration_lock_timeout",
                            old_id=old_id[:30],
                            numeric_id=numeric_id,
                        )
                        return {
                            "status": "skipped",
                            "reason": "lock_timeout",
                            "old_id": old_id,
                        }
                    raise  # Re-raise if not a duplicate key or lock error

        except (DataError, DataNotFoundError):
            pass  # Market not found on API, handle below
        except Exception as e:
            logger.warning("migration_lookup_failed", slug=slug, error=str(e))

    # Can't migrate - check if we should delete or mark as legacy
    # Preserve markets with positions, trades, or OHLCV data (valuable for backtesting)
    async with db.async_session() as session:
        has_positions = await has_related_records(session, "positions", old_id)
        has_trades = await has_related_records(session, "trades", old_id)
        has_ohlcv = await has_related_records(session, "ohlcv_bars", old_id)

    if has_positions or has_trades or has_ohlcv:
        if dry_run:
            return {
                "status": "would_mark_legacy",
                "old_id": old_id,
                "reason": "has_related_records",
            }
        try:
            await mark_as_legacy(db, old_id)
        except Exception as e:
            if "lock timeout" in str(e).lower() or "LockNotAvailable" in str(e):
                return {"status": "skipped", "reason": "lock_timeout", "old_id": old_id}
            raise
        return {"status": "marked_legacy", "old_id": old_id}
    else:
        if dry_run:
            return {
                "status": "would_delete",
                "old_id": old_id,
                "reason": "no_related_records",
            }
        try:
            await delete_market(db, old_id)
        except Exception as e:
            if "lock timeout" in str(e).lower() or "LockNotAvailable" in str(e):
                return {"status": "skipped", "reason": "lock_timeout", "old_id": old_id}
            raise
        return {"status": "deleted", "old_id": old_id}


async def verify_numeric_market(
    db,
    gamma_client: GammaClient,
    market_id: str,
    dry_run: bool = False,
) -> Optional[dict]:
    """Verify a numeric market ID exists on the API.

    Returns:
        Result dict if market is invalid, None if valid.
    """
    try:
        gamma_client.get_market(market_id)
        return None  # Market exists, no action needed
    except DataNotFoundError:
        # Market deleted from Polymarket
        async with db.async_session() as session:
            has_positions = await has_related_records(session, "positions", market_id)
            has_trades = await has_related_records(session, "trades", market_id)

        if has_positions or has_trades:
            if dry_run:
                return {
                    "status": "would_mark_legacy",
                    "market_id": market_id,
                    "reason": "api_404",
                }
            await mark_as_legacy(db, market_id)
            return {"status": "marked_legacy", "market_id": market_id, "reason": "api_404"}
        else:
            if dry_run:
                return {
                    "status": "would_delete",
                    "market_id": market_id,
                    "reason": "api_404",
                }
            await delete_market(db, market_id)
            return {"status": "deleted", "market_id": market_id, "reason": "api_404"}
    except DataError as e:
        if "422" in str(e):
            # ID format invalid - shouldn't happen for numeric IDs
            return {"status": "error", "market_id": market_id, "error": str(e)}
        return None  # Other errors, skip


async def run_dry_run(db) -> CleanupStats:
    """Run dry run to count and analyze markets to clean up."""
    print("\n=== DRY RUN ===\n")

    counts = await count_invalid_markets(db)
    stats = CleanupStats(
        condition_id_count=counts["condition_id_count"],
        slug_id_count=counts["slug_id_count"],
    )

    print(f"Invalid market IDs found:")
    print(f"  - Condition IDs (0x...): {counts['condition_id_count']}")
    print(f"  - Slug-style IDs: {counts['slug_id_count']}")
    print(f"  - Total invalid: {counts['total_invalid']}")
    print(f"\nMigration potential:")
    print(f"  - With slug (can attempt migration): {counts['with_slug']}")
    print(f"  - Without slug (will mark/delete): {counts['without_slug']}")
    print(f"\nBy status:")
    for status, count in counts["by_status"].items():
        print(f"  - {status}: {count}")
    print(f"\nPending resolution checks (will cause errors): {counts['pending_resolution']}")

    # Get samples
    samples = await get_sample_invalid_markets(db)
    stats.samples = samples

    print("\n--- Sample Condition IDs ---")
    for old_id, slug in samples["condition_ids"]:
        print(f"  {old_id}")
        if slug:
            print(f"    slug: {slug[:50]}...")

    print("\n--- Sample Slug-style IDs ---")
    for old_id, slug in samples["slug_ids"]:
        print(f"  {old_id}")

    # Test a few migrations
    print("\n--- Testing sample migrations ---")
    gamma_client = GammaClient()
    try:
        markets = await get_invalid_markets(db, limit=5)
        for old_id, condition_id, slug in markets:
            result = await process_single_market(
                db, gamma_client, old_id, condition_id, slug, dry_run=True
            )
            status = result["status"]
            if status == "would_migrate":
                print(f"  [MIGRATE] {old_id[:30]}... -> {result['new_id']}")
            elif status == "would_mark_legacy":
                print(f"  [LEGACY] {old_id[:30]}... (has related records)")
            elif status == "would_delete":
                print(f"  [DELETE] {old_id[:30]}... (orphaned)")
            elif status == "skipped":
                print(f"  [SKIP] {old_id[:30]}... ({result.get('reason', 'unknown')})")
    finally:
        gamma_client.close()

    return stats


async def run_test_single(db) -> None:
    """Test cleanup with a single market."""
    print("\n=== TEST SINGLE MARKET ===\n")

    markets = await get_invalid_markets(db, limit=1)
    if not markets:
        print("No invalid markets found!")
        return

    old_id, condition_id, slug = markets[0]
    print(f"Testing cleanup of:")
    print(f"  ID: {old_id}")
    print(f"  Condition ID: {condition_id}")
    print(f"  Slug: {slug}")
    print()

    gamma_client = GammaClient()
    try:
        # First do a dry run
        result = await process_single_market(
            db, gamma_client, old_id, condition_id, slug, dry_run=True
        )
        print(f"Dry run result: {result}")

        if result["status"].startswith("would_"):
            confirm = input("\nProceed with actual cleanup? [y/N]: ")
            if confirm.lower() != "y":
                print("Aborted.")
                return

            # Actually process
            result = await process_single_market(
                db, gamma_client, old_id, condition_id, slug, dry_run=False
            )
            print(f"Cleanup result: {result}")

            # Verify
            if result["status"] == "migrated":
                async with db.async_session() as session:
                    verify = await session.execute(
                        text("SELECT id, condition_id, slug FROM markets WHERE id = :id"),
                        {"id": result["new_id"]},
                    )
                    row = verify.fetchone()
                    if row:
                        print(f"\nVerification:")
                        print(f"  New ID: {row[0]}")
                        print(f"  Condition ID: {row[1]}")
                        print(f"  Slug: {row[2]}")
    finally:
        gamma_client.close()


async def run_cleanup(
    db,
    batch_size: int = 50,
    offset: int = 0,
    delay_between_batches: float = 1.0,
    verify_api: bool = False,
) -> CleanupStats:
    """Run full cleanup."""
    print("\n=== FULL CLEANUP ===\n")

    counts = await count_invalid_markets(db)
    total = counts["total_invalid"]
    stats = CleanupStats(
        condition_id_count=counts["condition_id_count"],
        slug_id_count=counts["slug_id_count"],
    )

    print(f"Total invalid markets to process: {total}")
    print(f"Starting from offset: {offset}")
    if verify_api:
        print("API verification enabled (will check numeric IDs too)")
    print()

    confirm = input("Proceed with cleanup? [y/N]: ")
    if confirm.lower() != "y":
        print("Aborted.")
        return stats

    start_time = time.time()
    gamma_client = GammaClient()

    try:
        processed = 0
        skipped_ids: set[str] = set()  # Track lock-timeout skips to avoid infinite loop
        while True:
            # Always fetch from offset 0 since we're modifying data
            markets = await get_invalid_markets(db, limit=batch_size, offset=0)
            if not markets:
                break

            # Filter out markets we already skipped due to lock timeout
            markets = [(oid, cid, s) for oid, cid, s in markets if oid not in skipped_ids]
            if not markets:
                print(f"\nAll remaining markets locked by production services ({len(skipped_ids)} skipped). Done for now.")
                break

            print(f"\nProcessing batch ({len(markets)} markets)...")

            for old_id, condition_id, slug in markets:
                try:
                    result = await process_single_market(
                        db, gamma_client, old_id, condition_id, slug, dry_run=False
                    )

                    status = result["status"]
                    if status == "migrated":
                        stats.migrated += 1
                    elif status == "marked_legacy":
                        stats.marked_legacy += 1
                    elif status == "deleted":
                        stats.deleted += 1
                    elif status == "skipped":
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
                            )
                        elif reason == "api_invalid":
                            stats.skipped_api_invalid += 1
                        elif reason == "lock_timeout":
                            stats.skipped_lock_timeout += 1
                            skipped_ids.add(old_id)

                    processed += 1
                    if processed % 100 == 0:
                        elapsed = time.time() - start_time
                        rate = processed / elapsed if elapsed > 0 else 0
                        print(f"  Progress: {processed} processed ({rate:.1f}/sec)")
                        print(f"    migrated={stats.migrated}, legacy={stats.marked_legacy}, deleted={stats.deleted}")

                except Exception as e:
                    stats.errors += 1
                    logger.error("cleanup_error", old_id=old_id[:30], error=str(e), exc_info=True)

            # Check remaining
            remaining = await count_invalid_markets(db)
            if remaining["total_invalid"] == 0:
                break

            await asyncio.sleep(delay_between_batches)

        # Optional: Verify numeric IDs against API
        if verify_api:
            print("\n--- Verifying numeric IDs against API ---")
            async with db.async_session() as session:
                result = await session.execute(
                    text("""
                        SELECT id FROM markets
                        WHERE status IN ('closed', 'resolved')
                        AND resolved_outcome_id IS NULL
                        AND id NOT LIKE '0x%'
                        AND id NOT LIKE '%-%'
                        LIMIT 1000
                    """)
                )
                numeric_markets = [row[0] for row in result.fetchall()]

            print(f"Checking {len(numeric_markets)} numeric market IDs...")
            for i, market_id in enumerate(numeric_markets):
                try:
                    result = await verify_numeric_market(db, gamma_client, market_id, dry_run=False)
                    if result:
                        if result["status"] == "marked_legacy":
                            stats.marked_legacy += 1
                            stats.api_404_count += 1
                        elif result["status"] == "deleted":
                            stats.deleted += 1
                            stats.api_404_count += 1

                    if (i + 1) % 50 == 0:
                        print(f"  Verified {i + 1}/{len(numeric_markets)}")

                except Exception as e:
                    logger.warning("api_verify_error", market_id=market_id, error=str(e))

                # Rate limit API calls
                await asyncio.sleep(0.1)

    finally:
        gamma_client.close()

    stats.elapsed_seconds = time.time() - start_time
    return stats


def print_stats(stats: CleanupStats) -> None:
    """Print cleanup statistics."""
    print("\n=== CLEANUP STATISTICS ===")
    print(f"Initial counts:")
    print(f"  - Condition IDs (0x...): {stats.condition_id_count}")
    print(f"  - Slug-style IDs: {stats.slug_id_count}")
    if stats.api_404_count:
        print(f"  - API 404s (deleted markets): {stats.api_404_count}")
    print(f"\nResults:")
    print(f"  - Successfully migrated: {stats.migrated}")
    print(f"  - Marked as legacy: {stats.marked_legacy}")
    print(f"  - Deleted (orphaned): {stats.deleted}")
    print(f"\nSkipped:")
    print(f"  - No slug: {stats.skipped_no_slug}")
    print(f"  - Not found on API: {stats.skipped_not_found}")
    print(f"  - Duplicate ID: {stats.skipped_duplicate}")
    print(f"  - API returned invalid: {stats.skipped_api_invalid}")
    print(f"  - Lock timeout (retry later): {stats.skipped_lock_timeout}")
    print(f"\nErrors: {stats.errors}")
    if stats.elapsed_seconds > 0:
        print(f"\nElapsed time: {stats.elapsed_seconds:.1f} seconds")
        total = stats.migrated + stats.marked_legacy + stats.deleted
        rate = total / stats.elapsed_seconds if stats.elapsed_seconds > 0 else 0
        print(f"Processing rate: {rate:.1f} markets/sec")


async def main():
    parser = argparse.ArgumentParser(
        description="Clean up invalid market IDs in the database"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Count and analyze without making changes",
    )
    parser.add_argument(
        "--test-single",
        action="store_true",
        help="Test cleanup with a single market",
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="Run full cleanup",
    )
    parser.add_argument(
        "--verify-api",
        action="store_true",
        help="Also verify numeric IDs against API (slower)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Batch size for processing",
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Starting offset",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Delay between batches (seconds)",
    )

    args = parser.parse_args()

    if not any([args.dry_run, args.test_single, args.cleanup]):
        parser.print_help()
        print("\nPlease specify one of: --dry-run, --test-single, or --cleanup")
        sys.exit(1)

    db = get_database()

    try:
        if args.dry_run:
            stats = await run_dry_run(db)
            print_stats(stats)
        elif args.test_single:
            await run_test_single(db)
        elif args.cleanup:
            stats = await run_cleanup(
                db,
                batch_size=args.batch_size,
                offset=args.offset,
                delay_between_batches=args.delay,
                verify_api=args.verify_api,
            )
            print_stats(stats)
    finally:
        pass  # Database cleanup handled by context manager


if __name__ == "__main__":
    asyncio.run(main())
