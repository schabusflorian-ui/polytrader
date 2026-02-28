"""
Autonomous agent implementation.

Self-managing agents that make trading decisions, monitor performance, and trigger learning.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Optional

from polytrader.agents.state_manager import (
    AgentState,
    AgentStateManager,
    LifecycleStage,
    get_state_manager,
)
from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


class AgentLifecycleStage(str, Enum):
    """Agent lifecycle stages."""

    TRAINING = "TRAINING"
    PAPER = "PAPER"
    CANARY = "CANARY"
    LIVE = "LIVE"
    RETIRED = "RETIRED"


@dataclass
class AgentPerformanceMetrics:
    """Performance metrics for an agent."""

    sharpe_ratio_1d: Optional[Decimal] = None
    sharpe_ratio_7d: Optional[Decimal] = None
    sharpe_ratio_30d: Optional[Decimal] = None

    total_return_pct: Decimal = Decimal("0")
    current_drawdown_pct: Decimal = Decimal("0")
    max_drawdown_pct: Optional[Decimal] = None

    total_trades: int = 0
    win_rate: Optional[Decimal] = None
    profit_factor: Optional[Decimal] = None

    consecutive_losses: int = 0
    days_in_stage: int = 0

    last_updated: Optional[datetime] = None


@dataclass
class AgentConfig:
    """Configuration for autonomous agent."""

    # Performance thresholds for promotion
    min_sharpe_for_promotion: Decimal = Decimal("0.8")
    min_trades_for_promotion: int = 30
    min_days_for_promotion: int = 7

    # Risk limits
    max_drawdown_trigger: Decimal = Decimal("20.0")  # Auto-retire at this drawdown
    max_consecutive_losses: int = 10

    # Divergence detection
    max_divergence_pct: Decimal = Decimal("50.0")  # Live vs backtest Sharpe

    # Signal filtering
    max_signals_per_check: int = 10  # Limit signals to avoid overtrading
    min_signal_strength: Decimal = Decimal("0.3")

    # Learning triggers
    reoptimize_after_trades: int = 100
    reoptimize_after_days: int = 30
    reoptimize_on_drop_pct: Decimal = Decimal("30.0")


class AutonomousAgent:
    """Autonomous trading agent with self-governance."""

    def __init__(
        self,
        name: str,
        version: str,
        strategies: list[BaseStrategy],
        initial_capital: Decimal,
        lifecycle_stage: AgentLifecycleStage = AgentLifecycleStage.TRAINING,
        config: Optional[AgentConfig] = None,
        state_manager: Optional[AgentStateManager] = None,
    ):
        """Initialize autonomous agent.

        Args:
            name: Agent name (unique identifier).
            version: Agent version.
            strategies: List of strategy instances.
            initial_capital: Initial capital allocation.
            lifecycle_stage: Starting lifecycle stage.
            config: Agent configuration (uses defaults if None).
            state_manager: State manager (uses global if None).
        """
        self.name = name
        self.version = version
        self.strategies = strategies
        self.initial_capital = initial_capital
        self.allocated_capital = initial_capital
        self.lifecycle_stage = lifecycle_stage

        self.config = config or AgentConfig()
        self.state_manager = state_manager or get_state_manager()

        self.metrics = AgentPerformanceMetrics()
        self.stage_entry_time = datetime.now(timezone.utc)

        # Current regime
        self.current_regime: Optional[str] = None
        self.regime_strategy_map: dict[str, list[str]] = {}

        # Tournament info
        self.tournament_rank: Optional[int] = None
        self.tournament_id: Optional[str] = None
        self.composite_score: Optional[Decimal] = None

        # State
        self.is_paused = False
        self.pause_reason: Optional[str] = None

        logger.info(
            "agent_initialized",
            agent=self.name,
            version=self.version,
            stage=self.lifecycle_stage.value,
            num_strategies=len(self.strategies),
            capital=float(self.initial_capital),
        )

    @property
    def strategy_names(self) -> list[str]:
        """Get names of active strategies."""
        return [s.__class__.__name__ for s in self.strategies]

    def generate_signals(
        self,
        market_data: dict[str, Any],
        **kwargs: Any,
    ) -> list[Signal]:
        """Generate trading signals from active strategies.

        Args:
            market_data: Market data dictionary.
            **kwargs: Additional arguments passed to strategies.

        Returns:
            List of filtered signals.
        """
        if self.is_paused:
            logger.debug(
                "agent_paused",
                agent=self.name,
                reason=self.pause_reason,
            )
            return []

        # Generate signals from all strategies
        all_signals = []
        for strategy in self.strategies:
            try:
                signals = strategy.generate_signals(market_data, **kwargs)
                all_signals.extend(signals)
            except Exception as e:
                logger.error(
                    "strategy_signal_generation_failed",
                    agent=self.name,
                    strategy=strategy.__class__.__name__,
                    error=str(e),
                    exc_info=True,
                )

        # Agent-level signal filtering
        filtered_signals = self._filter_signals(all_signals)

        logger.debug(
            "signals_generated",
            agent=self.name,
            raw_signals=len(all_signals),
            filtered_signals=len(filtered_signals),
        )

        return filtered_signals

    def _filter_signals(self, signals: list[Signal]) -> list[Signal]:
        """Apply agent-level signal filtering.

        Args:
            signals: Raw signals from strategies.

        Returns:
            Filtered signals.
        """
        # Filter by minimum strength
        strong_signals = [
            s for s in signals
            if s.strength >= float(self.config.min_signal_strength)
        ]

        # Sort by strength descending
        strong_signals.sort(key=lambda s: s.strength, reverse=True)

        # Limit number of signals
        limited_signals = strong_signals[: self.config.max_signals_per_check]

        return limited_signals

    def update_metrics(self, metrics: AgentPerformanceMetrics) -> None:
        """Update agent performance metrics.

        Args:
            metrics: New performance metrics.
        """
        self.metrics = metrics
        self.metrics.last_updated = datetime.now(timezone.utc)

        # Update days in stage
        self.metrics.days_in_stage = (
            datetime.now(timezone.utc) - self.stage_entry_time
        ).days

        logger.debug(
            "agent_metrics_updated",
            agent=self.name,
            sharpe_7d=float(metrics.sharpe_ratio_7d) if metrics.sharpe_ratio_7d else None,
            drawdown=float(metrics.current_drawdown_pct),
            total_trades=metrics.total_trades,
        )

    def check_promotion_eligibility(self) -> tuple[bool, str]:
        """Check if agent is eligible for promotion to next stage.

        Returns:
            Tuple of (is_eligible, reason).
        """
        if self.lifecycle_stage == AgentLifecycleStage.TRAINING:
            # TRAINING -> PAPER
            return True, "Training complete, ready for paper trading"

        elif self.lifecycle_stage == AgentLifecycleStage.PAPER:
            # PAPER -> CANARY
            if self.metrics.days_in_stage < self.config.min_days_for_promotion:
                return False, f"Need {self.config.min_days_for_promotion} days in paper trading"

            if self.metrics.total_trades < self.config.min_trades_for_promotion:
                return False, f"Need {self.config.min_trades_for_promotion} trades"

            if not self.metrics.sharpe_ratio_7d or self.metrics.sharpe_ratio_7d < self.config.min_sharpe_for_promotion:
                return False, f"Sharpe < {self.config.min_sharpe_for_promotion}"

            return True, "Paper trading successful, ready for canary"

        elif self.lifecycle_stage == AgentLifecycleStage.CANARY:
            # CANARY -> LIVE
            if self.metrics.days_in_stage < 1:  # At least 24 hours
                return False, "Need at least 24 hours in canary"

            if self.metrics.current_drawdown_pct > self.config.max_drawdown_trigger / 2:
                return False, f"Drawdown too high in canary: {self.metrics.current_drawdown_pct}%"

            return True, "Canary successful, ready for full deployment"

        else:
            return False, f"Cannot promote from {self.lifecycle_stage.value}"

    def check_retirement_conditions(self) -> tuple[bool, str]:
        """Check if agent should be retired.

        Returns:
            Tuple of (should_retire, reason).
        """
        # Max drawdown exceeded
        if self.metrics.max_drawdown_pct and self.metrics.max_drawdown_pct >= self.config.max_drawdown_trigger:
            return True, f"Max drawdown exceeded: {self.metrics.max_drawdown_pct}%"

        # Current drawdown too high
        if self.metrics.current_drawdown_pct >= self.config.max_drawdown_trigger:
            return True, f"Current drawdown too high: {self.metrics.current_drawdown_pct}%"

        # Too many consecutive losses
        if self.metrics.consecutive_losses >= self.config.max_consecutive_losses:
            return True, f"Too many consecutive losses: {self.metrics.consecutive_losses}"

        # Sharpe too low for live agents
        if self.lifecycle_stage == AgentLifecycleStage.LIVE:
            if self.metrics.sharpe_ratio_7d and self.metrics.sharpe_ratio_7d < Decimal("0.3"):
                return True, f"Sharpe too low: {self.metrics.sharpe_ratio_7d}"

        return False, ""

    def pause(self, reason: str) -> None:
        """Pause agent trading.

        Args:
            reason: Reason for pausing.
        """
        self.is_paused = True
        self.pause_reason = reason

        logger.warning(
            "agent_paused",
            agent=self.name,
            reason=reason,
        )

    def resume(self) -> None:
        """Resume agent trading."""
        self.is_paused = False
        self.pause_reason = None

        logger.info(
            "agent_resumed",
            agent=self.name,
        )

    def save_state(self) -> None:
        """Save agent state to database."""
        state = AgentState(
            agent_name=self.name,
            agent_version=self.version,
            lifecycle_stage=LifecycleStage(self.lifecycle_stage.value),
            deployment_mode=self.lifecycle_stage.value.lower(),
            active_strategy_names=self.strategy_names,
            allocated_capital=self.allocated_capital,
            initial_capital=self.initial_capital,
            current_regime=self.current_regime,
            regime_strategy_map=self.regime_strategy_map,
            live_sharpe_ratio_1d=self.metrics.sharpe_ratio_1d,
            live_sharpe_ratio_7d=self.metrics.sharpe_ratio_7d,
            live_sharpe_ratio_30d=self.metrics.sharpe_ratio_30d,
            tournament_rank=self.tournament_rank,
            tournament_id=self.tournament_id,
            composite_score=self.composite_score,
            max_drawdown_pct=self.metrics.max_drawdown_pct,
            max_drawdown_trigger=self.config.max_drawdown_trigger,
            current_drawdown_pct=self.metrics.current_drawdown_pct,
            state_data={
                "is_paused": self.is_paused,
                "pause_reason": self.pause_reason,
                "stage_entry_time": self.stage_entry_time.isoformat(),
                "consecutive_losses": self.metrics.consecutive_losses,
            },
            last_state_update=datetime.now(timezone.utc),
        )

        self.state_manager.save_agent_state(state)

    @classmethod
    def load_from_state(
        cls,
        agent_name: str,
        strategies: list[BaseStrategy],
        config: Optional[AgentConfig] = None,
        state_manager: Optional[AgentStateManager] = None,
    ) -> Optional[AutonomousAgent]:
        """Load agent from saved state.

        Args:
            agent_name: Name of agent to load.
            strategies: Strategy instances (must match saved state).
            config: Agent configuration.
            state_manager: State manager.

        Returns:
            AutonomousAgent if found, None otherwise.
        """
        sm = state_manager or get_state_manager()
        state = sm.load_agent_state(agent_name)

        if not state:
            return None

        agent = cls(
            name=state.agent_name,
            version=state.agent_version,
            strategies=strategies,
            initial_capital=state.initial_capital,
            lifecycle_stage=AgentLifecycleStage(state.lifecycle_stage.value),
            config=config,
            state_manager=sm,
        )

        # Restore state
        agent.allocated_capital = state.allocated_capital
        agent.current_regime = state.current_regime
        agent.regime_strategy_map = state.regime_strategy_map or {}
        agent.tournament_rank = state.tournament_rank
        agent.tournament_id = state.tournament_id
        agent.composite_score = state.composite_score

        # Restore metrics
        agent.metrics.sharpe_ratio_1d = state.live_sharpe_ratio_1d
        agent.metrics.sharpe_ratio_7d = state.live_sharpe_ratio_7d
        agent.metrics.sharpe_ratio_30d = state.live_sharpe_ratio_30d
        agent.metrics.max_drawdown_pct = state.max_drawdown_pct
        agent.metrics.current_drawdown_pct = state.current_drawdown_pct

        # Restore additional state
        if state.state_data:
            agent.is_paused = state.state_data.get("is_paused", False)
            agent.pause_reason = state.state_data.get("pause_reason")
            if "stage_entry_time" in state.state_data:
                agent.stage_entry_time = datetime.fromisoformat(
                    state.state_data["stage_entry_time"]
                )
            agent.metrics.consecutive_losses = state.state_data.get("consecutive_losses", 0)

        logger.info(
            "agent_loaded_from_state",
            agent=agent_name,
            stage=agent.lifecycle_stage.value,
        )

        return agent
