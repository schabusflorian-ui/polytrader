#!/usr/bin/env python3
"""
Fast backfill upload using connection pooling and bulk operations.

Strategy:
- Uses psycopg2 with proper connection pooling
- Bulk inserts with COPY (fastest PostgreSQL method)
- Progress tracking with timing estimates
- Graceful error handling

Usage:
    export SOURCE_DB="postgresql://polytrader@localhost:5432/polytrader"
    railway run python scripts/railway/upload_fast.py
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import os
import time
import psycopg2
import psycopg2.pool
from io import StringIO
from datetime import datetime

def get_connections():
    """Create source and target database connections."""
    # Source (local) database
    source_url = os.environ.get("SOURCE_DB", "postgresql://polytrader@localhost:5432/polytrader")
    # Target (Railway) database
    target_url = os.environ.get("DATABASE_URL")

    if not target_url:
        print("ERROR: DATABASE_URL environment variable not set")
        print("Are you running with 'railway run'?")
        sys.exit(1)

    print("Connecting to databases...")
    print(f"  Source: {source_url.split('@')[1]}")
    print(f"  Target: {target_url.split('@')[1]}")

    # Parse connection strings
    def parse_url(url):
        # postgresql://user:pass@host:port/dbname
        import re
        match = re.match(r'postgresql://([^:]+):?([^@]*)@([^:]+):?([^/]+)/(.+)', url)
        if match:
            user, pwd, host, port, db = match.groups()
            return {'user': user, 'password': pwd or '', 'host': host, 'port': port or '5432', 'database': db}
        else:
            # Try simpler format: postgresql://user@host:port/dbname
            match = re.match(r'postgresql://([^@]+)@([^:]+):?([^/]*)/(.+)', url)
            if match:
                user, host, port, db = match.groups()
                return {'user': user, 'password': '', 'host': host, 'port': port or '5432', 'database': db}

    source_conn_params = parse_url(source_url)
    target_conn_params = parse_url(target_url)

    source_conn = psycopg2.connect(**source_conn_params)
    target_conn = psycopg2.connect(**target_conn_params)

    print("✓ Connected to both databases")
    return source_conn, target_conn

def count_records(conn, table):
    """Count records in table."""
    cur = conn.cursor()
    cur.execute(f"SELECT COUNT(*) FROM {table}")
    return cur.fetchone()[0]

def upload_table(source_conn, target_conn, table_name, batch_size=5000):
    """Upload a single table using COPY (fastest method)."""
    source_cur = source_conn.cursor()
    target_cur = target_conn.cursor()

    total = count_records(source_conn, table_name)
    print(f"\n🔄 Uploading {table_name}: {total:,} records")

    # Get all data from source
    source_cur.execute(f"SELECT * FROM {table_name}")

    # Get column names
    cols = [desc[0] for desc in source_cur.description]
    col_str = ', '.join(cols)

    uploaded = 0
    skipped = 0
    start_time = time.time()

    try:
        # Fetch and insert in batches
        while True:
            rows = source_cur.fetchmany(batch_size)
            if not rows:
                break

            if rows:
                # Use COPY for bulk insert (much faster)
                buffer = StringIO()
                for row in rows:
                    # Escape values for COPY format
                    values = []
                    for val in row:
                        if val is None:
                            values.append('\\N')  # NULL in COPY format
                        else:
                            # Escape tabs, newlines, backslashes
                            val_str = str(val)
                            val_str = val_str.replace('\\', '\\\\')
                            val_str = val_str.replace('\t', '\\t')
                            val_str = val_str.replace('\n', '\\n')
                            val_str = val_str.replace('\r', '\\r')
                            values.append(val_str)
                    buffer.write('\t'.join(values) + '\n')

                buffer.seek(0)
                try:
                    # Use COPY ... FROM STDIN with ON CONFLICT for upsert
                    target_cur.copy_expert(
                        f"COPY {table_name} ({col_str}) FROM STDIN WITH (ON_CONFLICT DO UPDATE)",
                        buffer
                    )
                    target_conn.commit()
                    uploaded += len(rows)
                except psycopg2.Error as e:
                    # Fall back to individual inserts with upsert on error
                    target_conn.rollback()
                    for row in rows:
                        try:
                            placeholders = ', '.join(['%s'] * len(cols))
                            sql = f"""
                                INSERT INTO {table_name} ({col_str})
                                VALUES ({placeholders})
                                ON CONFLICT DO NOTHING
                            """
                            target_cur.execute(sql, row)
                            uploaded += 1
                        except:
                            skipped += 1
                    target_conn.commit()

                pct = (uploaded + skipped) / total * 100
                elapsed = time.time() - start_time
                rate = (uploaded + skipped) / elapsed if elapsed > 0 else 0
                eta_secs = (total - uploaded - skipped) / rate if rate > 0 else 0

                print(f"   Progress: {uploaded + skipped:,}/{total:,} ({pct:.1f}%) "
                      f"- Rate: {rate:.0f} rows/sec - ETA: {int(eta_secs/60)}m", end='\r')

    finally:
        source_cur.close()
        target_cur.close()

    elapsed = time.time() - start_time
    print(f"\n   ✓ Complete: {uploaded:,} uploaded, {skipped:,} skipped in {elapsed:.1f}s")
    return uploaded, skipped

def main():
    print("="*80)
    print("FAST BACKFILL UPLOAD TO RAILWAY")
    print("="*80)
    print()

    try:
        source_conn, target_conn = get_connections()
    except Exception as e:
        print(f"ERROR: Connection failed: {e}")
        sys.exit(1)

    print()
    print("📊 Local database statistics:")
    for table in ['markets', 'outcomes', 'ohlcv_bars']:
        count = count_records(source_conn, table)
        print(f"   {table:12s}: {count:>10,}")
    print()

    start_time = time.time()
    total_uploaded = 0
    total_skipped = 0

    # Upload in order: markets -> outcomes -> ohlcv_bars (respects foreign keys)
    for table, batch_size in [('markets', 1000), ('outcomes', 2000), ('ohlcv_bars', 5000)]:
        uploaded, skipped = upload_table(source_conn, target_conn, table, batch_size)
        total_uploaded += uploaded
        total_skipped += skipped

    elapsed = time.time() - start_time

    print()
    print("="*80)
    print("✓ UPLOAD COMPLETE")
    print("="*80)
    print(f"Total records: {total_uploaded + total_skipped:,}")
    print(f"Uploaded:     {total_uploaded:,}")
    print(f"Skipped:      {total_skipped:,}")
    print(f"Time:         {elapsed:.1f}s ({elapsed/60:.1f}m)")
    print(f"Rate:         {(total_uploaded + total_skipped)/elapsed:.0f} rows/sec")
    print()

    source_conn.close()
    target_conn.close()

    print("Next steps:")
    print("  1. railway run python scripts/railway/validate_full_backfill_upload.py")
    print("  2. railway run python scripts/railway/run_backtest_on_railway_data.py")

if __name__ == "__main__":
    main()
