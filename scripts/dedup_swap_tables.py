#!/usr/bin/env python3
"""
Fast OHLCV deduplication using table swap method.

Creates a new table with deduplicated data using DISTINCT ON,
then swaps the tables. Much faster than DELETE for large tables.
"""

import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from sqlalchemy import text
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)


def main():
    """Run deduplication via table swap."""
    print("\n" + "="*70)
    print("OHLCV DEDUPLICATION VIA TABLE SWAP")
    print("="*70)
    print(f"Started: {datetime.now(timezone.utc).isoformat()}")
    
    db = get_database()
    
    with db.session() as session:
        # Step 1: Get current counts
        print("\nStep 1: Analyzing current data...")
        result = session.execute(text("SELECT COUNT(*) FROM ohlcv_bars"))
        total_rows = result.scalar()
        print(f"  Total rows: {total_rows:,}")
        
        result = session.execute(text("""
            SELECT COUNT(*) FROM (
                SELECT DISTINCT market_id, outcome_id, timestamp, timeframe
                FROM ohlcv_bars
            ) t
        """))
        unique_rows = result.scalar()
        print(f"  Unique bars: {unique_rows:,}")
        print(f"  Duplicates to remove: {total_rows - unique_rows:,}")
        
        if total_rows == unique_rows:
            print("\n  No duplicates found!")
            return
        
        # Step 2: Create new deduplicated table
        print("\nStep 2: Creating deduplicated table (this may take a few minutes)...")
        start = time.time()
        
        session.execute(text("DROP TABLE IF EXISTS ohlcv_bars_deduped"))
        session.commit()
        
        # Use DISTINCT ON to keep one row per unique key (the one with lowest id)
        session.execute(text("""
            CREATE TABLE ohlcv_bars_deduped AS
            SELECT DISTINCT ON (market_id, outcome_id, timestamp, timeframe)
                id, symbol, market_id, outcome_id, timestamp, timeframe,
                open, high, low, close, volume, created_at
            FROM ohlcv_bars
            ORDER BY market_id, outcome_id, timestamp, timeframe, id
        """))
        session.commit()
        
        elapsed = time.time() - start
        print(f"  Created deduped table in {elapsed:.1f}s")
        
        # Verify row count
        result = session.execute(text("SELECT COUNT(*) FROM ohlcv_bars_deduped"))
        deduped_count = result.scalar()
        print(f"  Deduped table has {deduped_count:,} rows")
        
        # Step 3: Create indexes on new table
        print("\nStep 3: Creating indexes on new table...")
        start = time.time()
        
        indexes = [
            ("idx_dedup_market_outcome", "(market_id, outcome_id)"),
            ("idx_dedup_timestamp", "(timestamp)"),
            ("idx_dedup_market_outcome_timeframe_ts", "(market_id, outcome_id, timeframe, timestamp DESC)"),
        ]
        
        for idx_name, idx_cols in indexes:
            session.execute(text(f"CREATE INDEX IF NOT EXISTS {idx_name} ON ohlcv_bars_deduped {idx_cols}"))
            session.commit()
            print(f"  Created {idx_name}")
        
        # Add unique constraint
        session.execute(text("""
            ALTER TABLE ohlcv_bars_deduped 
            ADD CONSTRAINT uq_deduped_market_outcome_timestamp_timeframe 
            UNIQUE (market_id, outcome_id, timestamp, timeframe)
        """))
        session.commit()
        print("  Added UNIQUE constraint")
        
        elapsed = time.time() - start
        print(f"  Indexes created in {elapsed:.1f}s")
        
        # Step 4: Swap tables
        print("\nStep 4: Swapping tables...")
        start = time.time()
        
        # Drop foreign key constraints first
        session.execute(text("""
            ALTER TABLE ohlcv_bars DROP CONSTRAINT IF EXISTS ohlcv_bars_market_id_fkey
        """))
        session.execute(text("""
            ALTER TABLE ohlcv_bars DROP CONSTRAINT IF EXISTS ohlcv_bars_outcome_id_fkey
        """))
        session.commit()
        
        # Swap tables atomically
        session.execute(text("ALTER TABLE ohlcv_bars RENAME TO ohlcv_bars_old"))
        session.execute(text("ALTER TABLE ohlcv_bars_deduped RENAME TO ohlcv_bars"))
        session.commit()
        
        # Rename constraint
        session.execute(text("""
            ALTER TABLE ohlcv_bars 
            RENAME CONSTRAINT uq_deduped_market_outcome_timestamp_timeframe 
            TO uq_ohlcv_bars_market_outcome_timestamp_timeframe
        """))
        session.commit()
        
        # Rename indexes
        for idx_name, _ in indexes:
            new_name = idx_name.replace("dedup", "ohlcv_bars")
            try:
                session.execute(text(f"ALTER INDEX {idx_name} RENAME TO {new_name}"))
                session.commit()
            except Exception:
                pass  # Index might already have correct name
        
        elapsed = time.time() - start
        print(f"  Tables swapped in {elapsed:.1f}s")
        
        # Step 5: Recreate foreign keys (optional - they slow down inserts)
        print("\nStep 5: Recreating foreign key constraints...")
        try:
            session.execute(text("""
                ALTER TABLE ohlcv_bars 
                ADD CONSTRAINT ohlcv_bars_market_id_fkey 
                FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE
            """))
            session.execute(text("""
                ALTER TABLE ohlcv_bars 
                ADD CONSTRAINT ohlcv_bars_outcome_id_fkey 
                FOREIGN KEY (outcome_id) REFERENCES outcomes(id) ON DELETE CASCADE
            """))
            session.commit()
            print("  Foreign keys recreated")
        except Exception as e:
            print(f"  Warning: Could not recreate foreign keys: {e}")
            session.rollback()
        
        # Step 6: Drop old table
        print("\nStep 6: Dropping old table...")
        session.execute(text("DROP TABLE IF EXISTS ohlcv_bars_old"))
        session.commit()
        print("  Old table dropped")
        
        # Clean up tracking table
        print("\nStep 7: Cleaning up tracking table...")
        session.execute(text("TRUNCATE ohlcv_duplicates_to_process"))
        session.commit()
        print("  Tracking table cleared")
        
        # Final verification
        print("\n" + "-"*50)
        result = session.execute(text("SELECT COUNT(*) FROM ohlcv_bars"))
        final_count = result.scalar()
        print(f"DEDUPLICATION COMPLETE!")
        print(f"  Final row count: {final_count:,}")
        print(f"  Rows removed: {total_rows - final_count:,}")
        
        # Verify unique constraint exists
        result = session.execute(text("""
            SELECT 1 FROM pg_constraint 
            WHERE conname = 'uq_ohlcv_bars_market_outcome_timestamp_timeframe'
        """))
        if result.fetchone():
            print("  UNIQUE constraint: Active ✓")
        else:
            print("  UNIQUE constraint: MISSING ✗")
    
    print("\n" + "="*70)
    print(f"Completed: {datetime.now(timezone.utc).isoformat()}")
    print("="*70)


if __name__ == "__main__":
    main()
