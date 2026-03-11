#!/usr/bin/env python3
"""Top up paper trading account to a target equity level.

Adds cash to bring account equity to the target amount, preserving existing
positions and their P&L. This is equivalent to a capital injection — no
positions are closed or reset.

Usage:
    python scripts/maintenance/topup_paper_account.py [--target 50000] [--dry-run]
"""

import argparse
import sys
from decimal import Decimal

# Add project root to path
sys.path.insert(0, ".")

from sqlalchemy import text

from polytrader.data.storage import get_database


def topup_account(target_equity: float = 50000.0, dry_run: bool = True) -> None:
    """Top up paper trading account to target equity.

    Calculates the cash injection needed: target_equity - current_equity.
    Only modifies the cash column; equity recalculates from cash + positions.

    Args:
        target_equity: Target equity level (USD).
        dry_run: If True, only print what would be done.
    """
    database = get_database()

    with database.session() as session:
        # Get current account state
        row = session.execute(text("""
            SELECT account_id, cash, equity, unrealized_pnl, realized_pnl,
                   margin_used, updated_at
            FROM accounts
            WHERE account_id = 'default'
        """)).fetchone()

        if not row:
            print("ERROR: No 'default' account found.")
            return

        current_cash = float(row.cash)
        current_equity = float(row.equity)
        unrealized_pnl = float(row.unrealized_pnl) if row.unrealized_pnl else 0.0

        # Get position summary
        positions = session.execute(text("""
            SELECT COUNT(*) as count,
                   COALESCE(SUM(
                       CASE WHEN current_price IS NOT NULL AND quantity IS NOT NULL
                            THEN current_price * ABS(quantity)
                            ELSE 0
                       END
                   ), 0) as mtm_exposure
            FROM positions
            WHERE quantity > 0
        """)).fetchone()

        pos_count = positions.count
        mtm_exposure = float(positions.mtm_exposure)

        print("Current account state:")
        print(f"  Cash:           ${current_cash:>12,.2f}")
        print(f"  Equity:         ${current_equity:>12,.2f}")
        print(f"  Unrealized PnL: ${unrealized_pnl:>12,.2f}")
        print(f"  Positions:      {pos_count} (${mtm_exposure:,.2f} MtM exposure)")
        print()

        # Calculate injection needed
        # equity = cash + position_values, so to reach target equity:
        # new_cash = cash + (target_equity - current_equity)
        cash_injection = target_equity - current_equity
        new_cash = current_cash + cash_injection

        if cash_injection <= 0:
            print(f"Account equity (${current_equity:,.2f}) already at or above target (${target_equity:,.2f}).")
            print("No top-up needed.")
            return

        print(f"Target equity:    ${target_equity:>12,.2f}")
        print(f"Cash injection:   ${cash_injection:>12,.2f}")
        print(f"New cash:         ${new_cash:>12,.2f}")
        print(f"New equity:       ~${target_equity:>11,.2f} (cash + position values)")
        print()

        if dry_run:
            print("[DRY RUN] No changes made. Run with --no-dry-run to apply.")
            return

        # Update cash only — equity recalculates from cash + positions
        session.execute(text("""
            UPDATE accounts
            SET cash = :new_cash,
                equity = :new_equity,
                updated_at = NOW()
            WHERE account_id = 'default'
        """), {
            "new_cash": Decimal(str(new_cash)),
            "new_equity": Decimal(str(target_equity)),
        })
        session.commit()

        print(f"Account topped up. New cash: ${new_cash:,.2f}, new equity: ~${target_equity:,.2f}")
        print("Equity will be recalculated on next trading cycle from cash + position values.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Top up paper trading account to target equity.")
    parser.add_argument("--target", type=float, default=50000.0, help="Target equity (default $50,000)")
    parser.add_argument("--no-dry-run", action="store_true", help="Actually apply the top-up (default is dry-run)")
    args = parser.parse_args()

    topup_account(target_equity=args.target, dry_run=not args.no_dry_run)
