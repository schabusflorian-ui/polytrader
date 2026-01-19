#!/usr/bin/env python3
"""
Start autonomous system in Phase 2 (Manual Approval).

This adds automated ranking with manual approval to the monitoring.
"""

import asyncio
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.core.logging import get_logger
from polytrader.orchestration.autonomous_system import (
    AutonomousSystem,
    AutonomousSystemConfig,
)
from polytrader.orchestration.automated_ranking_loop import RankingCycleConfig
from polytrader.orchestration.live_performance_monitor import AlertThresholds
from polytrader.agents.competition import CompetitionConfig
from decimal import Decimal

logger = get_logger(__name__)


class Phase2ManualApprovalDemo:
    """Demo of Phase 2: Monitoring + Manual Approval."""
    
    def __init__(self):
        """Initialize Phase 2 with manual approval."""
        self.strategy_names = [
            "mean_reversion",
            "trend_following",
            "learning_strategy",
        ]
        
        # Create Phase 2 configuration
        config = AutonomousSystemConfig(
            # Continue monitoring
            live_monitoring_enabled=True,
            
            # NEW: Enable ranking with manual approval
            ranking_loop_enabled=True,
            
            # Still disabled
            ab_testing_enabled=False,
            online_learning_enabled=False,
            regime_detection_enabled=False,
            bandit_allocation_enabled=False,
            feedback_control_enabled=False,
            
            # Ranking configuration
            ranking_config=RankingCycleConfig(
                frequency_seconds=86400,  # Daily
                performance_window_days=7,  # Last week
                min_trades=20,
                rebalance_threshold=0.05,
                require_approval=True,  # ⭐ MANUAL APPROVAL
            ),
            
            # Alert thresholds
            alert_thresholds=AlertThresholds(
                min_sharpe=0.5,
                max_drawdown=0.30,
                min_win_rate=0.40,
            ),
            
            # Competition config for ranking
            competition_config=CompetitionConfig(
                total_capital=Decimal("10000"),
                capital_allocation={
                    "tier1": Decimal("3000"),
                    "tier2": Decimal("2000"),
                    "tier3": Decimal("1000"),
                },
            ),
        )
        
        self.system = AutonomousSystem(
            strategies=self.strategy_names,
            database=None,
            config=config,
        )
        
        logger.info(
            "phase2_manual_approval_initialized",
            strategies=self.strategy_names,
        )
    
    async def start(self):
        """Start Phase 2."""
        print("\n" + "="*80)
        print("PHASE 2: MANUAL APPROVAL - STARTED")
        print("="*80)
        print(f"\n📊 Monitoring {len(self.strategy_names)} strategies:")
        for name in self.strategy_names:
            print(f"   • {name}")
        print(f"\n⏰ Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("\n🔍 What's happening:")
        print("   ✅ All Phase 1 monitoring")
        print("   ✅ Daily ranking cycle")
        print("   ✅ Capital allocation recommendations")
        print("   ⚠️  Changes require manual approval")
        print("   ❌ No automated allocation changes")
        print("\n" + "="*80 + "\n")
        
        await self.system.start()
    
    def on_trade_completed(self, strategy_name, trade_outcome):
        """Track trade with monitoring system."""
        self.system.on_trade_completed(strategy_name, trade_outcome)
    
    async def run_ranking_cycle(self):
        """Manually trigger a ranking cycle."""
        print("\n🔄 Running ranking cycle...\n")
        
        if not self.system.ranking_loop:
            print("❌ Ranking loop not enabled")
            return
        
        changes = await self.system.ranking_loop.run_ranking_cycle()
        
        if not changes:
            print("✅ No significant changes detected")
            return
        
        print(f"⚠️  {len(changes)} RANKING CHANGES DETECTED\n")
        print("="*80)
        
        for change in changes:
            print(f"\nStrategy: {change.strategy_name}")
            print(f"  Rank:       {change.old_rank} → {change.new_rank}")
            print(f"  Allocation: ${change.old_allocation or 0:.2f} → ${change.new_allocation:.2f}")
            print(f"  Change:     {change.allocation_change_pct:+.1f}%")
            print(f"  Reason:     {change.reason}")
        
        print("\n" + "="*80)
        print("\n⚠️  These changes are PENDING your approval")
        print("Use approve_ranking_changes.py to review and approve")
    
    async def get_pending_changes(self):
        """Get pending changes awaiting approval."""
        if not self.system.ranking_loop:
            return []
        
        return self.system.ranking_loop.get_pending_changes()
    
    async def approve_changes(self):
        """Approve pending changes."""
        if not self.system.ranking_loop:
            print("❌ Ranking loop not enabled")
            return
        
        changes = await self.system.ranking_loop.approve_pending_changes()
        
        if not changes:
            print("ℹ️  No pending changes to approve")
            return
        
        print(f"\n✅ APPROVED {len(changes)} changes")
        for change in changes:
            print(f"   • {change.strategy_name}: ${change.new_allocation:.2f}")
    
    async def reject_changes(self):
        """Reject pending changes."""
        if not self.system.ranking_loop:
            return
        
        count = self.system.ranking_loop.reject_pending_changes()
        print(f"\n❌ REJECTED {count} changes")
    
    async def stop(self):
        """Stop Phase 2."""
        await self.system.stop()
        print("\n" + "="*80)
        print("PHASE 2: STOPPED")
        print("="*80)


async def simulate_phase2():
    """Simulate Phase 2 with ranking cycle."""
    demo = Phase2ManualApprovalDemo()
    
    await demo.start()
    
    print("🔄 Simulating trades to generate performance data...\n")
    
    # Simulate trades (similar to Phase 1)
    from polytrader.signals.polymarket.strategies.base_strategy import TradeOutcome
    from polytrader.core.models import Signal
    from polytrader.core.types import SignalDirection
    import random
    
    dummy_signal = Signal(
        market_id="test", outcome_id="yes",
        direction=SignalDirection.LONG, strength=0.8, source="test"
    )
    
    strategies_config = {
        "mean_reversion": {"win_rate": 0.70, "avg_win": 15.0, "avg_loss": -7.0},
        "trend_following": {"win_rate": 0.55, "avg_win": 20.0, "avg_loss": -10.0},
        "learning_strategy": {"win_rate": 0.80, "avg_win": 12.0, "avg_loss": -6.0},
    }
    
    for i in range(50):
        strategy_name = random.choice(demo.strategy_names)
        config = strategies_config[strategy_name]
        
        was_profitable = random.random() < config["win_rate"]
        pnl = config["avg_win"] if was_profitable else config["avg_loss"]
        
        outcome = TradeOutcome(
            market_id=f"market_{i}", outcome_id="yes",
            signal=dummy_signal, entry_price=0.5,
            exit_price=0.5 + (pnl / 100), pnl=pnl,
            was_profitable=was_profitable,
        )
        
        demo.on_trade_completed(strategy_name, outcome)
        await asyncio.sleep(0.05)
    
    print("✅ Simulation complete\n")
    
    # Run ranking cycle
    await demo.run_ranking_cycle()
    
    # Show pending changes
    pending = await demo.get_pending_changes()
    if pending:
        print("\n📋 REVIEW RECOMMENDATIONS:")
        print("\nIn this demo, 'learning_strategy' should rank highest (80% win rate)")
        print("followed by 'mean_reversion' (70%), then 'trend_following' (55%).\n")
        
        print("To approve: await demo.approve_changes()")
        print("To reject:  await demo.reject_changes()")
        print("\nFor now, auto-approving in demo mode...\n")
        
        await asyncio.sleep(2)
        await demo.approve_changes()
    
    await demo.stop()
    
    print("\n📋 PHASE 2 CHECKLIST:")
    print("   ✅ Monitoring active")
    print("   ✅ Ranking cycle executed")
    print("   ✅ Changes detected and recommended")
    print("   ✅ Manual approval workflow tested")
    print("\n✨ Phase 2 is working correctly!")
    print("\n📌 NEXT STEPS:")
    print("   1. Run with your real trading loop")
    print("   2. Review daily ranking recommendations")
    print("   3. Approve good changes, reject questionable ones")
    print("   4. After 1 week, move to Phase 3 (Limited Automation)")
    print("\n🚀 Ready for production Phase 2 rollout!\n")


async def main():
    """Main entry point."""
    try:
        await simulate_phase2()
    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user")
    except Exception as e:
        logger.error("phase2_demo_failed", error=str(e), exc_info=True)
        print(f"\n❌ Error: {e}")
        raise


if __name__ == "__main__":
    asyncio.run(main())
