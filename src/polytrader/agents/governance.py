"""
Agent governance system.

Handles agent promotion, demotion, and retirement based on performance rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from sqlalchemy import text

from polytrader.agents.autonomous_agent import AutonomousAgent, AgentLifecycleStage
from polytrader.core.logging import get_logger
from polytrader.data.storage.database import get_engine

logger = get_logger(__name__)


class GovernanceAction(str, Enum):
    """Governance action types."""

    REGISTER = "register"
    PROMOTE = "promote"
    DEMOTE = "demote"
    RETIRE = "retire"
    ROLLBACK = "rollback"
    UPDATE = "update"


@dataclass
class GovernanceDecision:
    """Decision from governance system."""

    action: GovernanceAction
    from_stage: Optional[AgentLifecycleStage]
    to_stage: AgentLifecycleStage
    reason: str
    triggered_by: str
    capital_allocation: Decimal
    approved: bool = True


@dataclass
class GovernanceConfig:
    """Configuration for agent governance."""

    # Promotion requirements
    # PAPER -> CANARY
    min_days_paper: int = 7
    min_trades_paper: int = 30
    min_sharpe_paper: Decimal = Decimal("0.8")
    max_divergence_paper: Decimal = Decimal("30.0")  # Live vs backtest

    # CANARY -> LIVE
    min_hours_canary: int = 24
    max_drawdown_canary: Decimal = Decimal("10.0")
    min_sharpe_canary: Decimal = Decimal("0.7")

    # Retirement triggers
    max_drawdown_retire: Decimal = Decimal("20.0")
    min_sharpe_retire: Decimal = Decimal("0.3")  # For live agents
    max_consecutive_losses_retire: int = 10

    # Capital allocation by stage
    capital_training: Decimal = Decimal("0")  # No capital
    capital_paper: Decimal = Decimal("10000")  # Paper money
    capital_canary_pct: Decimal = Decimal("10.0")  # % of total capital
    capital_live_pct: Decimal = Decimal("30.0")  # % of total capital (for top performers)


class AgentGovernance:
    """Agent governance system."""

    def __init__(
        self,
        config: Optional[GovernanceConfig] = None,
        total_capital: Optional[Decimal] = None,
    ):
        """Initialize governance system.

        Args:
            config: Governance configuration.
            total_capital: Total capital available for allocation.
        """
        self.config = config or GovernanceConfig()
        self.total_capital = total_capital or Decimal("100000")
        self.engine = get_engine()

    def evaluate_promotion(self, agent: AutonomousAgent) -> GovernanceDecision:
        """Evaluate if agent should be promoted.

        Args:
            agent: Agent to evaluate.

        Returns:
            GovernanceDecision.
        """
        current_stage = agent.lifecycle_stage

        if current_stage == AgentLifecycleStage.TRAINING:
            # TRAINING -> PAPER (always allowed)
            return GovernanceDecision(
                action=GovernanceAction.PROMOTE,
                from_stage=current_stage,
                to_stage=AgentLifecycleStage.PAPER,
                reason="Training complete, starting paper trading",
                triggered_by="governance",
                capital_allocation=self.config.capital_paper,
                approved=True,
            )

        elif current_stage == AgentLifecycleStage.PAPER:
            # PAPER -> CANARY
            is_eligible, reason = agent.check_promotion_eligibility()
            if not is_eligible:
                return GovernanceDecision(
                    action=GovernanceAction.PROMOTE,
                    from_stage=current_stage,
                    to_stage=AgentLifecycleStage.CANARY,
                    reason=reason,
                    triggered_by="governance",
                    capital_allocation=agent.allocated_capital,
                    approved=False,
                )

            # Additional checks
            if agent.metrics.days_in_stage < self.config.min_days_paper:
                return GovernanceDecision(
                    action=GovernanceAction.PROMOTE,
                    from_stage=current_stage,
                    to_stage=AgentLifecycleStage.CANARY,
                    reason=f"Need {self.config.min_days_paper} days in paper trading",
                    triggered_by="governance",
                    capital_allocation=agent.allocated_capital,
                    approved=False,
                )

            # Calculate canary capital (10% of total)
            canary_capital = self.total_capital * (self.config.capital_canary_pct / Decimal("100"))

            return GovernanceDecision(
                action=GovernanceAction.PROMOTE,
                from_stage=current_stage,
                to_stage=AgentLifecycleStage.CANARY,
                reason="Paper trading successful, promoting to canary",
                triggered_by="governance",
                capital_allocation=canary_capital,
                approved=True,
            )

        elif current_stage == AgentLifecycleStage.CANARY:
            # CANARY -> LIVE
            is_eligible, reason = agent.check_promotion_eligibility()
            if not is_eligible:
                return GovernanceDecision(
                    action=GovernanceAction.PROMOTE,
                    from_stage=current_stage,
                    to_stage=AgentLifecycleStage.LIVE,
                    reason=reason,
                    triggered_by="governance",
                    capital_allocation=agent.allocated_capital,
                    approved=False,
                )

            # Calculate live capital based on tournament rank
            live_capital = self._calculate_live_capital(agent)

            return GovernanceDecision(
                action=GovernanceAction.PROMOTE,
                from_stage=current_stage,
                to_stage=AgentLifecycleStage.LIVE,
                reason="Canary deployment successful, promoting to live",
                triggered_by="governance",
                capital_allocation=live_capital,
                approved=True,
            )

        else:
            return GovernanceDecision(
                action=GovernanceAction.PROMOTE,
                from_stage=current_stage,
                to_stage=current_stage,
                reason=f"Cannot promote from {current_stage.value}",
                triggered_by="governance",
                capital_allocation=agent.allocated_capital,
                approved=False,
            )

    def evaluate_retirement(self, agent: AutonomousAgent) -> GovernanceDecision:
        """Evaluate if agent should be retired.

        Args:
            agent: Agent to evaluate.

        Returns:
            GovernanceDecision.
        """
        should_retire, reason = agent.check_retirement_conditions()

        if should_retire:
            return GovernanceDecision(
                action=GovernanceAction.RETIRE,
                from_stage=agent.lifecycle_stage,
                to_stage=AgentLifecycleStage.RETIRED,
                reason=reason,
                triggered_by="governance",
                capital_allocation=Decimal("0"),
                approved=True,
            )

        return GovernanceDecision(
            action=GovernanceAction.RETIRE,
            from_stage=agent.lifecycle_stage,
            to_stage=agent.lifecycle_stage,
            reason="No retirement conditions met",
            triggered_by="governance",
            capital_allocation=agent.allocated_capital,
            approved=False,
        )

    def execute_decision(self, agent: AutonomousAgent, decision: GovernanceDecision) -> bool:
        """Execute governance decision.

        Args:
            agent: Agent to update.
            decision: Decision to execute.

        Returns:
            True if executed successfully, False otherwise.
        """
        if not decision.approved:
            logger.debug(
                "governance_decision_not_approved",
                agent=agent.name,
                action=decision.action.value,
                reason=decision.reason,
            )
            return False

        # Update agent state
        old_stage = agent.lifecycle_stage
        old_capital = agent.allocated_capital

        if decision.action == GovernanceAction.PROMOTE:
            agent.lifecycle_stage = decision.to_stage
            agent.allocated_capital = decision.capital_allocation
            agent.stage_entry_time = datetime.now(timezone.utc)

            if decision.to_stage == AgentLifecycleStage.PAPER:
                agent.metrics.promotion_date = datetime.now(timezone.utc)

        elif decision.action == GovernanceAction.RETIRE:
            agent.lifecycle_stage = AgentLifecycleStage.RETIRED
            agent.allocated_capital = Decimal("0")
            agent.metrics.retirement_date = datetime.now(timezone.utc)
            agent.metrics.retirement_reason = decision.reason

        # Save state
        agent.save_state()

        # Record history
        self._record_history(agent, decision, old_stage, old_capital)

        logger.info(
            "governance_decision_executed",
            agent=agent.name,
            action=decision.action.value,
            from_stage=old_stage.value if old_stage else None,
            to_stage=decision.to_stage.value,
            reason=decision.reason,
        )

        return True

    def _calculate_live_capital(self, agent: AutonomousAgent) -> Decimal:
        """Calculate capital allocation for live deployment.

        Args:
            agent: Agent being promoted.

        Returns:
            Allocated capital.
        """
        # Use tournament rank if available
        if agent.tournament_rank:
            if agent.tournament_rank <= 3:
                # Top 3: 10% each
                return self.total_capital * Decimal("0.10")
            elif agent.tournament_rank <= 6:
                # Rank 4-6: 6.7% each
                return self.total_capital * Decimal("0.067")
            elif agent.tournament_rank <= 9:
                # Rank 7-9: 3.3% each
                return self.total_capital * Decimal("0.033")
            else:
                # Bottom: Stay in paper
                return self.config.capital_paper
        else:
            # Default: 5%
            return self.total_capital * Decimal("0.05")

    def _record_history(
        self,
        agent: AutonomousAgent,
        decision: GovernanceDecision,
        old_stage: AgentLifecycleStage,
        old_capital: Decimal,
    ) -> None:
        """Record governance action in deployment history.

        Args:
            agent: Agent that was acted upon.
            decision: Decision that was executed.
            old_stage: Stage before action.
            old_capital: Capital before action.
        """
        with self.engine.connect() as conn:
            conn.execute(
                text("""
                    INSERT INTO agent_deployment_history (
                        agent_name, deployment_time, action, from_stage, to_stage,
                        action_reason, triggered_by, agent_version,
                        sharpe_at_deployment, tournament_rank,
                        capital_before, capital_after, passed_safety_gates
                    ) VALUES (
                        :agent_name, NOW(), :action, :from_stage, :to_stage,
                        :action_reason, :triggered_by, :agent_version,
                        :sharpe_at_deployment, :tournament_rank,
                        :capital_before, :capital_after, :passed_safety_gates
                    )
                """),
                {
                    "agent_name": agent.name,
                    "action": decision.action.value,
                    "from_stage": old_stage.value if old_stage else None,
                    "to_stage": decision.to_stage.value,
                    "action_reason": decision.reason,
                    "triggered_by": decision.triggered_by,
                    "agent_version": agent.version,
                    "sharpe_at_deployment": agent.metrics.sharpe_ratio_7d,
                    "tournament_rank": agent.tournament_rank,
                    "capital_before": old_capital,
                    "capital_after": decision.capital_allocation,
                    "passed_safety_gates": decision.approved,
                },
            )
            conn.commit()
