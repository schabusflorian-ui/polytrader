#!/usr/bin/env python3
"""
Check orderbook_snapshots coverage for markets that have signals in the last 12h.

Use to verify whether ExecutionValidator can find orderbooks for signal markets
(no_orderbook → all rejected). Run from repo root with DATABASE_URL set.

Usage:
  python scripts/diagnostic/check_orderbook_coverage_for_signals.py
"""

import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent.parent
src_root = project_root / "src"
if str(src_root) not in sys.path:
    sys.path.insert(0, str(src_root))

from sqlalchemy import text

from polytrader.data.storage import get_database


def main() -> None:
    db = get_database()
    with db.session() as session:
        # Distinct (market_id, outcome_id) from signals in last 12h
        rows = session.execute(
            text("""
                SELECT DISTINCT market_id, outcome_id
                FROM signals
                WHERE timestamp > NOW() - INTERVAL '12 hours'
                  AND market_id IS NOT NULL
                  AND outcome_id IS NOT NULL
            """)
        ).fetchall()
    n_pairs = len(rows)
    if n_pairs == 0:
        print("No (market_id, outcome_id) pairs from signals in last 12h. Nothing to check.")
        return

    with db.session() as session:
        # Distinct (market_id, outcome_id) from signals 12h, left join orderbook_snapshots
        # last 10 min; report count and latest timestamp per pair.
        latest_ob = session.execute(
            text("""
                WITH signal_pairs AS (
                    SELECT DISTINCT market_id, outcome_id
                    FROM signals
                    WHERE timestamp > NOW() - INTERVAL '12 hours'
                      AND market_id IS NOT NULL
                      AND outcome_id IS NOT NULL
                ),
                ob_recent AS (
                    SELECT market_id, outcome_id,
                           COUNT(*) AS snapshot_count,
                           MAX(timestamp) AS latest_ts
                    FROM orderbook_snapshots
                    WHERE timestamp > NOW() - INTERVAL '10 minutes'
                    GROUP BY market_id, outcome_id
                )
                SELECT s.market_id, s.outcome_id,
                       COALESCE(o.snapshot_count, 0) AS snapshot_count,
                       o.latest_ts AS latest_snapshot_ts
                FROM signal_pairs s
                LEFT JOIN ob_recent o ON s.market_id = o.market_id AND s.outcome_id = o.outcome_id
                ORDER BY COALESCE(o.snapshot_count, 0) DESC, s.market_id
            """)
        ).fetchall()

    with_coverage = sum(1 for r in latest_ob if (r[2] or 0) > 0)
    without_coverage = n_pairs - with_coverage

    print()
    print("=" * 60)
    print("Orderbook coverage for signal markets (last 12h)")
    print("=" * 60)
    print(f"  Signal (market_id, outcome_id) pairs: {n_pairs}")
    print(f"  With recent orderbook (last 10 min): {with_coverage}")
    print(f"  Without recent orderbook: {without_coverage}")
    if without_coverage > 0:
        print("  → ExecutionValidator may reject these as no_orderbook.")
    print()
    print("  First 20 pairs (snapshot_count, latest_ts):")
    for r in latest_ob[:20]:
        mid, oid, count, ts = r[0], r[1], r[2] or 0, r[3]
        ts_str = ts.isoformat() if ts else "N/A"
        print(f"    {mid} / {oid}  count={count}  latest={ts_str}")
    print("=" * 60)


if __name__ == "__main__":
    main()
    sys.exit(0)
