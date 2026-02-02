#!/usr/bin/env python3
"""
Weekly Factor IC Monitoring Script

Calculates Information Coefficient (IC) for all factors on recent market resolutions
and alerts if any factor has degraded >20% from baseline.

Schedule with cron:
    0 9 * * 1 /path/to/venv/bin/python /path/to/scripts/monitor_factor_ic_weekly.py

Or run manually:
    python scripts/monitor_factor_ic_weekly.py
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.data.storage.database import get_database
from polytrader.analytics.factors import ICMonitor, FactorWeightOptimizer


def run_weekly_ic_check(lookback_days: int = 30, alert_threshold: float = 0.20):
    """
    Run weekly IC monitoring check.
    
    Args:
        lookback_days: Days of history to analyze
        alert_threshold: Alert if IC degrades by this fraction (0.20 = 20%)
    """
    print("=" * 80)
    print(f"WEEKLY FACTOR IC MONITORING - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)
    
    db = get_database()
    
    with db.session() as session:
        # Initialize monitor
        monitor = ICMonitor(session, alert_threshold=alert_threshold)
        
        print(f"\nBaseline ICs (from 910-market validation):")
        for factor, ic in monitor.baseline_ics.items():
            print(f"  {factor:15s}: {ic:+.4f}")
        
        print(f"\nAnalyzing last {lookback_days} days of resolutions...")
        
        # Calculate recent IC drift
        drift = monitor.check_ic_drift(lookback_days=lookback_days)
        
        if not drift:
            print("\n⚠️  No recent resolutions found. Cannot calculate IC drift.")
            print("   (This is normal if no markets have resolved recently)")
            return
        
        print(f"\nIC Drift Analysis:")
        alerts = []
        for factor, drift_pct in drift.items():
            baseline = monitor.baseline_ics.get(factor, 0)
            recent_ic = baseline * (1 + drift_pct) if baseline else 0
            
            status = "✅" if abs(drift_pct) < alert_threshold else "🚨"
            print(f"  {factor:15s}: {drift_pct:+.2%} ({baseline:+.4f} → {recent_ic:+.4f}) {status}")
            
            if abs(drift_pct) > alert_threshold:
                alerts.append((factor, drift_pct, baseline, recent_ic))
        
        # Print alerts
        if alerts:
            print("\n" + "=" * 80)
            print("🚨 ALERTS TRIGGERED")
            print("=" * 80)
            for factor, drift_pct, baseline, recent_ic in alerts:
                print(f"\n⚠️  {factor.upper()} has degraded {drift_pct:.1%}")
                print(f"   Baseline IC: {baseline:+.4f}")
                print(f"   Recent IC:   {recent_ic:+.4f}")
                print(f"   Change:      {drift_pct:+.1%}")
            
            print("\n📋 RECOMMENDED ACTIONS:")
            print("1. Investigate why IC has degraded")
            print("2. Check if market regime has changed (trending → mean-reverting?)")
            print("3. Consider running weight optimizer to adjust")
            print("4. Review recent resolved markets for anomalies")
            
            # Suggest weight adjustment
            print("\n🤖 AUTO-ADJUSTMENT AVAILABLE:")
            print("   Run: python scripts/optimize_factor_weights.py --auto-adjust")
            
        else:
            print("\n✅ All factors stable! No alerts triggered.")
        
        print()


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Weekly Factor IC Monitoring")
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=30,
        help="Days of history to analyze (default: 30)"
    )
    parser.add_argument(
        "--alert-threshold",
        type=float,
        default=0.20,
        help="Alert threshold (0.20 = 20%% degradation, default: 0.20)"
    )
    
    args = parser.parse_args()
    
    try:
        run_weekly_ic_check(
            lookback_days=args.lookback_days,
            alert_threshold=args.alert_threshold
        )
        return 0
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
