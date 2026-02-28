"""
Feedback Control Loop for autonomous strategy management.

Monitors metrics continuously and triggers automated actions based on
performance thresholds.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Callable, Optional

from polytrader.core.logging import get_logger
from polytrader.orchestration.automated_ranking_loop import AutomatedRankingLoop
from polytrader.orchestration.live_performance_monitor import (
    AlertThresholds,
    LivePerformanceMonitor,
)
from polytrader.optimization.bandit_allocator import MultiArmedBandit

logger = get_logger(__name__)


class ControlAction(Enum):
    """Types of control actions."""
    
    PAUSE_STRATEGY = "pause_strategy"
    """Pause a strategy temporarily."""
    
    RESUME_STRATEGY = "resume_strategy"
    """Resume a paused strategy."""
    
    REDUCE_ALLOCATION = "reduce_allocation"
    """Reduce capital allocation."""
    
    INCREASE_ALLOCATION = "increase_allocation"
    """Increase capital allocation."""
    
    TRIGGER_RERANKING = "trigger_reranking"
    """Trigger immediate re-ranking cycle."""
    
    ALERT_ONLY = "alert_only"
    """Only send alert, no action."""


@dataclass
class ControlRule:
    """Rule that triggers a control action."""
    
    name: str
    """Rule name."""
    
    condition: Callable
    """Function that returns True if condition is met."""
    
    action: ControlAction
    """Action to take when condition is met."""
    
    action_params: dict
    """Parameters for the action."""
    
    cooldown_seconds: int = 3600
    """Minimum time between triggering this rule (seconds)."""
    
    last_triggered: Optional[datetime] = None
    """When rule was last triggered."""
    
    enabled: bool = True
    """Whether rule is enabled."""


@dataclass
class FeedbackConfig:
    """Configuration for feedback control loop."""
    
    check_interval_seconds: int = 60
    """How often to check metrics (seconds)."""
    
    thresholds: AlertThresholds = None
    """Performance thresholds."""
    
    enabled: bool = True
    """Whether feedback control is enabled."""
    
    # Action multipliers
    reduce_allocation_factor: float = 0.5
    """Factor to reduce allocation by (0.5 = 50%)."""
    
    increase_allocation_factor: float = 1.2
    """Factor to increase allocation by (1.2 = 120%)."""
    
    # Thresholds for actions
    pause_sharpe_threshold: float = 0.3
    """Pause strategy if Sharpe < this."""
    
    pause_drawdown_threshold: float = 0.30
    """Pause strategy if drawdown > this."""
    
    increase_sharpe_threshold: float = 1.5
    """Increase allocation if Sharpe > this."""
    
    increase_win_rate_threshold: float = 0.65
    """Increase allocation if win rate > this."""


class FeedbackController:
    """
    Feedback control loop for autonomous strategy management.
    
    Continuously monitors strategy performance and triggers automated actions
    based on configurable rules and thresholds.
    
    Features:
    - Real-time performance monitoring
    - Threshold-based action triggers
    - Configurable control rules
    - Action cooldowns to prevent oscillation
    - Event-based and scheduled triggers
    
    Example:
        ```python
        controller = FeedbackController(
            monitor=LivePerformanceMonitor(),
            ranking_loop=AutomatedRankingLoop(),
            bandit=MultiArmedBandit(),
            config=FeedbackConfig(check_interval_seconds=60),
        )
        
        # Start monitoring
        await controller.start()
        
        # Controller will automatically:
        # - Pause underperforming strategies
        # - Adjust allocations
        # - Trigger re-ranking when needed
        ```
    """
    
    def __init__(
        self,
        monitor: LivePerformanceMonitor,
        ranking_loop: Optional[AutomatedRankingLoop] = None,
        bandit: Optional[MultiArmedBandit] = None,
        config: Optional[FeedbackConfig] = None,
        action_callback: Optional[Callable] = None,
    ):
        """Initialize feedback controller.
        
        Args:
            monitor: LivePerformanceMonitor for metrics.
            ranking_loop: Optional AutomatedRankingLoop for re-ranking.
            bandit: Optional MultiArmedBandit for allocation.
            config: FeedbackConfig configuration.
            action_callback: Optional callback(action, strategy_name, details).
        """
        self.monitor = monitor
        self.ranking_loop = ranking_loop
        self.bandit = bandit
        self.config = config or FeedbackConfig()
        self.action_callback = action_callback
        
        if self.config.thresholds is None:
            self.config.thresholds = AlertThresholds()
        
        # Control rules
        self.rules: list[ControlRule] = []
        self._initialize_default_rules()
        
        # Paused strategies
        self.paused_strategies: set[str] = set()
        
        # Current allocations
        self.current_allocations: dict[str, Decimal] = {}
        
        # Control state
        self.is_running = False
        
        logger.info(
            "feedback_controller_initialized",
            check_interval=self.config.check_interval_seconds,
        )
    
    def _initialize_default_rules(self) -> None:
        """Initialize default control rules."""
        # Rule 1: Pause on low Sharpe
        self.add_rule(
            ControlRule(
                name="pause_on_low_sharpe",
                condition=lambda s: (
                    s.sharpe_24h < self.config.pause_sharpe_threshold
                    and s.trades_24h >= 10
                ),
                action=ControlAction.PAUSE_STRATEGY,
                action_params={},
                cooldown_seconds=7200,  # 2 hours
            )
        )
        
        # Rule 2: Reduce on high drawdown
        self.add_rule(
            ControlRule(
                name="reduce_on_drawdown",
                condition=lambda s: (
                    s.drawdown_24h > self.config.pause_drawdown_threshold
                ),
                action=ControlAction.REDUCE_ALLOCATION,
                action_params={"factor": self.config.reduce_allocation_factor},
                cooldown_seconds=3600,  # 1 hour
            )
        )
        
        # Rule 3: Increase on high performance
        self.add_rule(
            ControlRule(
                name="increase_on_high_performance",
                condition=lambda s: (
                    s.sharpe_24h > self.config.increase_sharpe_threshold
                    and s.win_rate_24h > self.config.increase_win_rate_threshold
                    and s.trades_24h >= 20
                ),
                action=ControlAction.INCREASE_ALLOCATION,
                action_params={"factor": self.config.increase_allocation_factor},
                cooldown_seconds=3600,  # 1 hour
            )
        )
        
        # Rule 4: Trigger re-ranking on regime change
        # (This would be connected to regime detector)
        self.add_rule(
            ControlRule(
                name="rerank_on_poor_performance",
                condition=lambda s: (
                    s.sharpe_7d < 0.5
                    and s.trades_7d >= 30
                ),
                action=ControlAction.TRIGGER_RERANKING,
                action_params={},
                cooldown_seconds=86400,  # Daily
            )
        )
    
    def add_rule(self, rule: ControlRule) -> None:
        """Add a control rule.
        
        Args:
            rule: ControlRule to add.
        """
        self.rules.append(rule)
        logger.info(
            "control_rule_added",
            rule_name=rule.name,
            action=rule.action.value,
        )
    
    def remove_rule(self, rule_name: str) -> bool:
        """Remove a control rule.
        
        Args:
            rule_name: Name of rule to remove.
        
        Returns:
            True if removed, False if not found.
        """
        for i, rule in enumerate(self.rules):
            if rule.name == rule_name:
                self.rules.pop(i)
                logger.info("control_rule_removed", rule_name=rule_name)
                return True
        return False
    
    async def start(self) -> None:
        """Start feedback control loop."""
        if not self.config.enabled:
            logger.info("feedback_control_disabled")
            return
        
        if self.is_running:
            logger.warning("feedback_control_already_running")
            return
        
        self.is_running = True
        logger.info("feedback_control_started")
        
        try:
            while self.is_running:
                await self._check_and_act()
                await asyncio.sleep(self.config.check_interval_seconds)
        except asyncio.CancelledError:
            logger.info("feedback_control_cancelled")
            self.is_running = False
            raise
    
    async def stop(self) -> None:
        """Stop feedback control loop."""
        self.is_running = False
        logger.info("feedback_control_stopped")
    
    async def _check_and_act(self) -> None:
        """Check metrics and trigger actions."""
        # Get current snapshots for all strategies
        snapshots = self.monitor.get_all_snapshots()
        
        for strategy_name, snapshot in snapshots.items():
            # Skip paused strategies
            if strategy_name in self.paused_strategies:
                continue
            
            # Check each rule
            for rule in self.rules:
                if not rule.enabled:
                    continue
                
                # Check cooldown
                if rule.last_triggered:
                    elapsed = (datetime.now(timezone.utc) - rule.last_triggered).total_seconds()
                    if elapsed < rule.cooldown_seconds:
                        continue
                
                # Check condition
                try:
                    if rule.condition(snapshot):
                        # Trigger action
                        await self._execute_action(
                            rule.action,
                            strategy_name,
                            rule.action_params,
                        )
                        rule.last_triggered = datetime.now(timezone.utc)
                except Exception as e:
                    logger.error(
                        "rule_check_failed",
                        rule_name=rule.name,
                        strategy=strategy_name,
                        error=str(e),
                    )
    
    async def _execute_action(
        self,
        action: ControlAction,
        strategy_name: str,
        params: dict,
    ) -> None:
        """Execute a control action.
        
        Args:
            action: ControlAction to execute.
            strategy_name: Strategy name.
            params: Action parameters.
        """
        logger.info(
            "executing_control_action",
            action=action.value,
            strategy=strategy_name,
            params=params,
        )
        
        if action == ControlAction.PAUSE_STRATEGY:
            await self._pause_strategy(strategy_name)
        
        elif action == ControlAction.RESUME_STRATEGY:
            await self._resume_strategy(strategy_name)
        
        elif action == ControlAction.REDUCE_ALLOCATION:
            factor = params.get("factor", 0.5)
            await self._adjust_allocation(strategy_name, factor)
        
        elif action == ControlAction.INCREASE_ALLOCATION:
            factor = params.get("factor", 1.2)
            await self._adjust_allocation(strategy_name, factor)
        
        elif action == ControlAction.TRIGGER_RERANKING:
            await self._trigger_reranking()
        
        elif action == ControlAction.ALERT_ONLY:
            # Just log, action callback will be called
            pass
        
        # Call custom callback
        if self.action_callback:
            try:
                await self.action_callback(action, strategy_name, params)
            except Exception as e:
                logger.error(
                    "action_callback_failed",
                    error=str(e),
                )
    
    async def _pause_strategy(self, strategy_name: str) -> None:
        """Pause a strategy.
        
        Args:
            strategy_name: Strategy to pause.
        """
        self.paused_strategies.add(strategy_name)
        logger.warning(
            "strategy_paused",
            strategy=strategy_name,
        )
    
    async def _resume_strategy(self, strategy_name: str) -> None:
        """Resume a paused strategy.
        
        Args:
            strategy_name: Strategy to resume.
        """
        if strategy_name in self.paused_strategies:
            self.paused_strategies.remove(strategy_name)
            logger.info(
                "strategy_resumed",
                strategy=strategy_name,
            )
    
    async def _adjust_allocation(
        self,
        strategy_name: str,
        factor: float,
    ) -> None:
        """Adjust capital allocation for strategy.
        
        Args:
            strategy_name: Strategy name.
            factor: Adjustment factor (0.5 = reduce by 50%, 1.2 = increase by 20%).
        """
        if strategy_name not in self.current_allocations:
            logger.warning(
                "no_allocation_to_adjust",
                strategy=strategy_name,
            )
            return
        
        old_allocation = self.current_allocations[strategy_name]
        new_allocation = old_allocation * Decimal(str(factor))
        
        self.current_allocations[strategy_name] = new_allocation
        
        logger.info(
            "allocation_adjusted",
            strategy=strategy_name,
            old_allocation=str(old_allocation),
            new_allocation=str(new_allocation),
            factor=factor,
        )
    
    async def _trigger_reranking(self) -> None:
        """Trigger immediate re-ranking cycle."""
        if self.ranking_loop:
            logger.info("triggering_immediate_reranking")
            try:
                await self.ranking_loop.run_ranking_cycle()
            except Exception as e:
                logger.error(
                    "reranking_failed",
                    error=str(e),
                )
        else:
            logger.warning("no_ranking_loop_configured")
    
    def pause_strategy_manually(self, strategy_name: str) -> None:
        """Manually pause a strategy.
        
        Args:
            strategy_name: Strategy to pause.
        """
        self.paused_strategies.add(strategy_name)
        logger.info(
            "strategy_paused_manually",
            strategy=strategy_name,
        )
    
    def resume_strategy_manually(self, strategy_name: str) -> None:
        """Manually resume a strategy.
        
        Args:
            strategy_name: Strategy to resume.
        """
        if strategy_name in self.paused_strategies:
            self.paused_strategies.remove(strategy_name)
            logger.info(
                "strategy_resumed_manually",
                strategy=strategy_name,
            )
    
    def get_paused_strategies(self) -> set[str]:
        """Get set of paused strategies.
        
        Returns:
            Set of paused strategy names.
        """
        return self.paused_strategies.copy()
    
    def is_strategy_paused(self, strategy_name: str) -> bool:
        """Check if strategy is paused.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            True if paused.
        """
        return strategy_name in self.paused_strategies
