#!/usr/bin/env python3
"""Count markets with hex (condition_id) primary key for quantitative review.

Run against production or a copy with DATABASE_URL or app config set.
Usage: from repo root, DATABASE_URL=postgresql://... python scripts/diagnostic/count_hex_markets.py
Or: python scripts/diagnostic/count_hex_markets.py (uses get_database() from app config).
"""

import sys
from pathlib import Path

# Ensure we can import from src
src_root = Path(__file__).resolve().parent.parent.parent / "src"
if str(src_root) not in sys.path:
    sys.path.insert(0, str(src_root))

from sqlalchemy import text

from polytrader.data.storage import get_database


def main() -> None:
    db = get_database()
    with db.session() as session:
        # Markets whose primary key is hex (condition_id format)
        hex_pk = session.execute(
            text("SELECT COUNT(*) AS n FROM markets WHERE id LIKE '0x%'")
        ).scalar()
        # Total and share
        row = session.execute(
            text("""
                SELECT
                    COUNT(*) AS total,
                    COUNT(*) FILTER (WHERE id LIKE '0x%') AS hex_pk,
                    ROUND(100.0 * COUNT(*) FILTER (WHERE id LIKE '0x%') / NULLIF(COUNT(*), 0), 2) AS hex_pct
                FROM markets
            """)
        ).fetchone()
        total = row[0] if row else 0
        hex_pk_count = row[1] if row else 0
        hex_pct = row[2] if row else 0
        # Open markets with hex id (these hit filter_markets / list_open)
        open_hex = session.execute(
            text(
                "SELECT COUNT(*) FROM markets WHERE status = 'open' AND id LIKE '0x%'"
            )
        ).scalar()

    print("Hex-id (condition_id) market counts")
    print("=" * 50)
    print(f"Total markets: {total:,}")
    print(f"Markets with hex PK (id LIKE '0x%'): {hex_pk_count:,}")
    print(f"Hex PK share: {hex_pct}%")
    print(f"Open markets with hex id: {open_hex:,}")
    print("=" * 50)


if __name__ == "__main__":
    main()
