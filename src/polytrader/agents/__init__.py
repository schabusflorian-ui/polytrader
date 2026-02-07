"""
Agent competition system for evolutionary strategy selection.

Provides infrastructure for competitive agent system where agents
compete based on backtest performance.
"""

from polytrader.agents.competition import (
    AgentCompetition,
    AgentRanking,
    Leaderboard,
    CompetitionConfig,
)
from polytrader.agents.backtest_runner import (
    AgentBacktestRunner,
    AgentBacktestConfig,
    AgentBacktestResult,
)
from polytrader.agents.registry import (
    AgentStrategyRegistry,
    AgentMetadata,
)
from polytrader.agents.autonomous_learner import (
    AutonomousLearner,
    LearnerConfig,
    LearningAction,
    ParameterVersion,
)

__all__ = [
    "AgentCompetition",
    "AgentRanking",
    "Leaderboard",
    "CompetitionConfig",
    "AgentBacktestRunner",
    "AgentBacktestConfig",
    "AgentBacktestResult",
    "AgentStrategyRegistry",
    "AgentMetadata",
    "AutonomousLearner",
    "LearnerConfig",
    "LearningAction",
    "ParameterVersion",
]
