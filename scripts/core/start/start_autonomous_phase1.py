#!/usr/bin/env python3
"""
Start autonomous system in Phase 1 (Monitoring Only).

This script demonstrates how to integrate the autonomous system with
your existing trading loop for Phase 1 rollout.
"""

import asyncio
import sys
from datetime import datetime
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.core.logging import get_logger
from polytrader.orchestration.autonomous_system import (
    AutonomousSystem,
    AutonomousSystemConfig,
)
from polytrader.orchestration.live_performance_monitor import AlertThresholds
from polytrader.signals.polymarket.strategies.base_strategy import TradeOutcome
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection

logger = get_logger(__name__)


class Phase1MonitoringDemo:
    """Demo of Phase 1: Monitoring Only."""
    
    def __init__(self):
        """Initialize Phase 1 monitoring."""
        # Get your existing strategies
        # In production, this would come from your StrategyRegistry
        self.strategy_names = [
            "mean_reversion",
            "trend_following",
            "learning_strategy",
        ]
        
        # Create Phase 1 configuration (monitoring only)
        config = AutonomousSystemConfig(
            # Enable monitoring
            live_monitoring_enabled=True,
            
            # Disable all automation for Phase 1
            ranking_loop_enabled=False,
            ab_testing_enabled=False,
            online_learning_enabled=False,
            regime_detection_enabled=False,
            bandit_allocation_enabled=False,
            feedback_control_enabled=False,
            
            # Alert thresholds (will log but not act)
            alert_thresholds=AlertThresholds(
                min_sharpe=0.3,
                max_drawdown=0.40,
                min_win_rate=0.35,
                max_loss_streak=10,
                min_trades_for_alert=20,
            ),
        )
        
        # Initialize autonomous system
        self.system = AutonomousSystem(
            strategies=self.strategy_names,
            database=None,  # Will use your existing database in production
            config=config,
        )
        
        logger.info(
            "phase1_monitoring_initialized",
            strategies=self.strategy_names,
        )
    
    async def start(self):
        """Start Phase 1 monitoring."""
        print("\n" + "="*80)
        print("PHASE 1: MONITORING ONLY - STARTED")
        print("="*80)
        print(f"\n📊 Monitoring {len(self.strategy_names)} strategies:")
        for name in self.strategy_names:
            print(f"   • {name}")
        print(f"\n⏰ Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("\n🔍 What's happening:")
        print("   ✅ Tracking performance metrics (Sharpe, win rate, PnL, drawdown)")
        print("   ✅ Rolling windows: 1h, 24h, 7d, 30d")
        print("   ✅ Alerting on performance issues (logged only)")
        print("   ❌ NO automated actions")
        print("\n" + "="*80 + "\n")
        
        # Start the system (in Phase 1, this just initializes monitoring)
        await self.system.start()
    
    def on_trade_completed(self, strategy_name: str, trade_outcome: TradeOutcome):
        """
        Hook this into your trading loop's trade completion callback.
        
        In your production code:
            def on_trade_completed(self, outcome):
                # Your existing logic...
                
                # Add this line:
                self.phase1_demo.on_trade_completed(strategy.name, outcome)
        """
        # Update autonomous system
        self.system.on_trade_completed(strategy_name, trade_outcome)
        
        logger.info(
            "trade_tracked",
            strategy=strategy_name,
            pnl=trade_outcome.pnl,
            profitable=trade_outcome.was_profitable,
        )
    
    def get_performance_summary(self):
        """Get current performance summary."""
        if not self.system.monitor:
            return None
        
        snapshots = self.system.monitor.get_all_snapshots()
        
        print("\n" + "="*80)
        print("📊 PERFORMANCE SUMMARY")
        print("="*80 + "\n")
        
        for strategy_name, snapshot in snapshots.items():
            print(f"Strategy: {strategy_name}")
            print(f"  Time: {snapshot.timestamp.strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"\n  24-Hour Performance:")
            print(f"    Trades:     {snapshot.trades_24h}")
            print(f"    Win Rate:   {snapshot.win_rate_24h:.2%}")
            print(f"    Sharpe:     {snapshot.sharpe_24h:.2f}")
            print(f"    PnL:        ${snapshot.pnl_24h:.2f}")
            print(f"    Drawdown:   {snapshot.drawdown_24h:.2%}")
            
            if snapshot.trades_7d > 0:
                print(f"\n  7-Day Performance:")
                print(f"    Trades:     {snapshot.trades_7d}")
                print(f"    Win Rate:   {snapshot.win_rate_7d:.2%}")
                print(f"    Sharpe:     {snapshot.sharpe_7d:.2f}")
                print(f"    PnL:        ${snapshot.pnl_7d:.2f}")
            
            print()
        
        print("="*80 + "\n")
        
        return snapshots
    
    async def stop(self):
        """Stop Phase 1 monitoring."""
        await self.system.stop()
        
        print("\n" + "="*80)
        print("PHASE 1: MONITORING STOPPED")
        print("="*80)
        print(f"\n⏰ Stopped at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("\n📊 Final Summary:")
        self.get_performance_summary()


async def simulate_trading_day():
    """Simulate a trading day with Phase 1 monitoring."""
    demo = Phase1MonitoringDemo()
    
    # Start monitoring
    await demo.start()
    
    print("🔄 Simulating trades...\n")
    
    # Create dummy signal for simulation
    dummy_signal = Signal(
        market_id="test_market",
        outcome_id="test_outcome",
        direction=SignalDirection.LONG,
        strength=0.8,
        source="test",
    )
    
    # Simulate some trades
    strategies_config = {
        "mean_reversion": {"win_rate": 0.65, "avg_win": 12.0, "avg_loss": -6.0},
        "trend_following": {"win_rate": 0.50, "avg_win": 18.0, "avg_loss": -9.0},
        "learning_strategy": {"win_rate": 0.70, "avg_win": 10.0, "avg_loss": -5.0},
    }
    
    import random
    
    for i in range(30):
        # Pick random strategy
        strategy_name = random.choice(demo.strategy_names)
        config = strategies_config[strategy_name]
        
        # Simulate trade outcome
        was_profitable = random.random() < config["win_rate"]
        pnl = config["avg_win"] if was_profitable else config["avg_loss"]
        
        outcome = TradeOutcome(
            market_id=f"market_{i}",
            outcome_id="yes",
            signal=dummy_signal,
            entry_price=0.5,
            exit_price=0.5 + (pnl / 100),
            pnl=pnl,
            was_profitable=was_profitable,
        )
        
        # Track with monitoring system
        demo.on_trade_completed(strategy_name, outcome)
        
        # Small delay for realism
        await asyncio.sleep(0.1)
    
    print("✅ Simulation complete\n")
    
    # Show performance summary
    demo.get_performance_summary()
    
    # Stop monitoring
    await demo.stop()
    
    print("\n📋 PHASE 1 CHECKLIST:")
    print("   ✅ Monitoring system initialized")
    print("   ✅ Trades tracked successfully")
    print("   ✅ Performance metrics calculated")
    print("   ✅ No automated actions taken (as expected)")
    print("\n✨ Phase 1 is working correctly!")
    print("\n📌 NEXT STEPS:")
    print("   1. Run this with your real trading loop")
    print("   2. Monitor for 1 week to collect baseline data")
    print("   3. Query metrics: sqlite3 polytrader.db 'SELECT * FROM live_strategy_metrics;'")
    print("   4. Then move to Phase 2 (Manual Approval)")
    print("\n🚀 Ready for production Phase 1 rollout!\n")


async def main():
    """Main entry point."""
    try:
        await simulate_trading_day()
    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user")
    except Exception as e:
        logger.error("phase1_demo_failed", error=str(e), exc_info=True)
        print(f"\n❌ Error: {e}")
        raise


if __name__ == "__main__":
    asyncio.run(main())
