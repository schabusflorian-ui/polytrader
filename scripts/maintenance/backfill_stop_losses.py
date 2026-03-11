#!/usr/bin/env python3
"""Backfill default stop-losses for positions missing them.

One-off script to add stop-loss risk controls to active positions that have
no active stop_loss or trailing_stop controls. This addresses the gap where
positions were opened before the default stop-loss feature was added.

Usage:
    python scripts/maintenance/backfill_stop_losses.py [--dry-run] [--stop-pct 0.25]
"""

import argparse
import sys
import uuid
from datetime import datetime, timezone

# Add project root to path
sys.path.insert(0, ".")

from sqlalchemy import text

from polytrader.data.storage import get_database


def backfill_stop_losses(dry_run: bool = True, stop_pct: float = 0.25) -> None:
    """Backfill stop-loss controls for positions without them.

    Args:
        dry_run: If True, only print what would be done without making changes.
        stop_pct: Stop-loss percentage (0.25 = trigger at -25% P&L).
    """
    database = get_database()
    trigger_pnl_pct = -stop_pct

    with database.session() as session:
        # Find active positions with quantity > 0 that lack stop_loss/trailing_stop controls
        rows = session.execute(text("""
            SELECT p.id, p.market_id, p.outcome_id, p.entry_price, p.current_price, p.quantity
            FROM positions p
            WHERE p.quantity > 0
              AND p.entry_price IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM risk_controls rc
                  WHERE rc.position_id = p.id::text
                    AND rc.status = 'active'
                    AND rc.control_type IN ('stop_loss', 'trailing_stop')
              )
            ORDER BY p.id
        """)).fetchall()

        if not rows:
            print("No positions found without stop-loss controls.")
            return

        print(f"Found {len(rows)} positions without stop-loss controls:")
        print(f"{'ID':>4}  {'Market':>40}  {'Entry':>8}  {'Current':>8}  {'P&L%':>7}  {'Qty':>8}")
        print("-" * 90)

        created = 0
        for row in rows:
            entry = float(row.entry_price) if row.entry_price else 0
            current = float(row.current_price) if row.current_price else 0
            pnl_pct = ((current - entry) / entry * 100) if entry > 0 else 0
            qty = float(row.quantity) if row.quantity else 0

            print(
                f"{row.id:>4}  {row.market_id[:40]:>40}  "
                f"${entry:>7.4f}  ${current:>7.4f}  "
                f"{pnl_pct:>+6.1f}%  {qty:>8.2f}"
            )

            if not dry_run:
                control_id = str(uuid.uuid4())
                session.execute(text("""
                    INSERT INTO risk_controls (
                        control_id, position_id, market_id, outcome_id,
                        control_type, trigger_pnl_pct, status, created_at, metadata
                    ) VALUES (
                        :control_id, :position_id, :market_id, :outcome_id,
                        'stop_loss', :trigger_pnl_pct, 'active', :created_at,
                        CAST(:metadata AS jsonb)
                    )
                """), {
                    "control_id": control_id,
                    "position_id": str(row.id),
                    "market_id": row.market_id,
                    "outcome_id": row.outcome_id,
                    "trigger_pnl_pct": trigger_pnl_pct,
                    "created_at": datetime.now(timezone.utc),
                    "metadata": f'{{"source": "backfill_stop_losses", "entry_price": "{entry}", "stop_pct": "{stop_pct}"}}',
                })
                created += 1

        if dry_run:
            print(f"\n[DRY RUN] Would create {len(rows)} stop-loss controls at {trigger_pnl_pct:.0%} trigger.")
            print("Run with --no-dry-run to apply.")
        else:
            session.commit()
            print(f"\nCreated {created} stop-loss controls at {trigger_pnl_pct:.0%} trigger.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backfill stop-losses for positions missing them.")
    parser.add_argument("--no-dry-run", action="store_true", help="Actually create the controls (default is dry-run)")
    parser.add_argument("--stop-pct", type=float, default=0.25, help="Stop-loss percentage (default 0.25 = 25%%)")
    args = parser.parse_args()

    backfill_stop_losses(dry_run=not args.no_dry_run, stop_pct=args.stop_pct)
