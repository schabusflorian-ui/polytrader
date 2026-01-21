"""
Agent risk assessment.

Assesses risk profile for agent strategies including tail risk,
correlation, and portfolio risk contribution.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.backtest.results import BacktestResult
from polytrader.backtest.tail_risk import TailRiskAnalyzer, TailRiskMetrics
from polytrader.backtest.black_swan import BlackSwanSimulator
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class AgentRiskProfile:
    """Risk profile for an agent."""

    agent_id: int
    agent_name: str

    # VaR metrics
    var_95: Decimal
    var_99: Decimal
    var_999: Decimal

    # CVaR (Expected Shortfall)
    cvar_95: Decimal
    cvar_99: Decimal
    cvar_999: Decimal

    # Tail risk
    tail_metrics: Optional[TailRiskMetrics] = None

    # Black swan
    black_swan_survival_rate: float = 0.0

    # Correlation with other agents
    correlation_matrix: dict[int, float] = field(default_factory=dict)

    # Portfolio risk contribution
    marginal_var: Decimal = Decimal("0")
    portfolio_contribution_pct: float = 0.0


class AgentRiskAssessor:
    """Assesses risk profile for agent strategies."""

    def __init__(self):
        """Initialize risk assessor."""
        pass

    def assess_agent_risk(
        self,
        agent_id: int,
        agent_name: str,
        results: list[BacktestResult],
    ) -> AgentRiskProfile:
        """Assess risk for an agent.

        Args:
            agent_id: Agent ID.
            agent_name: Agent name.
            results: List of BacktestResult objects.

        Returns:
            AgentRiskProfile with comprehensive risk metrics.
        """
        if not results:
            return AgentRiskProfile(
                agent_id=agent_id,
                agent_name=agent_name,
                var_95=Decimal("0"),
                var_99=Decimal("0"),
                var_999=Decimal("0"),
                cvar_95=Decimal("0"),
                cvar_99=Decimal("0"),
                cvar_999=Decimal("0"),
            )

        # Use first result for detailed analysis
        primary_result = results[0]

        # Calculate tail risk
        tail_analyzer = TailRiskAnalyzer()
        tail_metrics = tail_analyzer.calculate_tail_risk_metrics(primary_result)

        # Get VaR/CVaR from tail metrics
        var_95 = primary_result.var_95
        var_99 = primary_result.var_99
        var_999 = tail_metrics.var_999

        cvar_95 = primary_result.cvar_95
        cvar_99 = primary_result.cvar_99
        cvar_999 = tail_metrics.cvar_999

        return AgentRiskProfile(
            agent_id=agent_id,
            agent_name=agent_name,
            var_95=var_95,
            var_99=var_99,
            var_999=var_999,
            cvar_95=cvar_95,
            cvar_99=cvar_99,
            cvar_999=cvar_999,
            tail_metrics=tail_metrics,
        )

    def calculate_portfolio_risk(
        self,
        all_agent_results: dict[int, list[BacktestResult]],
    ) -> dict:
        """Calculate portfolio-level risk across all agents.

        Args:
            all_agent_results: Dictionary of agent_id -> list[BacktestResult].

        Returns:
            Dictionary with portfolio risk metrics.
        """
        # Extract equity curves
        equity_curves = {}
        for agent_id, results in all_agent_results.items():
            if results and results[0].equity_curve:
                equities = [float(eq) for _, eq in results[0].equity_curve]
                equity_curves[agent_id] = equities

        if len(equity_curves) < 2:
            return {"message": "Need at least 2 agents for portfolio risk"}

        # Calculate correlation matrix
        correlation_matrix = self._calculate_correlation_matrix(equity_curves)

        # Calculate portfolio VaR
        portfolio_var = self._calculate_portfolio_var(equity_curves, correlation_matrix)

        # Calculate diversification benefit
        individual_vars = {
            aid: self._calculate_var(curves)
            for aid, curves in equity_curves.items()
        }
        sum_individual_var = sum(individual_vars.values())
        diversification_benefit = (sum_individual_var - portfolio_var) / sum_individual_var if sum_individual_var > 0 else 0.0

        return {
            "correlation_matrix": correlation_matrix,
            "portfolio_var": portfolio_var,
            "diversification_benefit": diversification_benefit,
            "individual_vars": individual_vars,
        }

    def _calculate_correlation_matrix(
        self,
        equity_curves: dict[int, list[float]],
    ) -> dict[tuple[int, int], float]:
        """Calculate correlation matrix between agents.

        Args:
            equity_curves: Dictionary of agent_id -> equity curve.

        Returns:
            Dictionary of (agent_id_1, agent_id_2) -> correlation.
        """
        agent_ids = list(equity_curves.keys())
        correlation_matrix = {}

        for i, aid1 in enumerate(agent_ids):
            for aid2 in agent_ids[i:]:
                # Calculate returns
                returns1 = self._calculate_returns(equity_curves[aid1])
                returns2 = self._calculate_returns(equity_curves[aid2])

                # Calculate correlation
                if len(returns1) == len(returns2) and len(returns1) > 1:
                    corr = float(np.corrcoef(returns1, returns2)[0, 1])
                    correlation_matrix[(aid1, aid2)] = corr
                    if aid1 != aid2:
                        correlation_matrix[(aid2, aid1)] = corr

        return correlation_matrix

    def _calculate_returns(self, equity_curve: list[float]) -> list[float]:
        """Calculate returns from equity curve.

        Args:
            equity_curve: List of equity values.

        Returns:
            List of returns.
        """
        if len(equity_curve) < 2:
            return []

        returns = []
        for i in range(1, len(equity_curve)):
            if equity_curve[i - 1] > 0:
                ret = (equity_curve[i] - equity_curve[i - 1]) / equity_curve[i - 1]
                returns.append(ret)

        return returns

    def _calculate_var(self, equity_curve: list[float], confidence: float = 0.95) -> float:
        """Calculate VaR for an equity curve.

        Args:
            equity_curve: List of equity values.
            confidence: Confidence level.

        Returns:
            VaR value.
        """
        returns = self._calculate_returns(equity_curve)
        if not returns:
            return 0.0

        var = float(np.percentile(returns, (1 - confidence) * 100))
        return abs(var)

    def _calculate_portfolio_var(
        self,
        equity_curves: dict[int, list[float]],
        correlation_matrix: dict[tuple[int, int], float],
    ) -> float:
        """Calculate portfolio VaR.

        Args:
            equity_curves: Dictionary of agent equity curves.
            correlation_matrix: Correlation matrix.

        Returns:
            Portfolio VaR.
        """
        # Simplified portfolio VaR calculation
        # Assumes equal weighting across agents

        agent_ids = list(equity_curves.keys())
        n_agents = len(agent_ids)

        if n_agents == 0:
            return 0.0

        # Calculate individual VaRs
        individual_vars = [self._calculate_var(equity_curves[aid]) for aid in agent_ids]

        # Calculate portfolio VaR using correlation
        # Portfolio VaR = sqrt(sum of weighted VaRs with correlations)
        portfolio_var_squared = 0.0

        for i, aid1 in enumerate(agent_ids):
            for j, aid2 in enumerate(agent_ids):
                corr = correlation_matrix.get((aid1, aid2), 0.0 if aid1 != aid2 else 1.0)
                portfolio_var_squared += individual_vars[i] * individual_vars[j] * corr

        portfolio_var = np.sqrt(portfolio_var_squared) / n_agents  # Equal weighting

        return float(portfolio_var)
