"""
Register Agent 07 (Market Efficiency) strategy and agent.

Run this script to register the market efficiency strategy before running backtests.
"""

from polytrader.signals.polymarket.strategies.strategy_registry import get_default_registry
from polytrader.signals.polymarket.strategies.market_efficiency_strategy import (
    MarketEfficiencyStrategy,
)
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def register_agent_07():
    """Register Agent 07 Market Efficiency strategy and agent."""
    
    # Get registries
    strategy_registry = get_default_registry()
    agent_registry = AgentStrategyRegistry()
    
    # Create and register strategy
    strategy = MarketEfficiencyStrategy(
        name="market_efficiency_strategy",
        version="1.0.0",
        efficiency_threshold=0.6,
        min_priority=0.4,
    )
    
    strategy_registry.register(strategy)
    logger.info(
        "strategy_registered",
        strategy_name=strategy.name,
        version=strategy.version,
    )
    
    # Register agent
    agent_registry.register_agent(
        agent_name="market_efficiency",
        description="Targets inefficient markets while avoiding bot-dominated markets",
        strategies=[strategy.name],
        metadata={
            "focus": "Market efficiency analysis and selective trading",
            "approach": "Identifies and trades only in inefficient markets",
            "risk_profile": "Medium - avoids high-competition environments",
        },
    )
    
    logger.info(
        "agent_registered",
        agent_name="market_efficiency",
        strategies=[strategy.name],
    )
    
    print("✅ Agent 07 (Market Efficiency) registered successfully!")
    print(f"   Strategy: {strategy.name}")
    print(f"   Version: {strategy.version}")
    print(f"   Efficiency Threshold: {strategy.efficiency_threshold}")
    print(f"   Min Priority: {strategy.min_priority}")


if __name__ == "__main__":
    register_agent_07()
