#!/usr/bin/env python3
"""
Update Expert Metrics - Periodic Maintenance Script

This script should be run periodically (every hour) to:
1. Refresh materialized views (performance, portfolio risk)
2. Update portfolio correlations
3. Recalculate calibration for strategies with new data

Usage:
    python scripts/update_expert_metrics.py [--all] [--views] [--correlations] [--calibration]

Examples:
    # Refresh everything (default)
    python scripts/update_expert_metrics.py --all
    
    # Only refresh materialized views
    python scripts/update_expert_metrics.py --views
    
    # Update correlations and calibration
    python scripts/update_expert_metrics.py --correlations --calibration

Schedule with cron (every hour):
    0 * * * * cd /path/to/polytrader && python3 scripts/update_expert_metrics.py --all
"""

import argparse
import sys
from datetime import datetime

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.metrics.expert_integration import get_expert_metrics_integration

logger = get_logger(__name__)


def refresh_materialized_views(integration):
    """Refresh all materialized views."""
    print("📊 Refreshing materialized views...")
    try:
        integration.refresh_all_materialized_views()
        print("✅ Materialized views refreshed successfully")
        return True
    except Exception as e:
        print(f"❌ Failed to refresh views: {e}")
        logger.error("view_refresh_failed", error=str(e))
        return False


def update_portfolio_correlations(integration):
    """Update portfolio correlation matrix."""
    print("🔗 Updating portfolio correlations...")
    try:
        integration.update_portfolio_correlations()
        print("✅ Portfolio correlations updated successfully")
        return True
    except Exception as e:
        print(f"❌ Failed to update correlations: {e}")
        logger.error("correlation_update_failed", error=str(e))
        return False


def update_strategy_calibrations(integration):
    """Update calibration metrics for all strategies."""
    print("🎯 Updating strategy calibrations...")
    try:
        # Get strategies that need calibration update
        strategies = integration.calibration_repo.get_strategies_needing_calibration(days_old=7)
        
        if not strategies:
            print("   No strategies need calibration update")
            return True
        
        print(f"   Found {len(strategies)} strategies needing update")
        
        success_count = 0
        for strategy_name in strategies:
            try:
                integration._recalculate_calibration(strategy_name)
                print(f"   ✓ Updated {strategy_name}")
                success_count += 1
            except Exception as e:
                print(f"   ✗ Failed {strategy_name}: {e}")
                logger.error("strategy_calibration_failed", strategy=strategy_name, error=str(e))
        
        print(f"✅ Updated {success_count}/{len(strategies)} strategies")
        return success_count > 0 or len(strategies) == 0
        
    except Exception as e:
        print(f"❌ Failed to update calibrations: {e}")
        logger.error("calibration_update_failed", error=str(e))
        return False


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Update expert metrics (views, correlations, calibration)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    
    parser.add_argument(
        "--all",
        action="store_true",
        help="Update everything (default if no options specified)"
    )
    parser.add_argument(
        "--views",
        action="store_true",
        help="Refresh materialized views"
    )
    parser.add_argument(
        "--correlations",
        action="store_true",
        help="Update portfolio correlations"
    )
    parser.add_argument(
        "--calibration",
        action="store_true",
        help="Update strategy calibration metrics"
    )
    
    args = parser.parse_args()
    
    # If no specific option, do --all
    if not (args.views or args.correlations or args.calibration):
        args.all = True
    
    print("=" * 80)
    print(f"🔧 Expert Metrics Update - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)
    print()
    
    # Get database and integration service
    try:
        db = get_database()
        with db.session() as session:
            integration = get_expert_metrics_integration(session)
            
            success = True
            
            # Run requested updates
            if args.all or args.views:
                if not refresh_materialized_views(integration):
                    success = False
                print()
            
            if args.all or args.correlations:
                if not update_portfolio_correlations(integration):
                    success = False
                print()
            
            if args.all or args.calibration:
                if not update_strategy_calibrations(integration):
                    success = False
                print()
            
            # Commit changes
            session.commit()
            
            print("=" * 80)
            if success:
                print("✅ All updates completed successfully")
                print("=" * 80)
                return 0
            else:
                print("⚠️  Some updates failed (see errors above)")
                print("=" * 80)
                return 1
                
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        logger.error("expert_metrics_update_failed", error=str(e), exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
