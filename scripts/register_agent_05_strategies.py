#!/usr/bin/env python3
"""
Register Agent 5 (Timing Master) strategies.

Registers all 3 timing-based strategies in the StrategyRegistry:
1. TimeDecayStrategy (enhanced for Agent 5)
2. TemporalPatternStrategy (NEW)
3. OptimalTimingStrategy (NEW)
"""

from __future__ import annotations

import sys
from pathlib import Path
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.time_decay_strategy import TimeDecayStrategy
from polytrader.signals.polymarket.strategies.temporal_pattern_strategy import TemporalPatternStrategy
from polytrader.signals.polymarket.strategies.optimal_timing_strategy import OptimalTimingStrategy

setup_logging()
logger = get_logger(__name__)


def register_agent_05_strategies() -> bool:
    """Register all Agent 5 strategies.
    
    Returns:
        True if successful, False otherwise
    """
    try:
        registry = StrategyRegistry()
        
        print("\n" + "="*80)
        print("AGENT 5 - TIMING MASTER: STRATEGY REGISTRATION")
        print("="*80 + "\n")
        
        # 1. Register TimeDecayStrategy (enhanced)
        print("1. Registering TimeDecayStrategy (Event-Driven/Time-Decay)...")
        registry.register(
            TimeDecayStrategy,
            default_config={
                "min_signal_strength": 0.6,
                "min_time_to_close_hours": 1.0,
                "early_entry_days": 7.0,
                "exit_before_hours": 1.0,
                "time_decay_threshold": 0.6,
            }
        )
        print("   ✓ TimeDecayStrategy registered")
        print("     - Resolution proximity trading")
        print("     - Category-specific timing windows")
        print("     - Exit before settlement buffer")
        print("     - Risk controls: -8% stop, +20% profit, trailing stop\n")
        
        # 2. Register TemporalPatternStrategy (NEW)
        print("2. Registering TemporalPatternStrategy (Time-of-Day/Week Patterns)...")
        registry.register(
            TemporalPatternStrategy,
            default_config={
                "min_signal_strength": 0.65,
                "min_pattern_confidence": 0.60,
                "high_volatility_hours": [13, 14, 15, 20, 21, 22],  # Market open/close
                "low_volatility_hours": [0, 1, 2, 3, 4, 5, 6],       # Overnight
                "preferred_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
            }
        )
        print("   ✓ TemporalPatternStrategy registered")
        print("     - Time-of-day pattern detection")
        print("     - Day-of-week behavior analysis")
        print("     - Intraday volatility patterns")
        print("     - Risk controls: -8% stop, +20% profit, 2.5-day time exit\n")
        
        # 3. Register OptimalTimingStrategy (NEW)
        print("3. Registering OptimalTimingStrategy (Entry/Exit Optimization)...")
        registry.register(
            OptimalTimingStrategy,
            default_config={
                "min_signal_strength": 0.65,
                "min_timing_quality": 0.60,
                "min_expected_return": 0.05,  # 5% minimum
                "max_hold_days": 5.0,
            }
        )
        print("   ✓ OptimalTimingStrategy registered")
        print("     - Optimal entry window calculation")
        print("     - Dynamic hold period optimization")
        print("     - Expected return estimation")
        print("     - Risk controls: -7% stop, +18% profit, variable time exit, trailing stop\n")
        
        # Verify all strategies registered
        print("="*80)
        print("VERIFICATION")
        print("="*80 + "\n")
        
        strategies = {
            "time_decay_strategy": TimeDecayStrategy,
            "temporal_pattern_strategy": TemporalPatternStrategy,
            "optimal_timing_strategy": OptimalTimingStrategy,
        }
        
        all_registered = True
        for strategy_name, strategy_class in strategies.items():
            if registry.get(strategy_name):
                print(f"✓ {strategy_name}: Registered")
            else:
                print(f"✗ {strategy_name}: NOT FOUND")
                all_registered = False
        
        if all_registered:
            print("\n" + "="*80)
            print("SUCCESS: All Agent 5 strategies registered!")
            print("="*80 + "\n")
            
            print("Next Steps:")
            print("1. Register Agent 5 with these strategies")
            print("2. Run individual strategy backtests")
            print("3. Run Agent 5 competition backtest")
            print("4. Validate with walk-forward analysis\n")
            
            return True
        else:
            print("\n✗ ERROR: Some strategies failed to register\n")
            return False
        
    except Exception as e:
        logger.error("registration_failed", error=str(e), exc_info=True)
        print(f"\n✗ ERROR: {e}\n")
        return False


if __name__ == "__main__":
    success = register_agent_05_strategies()
    sys.exit(0 if success else 1)
