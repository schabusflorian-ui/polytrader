"""
Agent competition system.

Handles ranking, capital allocation, and leaderboard generation for competitive agents.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.backtest.results import BacktestResult
from polytrader.backtest.walk_forward import WalkForwardResult
from polytrader.backtest.bias_detection import BiasDetector, BiasDetectionResult
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class AgentRanking:
    """Ranking for a single agent."""

    agent_name: str
    """Agent name."""
    
    rank: int
    """Rank (1 = best, 10 = worst)."""
    
    sharpe_ratio: float
    """Sharpe ratio."""
    
    max_drawdown: float
    """Maximum drawdown (as positive percentage)."""
    
    alpha: float
    """Alpha (returns above benchmark)."""
    
    win_rate: float
    """Win rate (0.0 to 1.0)."""
    
    profit_factor: float
    """Profit factor (gross profit / gross loss)."""
    
    total_return: float
    """Total return percentage."""
    
    total_score: float
    """Weighted total score."""
    
    capital_allocation: Decimal
    """Capital allocated to this agent."""
    
    capital_percentage: float
    """Capital allocation as percentage of total."""
    
    backtest_result: Optional[BacktestResult] = None
    """Original backtest result (optional)."""
    
    walk_forward_result: Optional[WalkForwardResult] = None
    """Walk-forward validation result (optional)."""
    
    bias_detection: Optional[BiasDetectionResult] = None
    """Bias detection result (optional)."""
    
    overfitting_score: float = 0.0
    """Overfitting score from walk-forward analysis."""
    
    is_disqualified: bool = False
    """Whether agent is disqualified due to bias issues."""
    
    disqualification_reason: Optional[str] = None
    """Reason for disqualification if applicable."""


@dataclass
class CompetitionConfig:
    """Configuration for agent competition."""

    # Scoring weights (must sum to 1.0)
    sharpe_weight: float = 0.40
    drawdown_weight: float = 0.20
    alpha_weight: float = 0.20
    win_rate_weight: float = 0.10
    profit_factor_weight: float = 0.10
    
    # Capital allocation tiers
    tier1_capital_pct: float = 0.30  # Top 3 agents
    tier2_capital_pct: float = 0.20  # Rank 4-6
    tier3_capital_pct: float = 0.10  # Rank 7-9
    tier4_capital_pct: float = 0.05  # Bottom 1
    
    # Minimum requirements
    min_sharpe: float = 0.5  # Minimum Sharpe to be eligible
    min_trades: int = 10  # Minimum trades for valid backtest
    
    # Alpha score normalization (alpha_score = (alpha - alpha_min) / (alpha_max - alpha_min) clamped 0-1)
    alpha_min: float = -0.1  # Lower bound of expected alpha range
    alpha_max: float = 0.2  # Upper bound of expected alpha range
    
    # Capital allocation
    total_capital: Decimal = Decimal("10000")
    """Total capital pool to allocate."""


@dataclass
class Leaderboard:
    """Leaderboard for agent competition."""

    rankings: list[AgentRanking]
    """List of agent rankings, sorted by rank."""
    
    competition_date: datetime
    """Date of competition."""
    
    total_agents: int
    """Total number of agents."""
    
    total_capital: Decimal
    """Total capital allocated."""
    
    config: CompetitionConfig
    """Competition configuration used."""

    def get_top_agents(self, n: int = 3) -> list[AgentRanking]:
        """Get top N agents.
        
        Args:
            n: Number of top agents to return.
        
        Returns:
            List of top N agent rankings.
        """
        return self.rankings[:n]
    
    def get_bottom_agents(self, n: int = 1) -> list[AgentRanking]:
        """Get bottom N agents.
        
        Args:
            n: Number of bottom agents to return.
        
        Returns:
            List of bottom N agent rankings.
        """
        return self.rankings[-n:]
    
    def get_agent_by_name(self, agent_name: str) -> Optional[AgentRanking]:
        """Get ranking for specific agent.
        
        Args:
            agent_name: Agent name.
        
        Returns:
            AgentRanking or None if not found.
        """
        for ranking in self.rankings:
            if ranking.agent_name == agent_name:
                return ranking
        return None


class AgentCompetition:
    """Manages agent competition, ranking, and capital allocation."""

    def __init__(
        self,
        config: Optional[CompetitionConfig] = None,
        bias_detector: Optional[BiasDetector] = None,
    ):
        """Initialize competition system.
        
        Args:
            config: Competition configuration (uses defaults if None).
            bias_detector: Bias detector (creates new if None).
        """
        self.config = config or CompetitionConfig()
        self.bias_detector = bias_detector or BiasDetector()

    def rank_agents(
        self,
        backtest_results: dict[str, BacktestResult],
        walk_forward_results: Optional[dict[str, WalkForwardResult]] = None,
        bias_detection_results: Optional[dict[str, BiasDetectionResult]] = None,
    ) -> list[AgentRanking]:
        """Rank agents based on backtest results with bias checks.
        
        Args:
            backtest_results: Dictionary mapping agent names to BacktestResult.
            walk_forward_results: Optional walk-forward results for overfitting detection.
            bias_detection_results: Optional bias detection results.
        
        Returns:
            List of AgentRanking objects, sorted by rank (best first).
        """
        logger.info(
            "ranking_agents",
            num_agents=len(backtest_results),
            with_walk_forward=walk_forward_results is not None,
            with_bias_detection=bias_detection_results is not None,
        )

        rankings = []
        
        for agent_name, result in backtest_results.items():
            # Check for disqualifying biases
            is_disqualified = False
            disqualification_reason = None
            bias_detection = None
            
            if bias_detection_results and agent_name in bias_detection_results:
                bias_detection = bias_detection_results[agent_name]
                if not bias_detection.is_valid():
                    is_disqualified = True
                    disqualification_reason = "; ".join(bias_detection.warnings[:2])
                    logger.warning(
                        "agent_disqualified",
                        agent=agent_name,
                        reason=disqualification_reason,
                    )
            
            # Get walk-forward result
            wf_result = walk_forward_results.get(agent_name) if walk_forward_results else None
            overfitting_score = wf_result.overfitting_score if wf_result else 0.0
            
            # Check for overfitting
            if wf_result and overfitting_score > 1.5:
                logger.warning(
                    "agent_overfitting",
                    agent=agent_name,
                    overfitting_score=overfitting_score,
                )
                # Penalize overfitting in scoring
                sharpe = result.sharpe_ratio * (1.0 - min(0.5, (overfitting_score - 1.0) * 0.2))
            else:
                sharpe = result.sharpe_ratio
            
            # Check minimum requirements
            if result.total_trades < self.config.min_trades:
                logger.warning(
                    "agent_insufficient_trades",
                    agent=agent_name,
                    trades=result.total_trades,
                    min_required=self.config.min_trades,
                )
                # Still include but with penalty
                sharpe = sharpe * 0.5  # Penalty
            
            if sharpe < self.config.min_sharpe:
                logger.warning(
                    "agent_low_sharpe",
                    agent=agent_name,
                    sharpe=sharpe,
                    min_required=self.config.min_sharpe,
                )
                # Still include but will rank low
            
            # Calculate weighted score
            # Normalize metrics to 0-1 scale for scoring
            sharpe_score = max(0.0, min(1.0, sharpe / 3.0))  # Assume max Sharpe ~3.0
            drawdown_score = max(0.0, 1.0 - (result.max_drawdown_pct / 50.0))  # Lower drawdown = better
            # Alpha: normalize to 0-1 using configurable range (default -0.1 to 0.2)
            alpha_range = self.config.alpha_max - self.config.alpha_min
            alpha_normalized = (
                (result.alpha - self.config.alpha_min) / alpha_range
                if alpha_range > 0
                else 0.5
            )
            alpha_score = max(0.0, min(1.0, alpha_normalized))
            win_rate_score = result.win_rate  # Already 0-1
            profit_factor_score = max(0.0, min(1.0, result.profit_factor / 3.0))  # Assume max ~3.0
            
            total_score = (
                sharpe_score * self.config.sharpe_weight +
                drawdown_score * self.config.drawdown_weight +
                alpha_score * self.config.alpha_weight +
                win_rate_score * self.config.win_rate_weight +
                profit_factor_score * self.config.profit_factor_weight
            )
            
            ranking = AgentRanking(
                agent_name=agent_name,
                rank=0,  # Will be set after sorting
                sharpe_ratio=result.sharpe_ratio,
                max_drawdown=result.max_drawdown_pct,
                alpha=result.alpha,
                win_rate=result.win_rate,
                profit_factor=result.profit_factor,
                total_return=result.total_return_pct,
                total_score=total_score,
                capital_allocation=Decimal("0"),  # Will be set by allocate_capital
                capital_percentage=0.0,
                backtest_result=result,
                walk_forward_result=wf_result,
                bias_detection=bias_detection,
                overfitting_score=overfitting_score,
                is_disqualified=is_disqualified,
                disqualification_reason=disqualification_reason,
            )
            
            rankings.append(ranking)
        
        # Sort by total score (descending)
        rankings.sort(key=lambda r: r.total_score, reverse=True)
        
        # Assign ranks
        for i, ranking in enumerate(rankings, start=1):
            ranking.rank = i
        
        logger.info(
            "agents_ranked",
            num_rankings=len(rankings),
            top_agent=rankings[0].agent_name if rankings else None,
        )
        
        return rankings

    def allocate_capital(
        self,
        rankings: list[AgentRanking],
        total_capital: Optional[Decimal] = None,
    ) -> dict[str, Decimal]:
        """Allocate capital to agents based on rankings.
        
        Args:
            rankings: List of agent rankings (must be sorted by rank).
            total_capital: Total capital to allocate (uses config if None).
        
        Returns:
            Dictionary mapping agent names to capital allocation.
        """
        if total_capital is None:
            total_capital = self.config.total_capital
        
        allocations = {}
        
        for ranking in rankings:
            # Determine tier based on rank
            if ranking.rank <= 3:
                # Tier 1: Top 3
                capital_pct = self.config.tier1_capital_pct / 3.0  # Split among top 3
            elif ranking.rank <= 6:
                # Tier 2: Rank 4-6
                capital_pct = self.config.tier2_capital_pct / 3.0  # Split among 3
            elif ranking.rank <= 9:
                # Tier 3: Rank 7-9
                capital_pct = self.config.tier3_capital_pct / 3.0  # Split among 3
            else:
                # Tier 4: Bottom 1
                capital_pct = self.config.tier4_capital_pct
            
            capital = total_capital * Decimal(str(capital_pct))
            ranking.capital_allocation = capital
            ranking.capital_percentage = capital_pct * 100.0
            
            allocations[ranking.agent_name] = capital
        
        logger.info(
            "capital_allocated",
            total_capital=str(total_capital),
            allocations={k: str(v) for k, v in allocations.items()},
        )
        
        return allocations

    def generate_leaderboard(
        self,
        backtest_results: dict[str, BacktestResult],
        total_capital: Optional[Decimal] = None,
        walk_forward_results: Optional[dict[str, WalkForwardResult]] = None,
        bias_detection_results: Optional[dict[str, BiasDetectionResult]] = None,
    ) -> Leaderboard:
        """Generate complete leaderboard from backtest results with bias checks.
        
        Args:
            backtest_results: Dictionary mapping agent names to BacktestResult.
            total_capital: Total capital to allocate (uses config if None).
            walk_forward_results: Optional walk-forward results for overfitting detection.
            bias_detection_results: Optional bias detection results.
        
        Returns:
            Leaderboard object with rankings and capital allocation.
        """
        # Rank agents with bias checks
        rankings = self.rank_agents(
            backtest_results,
            walk_forward_results=walk_forward_results,
            bias_detection_results=bias_detection_results,
        )
        
        # Allocate capital
        allocations = self.allocate_capital(rankings, total_capital)
        
        # Create leaderboard
        leaderboard = Leaderboard(
            rankings=rankings,
            competition_date=datetime.now(timezone.utc),
            total_agents=len(rankings),
            total_capital=total_capital or self.config.total_capital,
            config=self.config,
        )
        
        logger.info(
            "leaderboard_generated",
            total_agents=leaderboard.total_agents,
            top_agent=rankings[0].agent_name if rankings else None,
        )
        
        return leaderboard

    def compare_agents(
        self,
        agent1_name: str,
        agent2_name: str,
        backtest_results: dict[str, BacktestResult],
    ) -> dict[str, any]:
        """Compare two agents side-by-side.
        
        Args:
            agent1_name: First agent name.
            agent2_name: Second agent name.
            backtest_results: Dictionary mapping agent names to BacktestResult.
        
        Returns:
            Dictionary with comparison metrics.
        """
        result1 = backtest_results.get(agent1_name)
        result2 = backtest_results.get(agent2_name)
        
        if not result1 or not result2:
            raise ValueError(f"Agent not found: {agent1_name if not result1 else agent2_name}")
        
        comparison = {
            "agent1": agent1_name,
            "agent2": agent2_name,
            "metrics": {
                "sharpe_ratio": {
                    "agent1": result1.sharpe_ratio,
                    "agent2": result2.sharpe_ratio,
                    "winner": agent1_name if result1.sharpe_ratio > result2.sharpe_ratio else agent2_name,
                },
                "max_drawdown": {
                    "agent1": result1.max_drawdown_pct,
                    "agent2": result2.max_drawdown_pct,
                    "winner": agent1_name if result1.max_drawdown_pct < result2.max_drawdown_pct else agent2_name,
                },
                "alpha": {
                    "agent1": result1.alpha,
                    "agent2": result2.alpha,
                    "winner": agent1_name if result1.alpha > result2.alpha else agent2_name,
                },
                "win_rate": {
                    "agent1": result1.win_rate,
                    "agent2": result2.win_rate,
                    "winner": agent1_name if result1.win_rate > result2.win_rate else agent2_name,
                },
                "profit_factor": {
                    "agent1": result1.profit_factor,
                    "agent2": result2.profit_factor,
                    "winner": agent1_name if result1.profit_factor > result2.profit_factor else agent2_name,
                },
            },
        }
        
        return comparison
