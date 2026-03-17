#!/usr/bin/env python3
"""
Reset drawdown protection state without touching account or positions.

Clears peak_equity, breach_time, cooldown_end_time so the drawdown
protection picks up current equity as the new baseline on next cycle.

Usage:
    DATABASE_URL="..." python scripts/admin/reset_drawdown.py [--dry-run]
"""
import sys
sys.path.insert(0, "src")


def main() -> None:
    dry_run = "--dry-run" in sys.argv

    from polytrader.data.storage import get_database
    from polytrader.data.storage.repositories import SystemStateRepository

    db = get_database()

    # Show current state
    with db.session() as session:
        repo = SystemStateRepository(session)
        dd_state = repo.get("drawdown_protection_state")
        emergency = repo.get_bool("emergency_halt", default=False)
        print("=== Current Drawdown State ===")
        print(f"  State: {dd_state}")
        print(f"  Emergency halt: {emergency}")

    if dry_run:
        print("\nDRY RUN — no changes made.")
        return

    # Reset
    with db.session() as session:
        repo = SystemStateRepository(session)
        repo.set(
            key="drawdown_protection_state",
            value="{}",
            value_type="json",
            description="Drawdown protection state (reset after stale price fix)",
            updated_by="reset_drawdown_script",
        )
        repo.set_bool(
            "emergency_halt",
            False,
            updated_by="reset_drawdown_script",
        )
        session.commit()

    print("\n=== Drawdown state cleared ===")
    print("  peak_equity → None (will pick up current equity on next cycle)")
    print("  breach_time → None")
    print("  cooldown → None")
    print("  emergency_halt → False")
    print("\nTrading can resume on next cycle.")


if __name__ == "__main__":
    main()
