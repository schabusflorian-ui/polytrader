"""
Agent strategy registry.

Manages agent-to-strategy mappings and agent metadata.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

logger = get_logger(__name__)


@dataclass
class AgentMetadata:
    """Metadata about an agent."""

    agent_name: str
    """Agent name."""
    
    description: str
    """Agent description."""
    
    specialization: str
    """Agent specialization (e.g., 'value-based', 'sentiment')."""
    
    strategy_names: list[str] = field(default_factory=list)
    """List of strategy names this agent implements."""
    
    substrategies: list[str] = field(default_factory=list)
    """List of substrategy names."""
    
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """When agent was created."""
    
    version: str = "1.0.0"
    """Agent version."""


class AgentStrategyRegistry:
    """Registry for agent-to-strategy mappings."""

    def __init__(self, strategy_registry: Optional[StrategyRegistry] = None):
        """Initialize agent registry.
        
        Args:
            strategy_registry: Strategy registry to use (creates new if None).
        """
        self.strategy_registry = strategy_registry or StrategyRegistry()
        self._agents: dict[str, AgentMetadata] = {}
        self._agent_strategies: dict[str, list[BaseStrategy]] = {}

    def register_agent(
        self,
        agent_name: str,
        strategy_names: list[str],
        description: str,
        specialization: str,
        substrategies: Optional[list[str]] = None,
    ) -> None:
        """Register an agent with its strategies.
        
        Args:
            agent_name: Agent name.
            strategy_names: List of strategy names this agent implements.
            description: Agent description.
            specialization: Agent specialization.
            substrategies: Optional list of substrategy names.
        """
        # Validate strategies exist
        for strategy_name in strategy_names:
            if not self.strategy_registry.get(strategy_name):
                raise ValueError(f"Strategy not found: {strategy_name}")
        
        metadata = AgentMetadata(
            agent_name=agent_name,
            description=description,
            specialization=specialization,
            strategy_names=strategy_names,
            substrategies=substrategies or [],
        )
        
        self._agents[agent_name] = metadata
        
        # Create strategy instances
        strategies = []
        for strategy_name in strategy_names:
            try:
                strategy = self.strategy_registry.create_instance(strategy_name)
                strategies.append(strategy)
            except Exception as e:
                logger.warning(
                    "failed_to_create_strategy_instance",
                    agent=agent_name,
                    strategy=strategy_name,
                    error=str(e),
                )
        
        self._agent_strategies[agent_name] = strategies
        
        logger.info(
            "agent_registered",
            agent=agent_name,
            num_strategies=len(strategies),
            specialization=specialization,
        )

    def get_agent_strategies(self, agent_name: str) -> list[BaseStrategy]:
        """Get strategy instances for an agent.
        
        Args:
            agent_name: Agent name.
        
        Returns:
            List of strategy instances.
        
        Raises:
            ValueError: If agent not found.
        """
        if agent_name not in self._agent_strategies:
            raise ValueError(f"Agent not found: {agent_name}")
        
        return self._agent_strategies[agent_name]

    def get_agent_metadata(self, agent_name: str) -> Optional[AgentMetadata]:
        """Get metadata for an agent.
        
        Args:
            agent_name: Agent name.
        
        Returns:
            AgentMetadata or None if not found.
        """
        return self._agents.get(agent_name)

    def list_all_agents(self) -> list[str]:
        """List all registered agent names.
        
        Returns:
            List of agent names.
        """
        return list(self._agents.keys())

    def get_all_agents_metadata(self) -> dict[str, AgentMetadata]:
        """Get metadata for all agents.
        
        Returns:
            Dictionary mapping agent names to metadata.
        """
        return self._agents.copy()

    def agent_exists(self, agent_name: str) -> bool:
        """Check if agent is registered.
        
        Args:
            agent_name: Agent name.
        
        Returns:
            True if agent exists, False otherwise.
        """
        return agent_name in self._agents
