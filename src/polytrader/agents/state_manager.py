"""
Agent state management.

Handles persistence and retrieval of agent state, learned parameters, and deployment configuration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from enum import Enum

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.data.storage.database import get_engine

logger = get_logger(__name__)


class LifecycleStage(str, Enum):
    """Agent lifecycle stages."""

    TRAINING = "TRAINING"
    PAPER = "PAPER"
    CANARY = "CANARY"
    LIVE = "LIVE"
    RETIRED = "RETIRED"


@dataclass
class AgentState:
    """Complete state snapshot for an autonomous agent."""

    agent_name: str
    agent_version: str
    lifecycle_stage: LifecycleStage
    deployment_mode: str

    # Active configuration
    active_strategy_names: list[str] = field(default_factory=list)
    allocated_capital: Decimal = Decimal("0")
    initial_capital: Decimal = Decimal("0")

    # Regime awareness
    current_regime: Optional[str] = None
    regime_strategy_map: Optional[dict[str, list[str]]] = None

    # Learned parameters
    learned_parameters: Optional[dict[str, Any]] = None

    # Performance metrics
    live_sharpe_ratio_1d: Optional[Decimal] = None
    live_sharpe_ratio_7d: Optional[Decimal] = None
    live_sharpe_ratio_30d: Optional[Decimal] = None

    # Tournament ranking
    tournament_rank: Optional[int] = None
    tournament_id: Optional[str] = None
    composite_score: Optional[Decimal] = None

    # Risk monitoring
    max_drawdown_pct: Optional[Decimal] = None
    max_drawdown_trigger: Decimal = Decimal("20.0")
    current_drawdown_pct: Decimal = Decimal("0.0")

    # Governance
    promotion_date: Optional[datetime] = None
    retirement_date: Optional[datetime] = None
    retirement_reason: Optional[str] = None

    # Additional state
    state_data: Optional[dict[str, Any]] = None
    last_state_update: Optional[datetime] = None

    # Timestamps
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


@dataclass
class StrategyParameters:
    """Optimized parameters for a strategy."""

    agent_name: str
    strategy_name: str
    parameters: dict[str, Any]

    # Context
    regime: Optional[str] = None

    # Performance
    performance_metrics: Optional[dict[str, Any]] = None
    validation_sharpe: Optional[Decimal] = None
    parameter_stability_score: Optional[Decimal] = None

    # Provenance
    source: str = "nested_cv"  # 'nested_cv', 'walk_forward', 'online_learning', 'manual'
    optimization_run_id: Optional[str] = None

    # Version
    version: int = 1
    is_active: bool = True

    # Timestamps
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class AgentStateManager:
    """Manages agent state persistence and retrieval."""

    def __init__(self):
        """Initialize state manager."""
        self.engine = get_engine()

    def save_agent_state(self, state: AgentState) -> None:
        """Save agent state to database.

        Args:
            state: Agent state to persist.
        """
        import json

        # JSON serialize JSONB fields for PostgreSQL
        regime_strategy_map_json = json.dumps(state.regime_strategy_map) if state.regime_strategy_map else None
        learned_parameters_json = json.dumps(state.learned_parameters) if state.learned_parameters else None
        state_data_json = json.dumps(state.state_data) if state.state_data else None

        with self.engine.connect() as conn:
            # Upsert agent deployment state
            conn.execute(
                text("""
                    INSERT INTO agent_deployment_state (
                        agent_name, agent_version, deployment_mode, lifecycle_stage,
                        active_strategy_names, current_regime, regime_strategy_map,
                        learned_parameters, allocated_capital, initial_capital,
                        live_sharpe_ratio_1d, live_sharpe_ratio_7d, live_sharpe_ratio_30d,
                        tournament_rank, tournament_id, composite_score,
                        max_drawdown_pct, max_drawdown_trigger, current_drawdown_pct,
                        promotion_date, retirement_date, retirement_reason,
                        state_data, last_state_update, created_at, updated_at
                    ) VALUES (
                        :agent_name, :agent_version, :deployment_mode, :lifecycle_stage,
                        :active_strategy_names, :current_regime, CAST(:regime_strategy_map AS jsonb),
                        CAST(:learned_parameters AS jsonb), :allocated_capital, :initial_capital,
                        :live_sharpe_ratio_1d, :live_sharpe_ratio_7d, :live_sharpe_ratio_30d,
                        :tournament_rank, :tournament_id, :composite_score,
                        :max_drawdown_pct, :max_drawdown_trigger, :current_drawdown_pct,
                        :promotion_date, :retirement_date, :retirement_reason,
                        CAST(:state_data AS jsonb), :last_state_update, NOW(), NOW()
                    )
                    ON CONFLICT (agent_name) DO UPDATE SET
                        agent_version = EXCLUDED.agent_version,
                        deployment_mode = EXCLUDED.deployment_mode,
                        lifecycle_stage = EXCLUDED.lifecycle_stage,
                        active_strategy_names = EXCLUDED.active_strategy_names,
                        current_regime = EXCLUDED.current_regime,
                        regime_strategy_map = EXCLUDED.regime_strategy_map,
                        learned_parameters = EXCLUDED.learned_parameters,
                        allocated_capital = EXCLUDED.allocated_capital,
                        initial_capital = EXCLUDED.initial_capital,
                        live_sharpe_ratio_1d = EXCLUDED.live_sharpe_ratio_1d,
                        live_sharpe_ratio_7d = EXCLUDED.live_sharpe_ratio_7d,
                        live_sharpe_ratio_30d = EXCLUDED.live_sharpe_ratio_30d,
                        tournament_rank = EXCLUDED.tournament_rank,
                        tournament_id = EXCLUDED.tournament_id,
                        composite_score = EXCLUDED.composite_score,
                        max_drawdown_pct = EXCLUDED.max_drawdown_pct,
                        max_drawdown_trigger = EXCLUDED.max_drawdown_trigger,
                        current_drawdown_pct = EXCLUDED.current_drawdown_pct,
                        promotion_date = EXCLUDED.promotion_date,
                        retirement_date = EXCLUDED.retirement_date,
                        retirement_reason = EXCLUDED.retirement_reason,
                        state_data = EXCLUDED.state_data,
                        last_state_update = EXCLUDED.last_state_update,
                        updated_at = NOW()
                """),
                {
                    "agent_name": state.agent_name,
                    "agent_version": state.agent_version,
                    "deployment_mode": state.deployment_mode,
                    "lifecycle_stage": state.lifecycle_stage.value if isinstance(state.lifecycle_stage, LifecycleStage) else state.lifecycle_stage,
                    "active_strategy_names": state.active_strategy_names,
                    "current_regime": state.current_regime,
                    "regime_strategy_map": regime_strategy_map_json,
                    "learned_parameters": learned_parameters_json,
                    "allocated_capital": state.allocated_capital,
                    "initial_capital": state.initial_capital,
                    "live_sharpe_ratio_1d": state.live_sharpe_ratio_1d,
                    "live_sharpe_ratio_7d": state.live_sharpe_ratio_7d,
                    "live_sharpe_ratio_30d": state.live_sharpe_ratio_30d,
                    "tournament_rank": state.tournament_rank,
                    "tournament_id": state.tournament_id,
                    "composite_score": state.composite_score,
                    "max_drawdown_pct": state.max_drawdown_pct,
                    "max_drawdown_trigger": state.max_drawdown_trigger,
                    "current_drawdown_pct": state.current_drawdown_pct,
                    "promotion_date": state.promotion_date,
                    "retirement_date": state.retirement_date,
                    "retirement_reason": state.retirement_reason,
                    "state_data": state_data_json,
                    "last_state_update": state.last_state_update or datetime.now(timezone.utc),
                },
            )
            conn.commit()

        logger.info(
            "agent_state_saved",
            agent=state.agent_name,
            stage=state.lifecycle_stage.value if isinstance(state.lifecycle_stage, LifecycleStage) else state.lifecycle_stage,
        )

    def load_agent_state(self, agent_name: str) -> Optional[AgentState]:
        """Load agent state from database.

        Args:
            agent_name: Name of agent to load.

        Returns:
            AgentState if found, None otherwise.
        """
        with self.engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT * FROM agent_deployment_state
                    WHERE agent_name = :agent_name
                """),
                {"agent_name": agent_name},
            )

            row = result.fetchone()
            if not row:
                return None

            # Convert row to dict
            row_dict = dict(row._mapping)

            return AgentState(
                agent_name=row_dict["agent_name"],
                agent_version=row_dict["agent_version"],
                lifecycle_stage=LifecycleStage(row_dict["lifecycle_stage"]),
                deployment_mode=row_dict["deployment_mode"],
                active_strategy_names=row_dict["active_strategy_names"] or [],
                allocated_capital=row_dict["allocated_capital"],
                initial_capital=row_dict["initial_capital"],
                current_regime=row_dict["current_regime"],
                regime_strategy_map=row_dict["regime_strategy_map"],
                learned_parameters=row_dict["learned_parameters"],
                live_sharpe_ratio_1d=row_dict["live_sharpe_ratio_1d"],
                live_sharpe_ratio_7d=row_dict["live_sharpe_ratio_7d"],
                live_sharpe_ratio_30d=row_dict["live_sharpe_ratio_30d"],
                tournament_rank=row_dict["tournament_rank"],
                tournament_id=row_dict["tournament_id"],
                composite_score=row_dict["composite_score"],
                max_drawdown_pct=row_dict["max_drawdown_pct"],
                max_drawdown_trigger=row_dict["max_drawdown_trigger"],
                current_drawdown_pct=row_dict["current_drawdown_pct"],
                promotion_date=row_dict["promotion_date"],
                retirement_date=row_dict["retirement_date"],
                retirement_reason=row_dict["retirement_reason"],
                state_data=row_dict["state_data"],
                last_state_update=row_dict["last_state_update"],
                created_at=row_dict["created_at"],
                updated_at=row_dict["updated_at"],
            )

    def save_strategy_parameters(self, params: StrategyParameters) -> None:
        """Save strategy parameters to database.

        Args:
            params: Strategy parameters to persist.
        """
        with self.engine.connect() as conn:
            # Deactivate old parameters for this agent/strategy/regime
            conn.execute(
                text("""
                    UPDATE agent_strategy_parameters
                    SET is_active = FALSE
                    WHERE agent_name = :agent_name
                      AND strategy_name = :strategy_name
                      AND (regime = :regime OR (regime IS NULL AND :regime IS NULL))
                      AND is_active = TRUE
                """),
                {
                    "agent_name": params.agent_name,
                    "strategy_name": params.strategy_name,
                    "regime": params.regime,
                },
            )

            # Insert new parameters
            conn.execute(
                text("""
                    INSERT INTO agent_strategy_parameters (
                        agent_name, strategy_name, regime, parameters,
                        performance_metrics, validation_sharpe, parameter_stability_score,
                        source, optimization_run_id, version, is_active,
                        created_at, updated_at
                    ) VALUES (
                        :agent_name, :strategy_name, :regime, :parameters,
                        :performance_metrics, :validation_sharpe, :parameter_stability_score,
                        :source, :optimization_run_id, :version, :is_active,
                        NOW(), NOW()
                    )
                """),
                {
                    "agent_name": params.agent_name,
                    "strategy_name": params.strategy_name,
                    "regime": params.regime,
                    "parameters": params.parameters,
                    "performance_metrics": params.performance_metrics,
                    "validation_sharpe": params.validation_sharpe,
                    "parameter_stability_score": params.parameter_stability_score,
                    "source": params.source,
                    "optimization_run_id": params.optimization_run_id,
                    "version": params.version,
                    "is_active": params.is_active,
                },
            )
            conn.commit()

        logger.info(
            "strategy_parameters_saved",
            agent=params.agent_name,
            strategy=params.strategy_name,
            regime=params.regime,
            version=params.version,
        )

    def load_strategy_parameters(
        self,
        agent_name: str,
        strategy_name: str,
        regime: Optional[str] = None,
    ) -> Optional[StrategyParameters]:
        """Load active strategy parameters from database.

        Args:
            agent_name: Agent name.
            strategy_name: Strategy name.
            regime: Optional regime (if None, loads regime-agnostic parameters).

        Returns:
            StrategyParameters if found, None otherwise.
        """
        with self.engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT * FROM agent_strategy_parameters
                    WHERE agent_name = :agent_name
                      AND strategy_name = :strategy_name
                      AND (regime = :regime OR (regime IS NULL AND :regime IS NULL))
                      AND is_active = TRUE
                    ORDER BY version DESC
                    LIMIT 1
                """),
                {
                    "agent_name": agent_name,
                    "strategy_name": strategy_name,
                    "regime": regime,
                },
            )

            row = result.fetchone()
            if not row:
                return None

            row_dict = dict(row._mapping)

            return StrategyParameters(
                agent_name=row_dict["agent_name"],
                strategy_name=row_dict["strategy_name"],
                parameters=row_dict["parameters"],
                regime=row_dict["regime"],
                performance_metrics=row_dict["performance_metrics"],
                validation_sharpe=row_dict["validation_sharpe"],
                parameter_stability_score=row_dict["parameter_stability_score"],
                source=row_dict["source"],
                optimization_run_id=row_dict["optimization_run_id"],
                version=row_dict["version"],
                is_active=row_dict["is_active"],
                created_at=row_dict["created_at"],
                updated_at=row_dict["updated_at"],
            )

    def list_all_agents(self, lifecycle_stage: Optional[LifecycleStage] = None) -> list[str]:
        """List all agent names.

        Args:
            lifecycle_stage: Optional filter by lifecycle stage.

        Returns:
            List of agent names.
        """
        with self.engine.connect() as conn:
            if lifecycle_stage:
                result = conn.execute(
                    text("""
                        SELECT agent_name FROM agent_deployment_state
                        WHERE lifecycle_stage = :stage
                        ORDER BY agent_name
                    """),
                    {"stage": lifecycle_stage.value},
                )
            else:
                result = conn.execute(
                    text("""
                        SELECT agent_name FROM agent_deployment_state
                        ORDER BY agent_name
                    """)
                )

            return [row[0] for row in result.fetchall()]

    def load_deployment_state(self, agent_name: str) -> Optional[dict[str, Any]]:
        """Load agent deployment state as a dictionary.

        Wrapper around load_agent_state() that returns a dict for convenience.

        Args:
            agent_name: Agent name.

        Returns:
            Deployment state dict or None if not found.
        """
        state = self.load_agent_state(agent_name)
        if not state:
            return None

        return {
            "agent_name": state.agent_name,
            "lifecycle_stage": state.lifecycle_stage.value,
            "deployment_mode": state.deployment_mode,
            "active_strategy_names": state.active_strategy_names,
            "allocated_capital": state.allocated_capital,
            "current_regime": state.current_regime,
            "regime_strategy_map": state.regime_strategy_map,
            "learned_parameters": state.learned_parameters,
            "live_sharpe_ratio_1d": state.live_sharpe_ratio_1d,
            "live_sharpe_ratio_7d": state.live_sharpe_ratio_7d,
            "live_sharpe_ratio_30d": state.live_sharpe_ratio_30d,
            "tournament_rank": state.tournament_rank,
            "max_drawdown_pct": state.max_drawdown_pct,
            "current_drawdown_pct": state.current_drawdown_pct,
            "last_optimization_date": state.last_state_update,  # Approximation
            "backtest_sharpe_ratio": state.composite_score,  # Approximation
        }

    def load_optimal_parameters(
        self,
        agent_name: str,
        strategy_name: str,
        regime: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """Load optimal parameters for a strategy.

        Wrapper around load_strategy_parameters() that returns just the parameters dict.

        Args:
            agent_name: Agent name.
            strategy_name: Strategy name.
            regime: Optional regime filter.

        Returns:
            Parameters dict or None if not found.
        """
        params = self.load_strategy_parameters(agent_name, strategy_name, regime)
        if not params:
            return None

        return params.parameters

    def save_learned_parameters(
        self,
        agent_name: str,
        strategy_name: str,
        parameters: dict[str, Any],
        source: str = "online_learning",
        regime: Optional[str] = None,
    ) -> None:
        """Save learned parameters for a strategy.

        Wrapper around save_strategy_parameters() for convenience.

        Args:
            agent_name: Agent name.
            strategy_name: Strategy name.
            parameters: Parameters to save.
            source: Source of parameters.
            regime: Optional regime.
        """
        params = StrategyParameters(
            agent_name=agent_name,
            strategy_name=strategy_name,
            parameters=parameters,
            regime=regime,
            source=source,
        )
        self.save_strategy_parameters(params)

    def get_latest_performance_snapshot(self, agent_name: str) -> Optional[dict[str, Any]]:
        """Get latest performance snapshot for an agent.

        Args:
            agent_name: Agent name.

        Returns:
            Performance snapshot dict or None if not found.
        """
        with self.engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT * FROM live_performance_snapshots
                    WHERE agent_name = :agent_name
                    ORDER BY snapshot_time DESC
                    LIMIT 1
                """),
                {"agent_name": agent_name},
            )

            row = result.fetchone()
            if not row:
                return None

            return dict(row._mapping)

    def update_deployment_state(
        self,
        agent_name: str,
        updates: dict[str, Any],
    ) -> None:
        """Update agent deployment state fields.

        Args:
            agent_name: Agent name.
            updates: Dictionary of fields to update.
        """
        # Load current state
        state = self.load_agent_state(agent_name)
        if not state:
            logger.warning("agent_not_found_for_update", agent=agent_name)
            return

        # Apply updates with type conversion for lifecycle_stage
        for key, value in updates.items():
            if hasattr(state, key):
                # Convert lifecycle_stage string to enum if needed
                if key == "lifecycle_stage" and isinstance(value, str):
                    value = LifecycleStage(value)
                setattr(state, key, value)

        # Save updated state
        self.save_agent_state(state)

    def record_regime_transition(
        self,
        agent_name: str,
        from_regime: Optional[str],
        to_regime: str,
        strategies_before: list[str],
        strategies_after: list[str],
        confidence: float,
        trigger_reason: str,
        market_conditions: Optional[dict[str, Any]] = None,
    ) -> None:
        """Record regime transition to database.

        Args:
            agent_name: Agent name.
            from_regime: Previous regime.
            to_regime: New regime.
            strategies_before: Strategies before transition.
            strategies_after: Strategies after transition.
            confidence: Classification confidence (0-1).
            trigger_reason: Why transition occurred.
            market_conditions: Optional market conditions at transition.
        """
        import json

        try:
            with self.engine.connect() as conn:
                # Serialize market conditions
                conditions_json = json.dumps(market_conditions) if market_conditions else None

                conn.execute(
                    text("""
                        INSERT INTO agent_regime_transitions (
                            agent_name, from_regime, to_regime,
                            strategies_before, strategies_after,
                            trigger_reason, confidence, market_conditions
                        ) VALUES (
                            :agent_name, :from_regime, :to_regime,
                            :strategies_before, :strategies_after,
                            :trigger_reason, :confidence, CAST(:market_conditions AS jsonb)
                        )
                    """),
                    {
                        "agent_name": agent_name,
                        "from_regime": from_regime,
                        "to_regime": to_regime,
                        "strategies_before": strategies_before,
                        "strategies_after": strategies_after,
                        "trigger_reason": trigger_reason,
                        "confidence": confidence,
                        "market_conditions": conditions_json,
                    },
                )
                conn.commit()

                logger.debug(
                    "regime_transition_recorded",
                    agent=agent_name,
                    from_regime=from_regime,
                    to_regime=to_regime,
                )

        except Exception as e:
            logger.error(
                "regime_transition_recording_failed",
                agent=agent_name,
                error=str(e),
            )

    def get_recent_regime_transitions(
        self,
        agent_name: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Get recent regime transitions for an agent.

        Args:
            agent_name: Agent name.
            limit: Maximum transitions to return.

        Returns:
            List of transition dicts.
        """
        with self.engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT *
                    FROM agent_regime_transitions
                    WHERE agent_name = :agent_name
                    ORDER BY transition_time DESC
                    LIMIT :limit
                """),
                {
                    "agent_name": agent_name,
                    "limit": limit,
                },
            )

            transitions = []
            for row in result.fetchall():
                transitions.append(dict(row._mapping))

            return transitions

    async def log_claude_decision(
        self,
        bundle_name: str,
        category: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        api_cost_usd: Decimal,
        input_context: dict[str, Any],
        decision: dict[str, Any],
        raw_response: str,
        confidence: Optional[float] = None,
        reasoning: Optional[str] = None,
        agent_name: Optional[str] = None,
        strategy_names: Optional[list[str]] = None,
    ) -> None:
        """Log Claude AI decision to database.

        Args:
            bundle_name: Bundle identifier (e.g., "agent_01").
            category: Decision category.
            model: Claude model used.
            prompt_tokens: Number of prompt tokens.
            completion_tokens: Number of completion tokens.
            total_tokens: Total tokens used.
            api_cost_usd: API cost in USD.
            input_context: Input context provided to Claude.
            decision: Parsed decision output.
            raw_response: Full raw response from Claude.
            confidence: Optional confidence score.
            reasoning: Optional reasoning text.
            agent_name: Optional agent name reference.
            strategy_names: Optional strategy names involved.
        """
        with self.engine.connect() as conn:
            conn.execute(
                text("""
                    INSERT INTO claude_agent_decisions (
                        bundle_name, decision_time, category, model,
                        prompt_tokens, completion_tokens, total_tokens, api_cost_usd,
                        input_context, decision, raw_response,
                        confidence, reasoning, agent_name, strategy_names
                    ) VALUES (
                        :bundle_name, NOW(), :category, :model,
                        :prompt_tokens, :completion_tokens, :total_tokens, :api_cost_usd,
                        :input_context, :decision, :raw_response,
                        :confidence, :reasoning, :agent_name, :strategy_names
                    )
                """),
                {
                    "bundle_name": bundle_name,
                    "category": category,
                    "model": model,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": total_tokens,
                    "api_cost_usd": api_cost_usd,
                    "input_context": input_context,
                    "decision": decision,
                    "raw_response": raw_response,
                    "confidence": confidence,
                    "reasoning": reasoning,
                    "agent_name": agent_name,
                    "strategy_names": strategy_names,
                },
            )
            conn.commit()

        logger.info(
            "claude_decision_logged",
            bundle=bundle_name,
            category=category,
            model=model,
            cost=float(api_cost_usd),
        )


# Global singleton
_state_manager: Optional[AgentStateManager] = None


def get_state_manager() -> AgentStateManager:
    """Get global state manager singleton.

    Returns:
        AgentStateManager instance.
    """
    global _state_manager
    if _state_manager is None:
        _state_manager = AgentStateManager()
    return _state_manager
