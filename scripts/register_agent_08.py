"""
Register Agent 08 (Time Decay) strategy and agent.

Run this script to register the time decay strategy before running backtests.
"""

from polytrader.signals.polymarket.strategies.strategy_registry import get_default_registry
from polytrader.signals.polymarket.strategies.time_decay_strategy import (
    TimeDecayStrategy,
)
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def register_agent_08():
    """Register Agent 08 Time Decay strategy and agent."""
    
    # Get registries
    strategy_registry = get_default_registry()
    agent_registry = AgentStrategyRegistry()
    
    # Create and register strategy
    strategy = TimeDecayStrategy(
        name="time_decay_strategy",
        version="1.0.0",
        min_signal_strength=0.6,
        min_time_to_close_hours=1.0,
    )
    
    strategy_registry.register(strategy)
    logger.info(
        "strategy_registered",
        strategy_name=strategy.name,
        version=strategy.version,
    )
    
    # Register agent
    agent_registry.register_agent(
        agent_name="time_decay",
        description="Optimizes entry/exit timing based on convergence patterns and time decay",
        strategies=[strategy.name],
        metadata={
            "focus": "Time-based entry/exit optimization",
            "approach": "Identifies optimal timing windows based on category-specific convergence patterns",
            "risk_profile": "Medium - balances timing and opportunity cost",
        },
    )
    
    logger.info(
        "agent_registered",
        agent_name="time_decay",
        strategies=[strategy.name],
    )
    
    print("✅ Agent 08 (Time Decay) registered successfully!")
    print(f"   Strategy: {strategy.name}")
    print(f"   Version: {strategy.version}")
    print(f"   Min Signal Strength: {strategy.min_signal_strength}")
    print(f"   Min Time to Close: {strategy.min_time_to_close_hours} hours")


if __name__ == "__main__":
    register_agent_08()
