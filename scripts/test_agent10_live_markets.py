#!/usr/bin/env python3
"""
Test Agent 10 (Edge Estimation) with live markets.

Monitors edge estimation, Kelly adjustments, and outcome recording in real-time.
"""

import os
import sys
import time
import asyncio
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

# Set environment variables BEFORE importing
os.environ["USE_KELLY_BET_SIZING"] = "true"
os.environ["USE_ENHANCED_EDGE_ESTIMATION"] = "true"
os.environ["EDGE_USE_CONSERVATIVE"] = "true"
os.environ["LOG_LEVEL"] = "INFO"

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.trade_planner import TradePlanner
from polytrader.execution.polymarket.resolution_monitor import ResolutionMonitor
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
from polytrader.signals.polymarket.strategy_performance import StrategyPerformanceTracker

logger = get_logger(__name__)


class Agent10LiveTester:
    """Test Agent 10 edge estimation with live markets."""
    
    def __init__(self):
        """Initialize tester."""
        self.database = get_database()
        self.stats = {
            "edge_estimates": 0,
            "kelly_adjustments": 0,
            "outcomes_recorded": 0,
            "volatility_calculations": 0,
            "bot_activity_detections": 0,
            "start_time": datetime.utcnow(),
        }
        
    def test_kelly_engine_initialization(self):
        """Test that Kelly engine initializes with edge estimation."""
        print("\n" + "="*80)
        print("TEST 1: Kelly Engine Initialization")
        print("="*80)
        
        try:
            risk_manager = PolymarketRiskManager(database=self.database)
            performance_tracker = StrategyPerformanceTracker()
            
            kelly_config = KellyConfig(
                use_enhanced_edge=True,
                use_conservative_edge=True,
                min_edge_confidence=0.5,
            )
            
            kelly_engine = KellyBetSizingEngine(
                config=kelly_config,
                risk_manager=risk_manager,
                performance_tracker=performance_tracker,
                database=self.database,
            )
            
            # Check that edge integration is initialized
            assert hasattr(kelly_engine, 'edge_integration'), "Edge integration not initialized"
            assert hasattr(kelly_engine, 'volatility_calc'), "Volatility calculator not initialized"
            assert hasattr(kelly_engine, 'bot_detector'), "Bot detector not initialized"
            assert kelly_engine._use_enhanced_edge == True, "Enhanced edge not enabled"
            
            print("✅ Kelly engine initialized successfully")
            print(f"   - Edge integration: {kelly_engine.edge_integration is not None}")
            print(f"   - Volatility calculator: {kelly_engine.volatility_calc is not None}")
            print(f"   - Bot detector: {kelly_engine.bot_detector is not None}")
            print(f"   - Enhanced edge enabled: {kelly_engine._use_enhanced_edge}")
            
            return kelly_engine
            
        except Exception as e:
            print(f"❌ Kelly engine initialization failed: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def test_trade_planner_integration(self):
        """Test that TradePlanner uses Kelly engine with edge estimation."""
        print("\n" + "="*80)
        print("TEST 2: TradePlanner Integration")
        print("="*80)
        
        try:
            trade_planner = TradePlanner(database=self.database)
            
            # Check that Kelly engine is initialized
            if hasattr(trade_planner, 'kelly_engine'):
                kelly_engine = trade_planner.kelly_engine
                
                if kelly_engine is None:
                    print("⚠️  Kelly engine is None (may be disabled)")
                    print("   Check: USE_KELLY_BET_SIZING environment variable")
                    return False
                
                # Check edge estimation components
                has_edge = hasattr(kelly_engine, 'edge_integration')
                has_volatility = hasattr(kelly_engine, 'volatility_calc')
                has_bot = hasattr(kelly_engine, 'bot_detector')
                
                print("✅ TradePlanner has Kelly engine")
                print(f"   - Edge integration: {has_edge}")
                print(f"   - Volatility calculator: {has_volatility}")
                print(f"   - Bot detector: {has_bot}")
                
                if has_edge and has_volatility and has_bot:
                    return True
                else:
                    print("⚠️  Some edge estimation components missing")
                    return False
            else:
                print("❌ TradePlanner does not have kelly_engine attribute")
                return False
                
        except Exception as e:
            print(f"❌ TradePlanner integration test failed: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def test_resolution_monitor_integration(self):
        """Test that ResolutionMonitor can receive Kelly engine."""
        print("\n" + "="*80)
        print("TEST 3: ResolutionMonitor Integration")
        print("="*80)
        
        try:
            # Get Kelly engine from TradePlanner
            trade_planner = TradePlanner(database=self.database)
            kelly_engine = None
            if hasattr(trade_planner, 'kelly_engine'):
                kelly_engine = trade_planner.kelly_engine
            
            # Create ResolutionMonitor with Kelly engine
            resolution_monitor = ResolutionMonitor(
                database=self.database,
                kelly_engine=kelly_engine,
            )
            
            print("✅ ResolutionMonitor initialized")
            print(f"   - Has Kelly engine: {resolution_monitor.kelly_engine is not None}")
            print(f"   - Can access active_bets: {hasattr(kelly_engine, '_active_bets') if kelly_engine else False}")
            
            return True
            
        except Exception as e:
            print(f"❌ ResolutionMonitor integration test failed: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def monitor_live_activity(self, duration_minutes: int = 30):
        """Monitor live trading activity for edge estimation."""
        print("\n" + "="*80)
        print("TEST 4: Live Market Monitoring")
        print("="*80)
        print(f"\nMonitoring for {duration_minutes} minutes...")
        print("Watch for:")
        print("  - enhanced_edge_estimate (edge calculations)")
        print("  - kelly_reduced_for_edge_uncertainty (Kelly adjustments)")
        print("  - edge_outcome_recorded (outcome recording)")
        print("  - volatility calculations")
        print("  - bot_activity detections")
        print("\nPress Ctrl+C to stop early\n")
        
        # Check log file location
        log_file = Path("logs/polytrader.log")
        if not log_file.exists():
            print(f"⚠️  Log file not found: {log_file}")
            print("   Monitoring will check for log entries in real-time")
        
        start_time = time.time()
        end_time = start_time + (duration_minutes * 60)
        
        try:
            while time.time() < end_time:
                # In a real implementation, we'd tail the log file
                # For now, just wait and let the system run
                time.sleep(10)
                
                elapsed = int(time.time() - start_time)
                remaining = int(end_time - time.time())
                print(f"[{elapsed//60}m {elapsed%60}s] Monitoring... ({remaining//60}m {remaining%60}s remaining)")
                
        except KeyboardInterrupt:
            print("\n\nMonitoring stopped by user")
        
        print("\n" + "="*80)
        print("MONITORING COMPLETE")
        print("="*80)
        print("\nCheck logs for:")
        print("  grep 'enhanced_edge_estimate' logs/polytrader.log")
        print("  grep 'kelly_reduced_for_edge_uncertainty' logs/polytrader.log")
        print("  grep 'edge_outcome_recorded' logs/polytrader.log")
        print("  grep 'volatility' logs/polytrader.log | grep -v 'volatility_factor'")
        print("  grep 'bot_activity' logs/polytrader.log")
    
    def run_all_tests(self):
        """Run all tests."""
        print("="*80)
        print("AGENT 10 (EDGE ESTIMATION) - LIVE MARKET TESTING")
        print("="*80)
        print(f"\nTest started: {datetime.utcnow()}")
        print(f"Environment:")
        print(f"  USE_KELLY_BET_SIZING: {os.getenv('USE_KELLY_BET_SIZING', 'not set')}")
        print(f"  USE_ENHANCED_EDGE_ESTIMATION: {os.getenv('USE_ENHANCED_EDGE_ESTIMATION', 'not set')}")
        print()
        
        results = {}
        
        # Test 1: Kelly Engine
        kelly_engine = self.test_kelly_engine_initialization()
        results['kelly_init'] = kelly_engine is not None
        
        # Test 2: TradePlanner
        results['trade_planner'] = self.test_trade_planner_integration()
        
        # Test 3: ResolutionMonitor
        results['resolution_monitor'] = self.test_resolution_monitor_integration()
        
        # Summary
        print("\n" + "="*80)
        print("TEST SUMMARY")
        print("="*80)
        for test_name, passed in results.items():
            status = "✅ PASS" if passed else "❌ FAIL"
            print(f"  {test_name}: {status}")
        
        all_passed = all(results.values())
        
        if all_passed:
            print("\n✅ All integration tests passed!")
            print("\nNext: Start live trading to monitor edge estimation")
            print("  python scripts/run_trader.py")
            print("\nOr monitor for 30 minutes:")
            response = input("  Start 30-minute monitoring? (y/n): ")
            if response.lower() == 'y':
                self.monitor_live_activity(duration_minutes=30)
        else:
            print("\n❌ Some tests failed. Fix issues before live testing.")
        
        return all_passed


def main():
    """Main function."""
    setup_logging()
    
    tester = Agent10LiveTester()
    success = tester.run_all_tests()
    
    if success:
        print("\n" + "="*80)
        print("READY FOR LIVE TESTING")
        print("="*80)
        print("\nTo start live trading:")
        print("  1. Ensure data collection is running")
        print("  2. Run: python scripts/run_trader.py")
        print("  3. Monitor logs: tail -f logs/polytrader.log | grep -E 'edge|kelly|outcome'")
        print("\nOr run monitoring script:")
        print("  python scripts/test_agent10_live_markets.py --monitor")
    else:
        sys.exit(1)


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Test Agent 10 with live markets")
    parser.add_argument("--monitor", action="store_true", help="Run monitoring only")
    parser.add_argument("--duration", type=int, default=30, help="Monitoring duration (minutes)")
    
    args = parser.parse_args()
    
    if args.monitor:
        setup_logging()
        tester = Agent10LiveTester()
        tester.monitor_live_activity(duration_minutes=args.duration)
    else:
        main()
