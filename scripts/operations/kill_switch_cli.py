#!/usr/bin/env python3
"""
Kill Switch CLI - Emergency Trading Halt Control.

Usage:
    python kill_switch_cli.py status
    python kill_switch_cli.py activate "Position mismatch detected"
    python kill_switch_cli.py deactivate
    python kill_switch_cli.py history --limit 10
"""

import os
import sys
from datetime import datetime

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.data.storage.database import get_engine
from polytrader.orchestration.kill_switch import KillSwitchTrigger, get_kill_switch

logger = get_logger(__name__)


def print_banner():
    """Print CLI banner."""
    print("=" * 80)
    print("KILL SWITCH - Emergency Trading Halt System")
    print("=" * 80)


def cmd_status():
    """Show kill switch status."""
    print_banner()
    print()

    kill_switch = get_kill_switch()
    state = kill_switch.get_state()

    if state.is_active:
        print("🔴 STATUS: ACTIVE (Trading Halted)")
        print()
        print(f"Activated At:  {state.activated_at}")
        print(f"Activated By:  {state.activated_by}")
        print(f"Reason:        {state.activation_reason}")
        print()
        print("Actions Taken:")
        print(f"  • Signal Generation Stopped: {state.signal_generation_stopped}")
        print(f"  • Pending Orders Cancelled:  {state.pending_orders_cancelled}")
        print(f"  • Positions Closed:          {state.positions_closed}")
    else:
        print("🟢 STATUS: INACTIVE (Trading Enabled)")

    print()
    print("=" * 80)


def cmd_activate(reason: str):
    """Activate kill switch.

    Args:
        reason: Reason for activation.
    """
    print_banner()
    print()

    if not reason:
        print("❌ ERROR: Reason is required")
        print("Usage: python kill_switch_cli.py activate \"reason here\"")
        sys.exit(1)

    # Confirm activation
    print("⚠️  WARNING: This will IMMEDIATELY HALT ALL TRADING")
    print()
    print(f"Reason: {reason}")
    print()
    confirm = input("Type 'CONFIRM' to proceed: ")

    if confirm != "CONFIRM":
        print("Activation cancelled.")
        sys.exit(0)

    # Activate
    kill_switch = get_kill_switch()
    success = kill_switch.activate(
        reason=reason, triggered_by=KillSwitchTrigger.MANUAL
    )

    if success:
        print()
        print("✅ Kill switch ACTIVATED")
        print("🔴 All trading is now HALTED")
        print()
        print("To resume trading, run: python kill_switch_cli.py deactivate")
    else:
        print()
        print("❌ Failed to activate kill switch")
        sys.exit(1)

    print()
    print("=" * 80)


def cmd_deactivate():
    """Deactivate kill switch."""
    print_banner()
    print()

    # Check if currently active
    kill_switch = get_kill_switch()
    state = kill_switch.get_state()

    if not state.is_active:
        print("ℹ️  Kill switch is already inactive")
        print()
        print("=" * 80)
        return

    # Confirm deactivation
    print("⚠️  WARNING: This will RESUME TRADING")
    print()
    print(f"Was activated at: {state.activated_at}")
    print(f"Reason: {state.activation_reason}")
    print()
    confirm = input("Type 'CONFIRM' to proceed: ")

    if confirm != "CONFIRM":
        print("Deactivation cancelled.")
        sys.exit(0)

    # Deactivate
    success = kill_switch.deactivate(deactivated_by="cli")

    if success:
        print()
        print("✅ Kill switch DEACTIVATED")
        print("🟢 Trading is now ENABLED")
    else:
        print()
        print("❌ Failed to deactivate kill switch")
        sys.exit(1)

    print()
    print("=" * 80)


def cmd_history(limit: int = 10):
    """Show kill switch activation history.

    Args:
        limit: Number of events to show.
    """
    print_banner()
    print()
    print(f"Recent Kill Switch Events (last {limit}):")
    print()

    engine = get_engine()

    try:
        with engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT
                        event_time,
                        event_type,
                        triggered_by,
                        reason,
                        old_state,
                        new_state
                    FROM kill_switch_history
                    ORDER BY event_time DESC
                    LIMIT :limit
                """),
                {"limit": limit},
            )

            events = result.fetchall()

            if not events:
                print("No events found.")
            else:
                for event in events:
                    event_time, event_type, triggered_by, reason, old_state, new_state = event

                    # Format timestamp
                    time_str = event_time.strftime("%Y-%m-%d %H:%M:%S")

                    # Format state change
                    state_str = f"{old_state} → {new_state}"

                    # Event icon
                    icon = "🔴" if event_type == "activated" else "🟢"

                    print(f"{icon} {time_str} | {event_type.upper()}")
                    print(f"   Triggered by: {triggered_by}")
                    if reason:
                        print(f"   Reason: {reason}")
                    print(f"   State: {state_str}")
                    print()

    except Exception as e:
        print(f"❌ ERROR: {e}")
        sys.exit(1)

    print("=" * 80)


def main():
    """Main CLI entry point."""
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python kill_switch_cli.py status")
        print("  python kill_switch_cli.py activate \"reason\"")
        print("  python kill_switch_cli.py deactivate")
        print("  python kill_switch_cli.py history [--limit 10]")
        sys.exit(1)

    command = sys.argv[1]

    if command == "status":
        cmd_status()

    elif command == "activate":
        if len(sys.argv) < 3:
            print("❌ ERROR: Reason required")
            print("Usage: python kill_switch_cli.py activate \"reason here\"")
            sys.exit(1)
        reason = sys.argv[2]
        cmd_activate(reason)

    elif command == "deactivate":
        cmd_deactivate()

    elif command == "history":
        limit = 10
        if "--limit" in sys.argv:
            try:
                limit_idx = sys.argv.index("--limit")
                limit = int(sys.argv[limit_idx + 1])
            except (IndexError, ValueError):
                print("❌ ERROR: Invalid --limit value")
                sys.exit(1)
        cmd_history(limit)

    else:
        print(f"❌ ERROR: Unknown command: {command}")
        print()
        print("Valid commands: status, activate, deactivate, history")
        sys.exit(1)


if __name__ == "__main__":
    main()
