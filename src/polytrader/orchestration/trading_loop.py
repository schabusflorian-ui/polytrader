"""
Main trading loop orchestrator.

Coordinates all trading system components in a continuous loop.
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional, TYPE_CHECKING

import yaml

from polytrader.core.account_service import AccountService
from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.ingestion.market_discovery import MarketDiscoveryService

# CRITICAL: Initialize logging first, before any loggers are created
# This enables Railway log filtering (drops INFO/DEBUG to prevent rate limiting)
setup_logging()
from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService
from polytrader.data.storage import Database, MarketRepository, get_database
from polytrader.data.storage.repositories import OrderbookSnapshotRepository
from polytrader.execution.polymarket.resolution_monitor import ResolutionMonitor
from polytrader.orchestration.events import EventBus, EventType
from polytrader.orchestration.lifecycle import LifecycleManager
from polytrader.orchestration.scheduler import TaskScheduler
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
from polytrader.signals.polymarket.trade_planner import TradePlanner
from polytrader.signals.polymarket.realtime_arbitrage_detector import (
    RealtimeArbitrageDetector,
    ArbitrageOpportunity,
)

# Hot paths (latency-critical, isolated from scheduler)
from polytrader.orchestration.hot_paths.arbitrage_handler import ArbitrageHandler
from polytrader.orchestration.hot_paths.signal_pipeline import SignalPipeline
from polytrader.core.latency_tracker import get_e2e_latency_tracker

# Scheduled tasks (grouped by function)
from polytrader.orchestration.scheduled_tasks import (
    MarketTasks,
    MonitoringTasks,
    ReconciliationTasks,
)

# Initialization module
from polytrader.orchestration.initialization import OrchestratorInitializer

# PHASE 1: Autonomous optimization system (monitoring only)
from polytrader.orchestration.autonomous_system import (
    AutonomousSystem,
    AutonomousSystemConfig,
)
from polytrader.orchestration.live_performance_monitor import AlertThresholds

# Risk monitoring system
from polytrader.execution.risk_monitoring import PositionMonitoringService

# Tail position monitoring (Taleb-style optionality exits)
from polytrader.orchestration.tail_position_monitor import (
    TailPositionMonitorService,
    create_tail_position_monitor,
)

# Dynamic recalibration pipeline (Bill Benter concept)
from polytrader.orchestration.recalibration_orchestrator import (
    RecalibrationOrchestrator,
    RecalibrationConfig,
    create_recalibration_orchestrator,
)

# Agent 10 & 12 integration
from polytrader.orchestration.outcome_tracker import OutcomeTracker, initialize_outcome_tracker
from polytrader.orchestration.ic_computation_service import ICComputationService, initialize_ic_service
from polytrader.data.storage.outcome_store import OutcomeStore, initialize_outcome_store
from polytrader.analytics.ic_calculator import ICCalculator

# Health check / heartbeat for container orchestration
from polytrader.orchestration.health import HeartbeatManager

# Alert delivery service (external notifications: Slack, Email, PagerDuty)
from polytrader.monitoring.alert_delivery import (
    AlertDeliveryService,
    get_alert_delivery_service,
)

# Market Context Service (unified factors + metrics + exploitability)
from polytrader.analytics.context import (
    MarketContextService,
    create_market_context_service,
)

# Resolution Path Service (Markov chain for market resolution dynamics)
from polytrader.analytics.regime.integration import (
    ResolutionPathService,
    PositionLifecycleManager,
    create_resolution_service,
    create_lifecycle_manager,
)

if TYPE_CHECKING:
    from polytrader.execution.polymarket.execution_service import PolymarketExecutionService

logger = get_logger(__name__)


class TradingOrchestrator:
    """Main orchestrator for the trading system.

    Coordinates market discovery, signal generation, trade planning,
    execution, and resolution monitoring in a continuous loop.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        event_bus: Optional[EventBus] = None,
        lifecycle_manager: Optional[LifecycleManager] = None,
        scheduler: Optional[TaskScheduler] = None,
    ) -> None:
        """Initialize trading orchestrator.

        Args:
            database: Database instance (uses global if None).
            event_bus: Event bus instance (creates new if None).
            lifecycle_manager: Lifecycle manager (creates new if None).
            scheduler: Task scheduler (creates new if None).
        """
        self.database = database or get_database()
        self.settings = get_settings()
        self.event_bus = event_bus or EventBus()
        self.lifecycle = lifecycle_manager or LifecycleManager(database=self.database)
        self.scheduler = scheduler or TaskScheduler()
        self.account_service = AccountService(database=self.database)

        # Initialize services
        self.market_discovery = MarketDiscoveryService(database=self.database)
        
        # Lazy import to avoid circular dependency
        from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
        self.execution_service = PolymarketExecutionService(database=self.database)
        
        # ResolutionMonitor will be initialized with kelly_engine after trade_planner is created
        # (see _initialize_outcome_tracking method)
        self.resolution_monitor = None

        # Initialize orderbook streaming (if enabled)
        self.orderbook_streaming = None
        self.orderbook_analyzer = None
        if self.settings.orderbook_streaming_enabled:
            self.orderbook_streaming = OrderbookStreamingService(
                database=self.database,
                max_snapshot_history=self.settings.orderbook_max_snapshot_history,
            )
            self.orderbook_analyzer = OrderbookAnalyzer(
                database=self.database,
                streaming_service=self.orderbook_streaming,
            )
            logger.info("orderbook_streaming_initialized")

        # Initialize real-time arbitrage detector and handler (if enabled)
        # Monitors WebSocket price updates for statistical arbitrage opportunities
        # Uses isolated ArbitrageHandler for optimal latency
        self.realtime_arbitrage_detector = None
        self.arbitrage_handler: Optional[ArbitrageHandler] = None
        self._realtime_ingestion = None
        if getattr(self.settings, 'realtime_arbitrage_enabled', True):
            # Create handler first (detector will be set after)
            self.arbitrage_handler = ArbitrageHandler(
                database=self.database,
                execution_service=self.execution_service,
                event_bus=self.event_bus,
                realtime_arbitrage_detector=None,  # Set after detector creation
                account_service=self.account_service,
            )

            # Create detector with handler's callback
            self.realtime_arbitrage_detector = RealtimeArbitrageDetector(
                database=self.database,
                min_deviation=getattr(
                    self.settings, 'realtime_arbitrage_min_deviation', Decimal("0.003")
                ),
                cooldown_seconds=getattr(
                    self.settings, 'realtime_arbitrage_cooldown_seconds', 5.0
                ),
                on_opportunity=self.arbitrage_handler.handle_arbitrage_opportunity,
            )

            # Wire detector back to handler
            self.arbitrage_handler.realtime_arbitrage_detector = self.realtime_arbitrage_detector

            logger.info("realtime_arbitrage_handler_initialized")
        else:
            logger.info("realtime_arbitrage_detector_disabled")
        
        # Check for HRP environment variable
        enable_hrp = os.environ.get("USE_HRP_PORTFOLIO_OPTIMIZATION", "false").lower() == "true"
        hrp_config = None
        
        if enable_hrp:
            # Load HRP config from YAML
            config_path = Path("config/portfolio_optimization.yaml")
            if config_path.exists():
                try:
                    with open(config_path) as f:
                        config = yaml.safe_load(f)
                        portfolio_config = config.get("portfolio_optimization", {})
                        hrp_config = portfolio_config.get("hrp", {})
                        # Merge with category_limits and rebalancing
                        hrp_config = {
                            **hrp_config,
                            "category_limits": portfolio_config.get("category_limits", {}),
                            "rebalancing": portfolio_config.get("rebalancing", {}),
                        }
                    logger.info("hrp_config_loaded_from_yaml", path=str(config_path))
                except Exception as e:
                    logger.warning(
                        "hrp_config_load_failed",
                        error=str(e),
                        path=str(config_path),
                        using_defaults=True,
                    )
            else:
                logger.warning("hrp_config_file_not_found", path=str(config_path), using_defaults=True)
        
        # Agent 08: Entry timing optimizer (optional, for paper and live)
        entry_timing_optimizer = None
        if self.settings.use_entry_timing_optimizer:
            try:
                from polytrader.signals.polymarket.entry_timing_optimizer import (
                    EntryTimingOptimizer,
                )
                kwargs = {}
                if self.settings.agent_08_weak_signal_threshold is not None:
                    kwargs["weak_signal_threshold"] = self.settings.agent_08_weak_signal_threshold
                if self.settings.agent_08_near_expiry_hours is not None:
                    kwargs["near_expiry_hours"] = self.settings.agent_08_near_expiry_hours
                if self.settings.agent_08_strong_signal_early_enter is not None:
                    kwargs["strong_signal_early_enter_threshold"] = self.settings.agent_08_strong_signal_early_enter
                entry_timing_optimizer = EntryTimingOptimizer(**kwargs)
                logger.info("entry_timing_optimizer_enabled", agent="agent_08", **kwargs)
            except Exception as e:
                logger.warning(
                    "entry_timing_optimizer_init_failed",
                    error=str(e),
                    continuing_without_timing=True,
                )

        # Initialize TradePlanner with unified signals, orderbook, and entry timing
        self.trade_planner = TradePlanner(
            database=self.database,
            event_bus=self.event_bus,
            enable_unified_signals=self.settings.use_unified_signals,
            orderbook_analyzer=self.orderbook_analyzer,
            enable_hrp=enable_hrp,
            hrp_config=hrp_config,
            entry_timing_optimizer=entry_timing_optimizer,
        )

        if self.orderbook_analyzer:
            logger.info("trade_planner_initialized_with_orderbook_analyzer")

        # Initialize risk dashboard (lazy-load)
        self.risk_dashboard: Optional[Any] = None

        # PHASE 1: Initialize autonomous optimization system (monitoring only)
        self.autonomous_system = self._initialize_autonomous_system()

        # Initialize risk monitoring service
        self.risk_monitoring = None
        if self.settings.risk_monitoring_enabled:
            self.risk_monitoring = PositionMonitoringService(
                database=self.database,
                execution_service=self.execution_service,
            )
            logger.info("risk_monitoring_initialized")

        # Initialize strategy health monitoring
        from polytrader.signals.polymarket.strategy_health import StrategyHealthMonitor
        self.strategy_health_monitor = StrategyHealthMonitor(
            database=self.database,
            persist_to_db=True,
            error_threshold=5,
            error_window_seconds=60,
            latency_threshold_ms=1000.0,
            circuit_breaker_timeout_seconds=300,
        )
        logger.info("strategy_health_monitor_initialized")

        # Initialize alert delivery service (external notifications)
        self.alert_delivery_service = get_alert_delivery_service(database=self.database)
        logger.info("alert_delivery_service_initialized")

        # Initialize Agent 10 & 12 infrastructure
        self._initialize_agent_infrastructure()

        # Initialize tail position monitor (Taleb-style optionality exits)
        self.tail_position_monitor = None
        if self.settings.tail_position_monitoring_enabled:
            self.tail_position_monitor = create_tail_position_monitor(
                database=self.database,
                event_bus=self.event_bus,
                execution_service=self.execution_service,
                max_daily_bleed_pct=getattr(self.settings, 'tail_max_daily_bleed_pct', 0.002),
                min_optionality_theta_ratio=getattr(self.settings, 'tail_min_optionality_ratio', 5.0),
                auto_execute_exits=getattr(self.settings, 'tail_auto_execute_exits', False),
            )
            logger.info("tail_position_monitor_initialized")

        # Initialize recalibration orchestrator (Bill Benter dynamic recalibration)
        self.recalibration_orchestrator = None
        if getattr(self.settings, 'recalibration_enabled', True):
            self.recalibration_orchestrator = create_recalibration_orchestrator(
                database=self.database,
                config=RecalibrationConfig(
                    ic_check_interval_hours=getattr(self.settings, 'recalibration_ic_check_hours', 1.0),
                    weight_update_interval_hours=getattr(self.settings, 'recalibration_weight_update_hours', 24.0),
                    factor_retirement_interval_hours=getattr(self.settings, 'recalibration_retirement_check_hours', 168.0),
                    ic_drift_threshold=getattr(self.settings, 'recalibration_ic_drift_threshold', 0.15),
                    enabled=True,
                    dry_run=getattr(self.settings, 'recalibration_dry_run', False),
                ),
            )
            logger.info("recalibration_orchestrator_initialized")

        # Initialize Market Context Service (unified factors + metrics + exploitability)
        # Provides tiered calculation: Tier 1 (top 100 markets every 15 min), Tier 2 (all active markets every 60 min)
        self.market_context_service: Optional[MarketContextService] = None
        if getattr(self.settings, 'market_context_enabled', True):
            try:
                self.market_context_service = create_market_context_service(
                    database=self.database,
                    cache_ttl_seconds=getattr(self.settings, 'market_context_cache_ttl', 300),
                    tier1_market_count=getattr(self.settings, 'market_context_tier1_count', 100),
                )
                logger.info(
                    "market_context_service_initialized",
                    cache_ttl=getattr(self.settings, 'market_context_cache_ttl', 300),
                    tier1_count=getattr(self.settings, 'market_context_tier1_count', 100),
                )
            except Exception as e:
                logger.warning(
                    "market_context_service_init_failed",
                    error=str(e),
                    continuing_without_context=True,
                )

        # Resolution Path Service (Markov chain for market resolution dynamics)
        # Provides time-to-resolution estimates and exit recommendations
        self.resolution_path_service: Optional[ResolutionPathService] = None
        self.position_lifecycle_manager: Optional[PositionLifecycleManager] = None
        if getattr(self.settings, 'resolution_path_enabled', True):
            try:
                self.resolution_path_service = create_resolution_service()
                self.position_lifecycle_manager = create_lifecycle_manager()
                
                # Wire lifecycle manager to execution service
                if self.execution_service and self.position_lifecycle_manager:
                    self.execution_service.lifecycle_manager = self.position_lifecycle_manager
                    
                logger.info("resolution_path_service_initialized")
            except Exception as e:
                logger.warning(
                    "resolution_path_service_init_failed",
                    error=str(e),
                    continuing_without_resolution_path=True,
                )

        # Initialize SignalPipeline (hot path for signal generation)
        self.signal_pipeline: Optional[SignalPipeline] = None
        if self.trade_planner:
            self.signal_pipeline = SignalPipeline(
                database=self.database,
                trade_planner=self.trade_planner,
                account_service=self.account_service,
                event_bus=self.event_bus,
                resolution_path_service=self.resolution_path_service,
                autonomous_system=self.autonomous_system,
            )
            logger.info("signal_pipeline_initialized")

        # Initialize scheduled task modules
        self.monitoring_tasks = MonitoringTasks(
            database=self.database,
            event_bus=self.event_bus,
            lifecycle=self.lifecycle,
            account_service=self.account_service,
            execution_service=self.execution_service,
            alert_delivery_service=self.alert_delivery_service,
            tail_position_monitor=self.tail_position_monitor,
            position_lifecycle_manager=self.position_lifecycle_manager,
            ic_service=self.ic_service,
        )
        logger.info("monitoring_tasks_initialized")

        self.market_tasks = MarketTasks(
            database=self.database,
            event_bus=self.event_bus,
            market_discovery=self.market_discovery,
            settings=self.settings,
            orderbook_streaming=self.orderbook_streaming,
            market_context_service=self.market_context_service,
        )
        logger.info("market_tasks_initialized")

        self.reconciliation_tasks = ReconciliationTasks(
            database=self.database,
            event_bus=self.event_bus,
            account_service=self.account_service,
            settings=self.settings,
            trade_planner=self.trade_planner,
        )
        logger.info("reconciliation_tasks_initialized")

        # State tracking
        self.running = False
        self.loop_interval = self.settings.trading_loop_interval_seconds

        # Phase 3.4: Removed last_* timestamp tracking - scheduler handles timing
        # No longer need: last_market_discovery, last_signal_generation, last_resolution_check

        # Initialize heartbeat manager for container health checks
        heartbeat_dir = os.environ.get("HEARTBEAT_DIR", "/app/state")
        self.heartbeat = HeartbeatManager(
            service_name="trading-loop",
            heartbeat_dir=heartbeat_dir,
            max_age_seconds=300,  # 5 minutes
        )
        logger.info("heartbeat_manager_initialized", heartbeat_dir=heartbeat_dir)

        # Phase 3.4: Task intervals configured in scheduler only
        # Scheduler tasks handle all timing - see _setup_scheduled_tasks()
        # No longer maintained in main loop

        # Register lifecycle callbacks
        self.lifecycle.register_startup_callback(self._on_startup)
        self.lifecycle.register_shutdown_callback(self._on_shutdown)

    def _initialize_autonomous_system(self) -> AutonomousSystem:
        """Initialize autonomous optimization system for Phase 1.
        
        Phase 1 enables monitoring only - no automated actions.
        """
        # Get list of active strategies from trade planner
        strategy_names = []
        try:
            # Extract strategy names from registered strategies
            if hasattr(self.trade_planner, 'signal_engine') and self.trade_planner.signal_engine:
                strategy_names = [
                    strategy.name 
                    for strategy in self.trade_planner.signal_engine.strategies
                ]
            
            if not strategy_names:
                # Fallback: Use common strategy names
                strategy_names = ["mean_reversion", "trend_following", "learning_strategy"]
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
            strategy_names = ["mean_reversion", "trend_following", "learning_strategy"]
        
        # Phase 3 configuration: Autonomous optimization enabled
        # Now that signal generation and trade planning are working,
        # enable optimization features to learn from trade outcomes.
        config = AutonomousSystemConfig(
            # Enable monitoring
            live_monitoring_enabled=True,

            # Observational components
            ranking_loop_enabled=True,      # Track strategy rankings
            regime_detection_enabled=True,  # Detect market regime changes

            # Enable autonomous optimization (Phase 3)
            ab_testing_enabled=True,        # 3 concurrent tests, 20% allocation
            bandit_allocation_enabled=True, # Thompson Sampling for strategy selection
            feedback_control_enabled=True,  # Auto-pause on drawdown

            # Keep online learning disabled until more trade history
            online_learning_enabled=False,  # Enable after 100+ trades

            # A/B testing settings
            max_concurrent_ab_tests=3,
            ab_test_allocation=0.20,        # 20% of capital to test variants
            ab_test_min_samples=50,         # Lower for paper trading

            # Alert thresholds (will trigger feedback actions)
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
    
    def _initialize_agent_infrastructure(self) -> None:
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
            
            # Initialize outcome tracker (Agent 10 & 12)
            # Get Kelly engine from trade planner
            kelly_engine = None
            if hasattr(self.trade_planner, 'kelly_engine'):
                kelly_engine = self.trade_planner.kelly_engine
            
            self.outcome_tracker = initialize_outcome_tracker(
                kelly_engine=kelly_engine,
                ic_outcome_store=self.outcome_store,
            )
            logger.info(
                "outcome_tracker_initialized",
                edge_tracking=kelly_engine is not None,
                ic_tracking=True,
            )
            
            # IC computation is scheduled in _setup_scheduled_tasks()
            logger.info("ic_computation_service_ready")
            
            logger.info("agent_infrastructure_initialized", agents=["Agent 10", "Agent 12"])
            
        except Exception as e:
            logger.error(
                "agent_infrastructure_initialization_failed",
                error=str(e),
                hint="Agents 10 & 12 will not function correctly",
            )
            # Set to None so we don't try to use them
            self.outcome_store = None
            self.outcome_tracker = None
            self.ic_service = None

    async def _on_startup(self) -> None:
        """Startup callback."""
        # Initialize database with markets if empty (first run)
        await self._initialize_database()

        # CRITICAL: Initialize idempotency with database persistence
        # This prevents duplicate orders on service restart
        try:
            from polytrader.core.idempotency import initialize_idempotency_manager
            initialize_idempotency_manager(database=self.database)
            logger.info("idempotency_manager_initialized_with_database")
        except Exception as e:
            logger.critical(
                "idempotency_initialization_failed",
                error=str(e),
                warning="CRITICAL: Duplicate orders may occur on restart!"
            )

        # Initialize account if it doesn't exist
        try:
            self.account_service.initialize_account(account_id="default", initial_cash=Decimal("10000"))
        except Exception as e:
            logger.warning("account_initialization_failed", error=str(e))

        # Start risk dashboard
        try:
            from polytrader.risk.polymarket.risk_dashboard import RiskDashboard

            self.risk_dashboard = RiskDashboard(
                database=self.database,
                event_bus=self.event_bus,
                update_interval=30.0,  # Update every 30 seconds
                execution_service=self.execution_service,
            )
            await self.risk_dashboard.start()
            logger.info("risk_dashboard_started")
        except Exception as e:
            logger.warning("risk_dashboard_startup_failed", error=str(e))

        # PHASE 1: Start autonomous monitoring system
        try:
            await self.autonomous_system.start()
            logger.info("autonomous_monitoring_started_phase1")
        except Exception as e:
            logger.warning("autonomous_system_startup_failed", error=str(e))

        # Start risk monitoring service
        if self.risk_monitoring:
            try:
                await self.risk_monitoring.start()
                logger.info("risk_monitoring_started")
            except Exception as e:
                logger.warning("risk_monitoring_startup_failed", error=str(e))

        await self.scheduler.start()
        await self._setup_scheduled_tasks()

    async def _initialize_database(self) -> None:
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
                        incremental=False
                    )
                    
                    logger.info("initial_discovery_completed", markets=synced)
                else:
                    logger.info("database_already_populated", market_count=count)
                    
        except Exception as e:
            logger.error("database_initialization_failed", error=str(e), exc_info=True)
            # Continue startup even if initialization fails

    async def _on_shutdown(self) -> None:
        """Shutdown callback.

        Graceful shutdown sequence:
        1. Stop accepting new trades
        2. Cancel all pending orders
        3. Run final reconciliation
        4. Stop monitoring services
        5. Stop scheduler
        """
        logger.info("graceful_shutdown_started")

        # STEP 1: Cancel all pending orders
        try:
            await self._cancel_all_pending_orders()
        except Exception as e:
            logger.error("shutdown_cancel_orders_failed", error=str(e), exc_info=True)

        # STEP 2: Run final reconciliation to ensure state consistency
        try:
            await self._run_final_reconciliation()
        except Exception as e:
            logger.error("shutdown_reconciliation_failed", error=str(e), exc_info=True)

        # STEP 3: Stop real-time arbitrage ingestion
        if self._realtime_ingestion:
            try:
                await self._realtime_ingestion.stop()
                logger.info("realtime_arbitrage_ingestion_stopped")
            except Exception as e:
                logger.warning("realtime_arbitrage_ingestion_shutdown_failed", error=str(e))

        # STEP 4: Stop risk dashboard
        if self.risk_dashboard:
            try:
                await self.risk_dashboard.stop()
                logger.info("risk_dashboard_stopped")
            except Exception as e:
                logger.warning("risk_dashboard_shutdown_failed", error=str(e))

        # STEP 5: Stop autonomous monitoring system
        if self.autonomous_system:
            try:
                await self.autonomous_system.stop()
                logger.info("autonomous_monitoring_stopped_phase1")
            except Exception as e:
                logger.warning("autonomous_system_shutdown_failed", error=str(e))

        # STEP 6: Stop risk monitoring service
        if self.risk_monitoring:
            try:
                await self.risk_monitoring.stop()
                logger.info("risk_monitoring_stopped")
            except Exception as e:
                logger.warning("risk_monitoring_shutdown_failed", error=str(e))

        # STEP 7: Stop scheduler (wait for in-progress tasks)
        await self.scheduler.stop(wait=True)
        logger.info("graceful_shutdown_completed")

    async def _cancel_all_pending_orders(self) -> None:
        """Cancel all pending orders during graceful shutdown."""
        from polytrader.data.storage.repositories import OrderRepository
        from polytrader.execution.polymarket.models import OrderStatus

        try:
            with self.database.session() as session:
                order_repo = OrderRepository(session)
                pending_orders = order_repo.get_by_status(
                    [OrderStatus.PENDING.value, OrderStatus.SUBMITTED.value]
                )

                if not pending_orders:
                    logger.info("shutdown_no_pending_orders")
                    return

                logger.info("shutdown_cancelling_pending_orders", count=len(pending_orders))

                cancelled = 0
                failed = 0
                for order in pending_orders:
                    try:
                        if self.execution_service and order.broker_order_id:
                            self.execution_service.cancel_order(order.broker_order_id)
                            cancelled += 1
                    except Exception as e:
                        logger.warning(
                            "shutdown_cancel_order_failed",
                            order_id=order.id,
                            broker_order_id=order.broker_order_id,
                            error=str(e),
                        )
                        failed += 1

                logger.info(
                    "shutdown_orders_cancelled",
                    cancelled=cancelled,
                    failed=failed,
                    total=len(pending_orders),
                )

        except Exception as e:
            logger.error("shutdown_cancel_orders_error", error=str(e), exc_info=True)

    async def _run_final_reconciliation(self) -> None:
        """Run final order and position reconciliation during shutdown."""
        try:
            # Only run if we have the necessary services
            if not self.settings.paper_trading and self.order_reconciliation:
                logger.info("shutdown_running_final_reconciliation")
                await asyncio.to_thread(self.order_reconciliation.reconcile_orders)
                logger.info("shutdown_final_reconciliation_completed")
            else:
                logger.info("shutdown_skipping_reconciliation", paper_trading=self.settings.paper_trading)
        except Exception as e:
            logger.error("shutdown_final_reconciliation_error", error=str(e), exc_info=True)

    async def _setup_scheduled_tasks(self) -> None:
        """Setup scheduled tasks using modular task classes.

        Phase 4: Tasks are now delegated to specialized task classes:
        - MarketTasks: Market discovery, context calculation
        - MonitoringTasks: Health checks, drawdown, OHLCV health
        - ReconciliationTasks: Position sync, account reconciliation

        Benefits:
        - Cleaner separation of concerns
        - Easier testing of individual task modules
        - Reduced trading_loop.py complexity
        """
        # === MARKET TASKS ===
        self.scheduler.add_periodic_task(
            task_id="market_discovery",
            func=self.market_tasks.discover_markets_task,
            interval_seconds=self.settings.market_discovery_interval_minutes * 60,
            timeout_seconds=120,
        )

        # === SIGNAL GENERATION (Hot Path - SignalPipeline) ===
        self.scheduler.add_periodic_task(
            task_id="signal_generation",
            func=self._generate_signals_task,
            interval_seconds=self.settings.signal_generation_interval_minutes * 60,
            timeout_seconds=45,
        )

        # === RECONCILIATION TASKS ===
        self.scheduler.add_periodic_task(
            task_id="resolution_monitoring",
            func=self.reconciliation_tasks.monitor_resolutions_task,
            interval_seconds=self.settings.resolution_monitoring_interval_minutes * 60,
            timeout_seconds=300,
        )

        self.scheduler.add_periodic_task(
            task_id="position_valuation",
            func=self.reconciliation_tasks.position_valuation_task,
            interval_seconds=120,
            timeout_seconds=60,
        )

        self.scheduler.add_periodic_task(
            task_id="reconciliation",
            func=self.reconciliation_tasks.reconciliation_task,
            interval_seconds=300,
            timeout_seconds=120,
        )

        self.scheduler.add_periodic_task(
            task_id="position_sync",
            func=self.reconciliation_tasks.sync_positions_task,
            interval_seconds=300,
            timeout_seconds=120,
        )

        # === MONITORING TASKS ===
        self.scheduler.add_periodic_task(
            task_id="health_check",
            func=self.monitoring_tasks.health_check_task,
            interval_seconds=self.settings.health_check_interval_seconds,
            timeout_seconds=30,
        )

        self.scheduler.add_periodic_task(
            task_id="alert_delivery",
            func=self.monitoring_tasks.deliver_alerts_task,
            interval_seconds=30,
            timeout_seconds=15,
        )
        logger.info("alert_delivery_task_scheduled", interval_seconds=30)

        self.scheduler.add_periodic_task(
            task_id="drawdown_protection",
            func=self.monitoring_tasks.check_drawdown_protection_task,
            interval_seconds=30,
            timeout_seconds=15,
        )

        self.scheduler.add_periodic_task(
            task_id="ohlcv_health_check",
            func=self.monitoring_tasks.check_ohlcv_health,
            interval_seconds=1800,
        )

        # Tail position monitoring (Taleb-style optionality exits)
        if self.tail_position_monitor:
            self.scheduler.add_periodic_task(
                task_id="tail_position_monitoring",
                func=self.monitoring_tasks.check_tail_positions_task,
                interval_seconds=1800,
            )
            logger.info("tail_position_monitoring_scheduled")

        # Whale monitoring delegated to standalone service
        if self.settings.whale_tracking_enabled:
            logger.info(
                "whale_monitoring_delegated_to_service",
                message="Whale monitoring handled by standalone whale-monitoring service",
            )

        # Dynamic recalibration pipeline (Bill Benter concept)
        if self.recalibration_orchestrator:
            # Hourly IC check (global)
            self.scheduler.add_periodic_task(
                task_id="recalibration_ic_check",
                func=self._run_ic_check_task,
                interval_seconds=3600,  # 1 hour
            )
            
            # Daily weight optimization (global)
            self.scheduler.add_periodic_task(
                task_id="recalibration_daily",
                func=self._run_daily_recalibration_task,
                interval_seconds=86400,  # 24 hours
            )
            
            # Daily category-specific recalibration (runs after global)
            self.scheduler.add_periodic_task(
                task_id="recalibration_categories",
                func=self._run_category_recalibration_task,
                interval_seconds=86400,  # 24 hours
            )
            
            # Weekly factor retirement check
            self.scheduler.add_periodic_task(
                task_id="recalibration_retirement",
                func=self._run_retirement_check_task,
                interval_seconds=604800,  # 7 days
            )
            
            logger.info("recalibration_tasks_scheduled")

        # Market Context Service scheduled tasks (tiered calculation)
        if self.market_context_service:
            # Tier 1: Top 100 markets (by volume) every 15 minutes
            self.scheduler.add_periodic_task(
                task_id="market_context_tier1",
                func=self.market_tasks.calculate_market_context_tier1_task,
                interval_seconds=900,  # 15 minutes
            )

            # Tier 2: All active markets every 60 minutes
            self.scheduler.add_periodic_task(
                task_id="market_context_tier2",
                func=self.market_tasks.calculate_market_context_tier2_task,
                interval_seconds=3600,  # 60 minutes
            )

            # Daily cleanup of old context records (90 day retention)
            self.scheduler.add_periodic_task(
                task_id="market_context_cleanup",
                func=self.market_tasks.cleanup_market_context_task,
                interval_seconds=86400,  # 24 hours
            )
            
            logger.info(
                "market_context_tasks_scheduled",
                tier1_interval_minutes=15,
                tier2_interval_minutes=60,
                cleanup_interval_hours=24,
            )

        # Daily IC computation (Agent 12 — Information Coefficient)
        if self.ic_service:
            self.scheduler.add_periodic_task(
                task_id="ic_computation_daily",
                func=self.monitoring_tasks.compute_daily_ic_task,
                interval_seconds=86400,  # 24 hours
            )
            logger.info("ic_computation_scheduled")

        logger.info("scheduled_tasks_setup_completed")

    def _handle_shutdown_signal(self, sig) -> None:
        """Handle SIGTERM/SIGINT for graceful shutdown."""
        import signal as signal_mod
        sig_name = signal_mod.Signals(sig).name
        logger.info("shutdown_signal_received", signal=sig_name)
        self.running = False

    async def _handle_arbitrage_opportunity(
        self,
        opportunity: ArbitrageOpportunity,
    ) -> None:
        """Handle detected arbitrage opportunity (delegates to ArbitrageHandler).

        DEPRECATED: Use self.arbitrage_handler.handle_arbitrage_opportunity() directly.
        This wrapper is kept for backward compatibility.
        """
        if self.arbitrage_handler:
            await self.arbitrage_handler.handle_arbitrage_opportunity(opportunity)
        else:
            logger.warning("arbitrage_handler_not_initialized")

    async def _execute_concurrent_orders(
        self,
        orders: list[tuple[Any, Any, Optional[Any]]],
    ) -> list[Any]:
        """Execute concurrent orders (delegates to ArbitrageHandler).

        DEPRECATED: Use self.arbitrage_handler.execute_concurrent_orders() directly.
        """
        if self.arbitrage_handler:
            return await self.arbitrage_handler.execute_concurrent_orders(orders)
        return []

    async def _start_realtime_arbitrage_ingestion(self) -> None:
        """Start real-time arbitrage ingestion (delegates to ArbitrageHandler).

        DEPRECATED: Use self.arbitrage_handler.start_realtime_arbitrage_ingestion() directly.
        """
        if self.arbitrage_handler:
            await self.arbitrage_handler.start_realtime_arbitrage_ingestion()

    async def run(self) -> None:
        """Run the main trading loop."""
        logger.info("trading_orchestrator_starting")

        # Register signal handlers for graceful shutdown (Railway sends SIGTERM)
        import signal
        loop = asyncio.get_event_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, self._handle_shutdown_signal, sig)

        # Circuit breaker: stop trading after too many consecutive errors
        max_consecutive_errors = getattr(self.settings, 'max_consecutive_loop_errors', 10)
        consecutive_errors = 0

        try:
            # Startup
            await self.lifecycle.startup()

            # Start orderbook streaming if enabled
            if self.orderbook_streaming:
                try:
                    await self.orderbook_streaming.start()
                    logger.info("orderbook_streaming_started")
                except Exception as e:
                    logger.error("orderbook_streaming_start_failed", error=str(e), exc_info=True)
                    # Continue without orderbook streaming

            # Start real-time arbitrage ingestion (if enabled)
            # Subscribes to WebSocket price updates for arbitrage-candidate markets
            if self.arbitrage_handler:
                try:
                    await self.arbitrage_handler.start_realtime_arbitrage_ingestion()
                except Exception as e:
                    logger.error(
                        "realtime_arbitrage_ingestion_start_failed",
                        error=str(e),
                        exc_info=True,
                    )
                    # Continue without real-time arbitrage detection

            self.running = True
            await self.event_bus.publish(
                EventType.SYSTEM_STARTED,
                {"timestamp": datetime.now(timezone.utc).isoformat()},
                source="orchestrator",
            )

            logger.info("trading_orchestrator_started")

            # Main loop
            while self.running:
                loop_start = datetime.now(timezone.utc)

                # CRITICAL: Check kill switch at start of every loop iteration
                # Kill switch is activated by reconciliation on position mismatches
                # or manually via CLI. Must halt trading immediately when active.
                from polytrader.orchestration.kill_switch import get_kill_switch
                kill_switch = get_kill_switch()
                if kill_switch.is_active():
                    state = kill_switch.get_state()
                    logger.critical(
                        "kill_switch_active_halting_trading",
                        activated_by=state.activated_by,
                        activation_reason=state.activation_reason,
                        activated_at=str(state.activated_at) if state.activated_at else None,
                    )
                    await self.event_bus.publish(
                        EventType.ERROR,
                        {
                            "type": "kill_switch_active",
                            "severity": "CRITICAL",
                            "reason": state.activation_reason,
                            "action": "trading_halted",
                        },
                        source="orchestrator",
                    )
                    break

                try:
                    # Run trading cycle
                    await self._trading_cycle()

                    # Calculate loop duration
                    loop_duration = (datetime.now(timezone.utc) - loop_start).total_seconds()

                    # Record heartbeat for container health checks
                    self.heartbeat.beat(
                        cycle_duration_seconds=loop_duration,
                        metadata={"cycle_type": "trading"},
                    )

                    # Log loop completion
                    logger.debug(
                        "trading_loop_iteration_completed",
                        duration_seconds=loop_duration,
                    )

                    # Reset circuit breaker on successful cycle
                    consecutive_errors = 0

                    # Wait before next iteration
                    await asyncio.sleep(self.loop_interval)

                except asyncio.CancelledError:
                    logger.info("trading_loop_cancelled")
                    break
                except Exception as e:
                    consecutive_errors += 1
                    logger.error(
                        "trading_loop_error",
                        error=str(e),
                        consecutive_errors=consecutive_errors,
                        max_consecutive_errors=max_consecutive_errors,
                        exc_info=True,
                    )
                    # Record error in heartbeat
                    self.heartbeat.record_error(str(e))

                    await self.event_bus.publish(
                        EventType.ERROR,
                        {"error": str(e), "source": "trading_loop", "consecutive": consecutive_errors},
                        source="orchestrator",
                    )

                    # Circuit breaker: stop if too many consecutive errors
                    if consecutive_errors >= max_consecutive_errors:
                        logger.critical(
                            "trading_loop_circuit_breaker_triggered",
                            consecutive_errors=consecutive_errors,
                            action="stopping_loop",
                        )
                        break

                    # Continue running despite errors
                    await asyncio.sleep(self.loop_interval)

        finally:
            # Shutdown
            self.running = False
            
            # Remove heartbeat file on graceful shutdown
            self.heartbeat.remove()
            
            await self.lifecycle.shutdown()
            await self.event_bus.publish(
                EventType.SYSTEM_STOPPED,
                {"timestamp": datetime.now(timezone.utc).isoformat()},
                source="orchestrator",
            )
            logger.info("trading_orchestrator_stopped")

    async def _trading_cycle(self) -> None:
        """Execute one trading cycle.

        Phase 3.4: All scheduled tasks (market discovery, signal generation,
        resolution monitoring) are now handled exclusively by the scheduler.

        The main loop performs health monitoring and raises if critical tasks are failing.
        This ensures the circuit breaker in the main loop catches scheduler failures.
        """
        # Check scheduler health - raise exception if tasks are failing
        # This connects scheduler failures to the main loop's circuit breaker
        health = self.scheduler.get_task_health()

        if not health["is_healthy"]:
            stale_tasks = health.get("stale_tasks", [])
            logger.error(
                "scheduler_health_check_failed",
                stale_tasks=stale_tasks,
                scheduler_running=health.get("scheduler_running"),
                task_count=health.get("task_count"),
            )

            # Emit event for alerting
            await self.event_bus.publish(
                EventType.ERROR,
                {
                    "type": "scheduler_unhealthy",
                    "severity": "WARNING",
                    "stale_tasks": stale_tasks,
                    "task_count": health.get("task_count"),
                },
                source="orchestrator",
            )

            # If scheduler itself isn't running, that's critical
            if not health.get("scheduler_running"):
                raise RuntimeError(
                    f"Scheduler is not running! Cannot execute trading tasks."
                )

            # If critical tasks are stale, raise to trigger circuit breaker
            critical_tasks = {"market_discovery", "signal_generation", "position_valuation", "reconciliation"}
            stale_critical = set(stale_tasks) & critical_tasks
            if stale_critical:
                raise RuntimeError(
                    f"Critical scheduled tasks are stale: {stale_critical}. "
                    f"Circuit breaker may trigger if this continues."
                )

        # Log health status periodically (every ~10 iterations to reduce noise)
        if hasattr(self, "_health_log_counter"):
            self._health_log_counter += 1
        else:
            self._health_log_counter = 0

        if self._health_log_counter % 10 == 0:
            logger.debug(
                "scheduler_health_ok",
                task_count=health.get("task_count"),
                scheduler_running=health.get("scheduler_running"),
            )

    # Phase 3.4: Removed _should_* time-check methods
    # Scheduler handles all timing - no manual interval checks needed

    async def _generate_signals_and_execute(self) -> None:
        """Generate signals and execute trades (delegates to SignalPipeline).

        DEPRECATED: Use self.signal_pipeline.generate_signals_and_execute() directly.
        """
        if self.signal_pipeline:
            await self.signal_pipeline.generate_signals_and_execute()
        else:
            logger.warning("signal_pipeline_not_initialized")

    async def _generate_signals_task(self) -> None:
        """Scheduled task for signal generation."""
        await self._generate_signals_and_execute()

    # =========================================================================
    # RECALIBRATION TASKS (Bill Benter Dynamic Recalibration)
    # =========================================================================

    async def _run_ic_check_task(self) -> None:
        """Scheduled task for hourly IC check (recalibration pipeline).
        
        Monitors factor IC performance and triggers weight adjustments
        when drift exceeds threshold.
        """
        if not self.recalibration_orchestrator:
            return
        
        try:
            logger.debug("recalibration_ic_check_starting")
            
            event = await self.recalibration_orchestrator.run_hourly_ic_check()
            
            if event.changes_made:
                logger.info(
                    "recalibration_ic_check_changes",
                    changes=event.changes_made,
                )
            
            # Publish event if significant drift detected
            if event.details.get("should_update_weights"):
                await self.event_bus.publish(
                    EventType.ANOMALY_DETECTED,
                    data={
                        "type": "ic_drift_detected",
                        "drift": event.details.get("ic_drift", {}),
                        "update_reason": event.details.get("update_reason"),
                    },
                    source="recalibration_orchestrator",
                )
            
            logger.debug(
                "recalibration_ic_check_completed",
                success=event.success,
            )
            
        except Exception as e:
            logger.error("recalibration_ic_check_failed", error=str(e), exc_info=True)

    async def _run_daily_recalibration_task(self) -> None:
        """Scheduled task for daily recalibration (weight optimization).
        
        Runs full IC analysis and optimizes factor weights.
        """
        if not self.recalibration_orchestrator:
            return
        
        try:
            logger.debug("recalibration_daily_starting")
            
            event = await self.recalibration_orchestrator.run_daily_recalibration()
            
            if event.changes_made:
                logger.info(
                    "recalibration_daily_changes",
                    changes=event.changes_made,
                )
                
                # Publish event for weight updates
                await self.event_bus.publish(
                    EventType.SIGNAL_GENERATED,
                    data={
                        "type": "factor_weights_updated",
                        "new_weights": event.details.get("optimized_weights", {}),
                        "recent_ics": event.details.get("recent_ics", {}),
                    },
                    source="recalibration_orchestrator",
                )
            
            logger.debug(
                "recalibration_daily_completed",
                success=event.success,
            )
            
        except Exception as e:
            logger.error("recalibration_daily_failed", error=str(e), exc_info=True)

    async def _run_retirement_check_task(self) -> None:
        """Scheduled task for weekly factor retirement check.
        
        Retires factors with consistently low IC.
        """
        if not self.recalibration_orchestrator:
            return
        
        try:
            logger.debug("recalibration_retirement_check_starting")
            
            event = await self.recalibration_orchestrator.run_weekly_retirement_check()
            
            if event.changes_made:
                logger.warning(
                    "recalibration_factor_retirement",
                    changes=event.changes_made,
                )
                
                # Publish event for factor retirement
                await self.event_bus.publish(
                    EventType.ANOMALY_DETECTED,
                    data={
                        "type": "factor_retirement",
                        "retired_factors": event.details.get("retired_this_check", []),
                        "at_risk_factors": event.details.get("at_risk_factors", []),
                    },
                    source="recalibration_orchestrator",
                )
            
            logger.debug(
                "recalibration_retirement_check_completed",
                success=event.success,
            )
            
        except Exception as e:
            logger.error("recalibration_retirement_check_failed", error=str(e), exc_info=True)

    async def _run_category_recalibration_task(self) -> None:
        """Scheduled task for category-specific recalibration.
        
        Runs IC analysis and weight optimization for each market category
        (crypto, politics, sports, etc.) separately.
        """
        if not self.recalibration_orchestrator:
            return
        
        try:
            logger.debug("recalibration_category_starting")
            
            results = await self.recalibration_orchestrator.run_all_category_recalibration()
            
            # Aggregate results
            categories_updated = []
            for category, event in results.items():
                if event.changes_made:
                    categories_updated.append(category)
                    logger.debug(
                        "category_weights_updated",
                        category=category,
                        changes=event.changes_made,
                    )
            
            if categories_updated:
                # Publish event for category weight updates
                await self.event_bus.publish(
                    EventType.SIGNAL_GENERATED,
                    data={
                        "type": "category_weights_updated",
                        "categories_updated": categories_updated,
                        "all_weights": self.recalibration_orchestrator.get_all_category_weights(),
                    },
                    source="recalibration_orchestrator",
                )
            
            logger.debug(
                "recalibration_category_completed",
                total_categories=len(results),
                categories_updated=len(categories_updated),
            )
            
        except Exception as e:
            logger.error("recalibration_category_failed", error=str(e), exc_info=True)
    async def stop(self) -> None:
        """Stop the orchestrator."""
        logger.info("trading_orchestrator_stopping")
        self.running = False

        # Stop orderbook streaming if enabled
        if self.orderbook_streaming:
            try:
                await self.orderbook_streaming.stop()
                logger.info("orderbook_streaming_stopped")
            except Exception as e:
                logger.error("orderbook_streaming_stop_failed", error=str(e))

    def get_state(self) -> dict[str, any]:  # type: ignore[type-arg]
        """Get orchestrator state.

        Returns:
            Dictionary with orchestrator state.
        """
        return {
            "running": self.running,
            "loop_interval": self.loop_interval,
            # Phase 3.4: Removed last_* timestamps - scheduler tracks task execution
            "scheduled_tasks": self.scheduler.get_task_count(),
            "event_count": self.event_bus.get_event_count(),
            "lifecycle_state": self.lifecycle.get_state().value,
            "uptime_seconds": self.lifecycle.get_uptime(),
        }


async def main():
    """Main entry point for trading loop."""
    orchestrator = TradingOrchestrator()
    
    try:
        await orchestrator.run()
    except KeyboardInterrupt:
        logger.info("received_keyboard_interrupt")
        await orchestrator.stop()
    except Exception as e:
        logger.error("orchestrator_failed", error=str(e), exc_info=True)
        await orchestrator.stop()
        raise


if __name__ == "__main__":
    asyncio.run(main())
