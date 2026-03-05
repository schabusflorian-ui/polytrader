#!/usr/bin/env python3
"""
Force-close a single position at current market price, recording realized PnL.

Usage:
    python scripts/admin/close_position.py <position_id> [--dry-run] [--yes]

Example:
    DATABASE_URL="..." python scripts/admin/close_position.py 573 --dry-run
    DATABASE_URL="..." python scripts/admin/close_position.py 573 --yes
"""
import sys
sys.path.insert(0, "src")

from decimal import Decimal


def main() -> None:
    args = sys.argv[1:]
    dry_run = "--dry-run" in args
    yes = "--yes" in args
    args = [a for a in args if not a.startswith("--")]

    if not args:
        print("Usage: python scripts/admin/close_position.py <position_id> [--dry-run] [--yes]")
        sys.exit(1)

    position_id = int(args[0])

    from polytrader.data.storage import get_database
    from polytrader.data.storage.models import PositionModel
    from polytrader.core.account_service import AccountService

    db = get_database()

    # Fetch position details and delete in one session
    pos_data = {}
    with db.session() as session:
        pos = session.query(PositionModel).get(position_id)
        if not pos:
            print(f"ERROR: position {position_id} not found")
            sys.exit(1)

        qty = pos.outcome_token_quantity or pos.quantity or Decimal("0")
        entry_price = pos.entry_price or Decimal("0")
        current_price = pos.current_price or entry_price

        # Realized PnL = (close_price - entry_price) * qty
        realized_pnl = (current_price - entry_price) * qty
        # Cash credit = close_price * qty (positive for long close, negative for short close)
        cash_credit = current_price * qty

        # Stash for use after session closes
        pos_data = {
            "market_id": pos.market_id,
            "outcome_id": pos.outcome_id,
            "qty": qty,
            "entry_price": entry_price,
            "current_price": current_price,
            "realized_pnl": realized_pnl,
            "cash_credit": cash_credit,
        }

        print(f"\nPosition {position_id}:")
        print(f"  market_id      = {pos.market_id}")
        print(f"  outcome_id     = {pos.outcome_id}")
        print(f"  quantity       = {qty}")
        print(f"  entry_price    = {entry_price}")
        print(f"  current_price  = {current_price}")
        print(f"  realized_pnl   = {realized_pnl:.4f}")
        print(f"  cash_credit    = {cash_credit:.4f} (returned from closing)")

        if dry_run:
            print("\nDRY RUN — no changes made.")
            return

        if not yes:
            confirm = input("\nClose this position? [y/N] ").strip().lower()
            if confirm != "y":
                print("Aborted.")
                return

        session.delete(pos)
        session.commit()
        print(f"\nPosition {position_id} deleted.")

    # Update account cash outside the position session
    account_service = AccountService(db)
    try:
        account_service.update_cash(
            account_id="default",
            delta=pos_data["cash_credit"],
            reason=f"Manual close: pos {position_id} market {pos_data['market_id']}",
            transaction_type="MANUAL_CLOSE",
            reference_id=str(position_id),
            metadata={
                "position_id": position_id,
                "market_id": pos_data["market_id"],
                "outcome_id": pos_data["outcome_id"],
                "close_price": str(pos_data["current_price"]),
                "entry_price": str(pos_data["entry_price"]),
                "quantity": str(pos_data["qty"]),
                "realized_pnl": str(pos_data["realized_pnl"]),
            },
        )
        print(f"Cash updated by {float(pos_data['cash_credit']):.2f}")
    except Exception as e:
        print(f"WARNING: cash update failed: {e}")
        print("Position deleted but account cash not updated — manual reconciliation needed.")

    print(f"\nDone. Realized PnL: {float(pos_data['realized_pnl']):.2f}")
    print("Kelly engine gross exposure will drop on the next trading cycle.")


if __name__ == "__main__":
    main()
