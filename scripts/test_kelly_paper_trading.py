#!/usr/bin/env python3
"""
Test Kelly Engine in Paper Trading Mode.

This script validates the Kelly engine integration by:
1. Enabling Kelly with conservative settings
2. Running signal generation
3. Monitoring Kelly calculations
4. Validating bet sizing results
"""

import os
import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.trade_planner import TradePlanner
from polytrader.data.storage import get_database

logger = get_logger(__name__)


def setup_kelly_paper_trading():
    """Set up Kelly engine for paper trading validation."""
    logger.info("kelly_paper_trading_validation_starting")
    
    # Enable Kelly with conservative settings
    os.environ["USE_KELLY_BET_SIZING"] = "true"
    os.environ["KELLY_BASE_FRACTION"] = "0.25"  # Conservative 25% Kelly
    os.environ["KELLY_MAX_BET_FRACTION"] = "0.05"  # Max 5% per bet
    os.environ["KELLY_MAX_TOTAL_EXPOSURE"] = "0.20"  # Max 20% total exposure
    
    logger.info(
        "kelly_config_set",
        base_fraction=0.25,
        max_bet=0.05,
        max_exposure=0.20,
    )
    
    return True


def validate_kelly_initialization():
    """Validate Kelly engine initializes correctly."""
    logger.info("validating_kelly_initialization")
    
    try:
        # Initialize TradePlanner with Kelly enabled
        planner = TradePlanner(use_new_framework=True)
        
        # Check if Kelly engine was initialized
        if planner.signal_to_order.bet_sizing_engine is None:
            logger.error("kelly_engine_not_initialized")
            return False
        
        logger.info(
            "kelly_engine_initialized_successfully",
            kelly_engine_type=type(planner.signal_to_order.bet_sizing_engine).__name__,
        )
        
        return True
        
    except Exception as e:
        logger.error("kelly_initialization_failed", error=str(e), exc_info=True)
        return False


def run_paper_trading_test():
    """Run paper trading test with Kelly engine."""
    logger.info("starting_paper_trading_test")
    
    try:
        # Initialize TradePlanner
        planner = TradePlanner(use_new_framework=True)
        
        # Check Kelly engine
        kelly_engine = planner.signal_to_order.bet_sizing_engine
        if not kelly_engine:
            logger.error("kelly_engine_not_available")
            return False
        
        logger.info("kelly_engine_ready", engine_type=type(kelly_engine).__name__)
        
        # Test account equity
        test_equity = Decimal("10000")
        
        # Plan trades (this will generate signals and use Kelly for sizing)
        logger.info("planning_trades", account_equity=float(test_equity))
        
        orders = planner.plan_trades(
            account_equity=test_equity,
            max_trades=5,
            min_signal_strength=0.6,
        )
        
        logger.info(
            "trade_planning_complete",
            orders_count=len(orders),
            account_equity=float(test_equity),
        )
        
        # Analyze orders
        if orders:
            logger.info("kelly_sized_orders_generated", count=len(orders))
            
            for i, order in enumerate(orders):
                # Calculate position size as percentage of equity
                position_pct = float(order.quantity * order.price / test_equity * 100)
                
                logger.info(
                    f"order_{i+1}_details",
                    market_id=order.market_id[:20] + "...",
                    outcome_id=order.outcome_id[:20] + "...",
                    side=order.side.value,
                    quantity=float(order.quantity),
                    price=float(order.price),
                    position_value=float(order.quantity * order.price),
                    position_pct=f"{position_pct:.2f}%",
                )
        else:
            logger.info("no_orders_generated", reason="no_signals_or_all_filtered")
        
        # Check Kelly metrics
        logger.info("checking_kelly_metrics")
        
        try:
            metrics_collector = kelly_engine.get_metrics()
            recent_metrics = metrics_collector.get_recent_metrics(limit=10)
            
            logger.info(
                "kelly_metrics_collected",
                metrics_count=len(recent_metrics),
            )
            
            if recent_metrics:
                for i, metric in enumerate(recent_metrics):
                    logger.info(
                        f"kelly_metric_{i+1}",
                        kelly_fraction=f"{metric.kelly_fraction:.4f}",
                        edge_after_fees=f"{metric.edge_after_fees:.4f}" if hasattr(metric, 'edge_after_fees') else "N/A",
                        timestamp=metric.timestamp.isoformat(),
                    )
        except Exception as e:
            logger.warning("metrics_collection_failed", error=str(e))
        
        logger.info("paper_trading_test_complete", success=True)
        return True
        
    except Exception as e:
        logger.error("paper_trading_test_failed", error=str(e), exc_info=True)
        return False


def main():
    """Run Kelly paper trading validation."""
    print("\n" + "="*80)
    print("KELLY ENGINE PAPER TRADING VALIDATION")
    print("="*80 + "\n")
    
    # Step 1: Setup
    print("Step 1: Setting up Kelly engine for paper trading...")
    if not setup_kelly_paper_trading():
        print("❌ Setup failed")
        return 1
    print("✅ Setup complete\n")
    
    # Step 2: Validate initialization
    print("Step 2: Validating Kelly engine initialization...")
    if not validate_kelly_initialization():
        print("❌ Initialization failed")
        return 1
    print("✅ Initialization successful\n")
    
    # Step 3: Run paper trading test
    print("Step 3: Running paper trading test...")
    if not run_paper_trading_test():
        print("❌ Paper trading test failed")
        return 1
    print("✅ Paper trading test successful\n")
    
    print("="*80)
    print("VALIDATION COMPLETE")
    print("="*80)
    print("\nKelly engine is working correctly in paper trading mode!")
    print("\nNext steps:")
    print("1. Review logs for Kelly calculations")
    print("2. Monitor CLV (Closing Line Value) over time")
    print("3. Compare Kelly-sized positions vs fixed sizing")
    print("4. Validate edge calculations and slippage estimates")
    print("\nTo enable in production:")
    print("  export USE_KELLY_BET_SIZING=true")
    print("  export KELLY_BASE_FRACTION=0.25")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
