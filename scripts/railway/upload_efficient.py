#!/usr/bin/env python3
"""
Efficient full backfill upload to Railway with large batches and minimal network round-trips.

Key optimizations:
- Larger batches (reduces network round-trips)
- Connection pooling
- Transaction batching
- Minimal logging

Usage:
    railway run python scripts/railway/upload_efficient.py
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import os
import time
import logging
from datetime import datetime
from sqlalchemy import create_engine, text, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import NullPool

# Suppress SQLAlchemy logging
logging.getLogger('sqlalchemy').setLevel(logging.ERROR)
logging.getLogger('sqlalchemy.engine').setLevel(logging.ERROR)

# Optimized batch sizes (larger = fewer round trips)
BATCH_SIZE = {
    'markets': 5000,
    'outcomes': 10000,
    'ohlcv_bars': 25000,  # Large for this huge table
}

def get_engines():
    """Get source and target database engines."""
    source_url = os.environ.get(
        'SOURCE_DB',
        'postgresql://polytrader@localhost:5432/polytrader'
    )
    target_url = os.environ.get('DATABASE_URL')

    if not target_url:
        print("ERROR: DATABASE_URL not set. Run with: railway run python ...")
        sys.exit(1)

    # Use raw DBAPI connections for speed (no ORM overhead)
    source_engine = create_engine(
        source_url,
        poolclass=NullPool,
        connect_args={'check_same_thread': False},
        echo=False,
    )
    target_engine = create_engine(
        target_url,
        poolclass=NullPool,
        connect_args={'connect_timeout': 30, 'keepalives': 1, 'keepalives_idle': 5},
        echo=False,
    )

    return source_engine, target_engine

def stream_table(source_conn, target_conn, table_name, batch_size):
    """Stream table from source to target with large batches."""
    print(f"\n📤 Uploading {table_name}...")

    # Count total
    total_sql = f"SELECT COUNT(*) FROM {table_name}"
    total = source_conn.execute(text(total_sql)).scalar()
    print(f"   Total: {total:,} rows")

    # Get columns
    columns_sql = f"SELECT * FROM {table_name} LIMIT 1"
    columns = list(source_conn.execute(text(columns_sql)).keys())
    col_list = ','.join(columns)

    uploaded = 0
    start_time = time.time()
    last_update = start_time

    # Stream in large batches
    for offset in range(0, total, batch_size):
        limit = min(batch_size, total - offset)

        # Fetch batch from source
        fetch_sql = f"SELECT {col_list} FROM {table_name} ORDER BY id LIMIT {limit} OFFSET {offset}"
        rows = source_conn.execute(text(fetch_sql)).fetchall()

        if not rows:
            break

        # Build upsert query (PostgreSQL specific)
        placeholders = ','.join([f'({",".join(["%s"] * len(columns))})'] * len(rows))
        upsert_sql = f"""
            INSERT INTO {table_name} ({col_list})
            VALUES {placeholders}
            ON CONFLICT DO NOTHING
        """

        # Flatten values
        values = []
        for row in rows:
            values.extend(row)

        # Execute batch
        target_conn.execute(text(upsert_sql), values)
        target_conn.commit()

        uploaded += len(rows)

        # Progress update (every 5 seconds)
        now = time.time()
        if now - last_update >= 5 or uploaded >= total:
            elapsed = now - start_time
            rate = uploaded / elapsed if elapsed > 0 else 0
            pct = (uploaded / total * 100) if total > 0 else 0
            eta_secs = (total - uploaded) / rate if rate > 0 else 0

            print(
                f"   {uploaded:,}/{total:,} ({pct:5.1f}%) "
                f"| {rate:6.0f} rows/s "
                f"| ETA: {int(eta_secs/60):3d}m {int(eta_secs%60):02d}s",
                end='\r'
            )
            last_update = now

    elapsed = time.time() - start_time
    print(f"   ✓ {uploaded:,} rows in {elapsed:6.1f}s ({uploaded/elapsed:.0f} rows/s)")

    return uploaded

def main():
    print("=" * 80)
    print("EFFICIENT BACKFILL UPLOAD TO RAILWAY")
    print("=" * 80)

    try:
        source_engine, target_engine = get_engines()
        print("✓ Connected to both databases")
    except Exception as e:
        print(f"✗ Connection failed: {e}")
        sys.exit(1)

    print()

    total_uploaded = 0
    tables_to_upload = [
        ('markets', BATCH_SIZE['markets']),
        ('outcomes', BATCH_SIZE['outcomes']),
        ('ohlcv_bars', BATCH_SIZE['ohlcv_bars']),
    ]

    overall_start = time.time()

    with source_engine.connect() as source_conn, target_engine.connect() as target_conn:
        # Get initial counts
        print("📊 Source database statistics:")
        for table, _ in tables_to_upload:
            count = source_conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
            print(f"   {table:12s}: {count:>10,}")
        print()

        # Upload each table
        for table, batch_size in tables_to_upload:
            uploaded = stream_table(source_conn, target_conn, table, batch_size)
            total_uploaded += uploaded

    overall_elapsed = time.time() - overall_start

    # Summary
    print()
    print("=" * 80)
    print("✓ UPLOAD COMPLETE")
    print("=" * 80)
    print(f"Total records uploaded: {total_uploaded:,}")
    print(f"Time elapsed:           {overall_elapsed/60:.1f} minutes")
    print(f"Average speed:          {total_uploaded/overall_elapsed:.0f} rows/second")
    print()

    print("Next steps:")
    print("  1. Validate: railway run python scripts/railway/validate_full_backfill_upload.py")
    print("  2. Backtest: railway run python scripts/railway/run_backtest_on_railway_data.py")
    print()

if __name__ == "__main__":
    main()
