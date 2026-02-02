#!/usr/bin/env python3
"""
Factor Weight Optimizer Script

Automatically adjusts factor weights based on recent IC performance.

Usage:
    # Dry run (show what would change):
    python scripts/optimize_factor_weights.py --dry-run

    # Apply adjustments (with backup):
    python scripts/optimize_factor_weights.py --auto-adjust

    # Apply with custom parameters:
    python scripts/optimize_factor_weights.py --auto-adjust --max-adjustment 0.05
"""

import sys
from pathlib import Path
from datetime import datetime

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.data.storage.database import get_database
from polytrader.analytics.factors import ICMonitor, FactorWeightOptimizer


def optimize_weights(
    lookback_days: int = 30,
    max_adjustment: float = 0.10,
    dry_run: bool = True,
    category: str = None
):
    """
    Optimize factor weights based on recent IC performance.
    
    Args:
        lookback_days: Days of history to analyze
        max_adjustment: Maximum weight change per update (0.10 = 10%)
        dry_run: If True, only show changes without applying
        category: If set, optimize category-specific weights
    """
    print("=" * 80)
    print(f"FACTOR WEIGHT OPTIMIZATION - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)
    
    db = get_database()
    
    with db.session() as session:
        # Calculate recent ICs
        monitor = ICMonitor(session)
        print(f"\nCalculating ICs from last {lookback_days} days...")
        
        # This would need to be implemented to return recent ICs
        # For now, simulate with baseline + drift
        drift = monitor.check_ic_drift(lookback_days=lookback_days)
        
        if not drift:
            print("\n⚠️  No recent resolutions. Cannot optimize weights.")
            return
        
        # Calculate recent ICs from drift
        recent_ics = {}
        for factor, drift_pct in drift.items():
            baseline = monitor.baseline_ics.get(factor, 0)
            recent_ics[factor] = baseline * (1 + drift_pct)
        
        print("\nRecent IC Performance:")
        for factor, ic in recent_ics.items():
            baseline = monitor.baseline_ics.get(factor, 0)
            change = ic - baseline
            print(f"  {factor:15s}: {ic:+.4f} (baseline: {baseline:+.4f}, change: {change:+.4f})")
        
        # Load current weights
        from polytrader.analytics.factors import FactorCalculator
        calc = FactorCalculator(session)
        current_weights = calc._load_factor_weights(category)
        
        print(f"\nCurrent Weights ({category or 'global'}):")
        for factor, weight in current_weights.items():
            print(f"  {factor:15s}: {weight:.3f}")
        
        # Optimize
        optimizer = FactorWeightOptimizer(max_adjustment=max_adjustment)
        new_weights = optimizer.optimize_weights(recent_ics, current_weights)
        
        print(f"\nOptimized Weights (max adjustment: {max_adjustment:.0%}):")
        changes = []
        for factor, new_weight in new_weights.items():
            old_weight = current_weights.get(factor, 0)
            change = new_weight - old_weight
            pct_change = (change / old_weight * 100) if old_weight else 0
            
            print(f"  {factor:15s}: {new_weight:.3f} (change: {change:+.3f} / {pct_change:+.1f}%)")
            
            if abs(change) > 0.001:
                changes.append((factor, old_weight, new_weight, change, pct_change))
        
        # Apply or show dry run
        if changes:
            print("\n" + "=" * 80)
            if dry_run:
                print("DRY RUN - No changes applied")
                print("=" * 80)
                print("\nTo apply these changes, run:")
                print(f"  python {sys.argv[0]} --auto-adjust")
            else:
                print("APPLYING CHANGES")
                print("=" * 80)
                
                # Save weights
                success = optimizer.save_weights_to_config(
                    new_weights,
                    category=category,
                    backup=True
                )
                
                if success:
                    print("\n✅ Weights updated successfully!")
                    print("   Backup saved to config/factor_analysis.yaml.bak")
                    print("\n📋 Next steps:")
                    print("   1. Review the changes in config/factor_analysis.yaml")
                    print("   2. Restart trading system to pick up new weights")
                    print("   3. Monitor performance over next week")
                else:
                    print("\n❌ Failed to save weights")
        else:
            print("\nℹ️  No weight changes needed. Factors are well-calibrated!")
        
        print()


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Optimize Factor Weights")
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=30,
        help="Days of history to analyze (default: 30)"
    )
    parser.add_argument(
        "--max-adjustment",
        type=float,
        default=0.10,
        help="Maximum weight change (0.10 = 10%%, default: 0.10)"
    )
    parser.add_argument(
        "--auto-adjust",
        action="store_true",
        help="Apply weight adjustments (default: dry run)"
    )
    parser.add_argument(
        "--category",
        type=str,
        help="Optimize category-specific weights (e.g., 'crypto', 'sports')"
    )
    
    args = parser.parse_args()
    
    try:
        optimize_weights(
            lookback_days=args.lookback_days,
            max_adjustment=args.max_adjustment,
            dry_run=not args.auto_adjust,
            category=args.category
        )
        return 0
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
