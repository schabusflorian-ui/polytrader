"""
Autonomous Trading System Integration.

Integrates all components for fully autonomous A/B testing and
dynamic strategy adjustment.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from polytrader.agents.competition import AgentCompetition, CompetitionConfig

from polytrader.core.logging import get_logger
from polytrader.optimization.ab_test_manager import ABTestManager
from polytrader.optimization.bandit_allocator import BanditAlgorithm, MultiArmedBandit
from polytrader.optimization.online_learning_engine import (
    OnlineLearningConfig,
    OnlineLearningEngine,
)
from polytrader.orchestration.automated_ranking_loop import (
    AutomatedRankingLoop,
    RankingCycleConfig,
)
from polytrader.orchestration.feedback_controller import FeedbackConfig, FeedbackController
from polytrader.orchestration.live_performance_monitor import (
    AlertThresholds,
    LivePerformanceMonitor,
)
from polytrader.signals.polymarket.regime_detector import RegimeDetector, RegimeAwareAllocator

logger = get_logger(__name__)


@dataclass
class AutonomousSystemConfig:
    """Configuration for autonomous trading system."""
    
    # Component enables
    live_monitoring_enabled: bool = True
    ranking_loop_enabled: bool = True
    ab_testing_enabled: bool = True
    online_learning_enabled: bool = True
    regime_detection_enabled: bool = True
    bandit_allocation_enabled: bool = True
    feedback_control_enabled: bool = True
    
    # Component configurations
    ranking_config: RankingCycleConfig = None
    online_learning_config: OnlineLearningConfig = None
    feedback_config: FeedbackConfig = None
    alert_thresholds: AlertThresholds = None
    competition_config: CompetitionConfig = None
    
    # Bandit configuration
    bandit_algorithm: BanditAlgorithm = BanditAlgorithm.THOMPSON_SAMPLING
    bandit_exploration_rate: float = 0.1
    
    # A/B testing configuration
    max_concurrent_ab_tests: int = 3
    ab_test_allocation: float = 0.2
    ab_test_min_samples: int = 100
    
    # Regime detection configuration
    regime_lookback_hours: int = 24
    regime_update_frequency: int = 3600  # 1 hour


class AutonomousSystem:
    """
    Autonomous trading system integrating all optimization components.
    
    Features:
    - Real-time performance monitoring
    - Automated ranking and capital reallocation
    - A/B testing of strategy variants
    - Online parameter learning
    - Regime-based strategy selection
    - Multi-armed bandit allocation
    - Feedback control loop
    
    Example:
        ```python
        system = AutonomousSystem(
            strategies=["strategy_a", "strategy_b", "strategy_c"],
            database=database,
            config=AutonomousSystemConfig(),
        )
        
        # Start all components
        await system.start()
        
        # System runs autonomously, optimizing strategies
        # Stop when done
        await system.stop()
        ```
    """
    
    def __init__(
        self,
        strategies: list[str],
        database=None,
        config: Optional[AutonomousSystemConfig] = None,
    ):
        """Initialize autonomous system.
        
        Args:
            strategies: List of strategy names.
            database: Database instance.
            config: AutonomousSystemConfig configuration.
        """
        self.strategies = strategies
        self.database = database
        self.config = config or AutonomousSystemConfig()
        
        # Initialize configurations
        if self.config.ranking_config is None:
            self.config.ranking_config = RankingCycleConfig()
        if self.config.online_learning_config is None:
            self.config.online_learning_config = OnlineLearningConfig()
        if self.config.feedback_config is None:
            self.config.feedback_config = FeedbackConfig()
        if self.config.alert_thresholds is None:
            self.config.alert_thresholds = AlertThresholds()
        
        # Initialize components (competition_config set inside _init_components)
        self._init_components()
        
        # Running state
        self.is_running = False
        self._tasks = []
        
        logger.info(
            "autonomous_system_initialized",
            num_strategies=len(strategies),
            components_enabled={
                "live_monitoring": self.config.live_monitoring_enabled,
                "ranking_loop": self.config.ranking_loop_enabled,
                "ab_testing": self.config.ab_testing_enabled,
                "online_learning": self.config.online_learning_enabled,
                "regime_detection": self.config.regime_detection_enabled,
                "bandit": self.config.bandit_allocation_enabled,
                "feedback_control": self.config.feedback_control_enabled,
            },
        )
    
    def _init_components(self) -> None:
        """Initialize all system components."""
        # Lazy import to avoid circular dependency
        from polytrader.agents.competition import AgentCompetition, CompetitionConfig
        
        # Initialize competition config if not set
        if self.config.competition_config is None:
            self.config.competition_config = CompetitionConfig()
        
        # Core monitoring
        self.monitor = LivePerformanceMonitor(
            database=self.database,
            alert_thresholds=self.config.alert_thresholds,
        ) if self.config.live_monitoring_enabled else None
        
        # Competition system
        self.competition = AgentCompetition(
            config=self.config.competition_config,
        )
        
        # Ranking loop
        self.ranking_loop = AutomatedRankingLoop(
            competition=self.competition,
            monitor=self.monitor,
            config=self.config.ranking_config,
            database=self.database,
        ) if self.config.ranking_loop_enabled and self.monitor else None
        
        # A/B testing
        self.ab_manager = ABTestManager(
            monitor=self.monitor,
            database=self.database,
            max_concurrent_tests=self.config.max_concurrent_ab_tests,
        ) if self.config.ab_testing_enabled and self.monitor else None
        
        # Online learning
        self.online_learner = OnlineLearningEngine(
            config=self.config.online_learning_config,
            database=self.database,
        ) if self.config.online_learning_enabled else None
        
        # Regime detection
        self.regime_detector = RegimeDetector(
            lookback_hours=self.config.regime_lookback_hours,
            update_frequency=self.config.regime_update_frequency,
            database=self.database,
        ) if self.config.regime_detection_enabled else None
        
        self.regime_allocator = RegimeAwareAllocator(
            regime_detector=self.regime_detector,
        ) if self.regime_detector else None
        
        # Multi-armed bandit
        self.bandit = MultiArmedBandit(
            strategies=self.strategies,
            algorithm=self.config.bandit_algorithm,
            exploration_rate=self.config.bandit_exploration_rate,
            database=self.database,
        ) if self.config.bandit_allocation_enabled else None
        
        # Feedback controller
        self.feedback_controller = FeedbackController(
            monitor=self.monitor,
            ranking_loop=self.ranking_loop,
            bandit=self.bandit,
            config=self.config.feedback_config,
        ) if self.config.feedback_control_enabled and self.monitor else None
    
    async def start(self) -> None:
        """Start all autonomous system components."""
        if self.is_running:
            logger.warning("autonomous_system_already_running")
            return
        
        self.is_running = True
        logger.info("autonomous_system_starting")
        
        # Start ranking loop
        if self.ranking_loop:
            task = asyncio.create_task(self.ranking_loop.start())
            self._tasks.append(task)
            logger.info("ranking_loop_started")
        
        # Start feedback controller
        if self.feedback_controller:
            task = asyncio.create_task(self.feedback_controller.start())
            self._tasks.append(task)
            logger.info("feedback_controller_started")
        
        logger.info("autonomous_system_started")
    
    async def stop(self) -> None:
        """Stop all autonomous system components."""
        if not self.is_running:
            return
        
        logger.info("autonomous_system_stopping")
        
        # Stop ranking loop
        if self.ranking_loop:
            await self.ranking_loop.stop()
        
        # Stop feedback controller
        if self.feedback_controller:
            await self.feedback_controller.stop()
        
        # Cancel all tasks
        for task in self._tasks:
            task.cancel()
        
        # Wait for tasks to complete
        await asyncio.gather(*self._tasks, return_exceptions=True)
        
        self.is_running = False
        self._tasks = []
        
        logger.info("autonomous_system_stopped")
    
    def on_trade_completed(
        self,
        strategy_name: str,
        trade_outcome,
    ) -> None:
        """Handle trade completion event.
        
        Updates all relevant components.
        
        Args:
            strategy_name: Strategy that generated the trade.
            trade_outcome: TradeOutcome with results.
        """
        # Update live monitor
        if self.monitor:
            self.monitor.on_trade_completed(strategy_name, trade_outcome)
        
        # Update online learner
        if self.online_learner:
            # Need strategy instance - would be passed in real system
            pass
        
        # Update bandit
        if self.bandit:
            was_successful = trade_outcome.was_profitable
            self.bandit.update(strategy_name, was_successful)
    
    def get_status(self) -> dict:
        """Get current system status.
        
        Returns:
            Dictionary with system status information.
        """
        status = {
            "is_running": self.is_running,
            "num_strategies": len(self.strategies),
        }
        
        # Monitor status
        if self.monitor:
            snapshots = self.monitor.get_all_snapshots()
            status["monitored_strategies"] = len(snapshots)
        
        # Ranking status
        if self.ranking_loop:
            status["last_ranking_cycle"] = self.ranking_loop.last_cycle_time
            status["pending_changes"] = len(self.ranking_loop.pending_changes)
        
        # A/B testing status
        if self.ab_manager:
            status["active_ab_tests"] = len(self.ab_manager.get_active_tests())
        
        # Bandit status
        if self.bandit:
            rankings = self.bandit.get_strategy_rankings()
            status["bandit_rankings"] = rankings[:5]  # Top 5
        
        # Feedback status
        if self.feedback_controller:
            status["paused_strategies"] = list(
                self.feedback_controller.get_paused_strategies()
            )
        
        # Regime status
        if self.regime_detector:
            detection = self.regime_detector.get_current_regime()
            if detection:
                status["current_regime"] = detection.regime.value
                status["regime_confidence"] = detection.confidence
        
        return status


# Configuration file template
def create_default_config() -> AutonomousSystemConfig:
    """Create default configuration.
    
    Returns:
        AutonomousSystemConfig with sensible defaults.
    """
    return AutonomousSystemConfig(
        # Enable all features
        live_monitoring_enabled=True,
        ranking_loop_enabled=True,
        ab_testing_enabled=True,
        online_learning_enabled=True,
        regime_detection_enabled=True,
        bandit_allocation_enabled=True,
        feedback_control_enabled=True,
        
        # Ranking: daily re-evaluation
        ranking_config=RankingCycleConfig(
            frequency_seconds=86400,  # Daily
            performance_window_days=30,
            min_trades=30,
        ),
        
        # Online learning: batch updates
        online_learning_config=OnlineLearningConfig(
            learning_rate=0.01,
            decay=0.999,
            update_frequency="batch",
            batch_size=10,
        ),
        
        # Feedback: check every minute
        feedback_config=FeedbackConfig(
            check_interval_seconds=60,
            pause_sharpe_threshold=0.3,
            pause_drawdown_threshold=0.30,
            increase_sharpe_threshold=1.5,
        ),
        
        # Alerts: moderate thresholds
        alert_thresholds=AlertThresholds(
            min_sharpe=0.5,
            max_drawdown=0.25,
            min_win_rate=0.40,
            max_loss_streak=5,
        ),
        
        # A/B testing: 3 concurrent, 20% to variants
        max_concurrent_ab_tests=3,
        ab_test_allocation=0.2,
        ab_test_min_samples=100,
        
        # Bandit: Thompson Sampling with 10% exploration
        bandit_algorithm=BanditAlgorithm.THOMPSON_SAMPLING,
        bandit_exploration_rate=0.1,
        
        # Regime: update hourly
        regime_lookback_hours=24,
        regime_update_frequency=3600,
    )
