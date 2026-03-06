#!/usr/bin/env python3
"""
Reset paper trading account to initial state.

Deletes all positions, resets account to $10k, clears drawdown state,
and records a BANKRUPTCY_RESET transaction.

Usage:
    DATABASE_URL="..." python scripts/admin/reset_account.py [--dry-run] [--yes]

Example:
    DATABASE_URL="..." python scripts/admin/reset_account.py --dry-run
    DATABASE_URL="..." python scripts/admin/reset_account.py --yes
"""
import sys
sys.path.insert(0, "src")

from decimal import Decimal


def main() -> None:
    args = sys.argv[1:]
    dry_run = "--dry-run" in args
    yes = "--yes" in args

    from polytrader.data.storage import get_database
    from polytrader.data.storage.models import PositionModel, AccountModel
    from polytrader.data.storage.repositories.account_repository import (
        AccountRepository,
        AccountTransactionRepository,
    )
    from polytrader.data.storage.repositories import SystemStateRepository

    db = get_database()
    reset_capital = Decimal("10000")

    # 1. Show current state
    with db.session() as session:
        account = session.query(AccountModel).filter(
            AccountModel.account_id == "default"
        ).first()

        positions = session.query(PositionModel).filter(
            PositionModel.quantity != 0
        ).all()

        print("\n=== Current State ===")
        if account:
            print(f"  cash             = {account.cash}")
            print(f"  equity           = {account.equity}")
            print(f"  realized_pnl     = {account.realized_pnl}")
            print(f"  unrealized_pnl   = {account.unrealized_pnl}")
        else:
            print("  No account found!")

        print(f"\n  Active positions: {len(positions)}")
        for pos in positions:
            qty = pos.outcome_token_quantity or pos.quantity or Decimal("0")
            entry = pos.entry_price or Decimal("0")
            current = pos.current_price or entry
            pnl = (current - entry) * qty
            print(
                f"    id={pos.id} market={pos.market_id} "
                f"qty={qty} entry={entry} current={current} "
                f"pnl={pnl:.4f} strategy={pos.strategy_id}"
            )

        # Check drawdown state (non-fatal if system_state table missing)
        try:
            state_repo = SystemStateRepository(session)
            dd_state = state_repo.get("drawdown_protection_state")
            emergency = state_repo.get_bool("emergency_halt", default=False)
            print(f"\n  Drawdown state:  {dd_state[:100] if dd_state else 'None'}...")
            print(f"  Emergency halt:  {emergency}")
        except Exception as e:
            print(f"\n  Drawdown state:  (unavailable: {e})")
            session.rollback()

    print(f"\n=== After Reset ===")
    print(f"  cash/equity      = {reset_capital}")
    print(f"  positions        = 0 (all deleted)")
    print(f"  drawdown state   = cleared")
    print(f"  emergency halt   = False")

    if dry_run:
        print("\nDRY RUN — no changes made.")
        return

    if not yes:
        confirm = input("\nReset account to $10,000? [y/N] ").strip().lower()
        if confirm != "y":
            print("Aborted.")
            return

    # 2. Execute reset
    with db.session() as session:
        # Get balance before for transaction record
        account_repo = AccountRepository(session)
        db_account = account_repo.get("default")
        balance_before = db_account.cash if db_account else Decimal("0")
        equity_before = db_account.equity if db_account else Decimal("0")

        # Delete all positions
        deleted = session.query(PositionModel).filter(
            PositionModel.quantity != 0
        ).delete(synchronize_session="fetch")
        print(f"\nDeleted {deleted} positions.")

        # Reset account
        account_repo.reset("default", reset_capital)
        print(f"Account reset to {reset_capital}.")

        # Record transaction
        tx_repo = AccountTransactionRepository(session)
        tx_repo.create(
            account_id="default",
            transaction_type="BANKRUPTCY_RESET",
            amount=reset_capital,
            balance_before=balance_before,
            balance_after=reset_capital,
            equity_before=equity_before,
            equity_after=reset_capital,
            description=f"Manual account reset: {deleted} positions closed",
            metadata={
                "triggered_by": "scripts/admin/reset_account.py",
                "positions_deleted": deleted,
                "previous_cash": str(balance_before),
                "previous_equity": str(equity_before),
            },
        )

        # Clear drawdown state (non-fatal if system_state table missing)
        try:
            state_repo = SystemStateRepository(session)
            state_repo.set(
                key="drawdown_protection_state",
                value="{}",
                value_type="json",
                description="Drawdown protection state (reset)",
                updated_by="reset_account_script",
            )
            state_repo.set_bool(
                "emergency_halt",
                False,
                updated_by="reset_account_script",
            )
        except Exception as e:
            print(f"  (Drawdown state clear skipped: {e})")

        session.commit()
        print("Drawdown state cleared.")
        print("Emergency halt cleared.")

    print(f"\nDone. Account reset to ${float(reset_capital):,.0f}.")


if __name__ == "__main__":
    main()
