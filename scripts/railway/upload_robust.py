#!/usr/bin/env python3
"""
Robust Railway Upload Script with Resume, Progress, and Memory Efficiency.

Features:
- Resumable: Saves progress to progress.json, continues from last checkpoint
- Memory-efficient: Streams data with server-side cursors, never loads all rows
- Progress tracking: Real-time progress with ETA, rate, and batch info
- Error handling: Logs skipped records with full details for debugging
- Idempotent: Uses ON CONFLICT DO NOTHING for safe retries

Usage:
    # Set environment variables
    export SOURCE_DATABASE_URL="postgresql://polytrader:polytrader@localhost:5432/polytrader"
    export DATABASE_URL="postgresql://postgres:xxx@host:port/railway"

    # Fresh upload
    python scripts/railway/upload_robust.py

    # Resume from checkpoint
    python scripts/railway/upload_robust.py --resume

    # Specific table only
    python scripts/railway/upload_robust.py --table ohlcv_bars

    # Dry run (count only)
    python scripts/railway/upload_robust.py --dry-run
"""

import sys
import os
import json
import time
import argparse
from pathlib import Path
from datetime import datetime, timezone
from dataclasses import dataclass, asdict, field
from typing import Iterator, Optional
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
import psycopg2
from psycopg2.extras import execute_values

# Configuration
PROGRESS_FILE = Path(__file__).parent / "upload_progress.json"
ERROR_LOG_FILE = Path(__file__).parent / "upload_errors.jsonl"

# Batch sizes - tuned for memory efficiency
BATCH_SIZES = {
    "markets": 5000,
    "outcomes": 10000,
    "ohlcv_bars": 25000,  # Larger batches for OHLCV (smaller row size)
    "strategy_results": 10000,
    "signals": 10000,
    "trades": 5000,
    "positions": 1000,
    "orders": 5000,
}
DEFAULT_BATCH_SIZE = 5000

# Tables in dependency order (foreign keys)
TABLE_ORDER = [
    "markets",
    "outcomes",
    "ohlcv_bars",
    "orderbook_snapshots",
    "strategy_results",
    "strategy_executions",
    "strategy_state",
    "strategy_health",
    "strategy_performance",
    "signals",
    "trades",
    "positions",
    "orders",
    "accounts",
    "account_transactions",
]


def json_serializer(obj):
    """JSON serializer for objects not serializable by default."""
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


@dataclass
class TableProgress:
    """Tracks upload progress for a single table."""
    table: str
    last_id: Optional[str] = None
    rows_uploaded: int = 0
    rows_skipped: int = 0
    started_at: str = ""
    last_updated: str = ""
    completed: bool = False
    source_count: int = 0


@dataclass
class UploadProgress:
    """Tracks overall upload progress."""
    tables: dict = field(default_factory=dict)
    started_at: str = ""
    last_updated: str = ""

    def save(self):
        """Persist progress to disk."""
        self.last_updated = datetime.now(timezone.utc).isoformat()
        with open(PROGRESS_FILE, "w") as f:
            json.dump(asdict(self), f, indent=2, default=json_serializer)

    @classmethod
    def load(cls) -> "UploadProgress":
        """Load progress from disk."""
        if PROGRESS_FILE.exists():
            with open(PROGRESS_FILE) as f:
                data = json.load(f)
                progress = cls()
                progress.started_at = data.get("started_at", "")
                progress.last_updated = data.get("last_updated", "")
                for table, tdata in data.get("tables", {}).items():
                    progress.tables[table] = TableProgress(**tdata)
                return progress
        return cls(started_at=datetime.now(timezone.utc).isoformat())

    def get_table(self, table: str) -> TableProgress:
        """Get or create table progress."""
        if table not in self.tables:
            self.tables[table] = TableProgress(
                table=table,
                started_at=datetime.now(timezone.utc).isoformat(),
            )
        return self.tables[table]


