#!/usr/bin/env python3
"""List markets whose outcomes are entirely in orderbook_skip_list; optionally mark resolved.

Such markets have no orderbook on Polymarket (all outcomes 404). Marking them
resolved removes them from list_open so the orderbook collector no longer
includes them. This reduces cycle size and failures; market/outcome rows stay.

Usage:
    # List only
    python scripts/diagnostic/list_and_optional_remove_404_markets.py

    # Mark those markets as resolved (they drop out of orderbook list)
    python scripts/diagnostic/list_and_optional_remove_404_markets.py --mark-resolved
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from sqlalchemy import text

from polytrader.data.storage import get_database


def main():
    parser = argparse.ArgumentParser(description="List/mark markets fully in orderbook_skip_list")
    parser.add_argument(
        "--mark-resolved",
        action="store_true",
        help="Set status='resolved' for those markets (they leave list_open)",
    )
    args = parser.parse_args()

    db = get_database()
    with db.session() as session:
        # Markets where every outcome is in the skip list
        q = text("""
            SELECT m.id, m.question, m.status
            FROM markets m
            WHERE m.status = 'open'
            AND NOT EXISTS (
                SELECT 1 FROM outcomes o
                WHERE o.market_id = m.id
                AND (o.clob_token_id IS NULL OR o.clob_token_id NOT IN (
                    SELECT clob_token_id FROM orderbook_skip_list WHERE market_id = m.id
                ))
            )
            AND EXISTS (SELECT 1 FROM outcomes o WHERE o.market_id = m.id AND o.clob_token_id IS NOT NULL)
        """)
        rows = session.execute(q).fetchall()

    if not rows:
        print("No open markets have all outcomes in orderbook_skip_list.")
        return 0

    print(f"Found {len(rows)} open market(s) whose outcomes are all in orderbook_skip_list:\n")
    for r in rows:
        q = (r.question or "")[:70]
        print(f"  {r.id}  {q}...")

    if not args.mark_resolved:
        print("\nRun with --mark-resolved to set status='resolved' so they leave the collector list.")
        return 0

    with db.session() as session:
        for r in rows:
            session.execute(
                text("UPDATE markets SET status = 'resolved' WHERE id = :id"),
                {"id": r.id},
            )
        session.commit()
    print(f"\nMarked {len(ids)} market(s) as resolved. They will no longer appear in orderbook collection.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
