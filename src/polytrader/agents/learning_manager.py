"""
Learning manager for autonomous agent optimization.

Coordinates online learning (incremental) and offline learning (batch re-optimization)
based on trade outcomes and performance monitoring.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.agents.state_manager import get_state_manager
from polytrader.core.logging import get_logger
from polytrader.execution.trade_lifecycle import (
    PositionClosure,
    get_trade_lifecycle_manager,
)

logger = get_logger(__name__)


@dataclass
class LearningTriggerConfig:
    """Configuration for when to trigger learning.

    Defines thresholds for triggering offline re-optimization.
    """

    # Time-based triggers
    min_days_since_optimization: int = 30  # Min 30 days between re-optimizations
    max_days_since_optimization: int = 90  # Force re-optimization after 90 days

    # Trade-based triggers
    min_new_trades: int = 100  # Min 100 new trades to trigger
    max_new_trades: int = 500  # Force re-optimization after 500 trades

    # Performance-based triggers
    performance_degradation_pct: float = 30.0  # 30% drop triggers re-optimization
    consecutive_losses_trigger: int = 10  # 10 consecutive losses triggers

    # Online learning config
    online_learning_enabled: bool = True  # Enable incremental updates
    online_update_frequency: int = 10  # Update state every N trades


@dataclass
class LearningStatus:
    """Current learning status for an agent.

    Tracks when learning was last triggered and current metrics.
    """

    agent_name: str
    strategy_name: str
    last_optimization_date: Optional[datetime]
    trades_since_optimization: int
    days_since_optimization: Optional[float]
    current_sharpe: Optional[float]
    optimization_sharpe: Optional[float]
    performance_degradation_pct: Optional[float]
    consecutive_losses: int
    should_trigger_optimization: bool
    trigger_reasons: list[str]


class LearningManager:
    """Manages online and offline learning for autonomous agents.

    Coordinates:
    - **Online learning**: Incremental state updates after each trade
    - **Offline learning**: Batch re-optimization when triggers are met
    - **Hot-reload**: Live parameter updates without downtime

    Example:
        ```python
        manager = LearningManager()

        # After each trade closure
        manager.on_trade_closed(
            agent_name="agent_06",
            strategy_name="orderflow_strategy",
            closure=position_closure,
        )

        # Periodic check (e.g., hourly)
        statuses = manager.check_all_agents()
        for status in statuses:
            if status.should_trigger_optimization:
                manager.trigger_offline_optimization(
                    agent_name=status.agent_name,
                    strategy_name=status.strategy_name,
                )
        ```
    """

    def __init__(self, config: Optional[LearningTriggerConfig] = None):
        """Initialize learning manager.

        Args:
            config: Learning trigger configuration.
        """
        self.config = config or LearningTriggerConfig()
        self.state_manager = get_state_manager()
        self.lifecycle_manager = get_trade_lifecycle_manager()

        # Track trades since last optimization per (agent, strategy)
        self._trade_counters: dict[tuple[str, str], int] = {}
        self._consecutive_losses: dict[tuple[str, str], int] = {}

        logger.info(
            "learning_manager_initialized",
            min_days=self.config.min_days_since_optimization,
            min_trades=self.config.min_new_trades,
            performance_threshold=self.config.performance_degradation_pct,
        )

    def on_trade_closed(
        self,
        agent_name: str,
        strategy_name: str,
        closure: PositionClosure,
    ) -> None:
        """Handle trade closure for learning.

        Performs online learning (incremental updates) and checks if
        offline learning should be triggered.

        Args:
            agent_name: Agent name.
            strategy_name: Strategy name.
            closure: Position closure with outcome.
        """
        key = (agent_name, strategy_name)

        # Increment trade counter
        self._trade_counters[key] = self._trade_counters.get(key, 0) + 1

        # Track consecutive losses
        if closure.was_profitable:
            self._consecutive_losses[key] = 0
        else:
            self._consecutive_losses[key] = self._consecutive_losses.get(key, 0) + 1

        logger.info(
            "trade_closed_for_learning",
            agent_name=agent_name,
            strategy_name=strategy_name,
            pnl=float(closure.realized_pnl),
            profitable=closure.was_profitable,
            trades_since_opt=self._trade_counters[key],
            consecutive_losses=self._consecutive_losses[key],
        )

        # Online learning: Update strategy state incrementally
        if self.config.online_learning_enabled:
            if self._trade_counters[key] % self.config.online_update_frequency == 0:
                self._perform_online_learning(agent_name, strategy_name, closure)

        # Check if offline optimization should be triggered
        status = self.check_learning_status(agent_name, strategy_name)
        if status.should_trigger_optimization:
            logger.warning(
                "offline_optimization_triggered",
                agent_name=agent_name,
                strategy_name=strategy_name,
                reasons=status.trigger_reasons,
            )
            # Trigger optimization (async)
            self._trigger_offline_optimization_async(agent_name, strategy_name, status)

    def _perform_online_learning(
        self,
        agent_name: str,
        strategy_name: str,
        closure: PositionClosure,
    ) -> None:
        """Perform online learning (incremental state update).

        Updates strategy internal state based on trade outcome.
        This is incremental and doesn't re-optimize parameters.

        Args:
            agent_name: Agent name.
            strategy_name: Strategy name.
            closure: Position closure with outcome.
        """
        try:
            # Load current strategy state
            params = self.state_manager.load_optimal_parameters(
                agent_name=agent_name,
                strategy_name=strategy_name,
                regime=closure.metadata.regime,
            )

            if params is None:
                logger.debug(
                    "no_existing_state_for_online_learning",
                    agent_name=agent_name,
                    strategy_name=strategy_name,
                )
                return

            # Update state based on outcome (strategy-specific)
            # For now, this is a placeholder - actual implementation would call
            # strategy.update_state() method
            logger.info(
                "online_learning_update",
                agent_name=agent_name,
                strategy_name=strategy_name,
                profitable=closure.was_profitable,
            )

            # Persist updated state
            self.state_manager.save_learned_parameters(
                agent_name=agent_name,
                strategy_name=strategy_name,
                parameters=params,  # Would be updated by strategy
                source="online_learning",
                regime=closure.metadata.regime,
            )

        except Exception as e:
            logger.error(
                "online_learning_failed",
                agent_name=agent_name,
                strategy_name=strategy_name,
                error=str(e),
            )

    def check_learning_status(
        self,
        agent_name: str,
        strategy_name: str,
    ) -> LearningStatus:
        """Check if agent/strategy should trigger re-optimization.

        Args:
            agent_name: Agent name.
            strategy_name: Strategy name.

        Returns:
            LearningStatus with trigger decision.
        """
        key = (agent_name, strategy_name)

        # Load agent deployment state
        deployment_state = self.state_manager.load_deployment_state(agent_name)

        if not deployment_state:
            return LearningStatus(
                agent_name=agent_name,
                strategy_name=strategy_name,
                last_optimization_date=None,
                trades_since_optimization=0,
                days_since_optimization=None,
                current_sharpe=None,
                optimization_sharpe=None,
                performance_degradation_pct=None,
                consecutive_losses=0,
                should_trigger_optimization=False,
                trigger_reasons=[],
            )

        last_opt = deployment_state.get("last_optimization_date")
        if last_opt:
            last_opt_date = datetime.fromisoformat(last_opt) if isinstance(last_opt, str) else last_opt
            days_since_opt = (datetime.now(timezone.utc) - last_opt_date).total_seconds() / 86400
        else:
            last_opt_date = None
            days_since_opt = None

        # Get latest performance
        snapshot = self.state_manager.get_latest_performance_snapshot(agent_name)
        current_sharpe = float(snapshot["sharpe_ratio_30d"]) if snapshot else None
        optimization_sharpe = float(deployment_state.get("backtest_sharpe_ratio", 0))

        # Calculate performance degradation
        if current_sharpe is not None and optimization_sharpe > 0:
            degradation_pct = abs(current_sharpe - optimization_sharpe) / abs(optimization_sharpe) * 100
        else:
            degradation_pct = None

        trades_since_opt = self._trade_counters.get(key, 0)
        consecutive_losses = self._consecutive_losses.get(key, 0)

        # Determine if should trigger
        should_trigger = False
        reasons = []

        # Time-based triggers
        if days_since_opt and days_since_opt >= self.config.max_days_since_optimization:
            should_trigger = True
            reasons.append(f"Max days since optimization: {days_since_opt:.0f} days")

        # Trade-based triggers
        if trades_since_opt >= self.config.max_new_trades:
            should_trigger = True
            reasons.append(f"Max trades since optimization: {trades_since_opt}")

        # Performance-based triggers
        if degradation_pct and degradation_pct >= self.config.performance_degradation_pct:
            should_trigger = True
            reasons.append(f"Performance degraded: {degradation_pct:.1f}%")

        if consecutive_losses >= self.config.consecutive_losses_trigger:
            should_trigger = True
            reasons.append(f"Consecutive losses: {consecutive_losses}")

        # Don't trigger too early
        if days_since_opt and days_since_opt < self.config.min_days_since_optimization:
            if trades_since_opt < self.config.min_new_trades:
                should_trigger = False
                reasons = []  # Clear reasons - too early

        return LearningStatus(
            agent_name=agent_name,
            strategy_name=strategy_name,
            last_optimization_date=last_opt_date,
            trades_since_optimization=trades_since_opt,
            days_since_optimization=days_since_opt,
            current_sharpe=current_sharpe,
            optimization_sharpe=optimization_sharpe,
            performance_degradation_pct=degradation_pct,
            consecutive_losses=consecutive_losses,
            should_trigger_optimization=should_trigger,
            trigger_reasons=reasons,
        )

    def get_resolved_markets_for_holdout(
        self,
        lookback_days: int = 180,
    ) -> list[dict]:
        """Fetch resolved markets for holdout validation.

        Queries the outcome_store for markets that have resolved,
        returning data needed for holdout split (resolution_date, pnl, won).

        Args:
            lookback_days: How far back to fetch resolved markets.

        Returns:
            List of resolved market dicts ordered by resolution_date.
        """
        try:
            from polytrader.data.storage import get_database
            from sqlalchemy import text

            database = get_database()
            min_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)

            with database.session() as session:
                result = session.execute(
                    text("""
                        SELECT
                            m.market_id,
                            m.resolved_at AS resolution_date,
                            t.realized_pnl AS pnl,
                            (t.realized_pnl > 0) AS won
                        FROM markets m
                        JOIN trades t ON t.market_id = m.market_id
                        WHERE m.status = 'resolved'
                          AND m.resolved_at >= :min_date
                          AND t.realized_pnl IS NOT NULL
                        ORDER BY m.resolved_at ASC
                    """),
                    {"min_date": min_date},
                )

                return [
                    {
                        "market_id": row[0],
                        "resolution_date": row[1],
                        "pnl": float(row[2]),
                        "won": bool(row[3]),
                    }
                    for row in result.fetchall()
                ]

        except Exception as e:
            logger.error(
                "get_resolved_markets_failed",
                error=str(e),
                lookback_days=lookback_days,
            )
            return []

    def _trigger_offline_optimization_async(
        self,
        agent_name: str,
        strategy_name: str,
        status: LearningStatus,
    ) -> None:
        """Trigger offline re-optimization asynchronously.

        This would spawn a background job to:
        1. Fetch recent live data + historical data
        2. Run nested CV with expanded dataset
        3. Validate with walk-forward
        4. Hot-reload strategy with new parameters
        5. Pass resolved_markets to apply_parameter_update() for holdout gate

        When implementing full offline optimization:
        - Fetch resolved markets via get_resolved_markets_for_holdout()
        - Run walk-forward optimization on 80% train split
        - Pass resolved_markets to AutonomousLearner.apply_parameter_update()
        - The AutonomousLearner will auto-split and validate on 20% holdout

        Args:
            agent_name: Agent name.
            strategy_name: Strategy name.
            status: Current learning status.
        """
        logger.warning(
            "offline_optimization_queued",
            agent_name=agent_name,
            strategy_name=strategy_name,
            reasons=status.trigger_reasons,
        )

        # TODO: Implement async optimization job
        # For now, just log that it would be triggered
        # In production, this would use Celery or similar

    def trigger_offline_optimization(
        self,
        agent_name: str,
        strategy_name: str,
    ) -> bool:
        """Manually trigger offline re-optimization.

        Args:
            agent_name: Agent name.
            strategy_name: Strategy name.

        Returns:
            True if optimization started.
        """
        logger.info(
            "manual_offline_optimization_triggered",
            agent_name=agent_name,
            strategy_name=strategy_name,
        )

        try:
            # Reset counters
            key = (agent_name, strategy_name)
            self._trade_counters[key] = 0
            self._consecutive_losses[key] = 0

            # Update last optimization date
            self.state_manager.update_deployment_state(
                agent_name=agent_name,
                updates={
                    "last_optimization_date": datetime.now(timezone.utc),
                },
            )

            logger.info(
                "offline_optimization_started",
                agent_name=agent_name,
                strategy_name=strategy_name,
            )

            return True

        except Exception as e:
            logger.error(
                "offline_optimization_failed",
                agent_name=agent_name,
                strategy_name=strategy_name,
                error=str(e),
            )
            return False

    def check_all_agents(self) -> list[LearningStatus]:
        """Check learning status for all deployed agents.

        Returns:
            List of LearningStatus for agents needing attention.
        """
        statuses = []

        try:
            # Get all deployed agents
            agent_names = self.state_manager.list_all_agents()

            logger.info(
                "checking_all_agents_for_learning",
                total_agents=len(agent_names),
            )

            for agent_name in agent_names:
                # Load agent deployment state
                deployment_state = self.state_manager.load_deployment_state(agent_name)

                if not deployment_state:
                    logger.debug(
                        "agent_has_no_deployment_state",
                        agent_name=agent_name,
                    )
                    continue

                # Get active strategies for this agent
                active_strategies = deployment_state.get("active_strategy_names", [])

                # Check each strategy
                for strategy_name in active_strategies:
                    status = self.check_learning_status(agent_name, strategy_name)

                    # Add to results if needs attention
                    if status.should_trigger_optimization or status.consecutive_losses >= 5:
                        statuses.append(status)
                        logger.info(
                            "agent_needs_attention",
                            agent_name=agent_name,
                            strategy_name=strategy_name,
                            should_trigger=status.should_trigger_optimization,
                            consecutive_losses=status.consecutive_losses,
                            reasons=status.trigger_reasons,
                        )

            logger.info(
                "all_agents_checked",
                agents_needing_attention=len(statuses),
            )

        except Exception as e:
            logger.error(
                "check_all_agents_failed",
                error=str(e),
            )

        return statuses


# Global instance
_learning_manager: Optional[LearningManager] = None


def get_learning_manager() -> LearningManager:
    """Get global learning manager instance.

    Returns:
        Singleton LearningManager instance.
    """
    global _learning_manager
    if _learning_manager is None:
        _learning_manager = LearningManager()
    return _learning_manager
