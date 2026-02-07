"""
Registry for autonomous agents.

Manages lifecycle, capital allocation, and coordination of multiple autonomous agents.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.agents.autonomous_agent import (
    AutonomousAgent,
    AgentConfig,
    AgentLifecycleStage,
)
from polytrader.agents.circuit_breaker import AgentCircuitBreaker, CircuitBreakerConfig
from polytrader.agents.governance import AgentGovernance, GovernanceConfig
from polytrader.agents.state_manager import AgentStateManager, get_state_manager
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

logger = get_logger(__name__)


@dataclass
class RegistryConfig:
    """Configuration for agent registry."""

    total_capital: Decimal = Decimal("100000")
    max_agents: int = 20
    auto_governance: bool = True  # Automatically evaluate promotion/retirement


class AutonomousAgentRegistry:
    """Registry for autonomous agents."""

    def __init__(
        self,
        config: Optional[RegistryConfig] = None,
        governance: Optional[AgentGovernance] = None,
        circuit_breaker: Optional[AgentCircuitBreaker] = None,
        state_manager: Optional[AgentStateManager] = None,
        strategy_registry: Optional[StrategyRegistry] = None,
    ):
        """Initialize agent registry.

        Args:
            config: Registry configuration.
            governance: Governance system (creates new if None).
            circuit_breaker: Circuit breaker (creates new if None).
            state_manager: State manager (uses global if None).
            strategy_registry: Strategy registry (creates new if None).
        """
        self.config = config or RegistryConfig()
        self.state_manager = state_manager or get_state_manager()
        self.strategy_registry = strategy_registry or StrategyRegistry()

        self.governance = governance or AgentGovernance(
            total_capital=self.config.total_capital
        )
        self.circuit_breaker = circuit_breaker or AgentCircuitBreaker()

        # Agent storage
        self._agents: dict[str, AutonomousAgent] = {}

        # Load open circuit breakers from database
        self.circuit_breaker.load_open_breakers()

        logger.info(
            "registry_initialized",
            total_capital=float(self.config.total_capital),
            max_agents=self.config.max_agents,
        )

    def register_agent(
        self,
        name: str,
        version: str,
        strategy_names: list[str],
        initial_capital: Decimal,
        lifecycle_stage: AgentLifecycleStage = AgentLifecycleStage.TRAINING,
        config: Optional[AgentConfig] = None,
    ) -> AutonomousAgent:
        """Register a new autonomous agent.

        Args:
            name: Agent name (unique).
            version: Agent version.
            strategy_names: Names of strategies to use.
            initial_capital: Initial capital allocation.
            lifecycle_stage: Starting lifecycle stage.
            config: Agent configuration.

        Returns:
            Registered AutonomousAgent.

        Raises:
            ValueError: If agent already exists or max agents reached.
        """
        if name in self._agents:
            raise ValueError(f"Agent already registered: {name}")

        if len(self._agents) >= self.config.max_agents:
            raise ValueError(f"Max agents reached: {self.config.max_agents}")

        # Create strategy instances
        strategies = []
        for strategy_name in strategy_names:
            strategy = self.strategy_registry.create_instance(strategy_name)
            if strategy:
                strategies.append(strategy)
            else:
                logger.warning(
                    "strategy_not_found",
                    agent=name,
                    strategy=strategy_name,
                )

        if not strategies:
            raise ValueError(f"No valid strategies found for agent: {name}")

        # Create agent
        agent = AutonomousAgent(
            name=name,
            version=version,
            strategies=strategies,
            initial_capital=initial_capital,
            lifecycle_stage=lifecycle_stage,
            config=config,
            state_manager=self.state_manager,
        )

        # Save initial state
        agent.save_state()

        # Add to registry
        self._agents[name] = agent

        logger.info(
            "agent_registered",
            agent=name,
            version=version,
            stage=lifecycle_stage.value,
            num_strategies=len(strategies),
            capital=float(initial_capital),
        )

        return agent

    def load_agent(
        self,
        agent_name: str,
        strategy_names: list[str],
        config: Optional[AgentConfig] = None,
    ) -> Optional[AutonomousAgent]:
        """Load agent from saved state.

        Args:
            agent_name: Name of agent to load.
            strategy_names: Names of strategies (must match saved state).
            config: Agent configuration.

        Returns:
            AutonomousAgent if found, None otherwise.
        """
        if agent_name in self._agents:
            logger.debug(
                "agent_already_loaded",
                agent=agent_name,
            )
            return self._agents[agent_name]

        # Create strategy instances
        strategies = []
        for strategy_name in strategy_names:
            strategy = self.strategy_registry.create_instance(strategy_name)
            if strategy:
                strategies.append(strategy)

        if not strategies:
            logger.error(
                "no_strategies_for_agent",
                agent=agent_name,
            )
            return None

        # Load from state
        agent = AutonomousAgent.load_from_state(
            agent_name=agent_name,
            strategies=strategies,
            config=config,
            state_manager=self.state_manager,
        )

        if agent:
            self._agents[agent_name] = agent

        return agent

    def get_agent(self, name: str) -> Optional[AutonomousAgent]:
        """Get agent by name.

        Args:
            name: Agent name.

        Returns:
            AutonomousAgent if found, None otherwise.
        """
        return self._agents.get(name)

    def get_all_agents(self) -> list[AutonomousAgent]:
        """Get all registered agents.

        Returns:
            List of all agents.
        """
        return list(self._agents.values())

    def get_active_agents(self) -> list[AutonomousAgent]:
        """Get all active agents (not retired).

        Returns:
            List of active agents.
        """
        return [
            agent
            for agent in self._agents.values()
            if agent.lifecycle_stage != AgentLifecycleStage.RETIRED
        ]

    def get_live_agents(self) -> list[AutonomousAgent]:
        """Get all live trading agents.

        Returns:
            List of live agents.
        """
        return [
            agent
            for agent in self._agents.values()
            if agent.lifecycle_stage == AgentLifecycleStage.LIVE
        ]

    def check_all_agents(self) -> dict[str, any]:
        """Check all agents for governance and circuit breaker conditions.

        Returns:
            Dictionary with check results.
        """
        results = {
            "total_agents": len(self._agents),
            "active_agents": 0,
            "promotions": [],
            "retirements": [],
            "circuit_breakers": [],
            "warnings": [],
        }

        for agent in self._agents.values():
            if agent.lifecycle_stage == AgentLifecycleStage.RETIRED:
                continue

            results["active_agents"] += 1

            # Check circuit breaker
            breaker_event = self.circuit_breaker.check_agent(agent)
            if breaker_event:
                results["circuit_breakers"].append({
                    "agent": agent.name,
                    "trigger": breaker_event.trigger_type.value,
                    "value": float(breaker_event.trigger_value),
                })
                continue  # Skip other checks if circuit breaker triggered

            if not self.config.auto_governance:
                continue

            # Check promotion eligibility
            promotion_decision = self.governance.evaluate_promotion(agent)
            if promotion_decision.approved:
                executed = self.governance.execute_decision(agent, promotion_decision)
                if executed:
                    results["promotions"].append({
                        "agent": agent.name,
                        "from": promotion_decision.from_stage.value if promotion_decision.from_stage else None,
                        "to": promotion_decision.to_stage.value,
                        "reason": promotion_decision.reason,
                    })

            # Check retirement conditions
            retirement_decision = self.governance.evaluate_retirement(agent)
            if retirement_decision.approved:
                executed = self.governance.execute_decision(agent, retirement_decision)
                if executed:
                    results["retirements"].append({
                        "agent": agent.name,
                        "reason": retirement_decision.reason,
                    })

        logger.info(
            "agent_check_complete",
            total=results["total_agents"],
            active=results["active_agents"],
            promotions=len(results["promotions"]),
            retirements=len(results["retirements"]),
            circuit_breakers=len(results["circuit_breakers"]),
        )

        return results

    def promote_agent(self, agent_name: str) -> bool:
        """Manually promote an agent.

        Args:
            agent_name: Name of agent to promote.

        Returns:
            True if promoted, False otherwise.
        """
        agent = self.get_agent(agent_name)
        if not agent:
            logger.error(
                "agent_not_found",
                agent=agent_name,
            )
            return False

        decision = self.governance.evaluate_promotion(agent)
        if not decision.approved:
            logger.warning(
                "promotion_not_approved",
                agent=agent_name,
                reason=decision.reason,
            )
            return False

        return self.governance.execute_decision(agent, decision)

    def retire_agent(self, agent_name: str, reason: str = "manual") -> bool:
        """Manually retire an agent.

        Args:
            agent_name: Name of agent to retire.
            reason: Reason for retirement.

        Returns:
            True if retired, False otherwise.
        """
        agent = self.get_agent(agent_name)
        if not agent:
            logger.error(
                "agent_not_found",
                agent=agent_name,
            )
            return False

        from polytrader.agents.governance import GovernanceDecision, GovernanceAction

        decision = GovernanceDecision(
            action=GovernanceAction.RETIRE,
            from_stage=agent.lifecycle_stage,
            to_stage=AgentLifecycleStage.RETIRED,
            reason=reason,
            triggered_by="manual",
            capital_allocation=Decimal("0"),
            approved=True,
        )

        return self.governance.execute_decision(agent, decision)

    def get_capital_allocation(self) -> dict[str, Decimal]:
        """Get capital allocation across all agents.

        Returns:
            Dictionary of agent_name -> allocated_capital.
        """
        return {
            agent.name: agent.allocated_capital
            for agent in self._agents.values()
        }

    def get_total_allocated(self) -> Decimal:
        """Get total capital currently allocated.

        Returns:
            Total allocated capital.
        """
        return sum(
            agent.allocated_capital
            for agent in self._agents.values()
            if agent.lifecycle_stage != AgentLifecycleStage.RETIRED
        )

    def get_available_capital(self) -> Decimal:
        """Get available capital for new agents.

        Returns:
            Available capital.
        """
        return self.config.total_capital - self.get_total_allocated()


# Global registry singleton
_autonomous_agent_registry: Optional[AutonomousAgentRegistry] = None


def get_autonomous_agent_registry(
    total_capital: Optional[Decimal] = None,
) -> AutonomousAgentRegistry:
    """Get global autonomous agent registry singleton.

    Args:
        total_capital: Total capital (only used on first call).

    Returns:
        AutonomousAgentRegistry instance.
    """
    global _autonomous_agent_registry
    if _autonomous_agent_registry is None:
        config = RegistryConfig()
        if total_capital:
            config.total_capital = total_capital
        _autonomous_agent_registry = AutonomousAgentRegistry(config=config)
    return _autonomous_agent_registry
