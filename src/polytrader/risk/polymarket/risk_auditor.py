"""
Risk Auditor.

Automated risk auditing to verify compliance with risk policies across the system.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.account_service import AccountService
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, PositionRepository, get_database
from polytrader.risk.polymarket.risk_policy import RiskPolicy, RiskPolicyManager
from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer

logger = get_logger(__name__)


@dataclass
class RiskFinding:
    """Risk audit finding."""

    type: str
    """Finding type: 'limit_violation', 'calculation_error', 'policy_violation', etc."""

    severity: str
    """Severity: 'critical', 'warning', 'info'."""

    description: str
    """Finding description."""

    position_id: Optional[str] = None
    """Position ID if finding relates to a position."""

    market_id: Optional[str] = None
    """Market ID if finding relates to a market."""

    limit_exceeded: Optional[str] = None
    """Name of limit that was exceeded."""

    actual_value: Optional[Decimal | float] = None
    """Actual value that violated limit."""

    limit_value: Optional[Decimal | float] = None
    """Limit value that was exceeded."""

    recommendation: Optional[str] = None
    """Recommendation for fixing the issue."""


@dataclass
class RiskAuditReport:
    """Risk audit report."""

    audit_time: datetime
    """Time when audit was performed."""

    findings: list[RiskFinding] = field(default_factory=list)
    """List of audit findings."""

    compliance_score: float = 1.0
    """Compliance score (0.0 to 1.0, 1.0 = fully compliant)."""

    total_positions_checked: int = 0
    """Total number of positions checked."""

    total_violations: int = 0
    """Total number of violations found."""

    critical_violations: int = 0
    """Number of critical violations."""

    warning_violations: int = 0
    """Number of warning violations."""

    def calculate_compliance_score(self) -> float:
        """Calculate compliance score based on findings.

        Returns:
            Compliance score (0.0 to 1.0).
        """
        if not self.findings:
            return 1.0

        # Weight by severity
        critical_weight = 10.0
        warning_weight = 2.0
        info_weight = 0.5

        total_penalty = 0.0
        for finding in self.findings:
            if finding.severity == "critical":
                total_penalty += critical_weight
            elif finding.severity == "warning":
                total_penalty += warning_weight
            else:
                total_penalty += info_weight

        # Normalize to [0, 1]
        max_penalty = len(self.findings) * critical_weight
        if max_penalty == 0:
            return 1.0

        score = max(0.0, 1.0 - (total_penalty / max_penalty))
        return score


class RiskAuditor:
    """Automated risk auditor.

    Audits risk management across the system to verify compliance with risk policies.
    """

    def __init__(
        self,
        policy_manager: Optional[RiskPolicyManager] = None,
        risk_enforcer: Optional[RiskEnforcer] = None,
        account_service: Optional[AccountService] = None,
        database: Optional[Database] = None,
        account_id: str = "default",
    ):
        """Initialize risk auditor.

        Args:
            policy_manager: Risk policy manager (creates default if None).
            risk_enforcer: Risk enforcer (creates default if None).
            account_service: Account service (creates default if None).
            database: Database instance (uses global if None).
            account_id: Account identifier.
        """
        self.policy_manager = policy_manager or RiskPolicyManager()
        self.risk_enforcer = risk_enforcer or RiskEnforcer(
            policy_manager=self.policy_manager, database=database
        )
        self.account_service = account_service or AccountService(database=database)
        self.database = database or get_database()
        self.account_id = account_id

    def audit_system(self) -> RiskAuditReport:
        """Perform comprehensive risk audit.

        Returns:
            RiskAuditReport with findings and compliance score.
        """
        logger.info("risk_audit_started", account_id=self.account_id)

        findings = []
        policy = self.policy_manager.get_active_policy()

        # 1. Audit positions
        position_findings = self._audit_positions(policy)
        findings.extend(position_findings)

        # 2. Audit portfolio exposure
        exposure_findings = self._audit_portfolio_exposure(policy)
        findings.extend(exposure_findings)

        # 3. Audit category exposure
        category_findings = self._audit_category_exposure(policy)
        findings.extend(category_findings)

        # 4. Audit account equity
        equity_findings = self._audit_account_equity(policy)
        findings.extend(equity_findings)

        # 5. Audit drawdown
        drawdown_findings = self._audit_drawdown(policy)
        findings.extend(drawdown_findings)

        # Count violations
        critical_violations = sum(1 for f in findings if f.severity == "critical")
        warning_violations = sum(1 for f in findings if f.severity == "warning")

        # Count positions checked
        with self.database.session() as session:
            position_repo = PositionRepository(session)
            total_positions = len(position_repo.get_all_active_positions())

        # Create report
        report = RiskAuditReport(
            audit_time=datetime.now(timezone.utc),
            findings=findings,
            total_positions_checked=total_positions,
            total_violations=len(findings),
            critical_violations=critical_violations,
            warning_violations=warning_violations,
        )

        # Calculate compliance score
        report.compliance_score = report.calculate_compliance_score()

        logger.info(
            "risk_audit_completed",
            account_id=self.account_id,
            total_findings=len(findings),
            critical_violations=critical_violations,
            warning_violations=warning_violations,
            compliance_score=report.compliance_score,
        )

        return report

    def _audit_positions(self, policy: RiskPolicy) -> list[RiskFinding]:
        """Audit all positions for limit violations.

        Args:
            policy: Risk policy.

        Returns:
            List of findings.
        """
        findings = []

        with self.database.session() as session:
            position_repo = PositionRepository(session)
            positions = position_repo.get_all_active_positions()

            for position in positions:
                # Check position size
                position_size = abs(position.quantity)
                if position_size > policy.max_position_size:
                    findings.append(
                        RiskFinding(
                            type="limit_violation",
                            severity="critical",
                            description=f"Position size exceeds maximum",
                            position_id=position.id,
                            market_id=position.market_id,
                            limit_exceeded="max_position_size",
                            actual_value=position_size,
                            limit_value=policy.max_position_size,
                            recommendation=f"Reduce position size to {policy.max_position_size} or less",
                        )
                    )

        return findings

    def _audit_portfolio_exposure(self, policy: RiskPolicy) -> list[RiskFinding]:
        """Audit portfolio exposure.

        Args:
            policy: Risk policy.

        Returns:
            List of findings.
        """
        findings = []

        total_exposure = self.risk_enforcer._calculate_portfolio_exposure(self.account_id)

        if total_exposure > policy.max_portfolio_exposure:
            findings.append(
                RiskFinding(
                    type="limit_violation",
                    severity="critical",
                    description="Portfolio exposure exceeds maximum",
                    limit_exceeded="max_portfolio_exposure",
                    actual_value=total_exposure,
                    limit_value=policy.max_portfolio_exposure,
                    recommendation=f"Reduce portfolio exposure to {policy.max_portfolio_exposure} or less",
                )
            )

        return findings

    def _audit_category_exposure(self, policy: RiskPolicy) -> list[RiskFinding]:
        """Audit category exposure.

        Args:
            policy: Risk policy.

        Returns:
            List of findings.
        """
        findings = []

        # Get all categories with positions
        with self.database.session() as session:
            from polytrader.data.storage.models import PositionModel, MarketModel

            categories = (
                session.query(MarketModel.category)
                .join(PositionModel, MarketModel.id == PositionModel.market_id)
                .distinct()
                .all()
            )

            for (category,) in categories:
                if not category:
                    continue

                category_exposure = self.risk_enforcer._calculate_category_exposure(
                    category, self.account_id
                )
                category_limit = policy.get_category_limit(category)

                if category_exposure > category_limit:
                    findings.append(
                        RiskFinding(
                            type="limit_violation",
                            severity="warning",
                            description=f"Category exposure exceeds limit for category: {category}",
                            limit_exceeded="max_category_exposure",
                            actual_value=category_exposure,
                            limit_value=category_limit,
                            recommendation=f"Reduce {category} exposure to {category_limit} or less",
                        )
                    )

        return findings

    def _audit_account_equity(self, policy: RiskPolicy) -> list[RiskFinding]:
        """Audit account equity.

        Args:
            policy: Risk policy.

        Returns:
            List of findings.
        """
        findings = []

        try:
            account = self.account_service.get_account(self.account_id)
            equity = account.equity

            if equity < policy.min_account_equity:
                findings.append(
                    RiskFinding(
                        type="limit_violation",
                        severity="critical",
                        description="Account equity below minimum",
                        limit_exceeded="min_account_equity",
                        actual_value=equity,
                        limit_value=policy.min_account_equity,
                        recommendation=f"Increase account equity to {policy.min_account_equity} or more",
                    )
                )
        except Exception as e:
            logger.warning("failed_to_audit_account_equity", error=str(e))

        return findings

    def _audit_drawdown(self, policy: RiskPolicy) -> list[RiskFinding]:
        """Audit drawdown.

        Args:
            policy: Risk policy.

        Returns:
            List of findings.
        """
        findings = []

        try:
            account = self.account_service.get_account(self.account_id)
            equity = account.equity

            # Use risk enforcer's drawdown protection if available
            if self.risk_enforcer.risk_manager:
                drawdown_state = self.risk_enforcer.risk_manager.drawdown_protection.update_equity(
                    equity
                )

                if drawdown_state.current_drawdown > policy.max_drawdown_threshold:
                    findings.append(
                        RiskFinding(
                            type="limit_violation",
                            severity="critical",
                            description="Drawdown exceeds maximum threshold",
                            limit_exceeded="max_drawdown_threshold",
                            actual_value=drawdown_state.current_drawdown,
                            limit_value=policy.max_drawdown_threshold,
                            recommendation="Reduce positions or wait for recovery",
                        )
                    )
        except Exception as e:
            logger.warning("failed_to_audit_drawdown", error=str(e))

        return findings
