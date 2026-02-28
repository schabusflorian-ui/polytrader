"""
Risk Monitor.

Real-time risk monitoring and alerting.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from polytrader.execution.polymarket.execution_service import PolymarketExecutionService

from polytrader.core.account_service import AccountService
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.risk.polymarket.risk_policy import RiskPolicy, RiskPolicyManager
from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer
from polytrader.risk.polymarket.max_drawdown_protector import MaximumDrawdownProtector

logger = get_logger(__name__)


@dataclass
class RiskMetrics:
    """Current risk metrics."""

    timestamp: datetime
    """Timestamp of metrics."""

    portfolio_exposure: Decimal
    """Total portfolio exposure."""

    portfolio_exposure_pct: float
    """Portfolio exposure as percentage of limit."""

    current_drawdown: float
    """Current drawdown (0.0 to 1.0)."""

    drawdown_status: str
    """Drawdown protection status."""

    account_equity: Decimal
    """Current account equity."""

    position_count: int
    """Number of active positions."""

    category_exposures: dict[str, Decimal] = field(default_factory=dict)
    """Exposure by category."""

    risk_limit_utilization: dict[str, float] = field(default_factory=dict)
    """Risk limit utilization (0.0 to 1.0)."""


class RiskMonitor:
    """Real-time risk monitoring.

    Monitors risk metrics continuously and provides alerts on threshold breaches.
    """

    def __init__(
        self,
        policy_manager: Optional[RiskPolicyManager] = None,
        risk_enforcer: Optional[RiskEnforcer] = None,
        drawdown_protector: Optional[MaximumDrawdownProtector] = None,
        account_service: Optional[AccountService] = None,
        database: Optional[Database] = None,
        account_id: str = "default",
        execution_service: Optional["PolymarketExecutionService"] = None,
    ):
        """Initialize risk monitor.

        Args:
            policy_manager: Risk policy manager (creates default if None).
            risk_enforcer: Risk enforcer (creates default if None).
            drawdown_protector: Drawdown protector (creates default if None).
            account_service: Account service (creates default if None).
            database: Database instance (uses global if None).
            account_id: Account identifier.
            execution_service: Execution service for drawdown protection.
        """
        self.policy_manager = policy_manager or RiskPolicyManager()
        self.risk_enforcer = risk_enforcer or RiskEnforcer(
            policy_manager=self.policy_manager, database=database
        )
        self.drawdown_protector = drawdown_protector or MaximumDrawdownProtector(
            database=database,
            account_id=account_id,
            execution_service=execution_service,
        )
        self.account_service = account_service or AccountService(database=database)
        self.database = database or get_database()
        self.account_id = account_id

    def get_current_metrics(self) -> RiskMetrics:
        """Get current risk metrics.

        Returns:
            RiskMetrics with current risk state.
        """
        policy = self.policy_manager.get_active_policy()

        # Get account equity
        try:
            account = self.account_service.get_account(self.account_id)
            equity = account.equity
        except (ValueError, KeyError, AttributeError) as e:
            logger.warning("account_equity_retrieval_failed", account_id=self.account_id, error=str(e))
            equity = Decimal("0")

        # Calculate portfolio exposure
        portfolio_exposure = self.risk_enforcer._calculate_portfolio_exposure(self.account_id)
        portfolio_exposure_pct = float(portfolio_exposure / policy.max_portfolio_exposure) if policy.max_portfolio_exposure > 0 else 0.0

        # Get drawdown status
        drawdown_state = self.drawdown_protector.get_status()
        current_drawdown = drawdown_state.current_drawdown
        drawdown_status = drawdown_state.status.value

        # Count positions
        with self.database.session() as session:
            from polytrader.data.storage.repositories import PositionRepository

            position_repo = PositionRepository(session)
            positions = position_repo.get_all_active_positions()
            position_count = len(positions)

        # Calculate category exposures
        category_exposures = {}
        with self.database.session() as session:
            from polytrader.data.storage.models import PositionModel, MarketModel

            categories = (
                session.query(MarketModel.category)
                .join(PositionModel, MarketModel.id == PositionModel.market_id)
                .distinct()
                .all()
            )

            for (category,) in categories:
                if category:
                    category_exposures[category] = self.risk_enforcer._calculate_category_exposure(
                        category, self.account_id
                    )

        # Calculate risk limit utilization
        risk_limit_utilization = {
            "portfolio_exposure": portfolio_exposure_pct,
            "drawdown": current_drawdown / policy.max_drawdown_threshold if policy.max_drawdown_threshold > 0 else 0.0,
        }

        return RiskMetrics(
            timestamp=datetime.now(timezone.utc),
            portfolio_exposure=portfolio_exposure,
            portfolio_exposure_pct=portfolio_exposure_pct,
            current_drawdown=current_drawdown,
            drawdown_status=drawdown_status,
            account_equity=equity,
            position_count=position_count,
            category_exposures=category_exposures,
            risk_limit_utilization=risk_limit_utilization,
        )

    def check_thresholds(self, metrics: Optional[RiskMetrics] = None) -> list[str]:
        """Check risk thresholds and return alerts.

        Args:
            metrics: Risk metrics (calculates if None).

        Returns:
            List of alert messages.
        """
        if metrics is None:
            metrics = self.get_current_metrics()

        alerts = []
        policy = self.policy_manager.get_active_policy()

        # Check portfolio exposure
        if metrics.portfolio_exposure_pct > 0.9:
            alerts.append(
                f"Portfolio exposure at {metrics.portfolio_exposure_pct:.1%} of limit"
            )
        elif metrics.portfolio_exposure_pct > 1.0:
            alerts.append(
                f"CRITICAL: Portfolio exposure exceeds limit by {(metrics.portfolio_exposure_pct - 1.0) * 100:.1f}%"
            )

        # Check drawdown
        if metrics.current_drawdown > policy.max_drawdown_threshold * 0.9:
            alerts.append(
                f"Drawdown at {metrics.current_drawdown:.1%} (threshold: {policy.max_drawdown_threshold:.1%})"
            )
        if metrics.current_drawdown > policy.max_drawdown_threshold:
            alerts.append(
                f"CRITICAL: Drawdown exceeds threshold by {(metrics.current_drawdown - policy.max_drawdown_threshold) * 100:.1f}%"
            )

        # Check account equity
        if metrics.account_equity < policy.min_account_equity:
            alerts.append(
                f"CRITICAL: Account equity ({metrics.account_equity}) below minimum ({policy.min_account_equity})"
            )

        # Check category exposures
        for category, exposure in metrics.category_exposures.items():
            category_limit = policy.get_category_limit(category)
            if exposure > category_limit * Decimal("0.9"):
                utilization = float(exposure / category_limit)
                alerts.append(
                    f"Category '{category}' exposure at {utilization:.1%} of limit"
                )

        return alerts

    def monitor(self) -> tuple[RiskMetrics, list[str]]:
        """Monitor risk and return metrics with alerts.

        Returns:
            Tuple of (RiskMetrics, list of alerts).
        """
        metrics = self.get_current_metrics()
        alerts = self.check_thresholds(metrics)

        if alerts:
            logger.warning("risk_threshold_alerts", alerts=alerts, account_id=self.account_id)

        return metrics, alerts

    def get_recent_violations(self, hours: int = 24) -> list[dict]:
        """Get recent risk violations.

        Args:
            hours: Number of hours to look back.

        Returns:
            List of violation dictionaries.
        """
        from polytrader.risk.polymarket.risk_auditor import RiskAuditor

        auditor = RiskAuditor(
            policy_manager=self.policy_manager,
            risk_enforcer=self.risk_enforcer,
            database=self.database,
            account_id=self.account_id,
        )

        report = auditor.audit_system()

        # Convert findings to violations
        violations = [
            {
                "type": finding.type,
                "severity": finding.severity,
                "description": finding.description,
                "position_id": finding.position_id,
                "market_id": finding.market_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            for finding in report.findings
        ]

        return violations
