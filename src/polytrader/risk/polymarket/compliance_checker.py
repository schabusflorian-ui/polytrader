"""
Risk Compliance Checker.

Checks compliance with risk policies in real-time.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.account_service import AccountService
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.risk.polymarket.risk_policy import RiskPolicy, RiskPolicyManager
from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer

logger = get_logger(__name__)


@dataclass
class ComplianceStatus:
    """Compliance status."""

    compliant: bool
    """Whether system is compliant."""

    violations: list[str] = None
    """List of violations (if any)."""

    timestamp: datetime = None
    """Timestamp of check."""

    def __post_init__(self):
        """Initialize fields."""
        if self.violations is None:
            self.violations = []
        if self.timestamp is None:
            self.timestamp = datetime.now(timezone.utc)


class ComplianceChecker:
    """Checks compliance with risk policies."""

    def __init__(
        self,
        policy_manager: Optional[RiskPolicyManager] = None,
        risk_enforcer: Optional[RiskEnforcer] = None,
        account_service: Optional[AccountService] = None,
        database: Optional[Database] = None,
        account_id: str = "default",
    ):
        """Initialize compliance checker.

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

    def check_compliance(self) -> ComplianceStatus:
        """Check compliance with risk policies.

        Returns:
            ComplianceStatus with compliance state.
        """
        violations = []
        policy = self.policy_manager.get_active_policy()

        # Check portfolio exposure
        total_exposure = self.risk_enforcer._calculate_portfolio_exposure(self.account_id)
        if total_exposure > policy.max_portfolio_exposure:
            violations.append(
                f"Portfolio exposure ({total_exposure}) exceeds limit ({policy.max_portfolio_exposure})"
            )

        # Check account equity
        try:
            account = self.account_service.get_account(self.account_id)
            if account.equity < policy.min_account_equity:
                violations.append(
                    f"Account equity ({account.equity}) below minimum ({policy.min_account_equity})"
                )
        except Exception as e:
            logger.warning("failed_to_check_account_equity", error=str(e))

        # Check positions
        with self.database.session() as session:
            from polytrader.data.storage.repositories import PositionRepository

            position_repo = PositionRepository(session)
            positions = position_repo.get_all_active_positions()

            for position in positions:
                position_size = abs(position.quantity)
                if position_size > policy.max_position_size:
                    violations.append(
                        f"Position {position.id} size ({position_size}) exceeds limit ({policy.max_position_size})"
                    )

        return ComplianceStatus(
            compliant=len(violations) == 0,
            violations=violations,
        )

    def get_compliance_score(self) -> float:
        """Get compliance score (0.0 to 1.0).

        Returns:
            Compliance score.
        """
        status = self.check_compliance()
        if status.compliant:
            return 1.0

        # Simple scoring: reduce by 0.1 per violation
        score = max(0.0, 1.0 - (len(status.violations) * 0.1))
        return score
