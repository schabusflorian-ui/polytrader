#!/usr/bin/env python3
"""
One-off script to analyze factor coverage in the database.
Reads DATABASE_URL from the environment (do not commit credentials).

Usage:
  DATABASE_URL='postgresql://...' python scripts/analyze_factors_db.py
"""

import os
import sys


def main() -> int:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("ERROR: Set DATABASE_URL in the environment", file=sys.stderr)
        return 1

    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)

    from sqlalchemy import create_engine, text

    engine = create_engine(database_url)
    min_liq = 100.0

    print("=" * 60)
    print("Factor coverage analysis (in-scope: open, liquidity >= 100)")
    print("=" * 60)

    with engine.connect() as conn:
        # 1) Total in-scope markets
        r = conn.execute(
            text("SELECT COUNT(*) AS total FROM markets WHERE status = 'open' AND liquidity >= :min_liq"),
            {"min_liq": min_liq},
        )
        row = r.fetchone()
        total_markets = row.total if row else 0
        print(f"\n1. In-scope markets (open, liquidity >= {min_liq}): {total_markets}")

        # 2) Markets with at least one factor row in last 2h
        r = conn.execute(
            text("""
                SELECT COUNT(DISTINCT mfs.market_id) AS fresh
                FROM market_factor_scores mfs
                JOIN markets m ON mfs.market_id = m.id
                WHERE m.status = 'open' AND m.liquidity >= :min_liq
                  AND mfs.score_date > NOW() - INTERVAL '2 hours'
            """),
            {"min_liq": min_liq},
        )
        row = r.fetchone()
        fresh_markets = row.fresh if row else 0
        print(f"2. In-scope markets with a factor row in last 2h: {fresh_markets}")

        if total_markets > 0:
            pct = round(100.0 * fresh_markets / total_markets, 2)
            print(f"   → Market coverage (fresh/total): {pct}% (threshold 80%)")
        else:
            print("   → No in-scope markets.")

        # 3) Total rows in market_factor_scores (and for in-scope)
        r = conn.execute(text("SELECT COUNT(*) AS c FROM market_factor_scores"))
        total_rows = r.fetchone().c
        r = conn.execute(
            text("""
                SELECT COUNT(*) AS c FROM market_factor_scores mfs
                JOIN markets m ON mfs.market_id = m.id
                WHERE m.status = 'open' AND m.liquidity >= :min_liq
            """),
            {"min_liq": min_liq},
        )
        inscope_rows = r.fetchone().c
        print(f"\n3. market_factor_scores: total rows = {total_rows}, in-scope rows = {inscope_rows}")

        # 4) Min/max score_date (in-scope)
        r = conn.execute(
            text("""
                SELECT MIN(mfs.score_date) AS oldest, MAX(mfs.score_date) AS newest
                FROM market_factor_scores mfs
                JOIN markets m ON mfs.market_id = m.id
                WHERE m.status = 'open' AND m.liquidity >= :min_liq
            """),
            {"min_liq": min_liq},
        )
        row = r.fetchone()
        if row and (row.oldest or row.newest):
            print(f"4. In-scope score_date range: oldest = {row.oldest}, newest = {row.newest}")
        else:
            print("4. No in-scope factor rows.")

    print("\n" + "=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
