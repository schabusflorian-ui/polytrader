#!/usr/bin/env python3
"""Validate signal generation: run same diagnostic queries as health /diagnostic.

Reports signals in last 12h, by source, hourly rate; orders and trades in last 12h.
Run from repo root with DATABASE_URL or app config set.
"""

import sys
from pathlib import Path

src_root = Path(__file__).resolve().parent.parent.parent / "src"
if str(src_root) not in sys.path:
    sys.path.insert(0, str(src_root))

from sqlalchemy import text

from polytrader.data.storage import get_database


def main() -> None:
    db = get_database()
    with db.session() as session:
        # Signals (12h)
        row = session.execute(
            text("""
                SELECT COUNT(*) as total,
                       COUNT(DISTINCT source) as sources,
                       COUNT(DISTINCT market_id) as markets
                FROM signals
                WHERE timestamp > NOW() - INTERVAL '12 hours'
            """)
        ).fetchone()
        signals_12h = {"total": row[0], "sources": row[1], "markets": row[2]}

        rows = session.execute(
            text("""
                SELECT source, COUNT(*) as count
                FROM signals
                WHERE timestamp > NOW() - INTERVAL '12 hours'
                GROUP BY source ORDER BY count DESC LIMIT 10
            """)
        ).fetchall()
        signals_by_source = [{"source": r[0], "count": r[1]} for r in rows]

        rows = session.execute(
            text("""
                SELECT DATE_TRUNC('hour', timestamp) as hour, COUNT(*) as signals
                FROM signals
                WHERE timestamp > NOW() - INTERVAL '6 hours'
                GROUP BY 1 ORDER BY 1 DESC
            """)
        ).fetchall()
        signal_rate_hourly = [
            {"hour": r[0].isoformat() if r[0] else None, "count": r[1]} for r in rows
        ]

        # Orders (12h)
        rows = session.execute(
            text("""
                SELECT status, COUNT(*) as count
                FROM orders
                WHERE created_at > NOW() - INTERVAL '12 hours'
                GROUP BY status
            """)
        ).fetchall()
        orders_12h = {r[0]: r[1] for r in rows} if rows else {}

        # Trades (12h)
        row = session.execute(
            text("""
                SELECT COUNT(*) as trades,
                       COALESCE(SUM(quantity::numeric * price::numeric), 0) as volume
                FROM trades
                WHERE timestamp > NOW() - INTERVAL '12 hours'
            """)
        ).fetchone()
        trades_12h = {"count": row[0], "volume": float(row[1])}

    print("Signal generation validation (same as health /diagnostic)")
    print("=" * 60)
    print("Signals (last 12h):")
    print(f"  total: {signals_12h['total']:,}  sources: {signals_12h['sources']}  markets: {signals_12h['markets']}")
    if signals_by_source:
        print("  by source (top 10):")
        for s in signals_by_source:
            print(f"    {s['source']}: {s['count']:,}")
    print("  hourly rate (last 6h):")
    for r in signal_rate_hourly:
        print(f"    {r['hour']}: {r['count']:,}")
    print("Orders (last 12h):", orders_12h)
    print("Trades (last 12h):", trades_12h["count"], "trades, volume:", trades_12h["volume"])
    print("=" * 60)


if __name__ == "__main__":
    main()
    sys.exit(0)
