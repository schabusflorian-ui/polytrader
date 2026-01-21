"""
Agent performance tracking.

Tracks and compares performance of Agents 01-06 over time.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Optional

from polytrader.backtest.results import BacktestResult
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class AgentPerformanceMetrics:
    """Performance metrics for an agent."""

    agent_id: int
    agent_name: str
    backtest_results: list[BacktestResult] = field(default_factory=list)

    # Aggregate metrics
    avg_sharpe_ratio: float = 0.0
    avg_return_pct: float = 0.0
    avg_win_rate: float = 0.0
    avg_clv: float = 0.0
    best_strategy: str = ""
    worst_strategy: str = ""

    # Improvement tracking
    baseline_sharpe: float = 0.0
    current_sharpe: float = 0.0
    improvement_pct: float = 0.0

    # Rank vs other agents
    rank_by_sharpe: int = 0
    rank_by_return: int = 0
    rank_by_clv: int = 0

    def __post_init__(self):
        """Calculate aggregate metrics from results."""
        if not self.backtest_results:
            return

        # Calculate averages
        sharpe_ratios = [r.sharpe_ratio for r in self.backtest_results]
        returns = [r.total_return_pct for r in self.backtest_results]
        win_rates = [r.win_rate for r in self.backtest_results]
        clvs = [r.avg_clv for r in self.backtest_results]

        self.avg_sharpe_ratio = sum(sharpe_ratios) / len(sharpe_ratios) if sharpe_ratios else 0.0
        self.avg_return_pct = sum(returns) / len(returns) if returns else 0.0
        self.avg_win_rate = sum(win_rates) / len(win_rates) if win_rates else 0.0
        self.avg_clv = sum(clvs) / len(clvs) if clvs else 0.0

        # Find best/worst strategies
        if len(self.backtest_results) > 0:
            best_result = max(self.backtest_results, key=lambda r: r.sharpe_ratio)
            worst_result = min(self.backtest_results, key=lambda r: r.sharpe_ratio)

            self.best_strategy = best_result.strategies_tested[0] if best_result.strategies_tested else "Unknown"
            self.worst_strategy = worst_result.strategies_tested[0] if worst_result.strategies_tested else "Unknown"

        # Calculate improvement
        if len(self.backtest_results) >= 2:
            self.baseline_sharpe = self.backtest_results[0].sharpe_ratio
            self.current_sharpe = self.backtest_results[-1].sharpe_ratio
            if self.baseline_sharpe != 0:
                self.improvement_pct = ((self.current_sharpe - self.baseline_sharpe) / abs(self.baseline_sharpe)) * 100


@dataclass
class AgentComparison:
    """Comparison of all agents."""

    agent_metrics: dict[int, AgentPerformanceMetrics] = field(default_factory=dict)
    leaderboard_by_sharpe: list[tuple[int, str, float]] = field(default_factory=list)
    leaderboard_by_return: list[tuple[int, str, float]] = field(default_factory=list)
    leaderboard_by_clv: list[tuple[int, str, float]] = field(default_factory=list)

    def __post_init__(self):
        """Calculate leaderboards."""
        if not self.agent_metrics:
            return

        # Sharpe ratio leaderboard
        sharpe_data = [
            (aid, metrics.agent_name, metrics.avg_sharpe_ratio)
            for aid, metrics in self.agent_metrics.items()
        ]
        self.leaderboard_by_sharpe = sorted(sharpe_data, key=lambda x: x[2], reverse=True)

        # Return leaderboard
        return_data = [
            (aid, metrics.agent_name, metrics.avg_return_pct)
            for aid, metrics in self.agent_metrics.items()
        ]
        self.leaderboard_by_return = sorted(return_data, key=lambda x: x[2], reverse=True)

        # CLV leaderboard
        clv_data = [
            (aid, metrics.agent_name, metrics.avg_clv)
            for aid, metrics in self.agent_metrics.items()
        ]
        self.leaderboard_by_clv = sorted(clv_data, key=lambda x: x[2], reverse=True)

        # Update ranks in agent metrics
        for rank, (aid, _, _) in enumerate(self.leaderboard_by_sharpe, 1):
            self.agent_metrics[aid].rank_by_sharpe = rank

        for rank, (aid, _, _) in enumerate(self.leaderboard_by_return, 1):
            self.agent_metrics[aid].rank_by_return = rank

        for rank, (aid, _, _) in enumerate(self.leaderboard_by_clv, 1):
            self.agent_metrics[aid].rank_by_clv = rank


class AgentPerformanceTracker:
    """Tracks and compares agent performance."""

    def __init__(self):
        """Initialize tracker."""
        self.agent_metrics: dict[int, AgentPerformanceMetrics] = {}

    def track_agent(
        self,
        agent_id: int,
        agent_name: str,
        results: list[BacktestResult],
    ) -> AgentPerformanceMetrics:
        """Track agent's backtest results.

        Args:
            agent_id: Agent ID.
            agent_name: Agent name.
            results: List of BacktestResult objects.

        Returns:
            AgentPerformanceMetrics for the agent.
        """
        metrics = AgentPerformanceMetrics(
            agent_id=agent_id,
            agent_name=agent_name,
            backtest_results=results,
        )

        self.agent_metrics[agent_id] = metrics

        logger.info(
            "agent_performance_tracked",
            agent_id=agent_id,
            agent_name=agent_name,
            num_results=len(results),
            avg_sharpe=metrics.avg_sharpe_ratio,
        )

        return metrics

    def compare_agents(self) -> AgentComparison:
        """Compare all tracked agents.

        Returns:
            AgentComparison object.
        """
        comparison = AgentComparison(agent_metrics=self.agent_metrics)

        logger.info(
            "agents_compared",
            num_agents=len(self.agent_metrics),
            top_sharpe=comparison.leaderboard_by_sharpe[0] if comparison.leaderboard_by_sharpe else None,
        )

        return comparison

    def generate_leaderboard(self, metric: str = "sharpe_ratio") -> dict:
        """Generate agent performance leaderboard.

        Args:
            metric: Metric to rank by.

        Returns:
            Dictionary with leaderboard data.
        """
        comparison = self.compare_agents()

        if metric == "sharpe_ratio":
            leaderboard = comparison.leaderboard_by_sharpe
        elif metric == "total_return":
            leaderboard = comparison.leaderboard_by_return
        elif metric == "clv":
            leaderboard = comparison.leaderboard_by_clv
        else:
            leaderboard = comparison.leaderboard_by_sharpe

        return {
            "metric": metric,
            "rankings": [
                {
                    "rank": rank,
                    "agent_id": aid,
                    "agent_name": name,
                    "value": value,
                }
                for rank, (aid, name, value) in enumerate(leaderboard, 1)
            ],
        }

    def generate_report(self) -> str:
        """Generate text report comparing all agents.

        Returns:
            Formatted text report.
        """
        comparison = self.compare_agents()

        lines = []
        lines.append("=" * 80)
        lines.append("AGENT PERFORMANCE COMPARISON")
        lines.append("=" * 80)
        lines.append("")

        # Leaderboard by Sharpe
        lines.append("RANKINGS BY SHARPE RATIO")
        lines.append("-" * 80)
        for rank, (aid, name, value) in enumerate(comparison.leaderboard_by_sharpe, 1):
            lines.append(f"{rank}. Agent {aid:02d} - {name}: {value:.2f}")
        lines.append("")

        # Leaderboard by Return
        lines.append("RANKINGS BY TOTAL RETURN")
        lines.append("-" * 80)
        for rank, (aid, name, value) in enumerate(comparison.leaderboard_by_return, 1):
            lines.append(f"{rank}. Agent {aid:02d} - {name}: {value:.2f}%")
        lines.append("")

        # Leaderboard by CLV
        lines.append("RANKINGS BY CLV (Edge Detection)")
        lines.append("-" * 80)
        for rank, (aid, name, value) in enumerate(comparison.leaderboard_by_clv, 1):
            lines.append(f"{rank}. Agent {aid:02d} - {name}: {value:.2%}")
        lines.append("")

        # Agent details
        lines.append("AGENT DETAILS")
        lines.append("-" * 80)
        for aid in sorted(comparison.agent_metrics.keys()):
            metrics = comparison.agent_metrics[aid]
            lines.append(f"\nAgent {aid:02d} - {metrics.agent_name}:")
            lines.append(f"  Average Sharpe: {metrics.avg_sharpe_ratio:.2f}")
            lines.append(f"  Average Return: {metrics.avg_return_pct:.2f}%")
            lines.append(f"  Average Win Rate: {metrics.avg_win_rate:.2%}")
            lines.append(f"  Average CLV: {metrics.avg_clv:.2%}")
            lines.append(f"  Best Strategy: {metrics.best_strategy}")
            if metrics.improvement_pct != 0:
                lines.append(f"  Improvement: {metrics.improvement_pct:+.1f}%")
            lines.append(f"  Rank (Sharpe): #{metrics.rank_by_sharpe}")

        lines.append("")
        lines.append("=" * 80)

        return "\n".join(lines)
