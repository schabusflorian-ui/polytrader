#!/usr/bin/env python3
"""
Quick test deployment for HRP - NO VOLUME FILTER

This bypasses the volume filter since all markets have volume_24h = 0
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger
from polytrader.data.storage.database import Database
from polytrader.core.config import get_settings
from polytrader.signals.polymarket.trade_planner import TradePlanner
from polytrader.portfolio.hrp_trade_planner import HRPTradePlanner
import yaml

logger = get_logger(__name__)


def quick_test():
    """Quick test of HRP deployment with NO volume filter."""
    
    print("\n" + "="*70)
    print("HRP DEPLOYMENT TEST - NO VOLUME FILTER")
    print("="*70 + "\n")
    
    # Initialize database
    logger.info("database_initializing")
    settings = get_settings()
    database = Database(database_url=settings.database_url)
    
    # Load HRP config
    hrp_config_path = "config/portfolio_optimization.yaml"
    with open(hrp_config_path, 'r') as f:
        hrp_config = yaml.safe_load(f)
    
    # Create baseline planner (NO VOLUME FILTER)
    logger.info("baseline_planner_initializing")
    baseline_planner = TradePlanner(database=database)
    
    # Create HRP planner (NO VOLUME FILTER)
    logger.info("hrp_planner_initializing")
    hrp_planner = HRPTradePlanner(
        database=database,
        enable_hrp=True,
        hrp_config=hrp_config,
    )
    
    # Test parameters - NO MIN VOLUME!
    account_equity = 10000.0
    max_trades = 10
    min_signal_strength = 0.6
    
    print(f"\nRunning comparison with NO volume filter...")
    print(f"  Account equity: ${account_equity:,.2f}")
    print(f"  Max trades: {max_trades}")
    print(f"  Min signal strength: {min_signal_strength}")
    print(f"  Volume filter: DISABLED (all markets eligible)")
    print()
    
    # Run baseline (NO MIN_VOLUME_24H!)
    print("1. Running BASELINE planner...")
    try:
        baseline_orders = baseline_planner.plan_trades(
            account_equity=account_equity,
            max_trades=max_trades,
            min_signal_strength=min_signal_strength,
            # KEY: Don't pass min_volume_24h!
        )
        print(f"   ✓ Baseline: {len(baseline_orders)} orders, ${sum(o.size for o in baseline_orders):,.2f}")
    except Exception as e:
        logger.error("baseline_failed", error=str(e))
        baseline_orders = []
        print(f"   ✗ Baseline failed: {e}")
    
    # Run HRP (NO MIN_VOLUME_24H!)
    print("\n2. Running HRP planner...")
    try:
        hrp_orders = hrp_planner.plan_trades(
            account_equity=account_equity,
            max_trades=max_trades,
            min_signal_strength=min_signal_strength,
            # KEY: Don't pass min_volume_24h!
        )
        print(f"   ✓ HRP: {len(hrp_orders)} orders, ${sum(o.size for o in hrp_orders):,.2f}")
        
        # Show HRP details
        if hasattr(hrp_planner, 'last_allocation') and hrp_planner.last_allocation:
            alloc = hrp_planner.last_allocation
            print(f"\n   HRP Metrics:")
            print(f"     Portfolio variance: {alloc.portfolio_variance:.6f}")
            print(f"     Number of positions: {len(alloc.positions)}")
            if alloc.positions:
                max_weight = max(p.hrp_weight for p in alloc.positions)
                print(f"     Max weight: {max_weight:.2%}")
                
                # Category exposure
                cat_exposure = {}
                for p in alloc.positions:
                    cat = getattr(p, 'category', 'unknown')
                    cat_exposure[cat] = cat_exposure.get(cat, 0) + float(p.size)
                
                if cat_exposure:
                    total = sum(cat_exposure.values())
                    print(f"\n   Category Exposure:")
                    for cat, size in sorted(cat_exposure.items(), key=lambda x: -x[1]):
                        pct = size / total * 100
                        print(f"     {cat:20s}: {pct:5.1f}%")
                        
    except Exception as e:
        logger.error("hrp_failed", error=str(e), exc_info=True)
        hrp_orders = []
        print(f"   ✗ HRP failed: {e}")
    
    # Summary
    print("\n" + "="*70)
    print("TEST COMPLETE")
    print("="*70)
    print(f"Baseline orders: {len(baseline_orders)}")
    print(f"HRP orders: {len(hrp_orders)}")
    
    if len(hrp_orders) > 0:
        print("\n✅ SUCCESS! HRP is working!")
    else:
        print("\n⚠️  No orders generated - check strategies and signals")
    
    print()


if __name__ == "__main__":
    quick_test()
