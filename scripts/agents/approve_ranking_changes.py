#!/usr/bin/env python3
"""
Interactive tool to review and approve ranking changes.

Use this during Phase 2 to manually review and approve/reject
capital allocation changes.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def display_change(change, index, total):
    """Display a ranking change."""
    print(f"\n{'='*80}")
    print(f"Change {index}/{total}: {change.strategy_name}")
    print(f"{'='*80}")
    print(f"\n  Rank Change:      {change.old_rank or 'NEW'} → {change.new_rank}")
    print(f"  Old Allocation:   ${change.old_allocation or 0:.2f}")
    print(f"  New Allocation:   ${change.new_allocation:.2f}")
    print(f"  Change:           {change.allocation_change_pct:+.1f}%")
    print(f"  Reason:           {change.reason}")
    print(f"  Timestamp:        {change.timestamp.strftime('%Y-%m-%d %H:%M:%S')}")


async def review_and_approve(system):
    """Review and approve/reject changes interactively."""
    if not system.ranking_loop:
        print("❌ Ranking loop not enabled in system")
        return
    
    pending = system.ranking_loop.get_pending_changes()
    
    if not pending:
        print("\n✅ No pending changes to review")
        return
    
    print(f"\n📋 {len(pending)} PENDING RANKING CHANGES")
    print("="*80)
    
    # Display all changes
    for i, change in enumerate(pending, 1):
        display_change(change, i, len(pending))
    
    print(f"\n{'='*80}")
    print("\n🤔 What would you like to do?")
    print("   1. Approve all changes")
    print("   2. Reject all changes")
    print("   3. Review individually")
    print("   4. Cancel (no action)")
    
    choice = input("\nYour choice (1-4): ").strip()
    
    if choice == "1":
        # Approve all
        print("\n⏳ Approving all changes...")
        approved = await system.ranking_loop.approve_pending_changes()
        print(f"\n✅ APPROVED {len(approved)} changes")
        for change in approved:
            print(f"   • {change.strategy_name}: ${change.new_allocation:.2f}")
    
    elif choice == "2":
        # Reject all
        print("\n⏳ Rejecting all changes...")
        count = system.ranking_loop.reject_pending_changes()
        print(f"\n❌ REJECTED {count} changes")
    
    elif choice == "3":
        # Review individually
        print("\n📝 Individual review not yet implemented in this demo")
        print("   For now, choose option 1 or 2")
    
    else:
        print("\n↩️  Cancelled, no changes made")


async def main():
    """Main entry point."""
    print("\n" + "="*80)
    print("RANKING CHANGES APPROVAL TOOL - PHASE 2")
    print("="*80)
    
    print("\nℹ️  This tool helps you review and approve ranking changes")
    print("   during Phase 2 (Manual Approval) rollout.")
    
    # In production, you'd load your actual autonomous system here
    # For demo, we'll show the interface
    
    print("\n📌 TO USE IN PRODUCTION:")
    print("   1. Import your autonomous system:")
    print("      from your_module import autonomous_system")
    print("   2. Run: await review_and_approve(autonomous_system)")
    
    print("\n🔍 TO CHECK FOR PENDING CHANGES:")
    print("   python -c \"")
    print("   from your_module import autonomous_system")
    print("   changes = autonomous_system.ranking_loop.get_pending_changes()")
    print("   print(f'{len(changes)} pending changes')")
    print("   \"")
    
    print("\n💡 TIPS FOR REVIEWING CHANGES:")
    print("   ✅ Approve if:")
    print("      • Rank changes match your intuition about performance")
    print("      • Allocation changes are reasonable (< 50% change)")
    print("      • Based on sufficient data (> 30 trades)")
    
    print("\n   ❌ Reject if:")
    print("      • Changes seem erratic or random")
    print("      • Based on too little data")
    print("      • Strategy behavior changed recently (code update)")
    
    print("\n📊 TO VIEW METRICS BEFORE APPROVING:")
    print("   sqlite3 polytrader.db \"")
    print("   SELECT strategy_name, sharpe_7d, win_rate_7d, trades_7d")
    print("   FROM live_strategy_metrics")
    print("   WHERE timestamp = (SELECT MAX(timestamp) FROM live_strategy_metrics)")
    print("   ORDER BY sharpe_7d DESC;\"")
    
    print("\n" + "="*80 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
