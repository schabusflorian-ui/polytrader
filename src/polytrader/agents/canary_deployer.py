"""
Canary deployment system.

Handles gradual rollout of agents with performance monitoring and rollback capability.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from sqlalchemy import text

from polytrader.agents.autonomous_agent import AgentLifecycleStage
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
from polytrader.core.logging import get_logger
from polytrader.data.storage.database import get_engine

logger = get_logger(__name__)


class CanaryStatus(str, Enum):
    """Canary deployment status."""

    ACTIVE = "active"
    MONITORING = "monitoring"
    SUCCESS = "success"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


@dataclass
class CanaryConfig:
    """Configuration for canary deployment."""

    # Canary parameters
    canary_capital_pct: Decimal = Decimal("10.0")  # % of full capital
    canary_duration_hours: int = 24  # Monitoring period

    # Performance thresholds
    max_drawdown_pct: Decimal = Decimal("15.0")  # Rollback trigger
    min_sharpe_ratio: Decimal = Decimal("0.5")  # Minimum acceptable
    max_divergence_pct: Decimal = Decimal("50.0")  # Live vs backtest

    # Promotion criteria
    min_trades_for_promotion: int = 10
    stable_performance_hours: int = 12  # No issues for this long


@dataclass
class CanaryDeployment:
    """Canary deployment record."""

    id: Optional[int] = None
    agent_name: str = ""
    agent_version: str = ""
    deployment_time: Optional[datetime] = None
    status: CanaryStatus = CanaryStatus.ACTIVE

    # Capital
    canary_capital: Decimal = Decimal("0")
    full_capital: Decimal = Decimal("0")

    # Expected performance (from backtest)
    backtest_sharpe: Decimal = Decimal("0")

    # Actual performance
    live_sharpe: Optional[Decimal] = None
    max_drawdown: Optional[Decimal] = None
    total_trades: int = 0

    # Monitoring
    check_count: int = 0
    last_check_time: Optional[datetime] = None
    issues_detected: list[str] = None

    # Completion
    completion_time: Optional[datetime] = None
    promoted_to_live: bool = False
    rollback_reason: Optional[str] = None


class CanaryDeployer:
    """Canary deployment system."""

    def __init__(self, config: Optional[CanaryConfig] = None):
        """Initialize canary deployer.

        Args:
            config: Canary configuration.
        """
        self.config = config or CanaryConfig()
        self.engine = get_engine()

        # Active deployments (agent_name -> deployment)
        self._active_deployments: dict[str, CanaryDeployment] = {}

        # Load active deployments from database
        self._load_active_deployments()

    def deploy_canary(
        self,
        agent_name: str,
        agent_version: str,
        full_capital: Decimal,
        backtest_sharpe: Decimal,
        active_strategy_names: list[str],
        tournament_rank: Optional[int] = None,
    ) -> CanaryDeployment:
        """Deploy agent in canary mode.

        Args:
            agent_name: Name of agent.
            agent_version: Agent version.
            full_capital: Full capital if promoted to live.
            backtest_sharpe: Expected Sharpe from backtest.
            active_strategy_names: List of active strategies.
            tournament_rank: Tournament rank.

        Returns:
            CanaryDeployment record.
        """
        # Calculate canary capital
        canary_capital = full_capital * (self.config.canary_capital_pct / Decimal("100"))

        deployment = CanaryDeployment(
            agent_name=agent_name,
            agent_version=agent_version,
            deployment_time=datetime.now(timezone.utc),
            status=CanaryStatus.ACTIVE,
            canary_capital=canary_capital,
            full_capital=full_capital,
            backtest_sharpe=backtest_sharpe,
            issues_detected=[],
        )

        # Register agent in registry
        registry = get_autonomous_agent_registry()
        try:
            agent = registry.register_agent(
                name=agent_name,
                version=agent_version,
                strategy_names=active_strategy_names,
                initial_capital=canary_capital,
                lifecycle_stage=AgentLifecycleStage.CANARY,
            )

            # Store tournament info if available
            if tournament_rank:
                agent.tournament_rank = tournament_rank
                agent.save_state()

        except Exception as e:
            logger.error(
                "canary_deployment_failed",
                agent=agent_name,
                error=str(e),
                exc_info=True,
            )
            deployment.status = CanaryStatus.FAILED
            deployment.rollback_reason = f"Registration failed: {e}"

        # Persist deployment
        self._persist_deployment(deployment)
        self._active_deployments[agent_name] = deployment

        logger.info(
            "canary_deployed",
            agent=agent_name,
            canary_capital=float(canary_capital),
            full_capital=float(full_capital),
        )

        return deployment

    def check_canary_health(self, agent_name: str) -> tuple[bool, list[str]]:
        """Check health of canary deployment.

        Args:
            agent_name: Name of agent.

        Returns:
            Tuple of (is_healthy, issues).
        """
        if agent_name not in self._active_deployments:
            return False, ["Canary deployment not found"]

        deployment = self._active_deployments[agent_name]
        issues = []

        # Get agent from registry
        registry = get_autonomous_agent_registry()
        agent = registry.get_agent(agent_name)

        if not agent:
            issues.append("Agent not found in registry")
            return False, issues

        # Check max drawdown
        if agent.metrics.current_drawdown_pct >= self.config.max_drawdown_pct:
            issues.append(
                f"Drawdown {agent.metrics.current_drawdown_pct}% >= {self.config.max_drawdown_pct}%"
            )

        # Check Sharpe ratio (if available)
        if agent.metrics.sharpe_ratio_7d:
            if agent.metrics.sharpe_ratio_7d < self.config.min_sharpe_ratio:
                issues.append(
                    f"Sharpe {agent.metrics.sharpe_ratio_7d} < {self.config.min_sharpe_ratio}"
                )

            # Check divergence from backtest
            divergence_pct = (
                (deployment.backtest_sharpe - agent.metrics.sharpe_ratio_7d)
                / deployment.backtest_sharpe
                * Decimal("100")
            )

            if divergence_pct >= self.config.max_divergence_pct:
                issues.append(
                    f"Divergence {divergence_pct:.1f}% >= {self.config.max_divergence_pct}%"
                )

        # Update deployment record
        deployment.check_count += 1
        deployment.last_check_time = datetime.now(timezone.utc)
        deployment.live_sharpe = agent.metrics.sharpe_ratio_7d
        deployment.max_drawdown = agent.metrics.max_drawdown_pct
        deployment.total_trades = agent.metrics.total_trades
        deployment.issues_detected = issues

        is_healthy = len(issues) == 0

        if not is_healthy:
            deployment.status = CanaryStatus.MONITORING
            logger.warning(
                "canary_health_issues",
                agent=agent_name,
                issues=issues,
            )
        else:
            logger.debug(
                "canary_healthy",
                agent=agent_name,
                checks=deployment.check_count,
            )

        self._update_deployment(deployment)

        return is_healthy, issues

    def check_promotion_eligibility(self, agent_name: str) -> tuple[bool, str]:
        """Check if canary is ready for promotion to live.

        Args:
            agent_name: Name of agent.

        Returns:
            Tuple of (is_ready, reason).
        """
        if agent_name not in self._active_deployments:
            return False, "Canary deployment not found"

        deployment = self._active_deployments[agent_name]

        # Check duration
        if not deployment.deployment_time:
            return False, "Invalid deployment time"

        hours_deployed = (
            datetime.now(timezone.utc) - deployment.deployment_time
        ).total_seconds() / 3600

        if hours_deployed < self.config.canary_duration_hours:
            return False, f"Need {self.config.canary_duration_hours} hours (current: {hours_deployed:.1f})"

        # Check trades
        if deployment.total_trades < self.config.min_trades_for_promotion:
            return False, f"Need {self.config.min_trades_for_promotion} trades (current: {deployment.total_trades})"

        # Check for recent issues
        if deployment.issues_detected:
            return False, f"Recent issues: {', '.join(deployment.issues_detected)}"

        # Check status
        if deployment.status != CanaryStatus.ACTIVE:
            return False, f"Invalid status: {deployment.status.value}"

        return True, "Canary successful, ready for live deployment"

    def promote_to_live(self, agent_name: str) -> bool:
        """Promote canary to full live deployment.

        Args:
            agent_name: Name of agent.

        Returns:
            True if promoted successfully, False otherwise.
        """
        is_ready, reason = self.check_promotion_eligibility(agent_name)
        if not is_ready:
            logger.warning(
                "canary_promotion_blocked",
                agent=agent_name,
                reason=reason,
            )
            return False

        deployment = self._active_deployments[agent_name]

        # Get agent from registry
        registry = get_autonomous_agent_registry()
        agent = registry.get_agent(agent_name)

        if not agent:
            logger.error(
                "agent_not_found_for_promotion",
                agent=agent_name,
            )
            return False

        # Promote agent in registry
        success = registry.promote_agent(agent_name)
        if not success:
            logger.error(
                "registry_promotion_failed",
                agent=agent_name,
            )
            return False

        # Update deployment record
        deployment.status = CanaryStatus.SUCCESS
        deployment.completion_time = datetime.now(timezone.utc)
        deployment.promoted_to_live = True

        self._update_deployment(deployment)
        del self._active_deployments[agent_name]

        logger.info(
            "canary_promoted_to_live",
            agent=agent_name,
            duration_hours=(deployment.completion_time - deployment.deployment_time).total_seconds() / 3600,
            total_trades=deployment.total_trades,
        )

        return True

    def rollback_canary(self, agent_name: str, reason: str) -> bool:
        """Rollback canary deployment.

        Args:
            agent_name: Name of agent.
            reason: Reason for rollback.

        Returns:
            True if rolled back successfully, False otherwise.
        """
        if agent_name not in self._active_deployments:
            logger.warning(
                "canary_not_found_for_rollback",
                agent=agent_name,
            )
            return False

        deployment = self._active_deployments[agent_name]

        # Retire agent in registry
        registry = get_autonomous_agent_registry()
        success = registry.retire_agent(agent_name, reason=f"Canary rollback: {reason}")

        # Update deployment record
        deployment.status = CanaryStatus.ROLLED_BACK
        deployment.completion_time = datetime.now(timezone.utc)
        deployment.rollback_reason = reason

        self._update_deployment(deployment)
        del self._active_deployments[agent_name]

        logger.warning(
            "canary_rolled_back",
            agent=agent_name,
            reason=reason,
        )

        return True

    def check_all_canaries(self) -> dict[str, any]:
        """Check health of all active canary deployments.

        Returns:
            Dictionary with check results.
        """
        results = {
            "active_canaries": len(self._active_deployments),
            "healthy": 0,
            "unhealthy": 0,
            "promotions": [],
            "rollbacks": [],
        }

        for agent_name, deployment in list(self._active_deployments.items()):
            # Check health
            is_healthy, issues = self.check_canary_health(agent_name)

            if is_healthy:
                results["healthy"] += 1
            else:
                results["unhealthy"] += 1

            # Check for auto-rollback conditions
            if deployment.max_drawdown and deployment.max_drawdown >= self.config.max_drawdown_pct:
                self.rollback_canary(agent_name, f"Max drawdown exceeded: {deployment.max_drawdown}%")
                results["rollbacks"].append({
                    "agent": agent_name,
                    "reason": "max_drawdown",
                })
                continue

            # Check for auto-promotion
            is_ready, reason = self.check_promotion_eligibility(agent_name)
            if is_ready:
                success = self.promote_to_live(agent_name)
                if success:
                    results["promotions"].append({
                        "agent": agent_name,
                        "duration_hours": (datetime.now(timezone.utc) - deployment.deployment_time).total_seconds() / 3600,
                    })

        logger.info(
            "canary_check_complete",
            active=results["active_canaries"],
            healthy=results["healthy"],
            unhealthy=results["unhealthy"],
            promotions=len(results["promotions"]),
            rollbacks=len(results["rollbacks"]),
        )

        return results

    def _persist_deployment(self, deployment: CanaryDeployment) -> None:
        """Persist canary deployment to database."""
        with self.engine.connect() as conn:
            result = conn.execute(
                text("""
                    INSERT INTO agent_deployment_history (
                        agent_name, deployment_time, action, from_stage, to_stage,
                        action_reason, triggered_by, agent_version,
                        sharpe_at_deployment, capital_before, capital_after,
                        passed_safety_gates, metadata
                    ) VALUES (
                        :agent_name, :deployment_time, 'promote', 'PAPER', 'CANARY',
                        'Tournament winner deployed to canary', 'canary_deployer', :agent_version,
                        :sharpe, 0, :capital,
                        TRUE, :metadata
                    ) RETURNING id
                """),
                {
                    "agent_name": deployment.agent_name,
                    "deployment_time": deployment.deployment_time,
                    "agent_version": deployment.agent_version,
                    "sharpe": deployment.backtest_sharpe,
                    "capital": deployment.canary_capital,
                    "metadata": {
                        "canary_status": deployment.status.value,
                        "full_capital": str(deployment.full_capital),
                        "backtest_sharpe": str(deployment.backtest_sharpe),
                    },
                },
            )
            row = result.fetchone()
            if row:
                deployment.id = row[0]
            conn.commit()

    def _update_deployment(self, deployment: CanaryDeployment) -> None:
        """Update canary deployment in database."""
        with self.engine.connect() as conn:
            conn.execute(
                text("""
                    UPDATE agent_deployment_history
                    SET metadata = :metadata
                    WHERE id = :id
                """),
                {
                    "id": deployment.id,
                    "metadata": {
                        "canary_status": deployment.status.value,
                        "full_capital": str(deployment.full_capital),
                        "backtest_sharpe": str(deployment.backtest_sharpe),
                        "live_sharpe": str(deployment.live_sharpe) if deployment.live_sharpe else None,
                        "max_drawdown": str(deployment.max_drawdown) if deployment.max_drawdown else None,
                        "total_trades": deployment.total_trades,
                        "check_count": deployment.check_count,
                        "last_check_time": deployment.last_check_time.isoformat() if deployment.last_check_time else None,
                        "issues_detected": deployment.issues_detected,
                        "completion_time": deployment.completion_time.isoformat() if deployment.completion_time else None,
                        "promoted_to_live": deployment.promoted_to_live,
                        "rollback_reason": deployment.rollback_reason,
                    },
                },
            )
            conn.commit()

    def _load_active_deployments(self) -> None:
        """Load active canary deployments from database."""
        with self.engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT * FROM agent_deployment_history
                    WHERE action = 'promote'
                      AND to_stage = 'CANARY'
                      AND deployment_time >= NOW() - INTERVAL '7 days'
                    ORDER BY deployment_time DESC
                """)
            )

            for row in result.fetchall():
                row_dict = dict(row._mapping)
                metadata = row_dict.get("metadata", {}) or {}

                # Only load if not completed
                if metadata.get("completion_time"):
                    continue

                deployment = CanaryDeployment(
                    id=row_dict["id"],
                    agent_name=row_dict["agent_name"],
                    agent_version=row_dict["agent_version"] or "unknown",
                    deployment_time=row_dict["deployment_time"],
                    status=CanaryStatus(metadata.get("canary_status", "active")),
                    canary_capital=Decimal(str(row_dict["capital_after"] or 0)),
                    full_capital=Decimal(metadata.get("full_capital", "0")),
                    backtest_sharpe=Decimal(metadata.get("backtest_sharpe", "0")),
                    live_sharpe=Decimal(metadata["live_sharpe"]) if metadata.get("live_sharpe") else None,
                    max_drawdown=Decimal(metadata["max_drawdown"]) if metadata.get("max_drawdown") else None,
                    total_trades=metadata.get("total_trades", 0),
                    check_count=metadata.get("check_count", 0),
                    issues_detected=metadata.get("issues_detected", []),
                )

                self._active_deployments[deployment.agent_name] = deployment

        logger.info(
            "canary_deployments_loaded",
            count=len(self._active_deployments),
        )
