#!/usr/bin/env python3
"""
Monitor signal generation for 12 hours.

Checks signal generation metrics, database, and logs every 5 minutes.
Creates a summary report at the end.
"""

import sys
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from sqlalchemy import func, and_
from polytrader.data.storage.models import SignalModel

setup_logging()
logger = get_logger(__name__)


def check_signals_in_db(database, start_time: datetime) -> dict:
    """Check signals in database since start_time."""
    with database.session() as session:
        # Count signals created since start
        signal_count = session.query(func.count(SignalModel.id)).filter(
            SignalModel.timestamp >= start_time
        ).scalar() or 0
        
        # Get latest signals
        latest_signals = session.query(SignalModel).filter(
            SignalModel.timestamp >= start_time
        ).order_by(SignalModel.timestamp.desc()).limit(5).all()
        
        return {
            "count": signal_count,
            "latest": [
                {
                    "id": s.id[:16] + "..." if len(s.id) > 16 else s.id,
                    "strategy": s.source or "unknown",
                    "timestamp": s.timestamp.isoformat() if s.timestamp else "",
                    "strength": float(s.strength) if s.strength else 0.0,
                }
                for s in latest_signals
            ],
        }


def monitor_signal_generation(duration_hours: int = 12):
    """Monitor signal generation for specified duration."""
    print("=" * 80)
    print("Signal Generation Monitoring")
    print("=" * 80)
    print(f"Duration: {duration_hours} hours")
    print(f"Start Time: {datetime.now(timezone.utc).isoformat()}Z")
    print(f"End Time: {(datetime.now(timezone.utc) + timedelta(hours=duration_hours)).isoformat()}Z")
    print()
    
    database = get_database()
    start_time = datetime.now(timezone.utc)
    end_time = start_time + timedelta(hours=duration_hours)
    check_interval = 300  # 5 minutes
    
    # Initial check
    initial_signals = check_signals_in_db(database, start_time - timedelta(hours=1))
    print(f"Initial signal count (last hour): {initial_signals['count']}")
    print()
    
    # Monitoring loop
    check_count = 0
    last_signal_count = initial_signals['count']
    signal_history = []
    
    print("Starting monitoring (checking every 5 minutes)...")
    print("Press Ctrl+C to stop early")
    print()
    
    try:
        while datetime.now(timezone.utc) < end_time:
            check_count += 1
            current_time = datetime.now(timezone.utc)
            elapsed = current_time - start_time
            remaining = end_time - current_time
            
            # Check signals
            signals = check_signals_in_db(database, start_time)
            new_signals = signals['count'] - last_signal_count
            
            signal_history.append({
                "time": current_time.isoformat(),
                "total": signals['count'],
                "new": new_signals,
            })
            
            # Print status
            print(f"[{current_time.strftime('%H:%M:%S')}] "
                  f"Elapsed: {str(elapsed).split('.')[0]}, "
                  f"Remaining: {str(remaining).split('.')[0]}")
            print(f"  Total signals: {signals['count']} (+{new_signals} since last check)")
            
            if signals['latest']:
                print(f"  Latest signal: {signals['latest'][0]['strategy']} "
                      f"at {signals['latest'][0]['timestamp']}")
            else:
                print("  No signals yet")
            print()
            
            last_signal_count = signals['count']
            
            # Sleep until next check
            time.sleep(check_interval)
            
    except KeyboardInterrupt:
        print("\n⚠️  Monitoring stopped early by user")
    
    # Final summary
    final_signals = check_signals_in_db(database, start_time)
    total_duration = datetime.now(timezone.utc) - start_time
    
    print("\n" + "=" * 80)
    print("Monitoring Summary")
    print("=" * 80)
    print(f"Duration: {str(total_duration).split('.')[0]}")
    print(f"Checks performed: {check_count}")
    print(f"Total signals generated: {final_signals['count']}")
    print(f"Average signals per hour: {final_signals['count'] / max(1, total_duration.total_seconds() / 3600):.2f}")
    print()
    
    if final_signals['latest']:
        print("Latest signals:")
        for sig in final_signals['latest'][:10]:
            print(f"  - {sig['strategy']}: {sig['strength']:.2f} at {sig['timestamp']}")
    else:
        print("⚠️  No signals generated during monitoring period")
    
    print()
    print("=" * 80)
    
    # Save history to file
    history_file = Path(__file__).parent.parent / "logs" / f"signal_monitoring_{start_time.strftime('%Y%m%d_%H%M%S')}.json"
    history_file.parent.mkdir(parents=True, exist_ok=True)
    import json
    with open(history_file, 'w') as f:
        json.dump({
            "start_time": start_time.isoformat(),
            "end_time": datetime.now(timezone.utc).isoformat(),
            "duration_seconds": total_duration.total_seconds(),
            "total_signals": final_signals['count'],
            "checks": check_count,
            "history": signal_history,
        }, f, indent=2)
    
    print(f"History saved to: {history_file}")
    print("=" * 80)


if __name__ == "__main__":
    monitor_signal_generation(duration_hours=12)
