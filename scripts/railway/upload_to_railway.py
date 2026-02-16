#!/usr/bin/env python3
"""
Upload full backfill to Railway with public proxy URL handling.

Converts internal postgres.railway.internal to public proxy automatically.
Uses psycopg2 execute_values for fast bulk inserts.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import os
import time
import logging
import psycopg2
from psycopg2.extras import execute_values
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

# Suppress SQLAlchemy logging
logging.getLogger('sqlalchemy').setLevel(logging.ERROR)

# Batch sizes - larger batches for execute_values
BATCH_SIZE = {
    'markets': 10000,
    'outcomes': 20000,
    'ohlcv_bars': 50000,
}

def convert_railway_url_to_public(db_url):
    """Convert Railway internal URL to public proxy URL."""
    if not db_url:
        return db_url

    # Railway internal: postgresql://user:pass@postgres.railway.internal:5432/railway
    # Public proxy: postgresql://user:pass@turntable.proxy.rlwy.net:55916/railway

    if 'postgres.railway.internal' in db_url:
        print("   Converting internal Railway URL to public proxy...")
        db_url = db_url.replace('postgres.railway.internal', 'turntable.proxy.rlwy.net')
        db_url = db_url.replace(':5432/', ':55916/')
        print(f"   ✓ Converted to public proxy (turntable.proxy.rlwy.net:55916)")

    return db_url

def get_engines():
    """Get source and target database engines."""
    source_url = os.environ.get(
        'SOURCE_DB',
        'postgresql://polytrader@localhost:5432/polytrader'
    )
    target_url = os.environ.get('DATABASE_URL')

    if not target_url:
        print("ERROR: DATABASE_URL not set")
        sys.exit(1)

    # Convert Railway internal URL to public proxy
    target_url = convert_railway_url_to_public(target_url)

    print(f"Source: {source_url.split('@')[1] if '@' in source_url else source_url}")
    print(f"Target: {target_url.split('@')[1] if '@' in target_url else target_url}")

    source_engine = create_engine(source_url, poolclass=NullPool, echo=False)
    target_engine = create_engine(target_url, poolclass=NullPool, echo=False, connect_args={'connect_timeout': 30})

    return source_engine, target_engine

def stream_table(source_conn, target_psycopg_conn, table_name, batch_size):
    """Stream table from source to target using psycopg2 execute_values."""
    print(f"\n📤 Uploading {table_name}...")

    total = source_conn.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar()
    print(f"   Total: {total:,} rows")

    if total == 0:
        print("   ✓ No rows to upload")
        return 0

    columns = list(source_conn.execute(text(f"SELECT * FROM {table_name} LIMIT 1")).keys())
    col_list = ','.join(columns)

    uploaded = 0
    start_time = time.time()
    last_update = start_time

    # Use psycopg2 cursor for fast bulk inserts
    cursor = target_psycopg_conn.cursor()

    for offset in range(0, total, batch_size):
        limit = min(batch_size, total - offset)
        rows = source_conn.execute(text(f"SELECT {col_list} FROM {table_name} ORDER BY id LIMIT {limit} OFFSET {offset}")).fetchall()

        if not rows:
            break

        # Convert SQLAlchemy rows to tuples
        values = [tuple(row) for row in rows]

        upsert_sql = f"""
            INSERT INTO {table_name} ({col_list})
            VALUES %s
            ON CONFLICT DO NOTHING
        """

        try:
            execute_values(cursor, upsert_sql, values, page_size=batch_size)
            target_psycopg_conn.commit()
            uploaded += len(rows)
        except Exception as e:
            target_psycopg_conn.rollback()
            print(f"\n   ⚠️  Error on batch at offset {offset}: {e}")
            # Continue with next batch

        now = time.time()
        if now - last_update >= 2 or uploaded >= total:
            elapsed = now - start_time
            rate = uploaded / elapsed if elapsed > 0 else 0
            pct = (uploaded / total * 100) if total > 0 else 0
            eta_secs = (total - uploaded) / rate if rate > 0 else 0

            print(
                f"   {uploaded:,}/{total:,} ({pct:5.1f}%) | {rate:6.0f} rows/s | ETA: {int(eta_secs/60):3d}m {int(eta_secs%60):02d}s",
                end='\r'
            )
            last_update = now

    cursor.close()
    elapsed = time.time() - start_time
    rate = uploaded / elapsed if elapsed > 0 else 0
    print(f"\n   ✓ Complete: {uploaded:,} rows in {elapsed:6.1f}s ({rate:.0f} rows/s)")
    return uploaded

def main():
    print("=" * 80)
    print("BACKFILL UPLOAD TO RAILWAY (WITH PUBLIC PROXY)")
    print("=" * 80)
    print()

    try:
        source_engine, target_engine = get_engines()
        print("✓ Engines created")
    except Exception as e:
        print(f"✗ Connection failed: {e}")
        sys.exit(1)

    # Get target URL for psycopg2 direct connection
    target_url = os.environ.get('DATABASE_URL')
    target_url = convert_railway_url_to_public(target_url)

    print()

    total_uploaded = 0
    tables = [('markets', BATCH_SIZE['markets']), ('outcomes', BATCH_SIZE['outcomes']), ('ohlcv_bars', BATCH_SIZE['ohlcv_bars'])]

    overall_start = time.time()

    # Use SQLAlchemy for source (reads), psycopg2 for target (fast bulk writes)
    with source_engine.connect() as source_conn:
        print("📊 Source statistics:")
        for table, _ in tables:
            count = source_conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
            print(f"   {table:12s}: {count:>10,}")
        print()

        # Connect to target with psycopg2 directly for fast bulk inserts
        print("🔗 Connecting to Railway PostgreSQL...")
        target_psycopg_conn = psycopg2.connect(target_url)
        print("   ✓ Connected")

        try:
            for table, batch_size in tables:
                try:
                    uploaded = stream_table(source_conn, target_psycopg_conn, table, batch_size)
                    total_uploaded += uploaded
                except Exception as e:
                    print(f"\n✗ Error uploading {table}: {e}")
                    import traceback
                    traceback.print_exc()
                    sys.exit(1)
        finally:
            target_psycopg_conn.close()

    overall_elapsed = time.time() - overall_start

    print()
    print("=" * 80)
    print("✓ UPLOAD COMPLETE")
    print("=" * 80)
    print(f"Total records: {total_uploaded:,}")
    print(f"Time: {overall_elapsed/60:.1f} minutes")
    print(f"Speed: {total_uploaded/overall_elapsed:.0f} rows/second")
    print()

if __name__ == "__main__":
    main()