def log_error(table: str, record_id: str, error: str, record_data: dict = None):
    """Log error to JSONL file for debugging."""
    with open(ERROR_LOG_FILE, "a") as f:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "table": table,
            "record_id": record_id,
            "error": str(error)[:500],  # Truncate long errors
        }
        if record_data:
            # Log first few fields for context
            entry["sample_data"] = {k: str(v)[:100] for k, v in list(record_data.items())[:5]}
        f.write(json.dumps(entry, default=json_serializer) + "\n")


def get_source_connection():
    """Get connection to source (local) database."""
    source_url = os.environ.get("SOURCE_DATABASE_URL")
    if not source_url:
        source_url = "postgresql://polytrader:polytrader@localhost:5432/polytrader"
        print(f"Using default SOURCE_DATABASE_URL: {source_url}")

    engine = create_engine(
        source_url,
        poolclass=NullPool,  # Don't pool - we're doing long streaming operations
    )
    return engine


def get_target_connection():
    """Get connection to target (Railway) database."""
    target_url = os.environ.get("DATABASE_URL")
    if not target_url:
        print("ERROR: DATABASE_URL not set")
        sys.exit(1)

    # Convert Railway internal URL to public proxy if needed
    if "postgres.railway.internal" in target_url:
        print("Converting Railway internal URL to public proxy...")
        target_url = target_url.replace("postgres.railway.internal", "turntable.proxy.rlwy.net")
        target_url = target_url.replace(":5432/", ":55916/")

    # Use psycopg2 directly for better control
    return psycopg2.connect(target_url)


def get_table_columns(conn, table_name: str) -> list[str]:
    """Get column names for a table."""
    result = conn.execute(text(f"SELECT * FROM {table_name} LIMIT 0"))
    return list(result.keys())


def get_table_count(conn, table_name: str) -> int:
    """Get total row count for a table."""
    result = conn.execute(text(f"SELECT COUNT(*) FROM {table_name}"))
    return result.scalar()


def get_primary_key_column(table_name: str) -> str:
    """Get primary key column name for ordering."""
    # Most tables use 'id', some use composite keys
    pk_columns = {
        "ohlcv_bars": "id",
        "orderbook_snapshots": "id",
        "strategy_results": "id",
        "markets": "id",
        "outcomes": "id",
        "signals": "id",
        "trades": "id",
        "positions": "id",
        "orders": "id",
    }
    return pk_columns.get(table_name, "id")


def stream_table(
    source_conn,
    table_name: str,
    columns: list[str],
    start_after_id: Optional[str] = None,
    batch_size: int = 5000,
) -> Iterator[list[dict]]:
    """Stream table data using server-side cursor.

    Never loads more than batch_size rows into memory.
    """
    col_list = ",".join(f'"{c}"' for c in columns)
    pk_col = get_primary_key_column(table_name)

    # Build query with optional resume point
    if start_after_id:
        query = text(f"""
            SELECT {col_list} FROM {table_name}
            WHERE "{pk_col}" > :start_id
            ORDER BY "{pk_col}"
        """)
        params = {"start_id": start_after_id}
    else:
        query = text(f"""
            SELECT {col_list} FROM {table_name}
            ORDER BY "{pk_col}"
        """)
        params = {}

    # Use server-side cursor for streaming
    result = source_conn.execution_options(
        stream_results=True
    ).execute(query, params)

    batch = []
    for row in result:
        batch.append(dict(zip(columns, row)))
        if len(batch) >= batch_size:
            yield batch
            batch = []

    if batch:
        yield batch


def upload_batch(
    target_conn,
    table_name: str,
    columns: list[str],
    batch: list[dict],
) -> tuple[int, int]:
    """Upload batch using execute_values with ON CONFLICT DO NOTHING.

    Returns (uploaded_count, skipped_count).
    """
    if not batch:
        return 0, 0

    col_list = ",".join(f'"{c}"' for c in columns)
    values = [tuple(row.get(c) for c in columns) for row in batch]

    sql = f"""
        INSERT INTO {table_name} ({col_list})
        VALUES %s
        ON CONFLICT DO NOTHING
    """

    cursor = target_conn.cursor()
    try:
        execute_values(cursor, sql, values, page_size=len(batch))
        target_conn.commit()
        uploaded = cursor.rowcount
        skipped = len(batch) - uploaded
        return uploaded, skipped
    except Exception as e:
        target_conn.rollback()
        print(f"\n  Batch failed: {e}")
        # Log first record for debugging
        if batch:
            log_error(table_name, str(batch[0].get("id", "unknown")), str(e), batch[0])
        # Fall back to row-by-row
        return upload_batch_fallback(target_conn, table_name, columns, batch)


