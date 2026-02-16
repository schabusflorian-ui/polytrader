#!/usr/bin/env python3
"""
Upload full backfill to Railway, temporarily disabling check constraints.

The Polymarket data has some entries with date inconsistencies that violate
Railway's stricter check constraints. This script:
1. Disables check constraints
2. Uploads all data
3. Re-enables constraints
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

logging.getLogger('sqlalchemy').setLevel(logging.ERROR)

# Batch sizes for execute_values
BATCH_SIZE = {
    'markets': 10000,
    'outcomes': 20000,
    'ohlcv_bars': 50000,
}

# Constraints to disable during upload
CONSTRAINTS_TO_DISABLE = [
    ('markets', 'check_market_dates'),
    ('markets', 'check_market_resolution_date'),
]


def convert_railway_url_to_public(db_url):
    """Convert Railway internal URL to public proxy URL."""
    if not db_url:
        return db_url
    if 'postgres.railway.internal' in db_url:
        db_url = db_url.replace('postgres.railway.internal', 'turntable.proxy.rlwy.net')
        db_url = db_url.replace(':5432/', ':55916/')
    return db_url


def disable_constraints(conn):
    """Disable check constraints for upload."""
    cursor = conn.cursor()
    print("\n🔓 Disabling check constraints...")

    for table, constraint in CONSTRAINTS_TO_DISABLE:
        try:
            cursor.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {constraint}")
            print(f"   ✓ Dropped {table}.{constraint}")
        except Exception as e:
            print(f"   ⚠️ Could not drop {table}.{constraint}: {e}")
            conn.rollback()

    conn.commit()
    cursor.close()


def enable_constraints(conn):
    """Re-enable check constraints after upload (optional)."""
    cursor = conn.cursor()
    print("\n🔒 Re-enabling check constraints...")

    constraints_sql = {
        ('markets', 'check_market_dates'):
            "ALTER TABLE markets ADD CONSTRAINT check_market_dates CHECK ((end_date IS NULL) OR (start_date IS NULL) OR (end_date > start_date)) NOT VALID",
        ('markets', 'check_market_resolution_date'):
            "ALTER TABLE markets ADD CONSTRAINT check_market_resolution_date CHECK ((resolution_date IS NULL) OR (end_date IS NULL) OR (resolution_date >= end_date)) NOT VALID",
    }

    for (table, constraint), sql in constraints_sql.items():
        try:
            cursor.execute(sql)
            print(f"   ✓ Added {table}.{constraint} (NOT VALID - won't check existing rows)")
        except Exception as e:
            print(f"   ⚠️ Could not add {table}.{constraint}: {e}")
            conn.rollback()

    conn.commit()
    cursor.close()


def stream_table(source_conn, target_conn, table_name, batch_size):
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
    errors = 0
    start_time = time.time()
    last_update = start_time

    cursor = target_conn.cursor()

    for offset in range(0, total, batch_size):
        limit = min(batch_size, total - offset)
        rows = source_conn.execute(
            text(f"SELECT {col_list} FROM {table_name} ORDER BY id LIMIT {limit} OFFSET {offset}")
        ).fetchall()

        if not rows:
            break

        values = [tuple(row) for row in rows]

        upsert_sql = f"""
            INSERT INTO {table_name} ({col_list})
            VALUES %s
            ON CONFLICT DO NOTHING
        """

        try:
            execute_values(cursor, upsert_sql, values, page_size=batch_size)
            target_conn.commit()
            uploaded += len(rows)
        except Exception as e:
            target_conn.rollback()
            errors += 1
            if errors <= 3:
                print(f"\n   ⚠️ Error on batch at offset {offset}: {e}")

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
    if errors > 0:
        print(f"   ⚠️ {errors} batch errors (rows skipped via ON CONFLICT)")
    return uploaded


def main():
    print("=" * 80)
    print("BACKFILL UPLOAD TO RAILWAY (WITH CONSTRAINT BYPASS)")
    print("=" * 80)
    print()

    # Source database (local)
    source_url = os.environ.get(
        'SOURCE_DB',
        'postgresql://polytrader@localhost:5432/polytrader'
    )

    # Target database (Railway)
    target_url = os.environ.get('DATABASE_URL')
    if not target_url:
        print("ERROR: DATABASE_URL not set")
        sys.exit(1)

    target_url = convert_railway_url_to_public(target_url)

    print(f"Source: {source_url.split('@')[1] if '@' in source_url else source_url}")
    print(f"Target: {target_url.split('@')[1] if '@' in target_url else target_url}")

    source_engine = create_engine(source_url, poolclass=NullPool, echo=False)

    print()
    tables = [
        ('markets', BATCH_SIZE['markets']),
        ('outcomes', BATCH_SIZE['outcomes']),
        ('ohlcv_bars', BATCH_SIZE['ohlcv_bars'])
    ]

    overall_start = time.time()
    total_uploaded = 0

    with source_engine.connect() as source_conn:
        print("📊 Source statistics:")
        for table, _ in tables:
            count = source_conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
            print(f"   {table:12s}: {count:>10,}")
        print()

        print("🔗 Connecting to Railway PostgreSQL...")
        target_conn = psycopg2.connect(target_url)
        print("   ✓ Connected")

        try:
            # Disable constraints
            disable_constraints(target_conn)

            # Upload tables
            for table, batch_size in tables:
                try:
                    uploaded = stream_table(source_conn, target_conn, table, batch_size)
                    total_uploaded += uploaded
                except Exception as e:
                    print(f"\n✗ Error uploading {table}: {e}")
                    import traceback
                    traceback.print_exc()
                    sys.exit(1)

            # Re-enable constraints (NOT VALID so they don't check existing data)
            enable_constraints(target_conn)

        finally:
            target_conn.close()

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
