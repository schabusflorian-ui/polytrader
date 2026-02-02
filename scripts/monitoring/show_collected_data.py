#!/usr/bin/env python3
"""
Show collected Agent 04 / whale / flow / trader data (counts and sample rows).

Uses DATABASE_URL from environment when set (PostgreSQL); otherwise SQLite
at project root (polytrader.db). Run from project root so .env is loaded
if you use it.

Usage:
    From project root:
    python scripts/monitoring/show_collected_data.py
    python scripts/monitoring/show_collected_data.py --limit 10
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Project root: scripts/monitoring/show_collected_data.py -> 2 parents
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

# Optional: load .env so DATABASE_URL is set
_env_file = PROJECT_ROOT / ".env"
if _env_file.exists():
    with open(_env_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def get_connection():
    """Return a DB connection (PostgreSQL or SQLite) and a flag for DB type."""
    db_url = os.environ.get("DATABASE_URL")
    if db_url and db_url.strip().lower().startswith("postgresql"):
        try:
            import psycopg2
            # Parse postgresql://user:pass@host:port/dbname
            u = db_url.strip().replace("postgresql://", "")
            if "@" in u:
                auth, rest = u.split("@", 1)
                user, passwd = auth.split(":", 1)
                host_port, dbname = rest.split("/", 1)
                host, port = host_port.rsplit(":", 1) if ":" in host_port else (host_port, "5432")
                conn = psycopg2.connect(
                    host=host, port=port, dbname=dbname, user=user, password=passwd
                )
            else:
                conn = psycopg2.connect(db_url)
            return conn, "postgres"
        except Exception as e:
            print(f"PostgreSQL connect failed: {e}", file=sys.stderr)
            sys.exit(1)
    # SQLite at project root
    db_path = PROJECT_ROOT / "polytrader.db"
    import sqlite3
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn, "sqlite"


def run_query(conn, db_type: str, sql: str, params=None):
    """Execute query and return list of rows as dicts (Postgres) or Row (SQLite)."""
    cur = conn.cursor()
    cur.execute(sql, params or ())
    if db_type == "postgres":
        columns = [d[0] for d in cur.description]
        return [dict(zip(columns, row)) for row in cur.fetchall()]
    return cur.fetchall()


def count(conn, db_type: str, table: str) -> int | None:
    """Return row count for table; None if table missing."""
    try:
        rows = run_query(conn, db_type, f"SELECT COUNT(*) AS n FROM {table}")
        return rows[0]["n"] if db_type == "postgres" else rows[0][0]
    except Exception:
        return None


def sample(conn, db_type: str, table: str, columns: str, order_col: str, limit: int = 5):
    """Return up to `limit` rows from table."""
    try:
        return run_query(
            conn,
            db_type,
            f"SELECT {columns} FROM {table} ORDER BY {order_col} DESC LIMIT {limit}",
        )
    except Exception:
        return []


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Show collected Agent 04 / whale / flow data")
    parser.add_argument("--limit", type=int, default=5, help="Sample rows per table (default 5)")
    args = parser.parse_args()
    limit = max(1, min(args.limit, 50))

    conn, db_type = get_connection()
    db_label = "PostgreSQL" if db_type == "postgres" else f"SQLite ({PROJECT_ROOT / 'polytrader.db'})"
    print(f"Database: {db_label}\n")

    # Prerequisite tables (why flow / performance might be empty)
    print("--- Prerequisite data (for flow & trader performance) ---")
    for table, col in [
        ("ohlcv_bars", "timestamp"),
        ("trades", "created_at"),
        ("trader_profiles", "trader_id"),
    ]:
        n = count(conn, db_type, table)
        if n is None:
            print(f"  {table}: (table not found)")
        else:
            print(f"  {table}: {n:,} rows")

    # Agent 04 collected data
    print("\n--- Collected data (Agent 04 pipelines) ---")
    tables_config = [
        (
            "whale_position_snapshots",
            "trader_address, snapshot_timestamp, market_id, outcome_id, shares, position_value_usd",
            "snapshot_timestamp",
        ),
        (
            "market_flow_metrics",
            "market_id, outcome_id, timestamp, buy_volume, sell_volume, whale_imbalance",
            "timestamp",
        ),
        (
            "trader_performance_history",
            "recorded_date, trader_address, total_pnl, win_rate, total_trades, composite_score, composite_rank",
            "recorded_date",
        ),
    ]
    for table, cols, order_col in tables_config:
        n = count(conn, db_type, table)
        if n is None:
            print(f"\n  {table}: (table not found)")
            continue
        print(f"\n  {table}: {n:,} rows")
        if n > 0:
            rows = sample(conn, db_type, table, cols, order_col, limit=limit)
            for i, row in enumerate(rows, 1):
                if db_type == "postgres":
                    print(f"    [{i}] {row}")
                else:
                    print(f"    [{i}] {dict(row)}")

    # Optional: rankings
    for table in ("trader_performance_rankings", "trader_composite_scores"):
        n = count(conn, db_type, table)
        if n is not None:
            print(f"\n  {table}: {n:,} rows")

    conn.close()
    print("\nDone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