def upload_batch_fallback(
    target_conn,
    table_name: str,
    columns: list[str],
    batch: list[dict],
) -> tuple[int, int]:
    """Row-by-row fallback when batch fails."""
    uploaded = 0
    skipped = 0

    col_list = ",".join(f'"{c}"' for c in columns)
    placeholders = ",".join(["%s"] * len(columns))

    cursor = target_conn.cursor()
    for row in batch:
        values = tuple(row.get(c) for c in columns)
        sql = f"""
            INSERT INTO {table_name} ({col_list})
            VALUES ({placeholders})
            ON CONFLICT DO NOTHING
        """

        try:
            cursor.execute(sql, values)
            target_conn.commit()
            if cursor.rowcount > 0:
                uploaded += 1
            else:
                skipped += 1
        except Exception as e:
            target_conn.rollback()
            skipped += 1
            log_error(table_name, str(row.get("id", "unknown")), str(e), row)

    return uploaded, skipped


def upload_table(
    source_engine,
    target_conn,
    table_name: str,
    progress: UploadProgress,
    resume: bool = False,
    dry_run: bool = False,
) -> TableProgress:
    """Upload single table with progress tracking."""

    table_progress = progress.get_table(table_name)

    # Check if already completed
    if table_progress.completed and resume:
        print(f"\n{table_name}: Already completed, skipping")
        return table_progress

    batch_size = BATCH_SIZES.get(table_name, DEFAULT_BATCH_SIZE)

    with source_engine.connect() as source_conn:
        # Get columns and count
        columns = get_table_columns(source_conn, table_name)
        total = get_table_count(source_conn, table_name)
        table_progress.source_count = total

        if total == 0:
            print(f"\n{table_name}: Empty table, skipping")
            table_progress.completed = True
            progress.save()
            return table_progress

        print(f"\n{table_name}: {total:,} rows (batch size: {batch_size:,})")

        if dry_run:
            print(f"  [DRY RUN] Would upload {total:,} rows")
            return table_progress

        # Resume from last checkpoint
        start_after = table_progress.last_id if resume else None
        if start_after:
            print(f"  Resuming from ID: {start_after}")

        start_time = time.time()

        for batch in stream_table(
            source_conn,
            table_name,
            columns,
            start_after_id=start_after,
            batch_size=batch_size,
        ):
            uploaded, skipped = upload_batch(target_conn, table_name, columns, batch)

            table_progress.rows_uploaded += uploaded
            table_progress.rows_skipped += skipped
            pk_col = get_primary_key_column(table_name)
            table_progress.last_id = str(batch[-1].get(pk_col))
            table_progress.last_updated = datetime.now(timezone.utc).isoformat()
            progress.save()  # Checkpoint after each batch

            # Progress display
            elapsed = time.time() - start_time
            rate = table_progress.rows_uploaded / elapsed if elapsed > 0 else 0
            pct = (table_progress.rows_uploaded + table_progress.rows_skipped) / total * 100 if total > 0 else 0
            remaining = total - table_progress.rows_uploaded - table_progress.rows_skipped
            eta = remaining / rate if rate > 0 else 0

            print(
                f"  {table_progress.rows_uploaded:,}/{total:,} ({pct:.1f}%) "
                f"| {rate:.0f}/s | ETA: {int(eta/60)}m{int(eta%60):02d}s | "
                f"Skipped: {table_progress.rows_skipped:,}",
                end="\r"
            )

    table_progress.completed = True
    progress.save()

    elapsed = time.time() - start_time
    print(f"\n  Completed: {table_progress.rows_uploaded:,} uploaded, "
          f"{table_progress.rows_skipped:,} skipped in {elapsed:.1f}s")

    return table_progress


