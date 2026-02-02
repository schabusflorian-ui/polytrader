"""
Register Agent 08 (Time Decay) strategy and agent.

Run this script to register the time decay strategy before running backtests.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add project root to path for imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.time_decay_strategy import TimeDecayStrategy

logger = get_logger(__name__)


def register_agent_08() -> None:
    """Register Agent 08 Time Decay strategy and agent."""
    # Step 1: Register strategy class (not instance)
    strategy_registry = StrategyRegistry()
    strategy_registry.register(
        strategy_class=TimeDecayStrategy,
        default_config={
            "min_signal_strength": 0.6,
            "min_time_to_close_hours": 1.0,
            "early_entry_days": 7.0,
            "exit_before_hours": 1.0,
            "time_decay_threshold": 0.6,
            "use_config_thresholds": True,
        },
        description="Agent 08: Time decay and convergence modeling - optimizes entry/exit timing",
        tags=["time-decay", "agent-08"],
        min_time_to_close_hours=0.5,
        max_time_to_close_hours=168.0,  # 7 days
        categories_preferred=["sports", "crypto", "entertainment"],
    )
    logger.info(
        "strategy_registered",
        strategy_name="time_decay_strategy",
        version="1.1.0",
    )

    # Step 2: Register agent with same registry
    agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
    agent_registry.register_agent(
        agent_name="agent_08",
        strategy_names=["time_decay_strategy"],
        description="Time decay and convergence modeling. Optimizes entry/exit timing based on category-specific convergence patterns.",
        specialization="time-decay",
        substrategies=["Time Decay Strategy"],
    )
    logger.info(
        "agent_registered",
        agent_name="agent_08",
        strategy_names=["time_decay_strategy"],
    )

    print("Agent 08 (Time Decay) registered successfully!")
    print("  Strategy: time_decay_strategy")
    print("  Agent: agent_08")


if __name__ == "__main__":
    try:
        register_agent_08()
    except Exception as e:
        logger.exception("agent_08_registration_failed", error=str(e))
        sys.exit(1)
