#!/usr/bin/env python3
"""
Deduplicate market_flow_metrics table in batches.

Deletes duplicate rows, keeping only the most recent one per 5-minute interval.
Runs in batches to avoid statement timeouts.

Expected impact:
- Delete ~19M duplicate rows (95% of table)
- Reclaim ~12 GB disk space
- Saves $9.60/month + prevents $48/month growth

Safety:
- Only deletes duplicates (keeps most recent per interval)
- Runs in batches with progress logging
- Verifies fix is deployed before proceeding
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

from sqlalchemy import text
from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage.database import get_database

setup_logging()
logger = get_logger(__name__)

BATCH_SIZE = 50000  # Delete 50k rows at a time


def verify_fix_deployed(db):
    """Verify the timestamp rounding fix is deployed (no new duplicates)."""
    logger.info("Verifying fix is deployed...")

    with db.session() as session:
        result = session.execute(text("""
            SELECT
                COUNT(*) as total,
                COUNT(DISTINCT CONCAT(market_id, '|', outcome_id, '|', DATE_TRUNC('minute', timestamp))) as unique_intervals
            FROM market_flow_metrics
            WHERE timestamp >= NOW() - INTERVAL '10 minutes'
        """)).fetchone()

        total = result.total
        unique = result.unique_intervals
        duplicates = total - unique

        logger.info(
            "fix_verification",
            total_rows=total,
            unique_intervals=unique,
            duplicates=duplicates,
            duplicate_pct=round(100.0 * duplicates / max(total, 1), 2)
        )

        if duplicates > 0:
            logger.error(
                "fix_not_deployed",
                message="New duplicates still being created! Do not proceed with cleanup.",
                duplicates=duplicates
            )
            return False

        logger.info("fix_verified", message="No new duplicates in last 10 minutes. Safe to proceed.")
        return True


def count_duplicates(db):
    """Count total duplicate rows to be deleted."""
    logger.info("Counting duplicates...")

    with db.session() as session:
        result = session.execute(text("""
            WITH ranked AS (
                SELECT id,
                       ROW_NUMBER() OVER (
                           PARTITION BY
                               market_id,
                               outcome_id,
                               DATE_TRUNC('hour', timestamp) +
                               INTERVAL '5 minutes' * FLOOR(EXTRACT(MINUTE FROM timestamp) / 5)
                           ORDER BY timestamp DESC, id DESC
                       ) as rn
                FROM market_flow_metrics
            )
            SELECT COUNT(*) FROM ranked WHERE rn > 1
        """)).fetchone()

        duplicate_count = result[0]
        logger.info("duplicates_counted", total_duplicates=duplicate_count)
        return duplicate_count


def deduplicate_batch(db):
    """Delete one batch of duplicates. Returns number deleted."""
    with db.session() as session:
        result = session.execute(text(f"""
            WITH ranked AS (
                SELECT id,
                       ROW_NUMBER() OVER (
                           PARTITION BY
                               market_id,
                               outcome_id,
                               DATE_TRUNC('hour', timestamp) +
                               INTERVAL '5 minutes' * FLOOR(EXTRACT(MINUTE FROM timestamp) / 5)
                           ORDER BY timestamp DESC, id DESC
                       ) as rn
                FROM market_flow_metrics
            ),
            to_delete AS (
                SELECT id FROM ranked WHERE rn > 1 LIMIT {BATCH_SIZE}
            )
            DELETE FROM market_flow_metrics
            WHERE id IN (SELECT id FROM to_delete)
        """))

        deleted = result.rowcount
        session.commit()
        return deleted


def main():
    """Run deduplication in batches."""
    logger.info("="*70)
    logger.info("MARKET_FLOW_METRICS DEDUPLICATION")
    logger.info("="*70)
    logger.info(f"Batch size: {BATCH_SIZE}")
    logger.info(f"Started at: {datetime.now(timezone.utc).isoformat()}")
    logger.info("="*70)

    db = get_database()

    # Step 1: Verify fix is deployed
    if not verify_fix_deployed(db):
        logger.critical("ABORTED: Fix not deployed. New duplicates still being created.")
        return 1

    # Step 2: Count duplicates
    total_duplicates = count_duplicates(db)

    if total_duplicates == 0:
        logger.info("no_duplicates_found", message="Table is already clean!")
        return 0

    logger.info(
        "deduplication_starting",
        total_duplicates=total_duplicates,
        estimated_batches=total_duplicates // BATCH_SIZE + 1
    )

    # Step 3: Delete in batches
    total_deleted = 0
    batch_num = 0

    while True:
        batch_num += 1
        logger.info(f"Processing batch {batch_num}...")

        deleted = deduplicate_batch(db)
        total_deleted += deleted

        logger.info(
            "batch_completed",
            batch=batch_num,
            deleted_this_batch=deleted,
            total_deleted=total_deleted,
            remaining=total_duplicates - total_deleted,
            progress_pct=round(100.0 * total_deleted / total_duplicates, 2)
        )

        if deleted == 0:
            break

        if deleted < BATCH_SIZE:
            # Last batch
            break

    logger.info("="*70)
    logger.info("DEDUPLICATION COMPLETE")
    logger.info(f"Total deleted: {total_deleted:,}")
    logger.info(f"Completed at: {datetime.now(timezone.utc).isoformat()}")
    logger.info("="*70)

    # Step 4: Verify cleanup
    logger.info("Verifying cleanup...")
    remaining = count_duplicates(db)

    if remaining > 0:
        logger.warning(
            "duplicates_remaining",
            remaining=remaining,
            message="Some duplicates remain. May need to run again."
        )
    else:
        logger.info("cleanup_verified", message="All duplicates removed!")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        logger.warning("Deduplication interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error("deduplication_failed", error=str(e), exc_info=True)
        sys.exit(1)
