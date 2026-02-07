"""
Deployment gatekeeper.

Performs safety checks before allowing tournament winners to be deployed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Optional

from polytrader.backtest.bias_detection import BiasDetectionResult
from polytrader.backtest.results import BacktestResult
from polytrader.backtest.walk_forward import WalkForwardResult
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class SafetyCheckResult(str, Enum):
    """Safety check result types."""

    PASS = "pass"
    FAIL = "fail"
    WARNING = "warning"


@dataclass
class SafetyCheck:
    """Individual safety check result."""

    name: str
    result: SafetyCheckResult
    value: Optional[float] = None
    threshold: Optional[float] = None
    message: str = ""


@dataclass
class DeploymentConfig:
    """Configuration for deployment safety checks."""

    # Performance thresholds
    min_sharpe: Decimal = Decimal("0.5")
    min_trades: int = 30
    min_win_rate: Decimal = Decimal("0.40")

    # Overfitting detection
    max_overfitting_score: Decimal = Decimal("1.5")  # From walk-forward
    min_parameter_stability: Decimal = Decimal("0.6")

    # Risk limits
    max_drawdown: Decimal = Decimal("25.0")  # Max acceptable drawdown %
    min_profit_factor: Decimal = Decimal("1.2")

    # Bias detection
    allow_lookahead_bias: bool = False
    allow_survivorship_bias: bool = False
    allow_data_snooping: bool = False


@dataclass
class DeploymentCandidate:
    """Candidate agent for deployment from tournament."""

    agent_name: str
    agent_version: str
    strategy_names: list[str]
    tournament_rank: int
    tournament_id: str

    # Performance metrics
    backtest_result: BacktestResult
    walk_forward_result: Optional[WalkForwardResult] = None
    bias_detection: Optional[BiasDetectionResult] = None

    # Composite score from tournament
    composite_score: Decimal = Decimal("0")


@dataclass
class DeploymentDecision:
    """Decision from deployment gatekeeper."""

    candidate: DeploymentCandidate
    approved: bool
    safety_checks: list[SafetyCheck] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    reason: str = ""

    # Capital allocation if approved
    allocated_capital: Decimal = Decimal("0")
    deployment_mode: str = "paper"  # 'paper', 'canary', 'live'


class DeploymentGatekeeper:
    """Gatekeeper for deployment safety checks."""

    def __init__(self, config: Optional[DeploymentConfig] = None):
        """Initialize deployment gatekeeper.

        Args:
            config: Deployment configuration.
        """
        self.config = config or DeploymentConfig()

    def evaluate_deployment(
        self,
        candidate: DeploymentCandidate,
        total_capital: Decimal = Decimal("100000"),
    ) -> DeploymentDecision:
        """Evaluate if candidate should be deployed.

        Args:
            candidate: Deployment candidate to evaluate.
            total_capital: Total capital available.

        Returns:
            DeploymentDecision.
        """
        logger.info(
            "evaluating_deployment_candidate",
            agent=candidate.agent_name,
            rank=candidate.tournament_rank,
        )

        safety_checks = []
        warnings = []

        # Check 1: Minimum Sharpe ratio
        sharpe_check = self._check_sharpe(candidate)
        safety_checks.append(sharpe_check)

        # Check 2: Minimum trades
        trades_check = self._check_trades(candidate)
        safety_checks.append(trades_check)

        # Check 3: Win rate
        win_rate_check = self._check_win_rate(candidate)
        safety_checks.append(win_rate_check)

        # Check 4: Max drawdown
        drawdown_check = self._check_drawdown(candidate)
        safety_checks.append(drawdown_check)

        # Check 5: Profit factor
        profit_factor_check = self._check_profit_factor(candidate)
        safety_checks.append(profit_factor_check)

        # Check 6: Overfitting (if walk-forward available)
        if candidate.walk_forward_result:
            overfitting_check = self._check_overfitting(candidate)
            safety_checks.append(overfitting_check)

        # Check 7: Bias detection (if available)
        if candidate.bias_detection:
            bias_check = self._check_bias(candidate)
            safety_checks.append(bias_check)

        # Determine if approved
        failed_checks = [c for c in safety_checks if c.result == SafetyCheckResult.FAIL]
        warning_checks = [c for c in safety_checks if c.result == SafetyCheckResult.WARNING]

        approved = len(failed_checks) == 0

        if warning_checks:
            warnings.extend([c.message for c in warning_checks])

        # Determine capital allocation and deployment mode
        if approved:
            allocated_capital, deployment_mode = self._calculate_allocation(
                candidate, total_capital
            )
        else:
            allocated_capital = Decimal("0")
            deployment_mode = "rejected"

        # Build reason
        if approved:
            reason = f"All safety checks passed. Deploying to {deployment_mode}."
        else:
            reason = f"Failed {len(failed_checks)} safety checks: {', '.join([c.name for c in failed_checks])}"

        decision = DeploymentDecision(
            candidate=candidate,
            approved=approved,
            safety_checks=safety_checks,
            warnings=warnings,
            reason=reason,
            allocated_capital=allocated_capital,
            deployment_mode=deployment_mode,
        )

        logger.info(
            "deployment_evaluation_complete",
            agent=candidate.agent_name,
            approved=approved,
            failed_checks=len(failed_checks),
            warnings=len(warnings),
            mode=deployment_mode,
        )

        return decision

    def _check_sharpe(self, candidate: DeploymentCandidate) -> SafetyCheck:
        """Check Sharpe ratio."""
        sharpe = candidate.backtest_result.sharpe_ratio

        if sharpe >= float(self.config.min_sharpe):
            return SafetyCheck(
                name="sharpe_ratio",
                result=SafetyCheckResult.PASS,
                value=sharpe,
                threshold=float(self.config.min_sharpe),
                message=f"Sharpe {sharpe:.2f} >= {self.config.min_sharpe}",
            )
        else:
            return SafetyCheck(
                name="sharpe_ratio",
                result=SafetyCheckResult.FAIL,
                value=sharpe,
                threshold=float(self.config.min_sharpe),
                message=f"Sharpe {sharpe:.2f} < {self.config.min_sharpe}",
            )

    def _check_trades(self, candidate: DeploymentCandidate) -> SafetyCheck:
        """Check minimum trades."""
        trades = candidate.backtest_result.total_trades

        if trades >= self.config.min_trades:
            return SafetyCheck(
                name="min_trades",
                result=SafetyCheckResult.PASS,
                value=float(trades),
                threshold=float(self.config.min_trades),
                message=f"{trades} trades >= {self.config.min_trades}",
            )
        else:
            return SafetyCheck(
                name="min_trades",
                result=SafetyCheckResult.FAIL,
                value=float(trades),
                threshold=float(self.config.min_trades),
                message=f"{trades} trades < {self.config.min_trades}",
            )

    def _check_win_rate(self, candidate: DeploymentCandidate) -> SafetyCheck:
        """Check win rate."""
        win_rate = candidate.backtest_result.win_rate

        if win_rate >= float(self.config.min_win_rate):
            return SafetyCheck(
                name="win_rate",
                result=SafetyCheckResult.PASS,
                value=win_rate,
                threshold=float(self.config.min_win_rate),
                message=f"Win rate {win_rate:.2%} >= {self.config.min_win_rate:.2%}",
            )
        else:
            return SafetyCheck(
                name="win_rate",
                result=SafetyCheckResult.WARNING,
                value=win_rate,
                threshold=float(self.config.min_win_rate),
                message=f"Win rate {win_rate:.2%} < {self.config.min_win_rate:.2%}",
            )

    def _check_drawdown(self, candidate: DeploymentCandidate) -> SafetyCheck:
        """Check maximum drawdown."""
        drawdown = candidate.backtest_result.max_drawdown

        if drawdown <= float(self.config.max_drawdown):
            return SafetyCheck(
                name="max_drawdown",
                result=SafetyCheckResult.PASS,
                value=drawdown,
                threshold=float(self.config.max_drawdown),
                message=f"Max drawdown {drawdown:.1f}% <= {self.config.max_drawdown}%",
            )
        else:
            return SafetyCheck(
                name="max_drawdown",
                result=SafetyCheckResult.FAIL,
                value=drawdown,
                threshold=float(self.config.max_drawdown),
                message=f"Max drawdown {drawdown:.1f}% > {self.config.max_drawdown}%",
            )

    def _check_profit_factor(self, candidate: DeploymentCandidate) -> SafetyCheck:
        """Check profit factor."""
        profit_factor = candidate.backtest_result.profit_factor

        if profit_factor >= float(self.config.min_profit_factor):
            return SafetyCheck(
                name="profit_factor",
                result=SafetyCheckResult.PASS,
                value=profit_factor,
                threshold=float(self.config.min_profit_factor),
                message=f"Profit factor {profit_factor:.2f} >= {self.config.min_profit_factor}",
            )
        else:
            return SafetyCheck(
                name="profit_factor",
                result=SafetyCheckResult.WARNING,
                value=profit_factor,
                threshold=float(self.config.min_profit_factor),
                message=f"Profit factor {profit_factor:.2f} < {self.config.min_profit_factor}",
            )

    def _check_overfitting(self, candidate: DeploymentCandidate) -> SafetyCheck:
        """Check overfitting score from walk-forward validation."""
        if not candidate.walk_forward_result:
            return SafetyCheck(
                name="overfitting",
                result=SafetyCheckResult.WARNING,
                message="No walk-forward validation available",
            )

        overfitting_score = candidate.walk_forward_result.overfitting_score

        if overfitting_score <= float(self.config.max_overfitting_score):
            return SafetyCheck(
                name="overfitting",
                result=SafetyCheckResult.PASS,
                value=float(overfitting_score),
                threshold=float(self.config.max_overfitting_score),
                message=f"Overfitting score {overfitting_score:.2f} <= {self.config.max_overfitting_score}",
            )
        else:
            return SafetyCheck(
                name="overfitting",
                result=SafetyCheckResult.FAIL,
                value=float(overfitting_score),
                threshold=float(self.config.max_overfitting_score),
                message=f"Overfitting score {overfitting_score:.2f} > {self.config.max_overfitting_score}",
            )

    def _check_bias(self, candidate: DeploymentCandidate) -> SafetyCheck:
        """Check for bias issues."""
        if not candidate.bias_detection:
            return SafetyCheck(
                name="bias_detection",
                result=SafetyCheckResult.WARNING,
                message="No bias detection available",
            )

        bias = candidate.bias_detection
        issues = []

        if bias.has_lookahead_bias and not self.config.allow_lookahead_bias:
            issues.append("lookahead bias")

        if bias.has_survivorship_bias and not self.config.allow_survivorship_bias:
            issues.append("survivorship bias")

        if bias.has_data_snooping and not self.config.allow_data_snooping:
            issues.append("data snooping")

        if issues:
            return SafetyCheck(
                name="bias_detection",
                result=SafetyCheckResult.FAIL,
                message=f"Bias issues detected: {', '.join(issues)}",
            )
        else:
            return SafetyCheck(
                name="bias_detection",
                result=SafetyCheckResult.PASS,
                message="No bias issues detected",
            )

    def _calculate_allocation(
        self,
        candidate: DeploymentCandidate,
        total_capital: Decimal,
    ) -> tuple[Decimal, str]:
        """Calculate capital allocation and deployment mode.

        Args:
            candidate: Deployment candidate.
            total_capital: Total capital available.

        Returns:
            Tuple of (allocated_capital, deployment_mode).
        """
        rank = candidate.tournament_rank

        if rank <= 3:
            # Top 3: Deploy to canary with 10% capital each
            return total_capital * Decimal("0.10"), "canary"
        elif rank <= 6:
            # Rank 4-6: Paper trading only
            return Decimal("10000"), "paper"
        else:
            # Rank 7+: Paper trading with reduced capital
            return Decimal("5000"), "paper"
