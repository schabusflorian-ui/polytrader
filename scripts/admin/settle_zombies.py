#!/usr/bin/env python3
"""
Settle zombie positions on resolved markets.

Zombie positions are positions where the market has resolved (closed=True,
outcomePrices show 0/1) but the system failed to detect the resolution
and settle automatically.

Usage:
    DATABASE_URL="..." python scripts/admin/settle_zombies.py --dry-run
    DATABASE_URL="..." python scripts/admin/settle_zombies.py --execute
"""
import sys
sys.path.insert(0, "src")

from decimal import Decimal


# ── Settlement definitions ──────────────────────────────────────────────
# Each entry: (position_id, settlement_price, market_question)
SETTLEMENTS = [
    # market 572473: Trump/Shelton Fed chair — outcome "Yes" lost (price=0)
    (574, Decimal("0"), "Will Trump nominate Judy Shelton as next Fed chair? → No (LOST)"),
    # market 1435464: Pelicans vs Lakers — outcome "Pelicans" lost (price=0)
    (572, Decimal("0"), "Pelicans vs. Lakers → Lakers won (LOST)"),
    # market 1405340: Musk tweets 180-199 — outcome "No" won (price=1)
    (567, Decimal("1"), "Will Musk post 180-199 tweets Feb24-Mar3? → No (WON)"),
]


def main() -> None:
    args = sys.argv[1:]
    dry_run = "--dry-run" in args
    execute = "--execute" in args

    if not dry_run and not execute:
        print("Usage: python scripts/admin/settle_zombies.py [--dry-run | --execute]")
        sys.exit(1)

    from polytrader.data.storage import get_database
    from polytrader.data.storage.models import PositionModel, MarketModel
    from polytrader.core.account_service import AccountService

    db = get_database()
    account_service = AccountService(db)

    total_cash_credit = Decimal("0")
    total_realized_pnl = Decimal("0")
    settled = []

    for position_id, settlement_price, description in SETTLEMENTS:
        print(f"\n{'='*60}")
        print(f"Position {position_id}: {description}")
        print(f"{'='*60}")

        with db.session() as session:
            pos = session.query(PositionModel).get(position_id)
            if not pos:
                print(f"  SKIP: position {position_id} not found")
                continue

            qty = pos.outcome_token_quantity or pos.quantity or Decimal("0")
            if qty == 0:
                print(f"  SKIP: position {position_id} already has zero quantity")
                continue

            entry_price = pos.entry_price or Decimal("0")

            # Realized PnL = (settlement_price - entry_price) * qty
            realized_pnl = (settlement_price - entry_price) * qty
            # Cash credit = settlement_price * qty
            cash_credit = settlement_price * qty

            print(f"  market_id       = {pos.market_id}")
            print(f"  outcome_id      = {pos.outcome_id}")
            print(f"  quantity        = {qty}")
            print(f"  entry_price     = {entry_price}")
            print(f"  settlement_price= {settlement_price}")
            print(f"  realized_pnl    = {realized_pnl:.4f}")
            print(f"  cash_credit     = {cash_credit:.4f}")

            if dry_run:
                print(f"  DRY RUN — no changes")
                total_cash_credit += cash_credit
                total_realized_pnl += realized_pnl
                continue

            # Update position: zero out quantity, set current_price to settlement
            pos.quantity = Decimal("0")
            if pos.outcome_token_quantity is not None:
                pos.outcome_token_quantity = Decimal("0")
            pos.current_price = settlement_price

            # Mark market as resolved if not already
            market = session.query(MarketModel).get(pos.market_id)
            if market and market.status != "resolved":
                market.status = "resolved"
                print(f"  Market {pos.market_id} status → resolved")

            session.commit()
            print(f"  Position {position_id} settled (qty → 0)")

        # Update account cash outside position session
        if not dry_run and cash_credit > 0:
            try:
                account_service.update_cash(
                    account_id="default",
                    delta=cash_credit,
                    reason=f"Settlement: pos {position_id} ({description})",
                    transaction_type="SETTLEMENT",
                    reference_id=str(position_id),
                    metadata={
                        "position_id": position_id,
                        "settlement_price": str(settlement_price),
                        "entry_price": str(entry_price),
                        "quantity": str(qty),
                        "realized_pnl": str(realized_pnl),
                    },
                )
                print(f"  Cash updated by +{float(cash_credit):.2f}")
            except Exception as e:
                print(f"  WARNING: cash update failed: {e}")

        total_cash_credit += cash_credit
        total_realized_pnl += realized_pnl
        settled.append(position_id)

    # Summary
    print(f"\n{'='*60}")
    print(f"SETTLEMENT SUMMARY")
    print(f"{'='*60}")
    print(f"  Positions settled: {len(settled) if not dry_run else 'N/A (dry run)'}")
    print(f"  Total cash credit: {float(total_cash_credit):.2f}")
    print(f"  Total realized PnL: {float(total_realized_pnl):.2f}")

    if dry_run:
        print(f"\n  DRY RUN — re-run with --execute to apply")


if __name__ == "__main__":
    main()
