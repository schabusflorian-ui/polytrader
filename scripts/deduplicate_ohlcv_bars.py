#!/usr/bin/env python3
"""
Deduplicate OHLCV bars in batches.

More efficient than a single DELETE with ROW_NUMBER() over 20M+ rows.
Processes in batches to avoid long-running transactions.
"""

import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)


def count_duplicates(session) -> int:
    """Count approximate number of duplicate rows."""
    from sqlalchemy import text
    
    result = session.execute(text("""
        SELECT COUNT(*) FROM (
            SELECT market_id, outcome_id, timestamp, timeframe, COUNT(*) as cnt
            FROM ohlcv_bars
            GROUP BY market_id, outcome_id, timestamp, timeframe
            HAVING COUNT(*) > 1
            LIMIT 10000
        ) as dups
    """))
    return result.scalar() or 0


def delete_duplicates_batch(session, batch_size: int = 50000) -> int:
    """Delete a batch of duplicates, keeping the one with highest volume."""
    from sqlalchemy import text
    
    # Find and delete duplicates in one operation
    result = session.execute(text("""
        WITH duplicates AS (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY market_id, outcome_id, timestamp, timeframe 
                       ORDER BY volume DESC, id DESC
                   ) as rn
            FROM ohlcv_bars
            WHERE (market_id, outcome_id, timestamp, timeframe) IN (
                SELECT market_id, outcome_id, timestamp, timeframe
                FROM ohlcv_bars
                GROUP BY market_id, outcome_id, timestamp, timeframe
                HAVING COUNT(*) > 1
                LIMIT :batch_limit
            )
        )
        DELETE FROM ohlcv_bars 
        WHERE id IN (
            SELECT id FROM duplicates WHERE rn > 1
        )
    """), {"batch_limit": batch_size})
    
    return result.rowcount


def add_unique_constraint(session) -> bool:
    """Add unique constraint after deduplication."""
    from sqlalchemy import text
    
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
    """Run deduplication in batches."""
    print("\n" + "="*70)
    print("OHLCV BARS DEDUPLICATION")
    print("="*70)
    print(f"Started: {datetime.now(timezone.utc).isoformat()}")
    
    db = get_database()
    
    total_deleted = 0
    batch_num = 0
    batch_size = 10000  # Smaller batches for faster commits
    
    print("\nPhase 1: Counting duplicates...")
    with db.session() as session:
        dup_count = count_duplicates(session)
        print(f"  Found at least {dup_count} duplicate groups (capped at 10K)")
    
    if dup_count == 0:
        print("\n  No duplicates found!")
    else:
        print(f"\nPhase 2: Deleting duplicates in batches of {batch_size}...")
        print("  (Press Ctrl+C to stop - progress is saved after each batch)")
        
        start_time = time.time()
        
        while True:
            batch_num += 1
            batch_start = time.time()
            
            try:
                with db.session() as session:
                    deleted = delete_duplicates_batch(session, batch_size)
                    session.commit()
                
                batch_time = time.time() - batch_start
                total_deleted += deleted
                
                if deleted == 0:
                    print(f"\n  Batch {batch_num}: No more duplicates found")
                    break
                
                elapsed = time.time() - start_time
                rate = total_deleted / elapsed if elapsed > 0 else 0
                
                print(f"  Batch {batch_num}: Deleted {deleted:,} rows ({batch_time:.1f}s) | "
                      f"Total: {total_deleted:,} | Rate: {rate:.0f}/s")
                
            except KeyboardInterrupt:
                print(f"\n\n  Interrupted! Progress saved: {total_deleted:,} rows deleted")
                break
            except Exception as e:
                print(f"\n  ERROR in batch {batch_num}: {e}")
                break
    
    elapsed_total = time.time() - start_time if 'start_time' in dir() else 0
    
    print(f"\n  Deduplication complete!")
    print(f"  Total deleted: {total_deleted:,} rows")
    print(f"  Total time: {elapsed_total:.1f}s")
    
    # Add unique constraint
    print("\nPhase 3: Adding UNIQUE constraint...")
    try:
        with db.session() as session:
            add_unique_constraint(session)
            session.commit()
        print("  ✓ UNIQUE constraint added successfully")
    except Exception as e:
        print(f"  ✗ Failed to add constraint: {e}")
        print("    (There may still be duplicates - run again)")
    
    print("\n" + "="*70)
    print(f"Completed: {datetime.now(timezone.utc).isoformat()}")
    print("="*70)


if __name__ == "__main__":
    main()
