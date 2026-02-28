#!/usr/bin/env python3
"""
Monitor Trading System Health

Continuously monitors the trading orchestrator and displays real-time status.
"""

import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.data.storage import get_database
from polytrader.data.storage.models import SignalModel, OrderModel, PositionModel, StrategyResultModel, TradeModel
from polytrader.core.config import get_settings
from sqlalchemy import desc, func

def check_process():
    """Check if orchestrator process is running."""
    import subprocess
    try:
        result = subprocess.run(
            ["ps", "aux"],
            capture_output=True,
            text=True,
            timeout=5
        )
        return "start_trading_orchestrator" in result.stdout
    except:
        return False

def get_recent_activity(hours=1):
    """Get recent trading activity."""
    db = get_database()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    
    with db.session() as session:
        signals = session.query(func.count(SignalModel.id)).filter(
            SignalModel.timestamp >= cutoff
        ).scalar()
        
        orders = session.query(func.count(OrderModel.id)).filter(
            OrderModel.created_at >= cutoff
        ).scalar()
        
        positions = session.query(func.count(PositionModel.id)).filter(
            PositionModel.quantity != 0
        ).scalar()
        
        trades = session.query(func.count(TradeModel.id)).filter(
            TradeModel.timestamp >= cutoff
        ).scalar()
        
        results = session.query(func.count(StrategyResultModel.id)).filter(
            StrategyResultModel.timestamp >= cutoff
        ).scalar()
        
        # Latest signal
        latest_signal = session.query(SignalModel).order_by(
            desc(SignalModel.timestamp)
        ).first()
        
        # Latest order
        latest_order = session.query(OrderModel).order_by(
            desc(OrderModel.created_at)
        ).first()
        
        return {
            'signals': signals,
            'orders': orders,
            'positions': positions,
            'trades': trades,
            'strategy_results': results,
            'latest_signal': latest_signal,
            'latest_order': latest_order,
        }

def monitor_loop(interval_seconds=60):
    """Main monitoring loop."""
    print("=" * 70)
    print(" " * 20 + "TRADING SYSTEM MONITOR")
    print("=" * 70)
    print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Check Interval: {interval_seconds} seconds")
    print("Press Ctrl+C to stop")
    print("=" * 70)
    print()
    
    settings = get_settings()
    
    try:
        while True:
            # Clear screen (optional - comment out if you want to see history)
            # print("\033[2J\033[H")
            
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            print(f"\n[{timestamp}] System Status")
            print("-" * 70)
            
            # Check process
            process_running = check_process()
            status = "✅ RUNNING" if process_running else "❌ STOPPED"
            print(f"Orchestrator Process: {status}")
            
            # Check configuration
            print(f"Paper Trading: {'✅ Enabled' if settings.paper_trading else '❌ Disabled'}")
            print(f"Live Trading: {'⚠️  Enabled' if settings.enable_live_trading else '✅ Disabled (Safe)'}")
            
            # Get activity
            activity = get_recent_activity(hours=1)
            
            print(f"\n📊 Activity (Last Hour):")
            print(f"  Signals Generated: {activity['signals']}")
            print(f"  Strategy Results: {activity['strategy_results']}")
            print(f"  Orders Created: {activity['orders']}")
            print(f"  Trades Executed: {activity['trades']}")
            print(f"  Active Positions: {activity['positions']}")
            
            # Latest activity
            if activity['latest_signal']:
                signal = activity['latest_signal']
                age = datetime.now(timezone.utc) - (signal.timestamp.replace(tzinfo=timezone.utc) if signal.timestamp.tzinfo is None else signal.timestamp)
                print(f"\n📶 Latest Signal:")
                print(f"  Time: {signal.timestamp} ({age.total_seconds():.0f}s ago)")
                print(f"  Source: {signal.source}")
                print(f"  Direction: {signal.direction}")
                print(f"  Strength: {signal.strength:.2f}")
            
            if activity['latest_order']:
                order = activity['latest_order']
                age = datetime.now(timezone.utc) - (order.created_at.replace(tzinfo=timezone.utc) if order.created_at.tzinfo is None else order.created_at)
                print(f"\n📝 Latest Order:")
                print(f"  Time: {order.created_at} ({age.total_seconds():.0f}s ago)")
                print(f"  Status: {order.status}")
                print(f"  Side: {order.side}")
                print(f"  Quantity: {order.quantity}")
            
            # Health assessment
            print(f"\n💚 Health Assessment:")
            if not process_running:
                print("  ⚠️  WARNING: Orchestrator process not running!")
            elif activity['signals'] == 0 and activity['strategy_results'] == 0:
                print("  ⚠️  No signals generated - may need to adjust filters")
            elif activity['signals'] > 0 and activity['orders'] == 0:
                print("  ⚠️  Signals generated but no orders - checking pipeline...")
            elif activity['orders'] > 0 and activity['trades'] == 0:
                print("  ⚠️  Orders created but not executed - checking execution...")
            else:
                print("  ✅ System appears healthy")
            
            print("\n" + "=" * 70)
            print(f"Next check in {interval_seconds} seconds... (Ctrl+C to stop)")
            
            time.sleep(interval_seconds)
            
    except KeyboardInterrupt:
        print("\n\nMonitoring stopped.")
        sys.exit(0)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Monitor trading system")
    parser.add_argument(
        "--interval",
        type=int,
        default=60,
        help="Check interval in seconds (default: 60)"
    )
    args = parser.parse_args()
    
    monitor_loop(interval_seconds=args.interval)