def verify_counts(source_engine, target_conn, tables: list[str]) -> dict:
    """Verify row counts match between source and target."""
    print("\n" + "=" * 60)
    print("VERIFICATION")
    print("=" * 60)

    results = {}
    cursor = target_conn.cursor()

    with source_engine.connect() as source_conn:
        for table in tables:
            try:
                source_count = get_table_count(source_conn, table)
                cursor.execute(f"SELECT COUNT(*) FROM {table}")
                target_count = cursor.fetchone()[0]

                match = "OK" if source_count == target_count else "MISMATCH"
                diff = target_count - source_count

                results[table] = {
                    "source": source_count,
                    "target": target_count,
                    "diff": diff,
                    "match": source_count == target_count,
                }

                print(f"{table}: {source_count:,} -> {target_count:,} [{match}]")
            except Exception as e:
                print(f"{table}: ERROR - {e}")
                results[table] = {"error": str(e)}

    return results


def main():
    parser = argparse.ArgumentParser(description="Robust Railway Database Upload")
    parser.add_argument("--resume", action="store_true", help="Resume from checkpoint")
    parser.add_argument("--table", help="Upload specific table only")
    parser.add_argument("--dry-run", action="store_true", help="Count only, don't upload")
    parser.add_argument("--verify", action="store_true", help="Verify counts only")
    parser.add_argument("--reset", action="store_true", help="Reset progress file")
    args = parser.parse_args()

    # Reset progress if requested
    if args.reset and PROGRESS_FILE.exists():
        PROGRESS_FILE.unlink()
        print("Progress file reset")
        if ERROR_LOG_FILE.exists():
            ERROR_LOG_FILE.unlink()
            print("Error log reset")

    # Get connections
    source_engine = get_source_connection()
    target_conn = get_target_connection()

    # Set timeouts on target
    cursor = target_conn.cursor()
    cursor.execute("SET statement_timeout = '600s'")
    cursor.execute("SET lock_timeout = '30s'")
    target_conn.commit()

    # Determine tables to upload
    tables = [args.table] if args.table else TABLE_ORDER

    # Filter to existing tables only
    with source_engine.connect() as conn:
        existing = set()
        for table in tables:
            try:
                conn.execute(text(f"SELECT 1 FROM {table} LIMIT 1"))
                existing.add(table)
            except Exception:
                pass
        tables = [t for t in tables if t in existing]

    print(f"Tables to process: {', '.join(tables)}")

    # Verify only mode
    if args.verify:
        verify_counts(source_engine, target_conn, tables)
        target_conn.close()
        return

    # Load or create progress
    progress = UploadProgress.load() if args.resume else UploadProgress(
        started_at=datetime.now(timezone.utc).isoformat()
    )

    # Upload tables
    print("\n" + "=" * 60)
    print("UPLOADING DATA")
    print("=" * 60)

    for table in tables:
        try:
            upload_table(
                source_engine,
                target_conn,
                table,
                progress,
                resume=args.resume,
                dry_run=args.dry_run,
            )
        except Exception as e:
            print(f"\n  ERROR uploading {table}: {e}")
            log_error(table, "table_level", str(e))
            continue

    # Verify counts
    if not args.dry_run:
        verify_counts(source_engine, target_conn, tables)

    target_conn.close()

    # Summary
    print("\n" + "=" * 60)
    print("UPLOAD COMPLETE")
    print("=" * 60)

    total_uploaded = sum(t.rows_uploaded for t in progress.tables.values())
    total_skipped = sum(t.rows_skipped for t in progress.tables.values())
    print(f"Total: {total_uploaded:,} uploaded, {total_skipped:,} skipped")

    if ERROR_LOG_FILE.exists():
        error_count = sum(1 for _ in open(ERROR_LOG_FILE))
        if error_count > 0:
            print(f"Errors logged to: {ERROR_LOG_FILE} ({error_count} entries)")


if __name__ == "__main__":
    main()