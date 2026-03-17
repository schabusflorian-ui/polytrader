"""
Initialization module for the trading orchestrator.

This module contains initialization logic that runs once at startup:
- Autonomous system initialization
- Agent infrastructure setup (Agent 10, Agent 12)
- Database initialization
- Account and service setup
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any, Optional, TYPE_CHECKING

from polytrader.analytics.ic_calculator import ICCalculator
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database
from polytrader.data.storage.outcome_store import initialize_outcome_store
from polytrader.orchestration.autonomous_system import (
    AutonomousSystem,
    AutonomousSystemConfig,
)
from polytrader.orchestration.ic_computation_service import initialize_ic_service
from polytrader.orchestration.live_performance_monitor import AlertThresholds
from polytrader.orchestration.outcome_tracker import initialize_outcome_tracker

if TYPE_CHECKING:
    from polytrader.data.ingestion.polymarket import MarketDiscoveryService
    from polytrader.signals.polymarket.trade_planner import TradePlanner

logger = get_logger(__name__)


class OrchestratorInitializer:
    """Handles one-time initialization for the trading orchestrator.

    Extracts initialization logic from TradingOrchestrator for cleaner
    separation of concerns.
    """

    def __init__(
        self,
        database: Database,
        trade_planner: "TradePlanner",
        market_discovery: "MarketDiscoveryService",
    ) -> None:
        """Initialize the orchestrator initializer.

        Args:
            database: Database instance.
            trade_planner: Trade planner for strategy access.
            market_discovery: Market discovery service.
        """
        self.database = database
        self.trade_planner = trade_planner
        self.market_discovery = market_discovery

        # Initialized components (set during init methods)
        self.outcome_store: Optional[Any] = None
        self.outcome_tracker: Optional[Any] = None
        self.ic_calculator: Optional[ICCalculator] = None
        self.ic_service: Optional[Any] = None

        logger.info("orchestrator_initializer_created")

    def initialize_autonomous_system(self) -> AutonomousSystem:
        """Initialize autonomous optimization system.

        Phase 3 configuration enables:
        - Live monitoring
        - Ranking loop
        - Regime detection
        - A/B testing
        - Bandit allocation
        - Feedback control

        Returns:
            Initialized AutonomousSystem instance.
        """
        # Get list of active strategies from trade planner
        strategy_names = self._get_strategy_names()

        # Phase 3 configuration: Autonomous optimization enabled
        config = AutonomousSystemConfig(
            # Enable monitoring
            live_monitoring_enabled=True,
            # Observational components
            ranking_loop_enabled=True,
            regime_detection_enabled=True,
            # Enable autonomous optimization (Phase 3)
            ab_testing_enabled=True,
            bandit_allocation_enabled=True,
            feedback_control_enabled=True,
            # Keep online learning disabled until more trade history
            online_learning_enabled=False,
            # A/B testing settings
            max_concurrent_ab_tests=3,
            ab_test_allocation=0.20,
            ab_test_min_samples=50,
            # Alert thresholds
            alert_thresholds=AlertThresholds(
                min_sharpe=0.3,
                max_drawdown=0.40,
                min_win_rate=0.35,
                max_loss_streak=10,
                min_trades_for_alert=20,
            ),
        )

        system = AutonomousSystem(
            strategies=strategy_names,
            database=self.database,
            config=config,
        )

        logger.info(
            "autonomous_system_initialized_phase3",
            ranking_loop=True,
            regime_detection=True,
            ab_testing=True,
            bandit_allocation=True,
            feedback_control=True,
            online_learning=False,
            strategies=strategy_names,
        )

        return system

    def _get_strategy_names(self) -> list[str]:
        """Get list of active strategy names from trade planner.

        Returns:
            List of strategy names.
        """
        strategy_names = []
        try:
            if hasattr(self.trade_planner, "strategy_registry") and self.trade_planner.strategy_registry:
                strategy_names = self.trade_planner.strategy_registry.list_all()

            if not strategy_names:
                # Fallback: Use common strategy names
                strategy_names = [
                    "mean_reversion",
                    "trend_following",
                    "learning_strategy",
                ]
                logger.info(
                    "using_default_strategy_names",
                    strategies=strategy_names,
                )
        except Exception as e:
            logger.warning(
                "failed_to_get_strategy_names",
                error=str(e),
                using_defaults=True,
            )
            strategy_names = [
                "mean_reversion",
                "trend_following",
                "learning_strategy",
            ]

        return strategy_names

    def initialize_agent_infrastructure(self) -> None:
        """Initialize Agent 10 (Edge Estimation) & Agent 12 (IC Analysis) infrastructure.

        Sets up:
        - Outcome store for recording trade results
        - Outcome tracker for both agents
        - IC computation service for Agent 12
        """
        try:
            # Initialize outcome store (Agent 12)
            self.outcome_store = initialize_outcome_store(self.database)
            logger.info("outcome_store_initialized")

            # Initialize IC calculator (Agent 12)
            self.ic_calculator = ICCalculator(
                min_samples=80,
                strong_ic_threshold=0.08,
                weak_ic_threshold=0.03,
            )
            logger.info("ic_calculator_initialized")

            # Initialize IC computation service (Agent 12)
            self.ic_service = initialize_ic_service(
                database=self.database,
                ic_calculator=self.ic_calculator,
                outcome_store=self.outcome_store,
            )
            logger.info("ic_computation_service_initialized")

            # Initialize outcome tracker (Agent 10, Agent 12, Strategy Performance)
            kelly_engine = None
            if hasattr(self.trade_planner, "kelly_engine"):
                kelly_engine = self.trade_planner.kelly_engine

            performance_tracker = None
            if hasattr(self.trade_planner, "performance_tracker"):
                performance_tracker = self.trade_planner.performance_tracker

            self.outcome_tracker = initialize_outcome_tracker(
                kelly_engine=kelly_engine,
                ic_outcome_store=self.outcome_store,
                performance_tracker=performance_tracker,
            )
            logger.info(
                "outcome_tracker_initialized",
                edge_tracking=kelly_engine is not None,
                ic_tracking=True,
                performance_tracking=performance_tracker is not None,
            )

            logger.info(
                "agent_infrastructure_initialized",
                agents=["Agent 10", "Agent 12"],
            )

        except Exception as e:
            import traceback

            logger.critical(
                "ic_service_initialization_failed",
                error=str(e),
                traceback=traceback.format_exc(),
                impact="IC computation DISABLED - signal caching will NOT work, strategy validation unavailable",
                agents_affected=["Agent 10 (Outcome Tracker)", "Agent 12 (IC Analysis)"],
            )

            # Set to None so we don't try to use them
            # Note: Trading loop will check "if self.ic_service:" before scheduling IC task
            self.outcome_store = None
            self.outcome_tracker = None
            self.ic_service = None

            # Could optionally raise here to fail fast instead of silent failure:
            # raise RuntimeError(f"IC service initialization failed: {e}") from e

    async def initialize_database(self) -> None:
        """Populate database with markets if empty (first run)."""
        try:
            with self.database.session() as session:
                from polytrader.data.storage.models import MarketModel

                # Check if markets table is empty
                count = session.query(MarketModel).count()

                if count == 0:
                    logger.info("database_empty_running_initial_discovery")

                    # Run initial market discovery
                    synced = await asyncio.to_thread(
                        self.market_discovery.discover_markets,
                        status="open",
                        limit=500,
                        incremental=False,
                    )

                    logger.info("initial_discovery_completed", markets=synced)
                else:
                    logger.info("database_already_populated", market_count=count)

        except Exception as e:
            logger.error(
                "database_initialization_failed",
                error=str(e),
                exc_info=True,
            )
            # Continue startup even if initialization fails

    async def initialize_account(self, account_service: Any) -> None:
        """Initialize trading account if it doesn't exist.

        Args:
            account_service: Account service for initialization.
        """
        try:
            account_service.initialize_account(
                account_id="default",
                initial_cash=Decimal("10000"),
            )
            logger.info("account_initialized")
        except Exception as e:
            logger.warning("account_initialization_failed", error=str(e))

    async def initialize_idempotency(self) -> None:
        """Initialize idempotency manager with database persistence.

        CRITICAL: This prevents duplicate orders on service restart.
        """
        try:
            from polytrader.core.idempotency import initialize_idempotency_manager

            initialize_idempotency_manager(database=self.database)
            logger.info("idempotency_manager_initialized_with_database")
        except Exception as e:
            logger.critical(
                "idempotency_initialization_failed",
                error=str(e),
                warning="CRITICAL: Duplicate orders may occur on restart!",
            )
