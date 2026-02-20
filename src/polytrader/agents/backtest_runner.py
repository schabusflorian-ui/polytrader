"""
Agent backtest runner.

Runs backtests for agents and generates comparison reports.
Integrates with StrategyLifecycleTracker for survivorship bias prevention.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Optional

from polytrader.backtest.affinity_matrix import AffinityMatrix
from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.results import BacktestResult
from polytrader.backtest.comparison import compare_strategies, StrategyComparison
from polytrader.backtest.walk_forward import WalkForwardAnalyzer, WalkForwardResult
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.agents.autonomous_learner import AutonomousLearner, LearnerConfig, LearningAction
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.agents.competition import AgentCompetition, Leaderboard

logger = get_logger(__name__)


def _get_lifecycle_tracker():
    """Lazy import to avoid circular dependency."""
    try:
        from polytrader.signals.polymarket.strategy_lifecycle import get_lifecycle_tracker
        return get_lifecycle_tracker()
    except (ImportError, RuntimeError, AttributeError):
        return None


@dataclass
class AgentBacktestConfig:
    """Configuration for agent backtest execution."""

    start_date: datetime
    """Backtest start date."""
    
    end_date: datetime
    """Backtest end date."""
    
    initial_capital: Decimal = Decimal("10000")
    """Initial capital per agent."""
    
    backtest_config: Optional[BacktestConfig] = None
    """Backtest configuration (slippage, fees, etc.)."""
    
    agent_names: Optional[list[str]] = None
    """List of agent names to test (None = all agents)."""
    
    parallel: bool = True
    """Whether to run backtests in parallel."""
    
    require_walk_forward: bool = True
    """Whether to require walk-forward validation (recommended to prevent overfitting)."""
    
    walk_forward_train_days: int = 90
    """Training period duration in days for walk-forward analysis."""
    
    walk_forward_test_days: int = 30
    """Testing period duration in days for walk-forward analysis."""
    
    max_overfitting_score: float = 1.5
    """Maximum allowed overfitting score (train/test performance ratio)."""

    enable_learning: bool = False
    """Run the autonomous learning cycle after backtests to update affinity matrix."""

    learner_config: Optional[LearnerConfig] = None
    """Configuration for the autonomous learner (uses defaults if None)."""


@dataclass
class AgentBacktestResult:
    """Results from agent backtest execution."""

    results: dict[str, BacktestResult] = field(default_factory=dict)
    """Agent name -> BacktestResult mapping."""
    
    walk_forward_results: dict[str, WalkForwardResult] = field(default_factory=dict)
    """Agent name -> WalkForwardResult mapping (if walk-forward validation enabled)."""
    
    leaderboard: Optional[Leaderboard] = None
    """Leaderboard with rankings and capital allocation."""
    
    comparison: Optional[StrategyComparison] = None
    """Strategy comparison if multiple agents tested."""
    
    summary: dict[str, any] = field(default_factory=dict)
    """Summary statistics."""
    
    overfitting_warnings: dict[str, dict] = field(default_factory=dict)
    """Agent name -> overfitting analysis mapping."""

    learning_actions: list[LearningAction] = field(default_factory=list)
    """Actions taken by the autonomous learner (edge decay, market filters, etc.)."""

    def __post_init__(self):
        """Calculate summary statistics."""
        if not self.results:
            return

        # Calculate aggregate metrics
        total_returns = [r.total_return_pct for r in self.results.values()]
        sharpe_ratios = [r.sharpe_ratio for r in self.results.values()]
        max_drawdowns = [r.max_drawdown_pct for r in self.results.values()]
        win_rates = [r.win_rate for r in self.results.values()]

        self.summary = {
            "num_agents": len(self.results),
            "avg_return": sum(total_returns) / len(total_returns) if total_returns else 0.0,
            "avg_sharpe": sum(sharpe_ratios) / len(sharpe_ratios) if sharpe_ratios else 0.0,
            "avg_max_drawdown": sum(max_drawdowns) / len(max_drawdowns) if max_drawdowns else 0.0,
            "avg_win_rate": sum(win_rates) / len(win_rates) if win_rates else 0.0,
            "best_return": max(total_returns) if total_returns else 0.0,
            "worst_return": min(total_returns) if total_returns else 0.0,
            "best_sharpe": max(sharpe_ratios) if sharpe_ratios else 0.0,
            "worst_sharpe": min(sharpe_ratios) if sharpe_ratios else 0.0,
        }

        # Create comparison if multiple agents
        if len(self.results) > 1:
            self.comparison = compare_strategies(list(self.results.values()))


class AgentBacktestRunner:
    """Runs backtests for agents and generates competition results."""

    def __init__(
        self,
        agent_registry: AgentStrategyRegistry,
        database: Optional[Database] = None,
        competition: Optional[AgentCompetition] = None,
    ):
        """Initialize agent backtest runner.
        
        Args:
            agent_registry: Agent strategy registry.
            database: Database instance (uses global if None).
            competition: Competition system (creates new if None).
        """
        self.agent_registry = agent_registry
        self.database = database or get_database()
        self.competition = competition or AgentCompetition()

    def run_all_agents(
        self,
        config: AgentBacktestConfig,
    ) -> AgentBacktestResult:
        """Run backtests for all agents.
        
        Args:
            config: Agent backtest configuration.
        
        Returns:
            AgentBacktestResult with all results and leaderboard.
        """
        agent_names = config.agent_names or self.agent_registry.list_all_agents()
        
        logger.info(
            "agent_backtest_started",
            num_agents=len(agent_names),
            start_date=config.start_date.isoformat(),
            end_date=config.end_date.isoformat(),
        )

        results = {}
        walk_forward_results = {}
        overfitting_warnings = {}
        
        lifecycle_tracker = _get_lifecycle_tracker()
        
        for agent_name in agent_names:
            # Track backtest started
            if lifecycle_tracker:
                lifecycle_tracker.record_backtest_started(
                    strategy_name=agent_name,
                    triggered_by="backtest_runner",
                    metadata={
                        "start_date": config.start_date.isoformat(),
                        "end_date": config.end_date.isoformat(),
                        "initial_capital": str(config.initial_capital),
                    },
                )
            
            try:
                result = self.run_agent(
                    agent_name=agent_name,
                    start_date=config.start_date,
                    end_date=config.end_date,
                    initial_capital=config.initial_capital,
                    backtest_config=config.backtest_config,
                )
                results[agent_name] = result
                
                # Run walk-forward validation if required
                if config.require_walk_forward:
                    wf_result = self._run_walk_forward_validation(
                        agent_name=agent_name,
                        config=config,
                    )
                    walk_forward_results[agent_name] = wf_result
                    
                    # Check for overfitting
                    if wf_result.overfitting_score > config.max_overfitting_score:
                        logger.warning(
                            "overfitting_detected",
                            agent=agent_name,
                            overfitting_score=wf_result.overfitting_score,
                            threshold=config.max_overfitting_score,
                        )
                        overfitting_warnings[agent_name] = {
                            "overfitting_score": wf_result.overfitting_score,
                            "threshold": config.max_overfitting_score,
                            "train_sharpe": wf_result.avg_train_sharpe,
                            "test_sharpe": wf_result.avg_test_sharpe,
                        }
                
                # Track backtest completed
                if lifecycle_tracker:
                    lifecycle_tracker.record_backtest_completed(
                        strategy_name=agent_name,
                        sharpe_ratio=result.sharpe_ratio,
                        total_return=result.total_return_pct,
                        win_rate=result.win_rate,
                        total_trades=result.total_trades,
                        triggered_by="backtest_runner",
                        metadata={
                            "max_drawdown": result.max_drawdown_pct,
                            "overfitting_score": walk_forward_results.get(agent_name).overfitting_score if agent_name in walk_forward_results else None,
                        },
                    )
                
                logger.info(
                    "agent_backtest_completed",
                    agent=agent_name,
                    return_pct=result.total_return_pct,
                    sharpe=result.sharpe_ratio,
                    overfitting_score=walk_forward_results.get(agent_name).overfitting_score if agent_name in walk_forward_results else None,
                )
            except Exception as e:
                # Track backtest failed
                if lifecycle_tracker:
                    lifecycle_tracker.record_backtest_failed(
                        strategy_name=agent_name,
                        error_message=str(e),
                        error_type=type(e).__name__,
                        triggered_by="backtest_runner",
                    )
                
                logger.error(
                    "agent_backtest_failed",
                    agent=agent_name,
                    error=str(e),
                )
                continue

        # Run bias detection on all results
        bias_detection_results = {}
        for agent_name, result in results.items():
            wf_result = walk_forward_results.get(agent_name) if walk_forward_results else None
            bias_result = self.competition.bias_detector.detect_all_biases(
                backtest_result=result,
                walk_forward_result=wf_result,
            )
            bias_detection_results[agent_name] = bias_result

        # Generate leaderboard with bias checks
        leaderboard = self.competition.generate_leaderboard(
            backtest_results=results,
            total_capital=config.initial_capital * Decimal(str(len(agent_names))),
            walk_forward_results=walk_forward_results,
            bias_detection_results=bias_detection_results,
        )

        agent_result = AgentBacktestResult(
            results=results,
            walk_forward_results=walk_forward_results,
            leaderboard=leaderboard,
            overfitting_warnings=overfitting_warnings,
        )

        # Run autonomous learning cycle if enabled
        if config.enable_learning:
            learning_actions = self._run_learning_cycle(
                results=results,
                walk_forward_results=walk_forward_results,
                learner_config=config.learner_config,
            )
            agent_result.learning_actions = learning_actions

        # Add bias detection results to summary
        agent_result.summary["bias_detection"] = {
            "total_agents": len(results),
            "disqualified_agents": sum(1 for bd in bias_detection_results.values() if not bd.is_valid()),
            "overfitting_warnings": len(overfitting_warnings),
        }
        agent_result.summary["learning"] = {
            "actions_taken": len(agent_result.learning_actions),
            "action_types": dict(
                __import__("collections").Counter(
                    a.action_type for a in agent_result.learning_actions
                )
            ) if agent_result.learning_actions else {},
        }

        logger.info(
            "all_agent_backtests_completed",
            num_completed=len(results),
            top_agent=leaderboard.rankings[0].agent_name if leaderboard.rankings else None,
            overfitting_warnings_count=len(overfitting_warnings),
            learning_actions=len(agent_result.learning_actions),
        )

        return agent_result

    def run_agent(
        self,
        agent_name: str,
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
        backtest_config: Optional[BacktestConfig] = None,
    ) -> BacktestResult:
        """Run backtest for a single agent.
        
        Args:
            agent_name: Agent name.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Initial capital.
            backtest_config: Backtest configuration (uses defaults if None).
        
        Returns:
            BacktestResult for the agent.
        
        Raises:
            ValueError: If agent not found.
        """
        if not self.agent_registry.agent_exists(agent_name):
            raise ValueError(f"Agent not found: {agent_name}")

        # Get agent strategies
        strategies = self.agent_registry.get_agent_strategies(agent_name)
        
        if not strategies:
            raise ValueError(f"Agent has no strategies: {agent_name}")

        # Create backtest engine
        bt_config = backtest_config or BacktestConfig()
        engine = BacktestEngine(database=self.database, config=bt_config)

        # Run backtest
        result = engine.run_backtest(
            strategies=strategies,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
        )

        # Update result with agent name
        if result.strategies_tested:
            result.strategies_tested = [agent_name]
        else:
            result.strategies_tested = [agent_name]

        return result

    def _run_walk_forward_validation(
        self,
        agent_name: str,
        config: AgentBacktestConfig,
    ) -> WalkForwardResult:
        """Run walk-forward validation for an agent.
        
        Args:
            agent_name: Agent name.
            config: Agent backtest configuration.
        
        Returns:
            WalkForwardResult with overfitting analysis.
        """
        from datetime import timedelta
        
        strategies = self.agent_registry.get_agent_strategies(agent_name)
        
        # Create walk-forward analyzer
        wf_analyzer = WalkForwardAnalyzer(
            config=config.backtest_config,
        )
        
        # Run walk-forward analysis
        wf_result = wf_analyzer.run_walk_forward(
            strategies=strategies,
            start_date=config.start_date,
            end_date=config.end_date,
            train_period=timedelta(days=config.walk_forward_train_days),
            test_period=timedelta(days=config.walk_forward_test_days),
            initial_capital=config.initial_capital,
        )
        
        logger.info(
            "walk_forward_completed",
            agent=agent_name,
            overfitting_score=wf_result.overfitting_score,
            avg_train_sharpe=wf_result.avg_train_sharpe,
            avg_test_sharpe=wf_result.avg_test_sharpe,
        )
        
        return wf_result

    def _run_learning_cycle(
        self,
        results: dict[str, BacktestResult],
        walk_forward_results: dict[str, WalkForwardResult],
        learner_config: Optional[LearnerConfig] = None,
    ) -> list[LearningAction]:
        """Run the autonomous learning cycle after backtests.

        Feeds backtest results into the affinity matrix, then runs
        the learner's checks for edge decay, market filtering, and
        strategy retirement.

        Args:
            results: Agent name → BacktestResult mapping.
            walk_forward_results: Agent name → WalkForwardResult mapping.
            learner_config: Optional learner configuration.

        Returns:
            List of learning actions taken.
        """
        logger.info("learning_cycle_started", agents=len(results))

        affinity_matrix = AffinityMatrix(database=self.database)
        try:
            affinity_matrix.load_from_database()
        except Exception as e:
            logger.warning("affinity_load_failed", error=str(e))

        # Feed backtest results into affinity matrix
        for agent_name, bt_result in results.items():
            # Determine if this is a "recent" result based on walk-forward
            wf = walk_forward_results.get(agent_name)
            is_recent = wf is not None and wf.overfitting_score <= 1.5

            affinity_matrix.update_from_backtest(
                strategy_name=agent_name,
                category="all",  # Agent-level aggregate
                regime="all",
                sharpe_ratio=bt_result.sharpe_ratio,
                win_rate=bt_result.win_rate,
                avg_pnl=float(
                    bt_result.total_pnl / max(1, bt_result.total_trades)
                ),
                total_trades=bt_result.total_trades,
                profit_factor=bt_result.profit_factor,
                max_drawdown_pct=bt_result.max_drawdown_pct,
                is_recent=is_recent,
            )

        # Save updated affinity matrix
        try:
            affinity_matrix.save_to_database()
        except Exception as e:
            logger.warning("affinity_save_failed", error=str(e))

        # Run the autonomous learner
        learner = AutonomousLearner(
            database=self.database,
            config=learner_config or LearnerConfig(),
            affinity_matrix=affinity_matrix,
        )

        actions = learner.run_learning_cycle()

        logger.info(
            "learning_cycle_completed",
            total_actions=len(actions),
            action_types=[a.action_type for a in actions],
        )

        return actions

    def compare_agents(
        self,
        agent_names: list[str],
        backtest_results: dict[str, BacktestResult],
    ) -> dict[str, any]:
        """Compare multiple agents.
        
        Args:
            agent_names: List of agent names to compare.
            backtest_results: Dictionary mapping agent names to BacktestResult.
        
        Returns:
            Comparison dictionary.
        """
        filtered_results = {
            name: backtest_results[name]
            for name in agent_names
            if name in backtest_results
        }

        if len(filtered_results) < 2:
            raise ValueError("Need at least 2 agents to compare")

        comparison = compare_strategies(list(filtered_results.values()))
        
        return {
            "agents": agent_names,
            "comparison": comparison.get_summary(),
            "rankings": {
                "sharpe_ratio": comparison.rankings.get("sharpe_ratio", []),
                "total_return_pct": comparison.rankings.get("total_return_pct", []),
                "max_drawdown_pct": comparison.rankings.get("max_drawdown_pct", []),
            },
        }
