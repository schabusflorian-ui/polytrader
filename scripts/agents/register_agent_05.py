#!/usr/bin/env python3
"""
Register Agent 5 (Timing Master) with its strategies.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.time_decay_strategy import TimeDecayStrategy
from polytrader.signals.polymarket.strategies.temporal_pattern_strategy import TemporalPatternStrategy
from polytrader.signals.polymarket.strategies.optimal_timing_strategy import OptimalTimingStrategy

setup_logging()
logger = get_logger(__name__)


def register_agent_05():
    """Register Agent 5 with its timing strategies."""
    try:
        print("\n" + "="*80)
        print("AGENT 5 - TIMING MASTER: REGISTRATION")
        print("="*80 + "\n")
        
        # First register strategies
        print("Step 1: Registering strategies...")
        strategy_registry = StrategyRegistry()
        
        # Register TimeDecayStrategy
        strategy_registry.register(
            TimeDecayStrategy,
            default_config={
                "min_signal_strength": 0.6,
                "min_time_to_close_hours": 1.0,
                "early_entry_days": 7.0,
                "exit_before_hours": 1.0,
                "time_decay_threshold": 0.6,
            }
        )
        print("   ✓ time_decay_strategy")
        
        # Register TemporalPatternStrategy
        strategy_registry.register(
            TemporalPatternStrategy,
            default_config={
                "min_signal_strength": 0.65,
                "min_pattern_confidence": 0.60,
            }
        )
        print("   ✓ temporal_pattern_strategy")
        
        # Register OptimalTimingStrategy
        strategy_registry.register(
            OptimalTimingStrategy,
            default_config={
                "min_signal_strength": 0.65,
                "min_timing_quality": 0.60,
                "min_expected_return": 0.05,
                "max_hold_days": 5.0,
            }
        )
        print("   ✓ optimal_timing_strategy\n")
        
        # Register agent
        print("Step 2: Registering Agent 5...")
        agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
        
        agent_registry.register_agent(
            agent_name="timing_master",
            strategy_names=[
                "time_decay_strategy",
                "temporal_pattern_strategy",
                "optimal_timing_strategy",
            ],
            description="Event-driven and timing-based strategies",
            specialization="timing-based",
            substrategies=[
                "Event-Driven/Time-Decay",
                "Temporal Pattern Recognition",
                "Time-Based Entry/Exit",
            ],
        )
        print("   ✓ Agent 5 (timing_master) registered\n")
        
        # Verify
        print("Step 3: Verification...")
        agent_strategies = agent_registry.get_agent_strategies("timing_master")
        metadata = agent_registry.get_agent_metadata("timing_master")
        
        print(f"   Agent Name: {metadata.agent_name}")
        print(f"   Specialization: {metadata.specialization}")
        print(f"   Number of Strategies: {len(agent_strategies)}")
        print(f"   Strategies:")
        for strategy in agent_strategies:
            print(f"      - {strategy.name}")
        
        print("\n" + "="*80)
        print("SUCCESS: Agent 5 registered and ready!")
        print("="*80 + "\n")
        
        print("Agent 5 Strategies:")
        print("1. TimeDecayStrategy:")
        print("   - Resolution proximity trading")
        print("   - Exit before settlement")
        print("   - Risk: -8% stop, +20% profit, trailing stop\n")
        
        print("2. TemporalPatternStrategy:")
        print("   - Time-of-day patterns")
        print("   - Day-of-week behaviors")
        print("   - Risk: -8% stop, +20% profit, 2.5-day exit\n")
        
        print("3. OptimalTimingStrategy:")
        print("   - Optimal entry/exit windows")
        print("   - Dynamic hold periods")
        print("   - Risk: -7% stop, +18% profit, variable exit, trailing stop\n")
        
        return True
        
    except Exception as e:
        logger.error("registration_failed", error=str(e), exc_info=True)
        print(f"\n✗ ERROR: {e}\n")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = register_agent_05()
    sys.exit(0 if success else 1)
