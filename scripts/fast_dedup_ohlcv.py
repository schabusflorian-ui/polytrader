#!/usr/bin/env python3
"""
Fast OHLCV deduplication using pre-computed tracking table.

Uses ohlcv_duplicates_to_process table to efficiently delete duplicates
in batches, keeping only one row per unique (market_id, outcome_id, timestamp, timeframe).
"""

import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from sqlalchemy import text
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)


def delete_batch(session, batch_size: int = 5000) -> int:
    """Delete a batch of duplicates using the tracking table.
    
    Processes batch_size duplicate groups at a time.
    For each group, deletes all rows except the one with MIN(id).
    
    Returns number of rows deleted.
    """
    # This query:
    # 1. Takes a batch of duplicate groups from tracking table
    # 2. For each group, finds all row IDs except the MIN(id)
    # 3. Deletes those rows
    result = session.execute(text("""
        WITH batch_groups AS (
            SELECT market_id, outcome_id, timestamp, timeframe
            FROM ohlcv_duplicates_to_process
            LIMIT :batch_size
        ),
        rows_to_keep AS (
            SELECT MIN(b.id) as keep_id, g.market_id, g.outcome_id, g.timestamp, g.timeframe
            FROM ohlcv_bars b
            INNER JOIN batch_groups g 
                ON b.market_id = g.market_id 
                AND b.outcome_id = g.outcome_id 
                AND b.timestamp = g.timestamp 
                AND b.timeframe = g.timeframe
            GROUP BY g.market_id, g.outcome_id, g.timestamp, g.timeframe
        ),
        rows_to_delete AS (
            SELECT b.id
            FROM ohlcv_bars b
            INNER JOIN batch_groups g 
                ON b.market_id = g.market_id 
                AND b.outcome_id = g.outcome_id 
                AND b.timestamp = g.timestamp 
                AND b.timeframe = g.timeframe
            LEFT JOIN rows_to_keep k 
                ON b.id = k.keep_id
            WHERE k.keep_id IS NULL
        )
        DELETE FROM ohlcv_bars WHERE id IN (SELECT id FROM rows_to_delete)
    """), {"batch_size": batch_size})
    
    deleted = result.rowcount
    
    # Remove processed groups from tracking table
    if deleted > 0:
        session.execute(text("""
            DELETE FROM ohlcv_duplicates_to_process
            WHERE (market_id, outcome_id, timestamp, timeframe) IN (
                SELECT market_id, outcome_id, timestamp, timeframe
                FROM ohlcv_duplicates_to_process
                LIMIT :batch_size
            )
        """), {"batch_size": batch_size})
    
    return deleted


def get_remaining_count(session) -> int:
    """Get count of remaining duplicate groups to process."""
    result = session.execute(text(
        "SELECT COUNT(*) FROM ohlcv_duplicates_to_process"
    ))
    return result.scalar() or 0


def add_unique_constraint(session) -> bool:
    """Add unique constraint after deduplication."""
    # Check if constraint exists
    result = session.execute(text("""
        SELECT 1 FROM pg_constraint 
        WHERE conname = 'uq_ohlcv_bars_market_outcome_timestamp_timeframe'
    """))
    
    if result.fetchone():
        print("  UNIQUE constraint already exists")
        return True
    
    # Add constraint
    session.execute(text("""
        ALTER TABLE ohlcv_bars 
        ADD CONSTRAINT uq_ohlcv_bars_market_outcome_timestamp_timeframe 
        UNIQUE (market_id, outcome_id, timestamp, timeframe)
    """))
    
    return True


def main():
    """Run fast deduplication."""
    print("\n" + "="*70)
    print("FAST OHLCV DEDUPLICATION")
    print("="*70)
    print(f"Started: {datetime.now(timezone.utc).isoformat()}")
    
    db = get_database()
    
    # Get initial count
    with db.session() as session:
        remaining = get_remaining_count(session)
        print(f"\nDuplicate groups to process: {remaining:,}")
    
    if remaining == 0:
        print("No duplicates to process!")
        return
    
    total_deleted = 0
    batch_num = 0
    batch_size = 2000  # Process 2000 duplicate groups at a time
    start_time = time.time()
    
    print(f"\nDeleting duplicates in batches of {batch_size} groups...")
    print("(Press Ctrl+C to stop - progress is saved after each batch)\n")
    
    while remaining > 0:
        batch_num += 1
        batch_start = time.time()
        
        try:
            with db.session() as session:
                deleted = delete_batch(session, batch_size)
                session.commit()
                remaining = get_remaining_count(session)
            
            batch_time = time.time() - batch_start
            total_deleted += deleted
            
            elapsed = time.time() - start_time
            rate = total_deleted / elapsed if elapsed > 0 else 0
            eta_seconds = remaining * (batch_time / batch_size) if batch_size > 0 else 0
            eta_minutes = eta_seconds / 60
            
            print(f"Batch {batch_num}: Deleted {deleted:,} rows ({batch_time:.1f}s) | "
                  f"Total: {total_deleted:,} | Remaining groups: {remaining:,} | "
                  f"Rate: {rate:.0f}/s | ETA: {eta_minutes:.0f}min")
            
            if deleted == 0 and remaining > 0:
                print("WARNING: No rows deleted but groups remain - possible issue")
                break
                
        except KeyboardInterrupt:
            print(f"\n\nInterrupted! Progress saved: {total_deleted:,} rows deleted")
            print(f"Remaining groups: {remaining:,}")
            break
        except Exception as e:
            print(f"\nERROR in batch {batch_num}: {e}")
            import traceback
            traceback.print_exc()
            break
    
    elapsed_total = time.time() - start_time
    
    print(f"\n" + "-"*50)
    print(f"Deduplication complete!")
    print(f"Total deleted: {total_deleted:,} rows")
    print(f"Total time: {elapsed_total:.1f}s ({elapsed_total/60:.1f} min)")
    
    # Check if we can add constraint
    with db.session() as session:
        remaining = get_remaining_count(session)
    
    if remaining == 0:
        print("\nAdding UNIQUE constraint...")
        try:
            with db.session() as session:
                add_unique_constraint(session)
                session.commit()
            print("  ✓ UNIQUE constraint added successfully")
        except Exception as e:
            print(f"  ✗ Failed to add constraint: {e}")
    else:
        print(f"\n  Skipping constraint - {remaining:,} groups still remaining")
    
    print("\n" + "="*70)
    print(f"Completed: {datetime.now(timezone.utc).isoformat()}")
    print("="*70)


if __name__ == "__main__":
    main()
