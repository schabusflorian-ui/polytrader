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

        # Initialize real-time arbitrage detector (if enabled)
        # Monitors WebSocket price updates for statistical arbitrage opportunities
        self.realtime_arbitrage_detector = None
        self._realtime_ingestion = None
        if getattr(self.settings, 'realtime_arbitrage_enabled', True):
            self.realtime_arbitrage_detector = RealtimeArbitrageDetector(
                database=self.database,
                min_deviation=getattr(
                    self.settings, 'realtime_arbitrage_min_deviation', Decimal("0.003")
                ),
                cooldown_seconds=getattr(
                    self.settings, 'realtime_arbitrage_cooldown_seconds', 5.0
                ),
                on_opportunity=self._handle_arbitrage_opportunity,
            )
            logger.info("realtime_arbitrage_detector_initialized")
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
        """Setup scheduled tasks.

        Phase 3.4: All task timing is now controlled exclusively by the scheduler.
        The main loop no longer performs manual time checks or conditionally
        runs tasks - scheduler handles all timing logic.

        Benefits:
        - No duplicate work (main loop + scheduler)
        - Easier to adjust intervals (config only)
        - Cleaner separation of concerns
        - Standard pattern for scheduled tasks
        """
        # Market discovery task (scheduler-only timing)
        # Timeout: 2 minutes (task interval is typically 5 minutes)
        self.scheduler.add_periodic_task(
            task_id="market_discovery",
            func=self._discover_markets_task,
            interval_seconds=self.settings.market_discovery_interval_minutes * 60,
            timeout_seconds=120,  # 2 minutes max
        )

        # Signal generation task (scheduler-only timing)
        # Timeout: 45 seconds (task interval is typically 1 minute)
        self.scheduler.add_periodic_task(
            task_id="signal_generation",
            func=self._generate_signals_task,
            interval_seconds=self.settings.signal_generation_interval_minutes * 60,
            timeout_seconds=45,  # 45 seconds max
        )

        # Resolution monitoring task (scheduler-only timing)
        # Timeout: 5 minutes (task interval is typically 10 minutes)
        self.scheduler.add_periodic_task(
            task_id="resolution_monitoring",
            func=self._monitor_resolutions_task,
            interval_seconds=self.settings.resolution_monitoring_interval_minutes * 60,
            timeout_seconds=300,  # 5 minutes max
        )

        # Health check task
        # Timeout: 30 seconds (should be fast)
        self.scheduler.add_periodic_task(
            task_id="health_check",
            func=self._health_check_task,
            interval_seconds=self.settings.health_check_interval_seconds,
            timeout_seconds=30,  # 30 seconds max
        )

        # Alert delivery task (deliver pending alerts to Slack/Email/PagerDuty)
        # Runs every 30 seconds to ensure timely notification delivery
        # Timeout: 15 seconds (should be very fast)
        self.scheduler.add_periodic_task(
            task_id="alert_delivery",
            func=self._deliver_alerts_task,
            interval_seconds=30,  # Check for pending alerts every 30 seconds
            timeout_seconds=15,  # 15 seconds max
        )
        logger.info("alert_delivery_task_scheduled", interval_seconds=30)

        # CONSOLIDATED: Position valuation (combines price updates + equity refresh)
        # Runs every 2 minutes for better performance (was 30s + 5min = 2 separate tasks)
        # Timeout: 60 seconds
        self.scheduler.add_periodic_task(
            task_id="position_valuation",
            func=self._position_valuation_task,
            interval_seconds=120,  # 2 minutes
            timeout_seconds=60,  # 1 minute max
        )

        # CONSOLIDATED: Reconciliation (combines order + account reconciliation)
        # Runs every 5 minutes for better efficiency (was 60s + daily = 2 separate tasks)
        # Timeout: 2 minutes
        self.scheduler.add_periodic_task(
            task_id="reconciliation",
            func=self._reconciliation_task,
            interval_seconds=300,  # 5 minutes
            timeout_seconds=120,  # 2 minutes max
        )

        # Position synchronization (every 5 minutes)
        # Timeout: 2 minutes
        self.scheduler.add_periodic_task(
            task_id="position_sync",
            func=self._sync_positions_task,
            interval_seconds=300,
            timeout_seconds=120,  # 2 minutes max
        )

        # Drawdown protection monitoring (every 30 seconds)
        # Timeout: 15 seconds (CRITICAL - must be fast)
        self.scheduler.add_periodic_task(
            task_id="drawdown_protection",
            func=self._check_drawdown_protection_task,
            interval_seconds=30,
            timeout_seconds=15,  # 15 seconds max - this is critical
        )
        
        # Whale monitoring is now handled by standalone whale-monitoring service
        # See: scripts/core/start/start_whale_monitoring_service.py
        # Deploy via: deployment/railway/start-whale-monitoring.sh
        #
        # The whale-monitoring service handles:
        # - Tiered monitoring (HOT/WARM/COLD at 2/5/15 min intervals)
        # - Trade derivation from position snapshots
        # - Tier promotion/demotion based on activity
        # - Leaderboard discovery for new whales
        # - Lifecycle management (validation/removal)
        # - Trader profile updates
        #
        # Trading loop only consumes whale data from:
        # - whale_derived_trades table
        # - trader_profiles table
        # - whale_activity_tiers table
        if self.settings.whale_tracking_enabled:
            logger.info(
                "whale_monitoring_delegated_to_service",
                message="Whale monitoring handled by standalone whale-monitoring service",
            )

        # OHLCV health monitoring (every 30 minutes)
        # NOTE: Real-time OHLCV collection should run as separate process via start_realtime_collection.py
        # This task monitors that OHLCV data is being collected
        self.scheduler.add_periodic_task(
            task_id="ohlcv_health_check",
            func=self._check_ohlcv_health,
            interval_seconds=1800,  # 30 minutes
        )

        # Tail position monitoring (Taleb-style optionality exits) - every 30 minutes
        if self.tail_position_monitor:
            self.scheduler.add_periodic_task(
                task_id="tail_position_monitoring",
                func=self._check_tail_positions_task,
                interval_seconds=1800,  # 30 minutes
            )
            logger.info("tail_position_monitoring_scheduled")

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
                func=self._calculate_market_context_tier1_task,
                interval_seconds=900,  # 15 minutes
            )
            
            # Tier 2: All active markets every 60 minutes
            self.scheduler.add_periodic_task(
                task_id="market_context_tier2",
                func=self._calculate_market_context_tier2_task,
                interval_seconds=3600,  # 60 minutes
            )
            
            # Daily cleanup of old context records (90 day retention)
            self.scheduler.add_periodic_task(
                task_id="market_context_cleanup",
                func=self._cleanup_market_context_task,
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
                func=self._compute_daily_ic_task,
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
        """Handle detected arbitrage opportunity for urgent execution.

        Called by RealtimeArbitrageDetector when price deviation detected.
        Bypasses normal signal aggregation for immediate execution.

        Args:
            opportunity: Detected arbitrage opportunity.
        """
        try:
            # Idempotency check: prevent duplicate orders within 10-second window
            # Key format: arb:{market_id}:{10-second-bucket}
            from polytrader.core.idempotency import get_idempotency_manager

            time_bucket = int(datetime.now(timezone.utc).timestamp() // 10)  # 10-second buckets
            idempotency_key = f"arb:{opportunity.market_id}:{time_bucket}"

            idempotency_manager = get_idempotency_manager()
            if idempotency_manager:
                existing = idempotency_manager.store.get(idempotency_key)
                if existing:
                    logger.debug(
                        "arbitrage_opportunity_duplicate_skipped",
                        market_id=opportunity.market_id,
                        idempotency_key=idempotency_key,
                    )
                    return
                # Mark as pending
                idempotency_manager.store.set(
                    key=idempotency_key,
                    request_hash=f"{opportunity.deviation}:{opportunity.direction.value}",
                    status="pending",
                    ttl_seconds=30,  # Short TTL for arbitrage
                )

            logger.info(
                "realtime_arbitrage_opportunity_received",
                market_id=opportunity.market_id,
                deviation=str(opportunity.deviation),
                direction=opportunity.direction.value,
                urgency=opportunity.urgency,
            )

            # Create signal from opportunity
            signal = self.realtime_arbitrage_detector.create_signal_from_opportunity(
                opportunity
            )

            # Get account equity for position sizing
            try:
                account = self.account_service.get_account("default")
                account_equity = account.equity
            except Exception as e:
                logger.warning(
                    "arbitrage_account_equity_failed",
                    error=str(e),
                    using_default=True,
                )
                account_equity = Decimal("10000")

            # Calculate position size (conservative for arbitrage)
            # Use 2% of equity per arbitrage trade max
            max_position_value = account_equity * Decimal("0.02")

            # Get market for order creation
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                db_market = market_repo.get(opportunity.market_id)

                if not db_market:
                    logger.warning(
                        "arbitrage_market_not_found",
                        market_id=opportunity.market_id,
                    )
                    return

                from polytrader.core.models_polymarket import Market, MarketStatus, MarketType

                market = Market(
                    id=db_market.id,
                    question=db_market.question,
                    slug=db_market.slug,
                    status=MarketStatus(db_market.status) if db_market.status else MarketStatus.OPEN,
                    market_type=MarketType(db_market.market_type) if db_market.market_type else MarketType.BINARY,
                    liquidity=db_market.liquidity,
                    volume_24h=db_market.volume_24h,
                    end_date=db_market.end_date,
                )

            # Create urgent order
            from polytrader.core.models import Order
            from polytrader.core.types import OrderSide, OrderType

            # Determine side based on direction
            side = OrderSide.BUY if signal.direction.value == "LONG" else OrderSide.SELL

            # Calculate quantity based on price and max position value
            best_outcome_id = signal.outcome_id
            best_price = opportunity.outcomes.get(best_outcome_id, Decimal("0.5"))
            if best_price > 0:
                quantity = min(
                    max_position_value / best_price,
                    Decimal("100"),  # Max 100 contracts per arb trade
                )
            else:
                quantity = Decimal("10")

            order = Order(
                market_id=opportunity.market_id,
                outcome_id=best_outcome_id,
                side=side,
                order_type=OrderType.MARKET,  # Market order for speed
                quantity=quantity,
                signal_source="realtime_statistical_arbitrage",
                metadata={
                    "urgency": "HIGH",
                    "deviation": str(opportunity.deviation),
                    "total_price": str(opportunity.total_price),
                    "detection_type": "realtime",
                },
            )

            # Fetch orderbook for better fill simulation
            orderbook = None
            try:
                with self.database.session() as session:
                    orderbook_repo = OrderbookSnapshotRepository(session)
                    orderbook = orderbook_repo.get_latest(
                        market_id=opportunity.market_id,
                        outcome_id=best_outcome_id,
                    )
                    if orderbook:
                        session.refresh(orderbook)
                        session.expunge(orderbook)
            except Exception as e:
                logger.warning(
                    "orderbook_fetch_failed_for_arbitrage",
                    market_id=opportunity.market_id,
                    error=str(e),
                )

            # Execute immediately
            logger.info(
                "executing_urgent_arbitrage_order",
                market_id=opportunity.market_id,
                side=side.value,
                quantity=str(quantity),
                deviation=str(opportunity.deviation),
                has_orderbook=orderbook is not None,
            )

            result = await self.execution_service.execute_order_async(
                order=order,
                market=market,
                orderbook=orderbook,
            )

            if result and result.success:
                logger.info(
                    "arbitrage_order_executed",
                    market_id=opportunity.market_id,
                    order_id=result.order_id if hasattr(result, 'order_id') else None,
                    fill_price=str(result.fill_price) if hasattr(result, 'fill_price') else None,
                )

                # Publish event
                await self.event_bus.publish(
                    EventType.ORDER_FILLED,
                    {
                        "market_id": opportunity.market_id,
                        "source": "realtime_arbitrage",
                        "deviation": str(opportunity.deviation),
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    },
                    source="orchestrator",
                )
            else:
                logger.warning(
                    "arbitrage_order_failed",
                    market_id=opportunity.market_id,
                    error=str(result.error) if result and hasattr(result, 'error') else "unknown",
                )

        except Exception as e:
            logger.error(
                "arbitrage_opportunity_handling_failed",
                market_id=opportunity.market_id,
                error=str(e),
                exc_info=True,
            )

    async def _execute_concurrent_orders(
        self,
        orders: list[tuple[Any, Any, Optional[Any]]],
    ) -> list[Any]:
        """Execute multiple orders concurrently for multi-leg arbitrage.

        This method executes orders in parallel using asyncio.gather,
        significantly reducing total execution time for multi-leg trades.

        Args:
            orders: List of (order, market, orderbook) tuples to execute.

        Returns:
            List of executed orders (or exceptions for failed orders).
        """
        if not orders:
            return []

        tasks = [
            self.execution_service.execute_order_async(
                order=order,
                market=market,
                orderbook=orderbook,
            )
            for order, market, orderbook in orders
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        executed = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                order, market, _ = orders[i]
                logger.error(
                    "concurrent_order_execution_failed",
                    market_id=market.id if market else None,
                    order_id=order.id if hasattr(order, 'id') else None,
                    error=str(result),
                )
            else:
                executed.append(result)

        logger.info(
            "concurrent_orders_executed",
            total=len(orders),
            successful=len(executed),
            failed=len(orders) - len(executed),
        )

        return executed

    async def _start_realtime_arbitrage_ingestion(self) -> None:
        """Start real-time ingestion for arbitrage-candidate markets.

        Subscribes to WebSocket price updates for markets with
        historical price deviations, enabling real-time arbitrage detection.
        """
        logger.info("realtime_arbitrage_ingestion_starting")
        try:
            from polytrader.data.ingestion import RealtimeIngestionService
            from polytrader.signals.polymarket.market_filter import MarketFilter

            # Find markets with historical arbitrage opportunities
            market_filter = MarketFilter(database=self.database)
            arb_markets = market_filter.find_statistical_arbitrage_markets(
                min_deviation=Decimal("0.003"),
                limit=30,  # Focus on top 30 arbitrage candidates
            )

            logger.info(
                "arbitrage_markets_found_for_subscription",
                count=len(arb_markets) if arb_markets else 0,
            )

            if not arb_markets:
                logger.info("no_arbitrage_markets_found_for_subscription")
                return

            # Build subscription list: (market_id, clob_token_id)
            market_outcomes = []
            with self.database.session() as session:
                from polytrader.data.storage.repositories import OutcomeRepository
                outcome_repo = OutcomeRepository(session)

                for market, deviation in arb_markets:
                    outcomes = outcome_repo.get_by_market(market.id)
                    for outcome in outcomes:
                        if outcome.clob_token_id:
                            market_outcomes.append(
                                (market.id, str(outcome.clob_token_id))
                            )

            if not market_outcomes:
                logger.warning("no_valid_outcomes_for_arbitrage_subscription")
                return

            # Start real-time ingestion with arbitrage callback
            self._realtime_ingestion = RealtimeIngestionService(self.database)
            await self._realtime_ingestion.start(
                market_outcomes=market_outcomes,
                on_price_update=self.realtime_arbitrage_detector.on_price_update,
            )

            logger.info(
                "realtime_arbitrage_ingestion_started",
                markets=len(arb_markets),
                subscriptions=len(market_outcomes),
                deviations=[f"{float(d):.4f}" for _, d in arb_markets[:5]],
            )

        except Exception as e:
            logger.error(
                "realtime_arbitrage_ingestion_start_failed",
                error=str(e),
                exc_info=True,
            )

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
            if self.realtime_arbitrage_detector:
                try:
                    await self._start_realtime_arbitrage_ingestion()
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

    async def _discover_markets(self) -> None:
        """Discover new markets."""
        logger.debug("market_discovery_started")
        try:
            # Run in thread since it's sync
            count = await asyncio.to_thread(
                self.market_discovery.discover_markets,
                status="open",
                limit=100,
                incremental=True,
            )

            # Phase 3.4: Removed self.last_market_discovery tracking - scheduler handles timing

            # Subscribe to orderbook updates for discovered markets
            if self.orderbook_streaming and count > 0:
                await self._subscribe_to_active_markets()

            await self.event_bus.publish(
                EventType.MARKET_DISCOVERED,
                {"count": count, "timestamp": datetime.now(timezone.utc).isoformat()},
                source="orchestrator",
            )

            logger.debug("market_discovery_completed", count=count)

        except Exception as e:
            logger.error("market_discovery_failed", error=str(e), exc_info=True)
            await self.event_bus.publish(
                EventType.ERROR,
                {"error": str(e), "source": "market_discovery"},
                source="orchestrator",
            )

    async def _subscribe_to_active_markets(self) -> None:
        """Subscribe to orderbook updates for active markets."""
        if not self.orderbook_streaming:
            return

        try:
            # Get active markets from database
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                # Get open markets (limit to avoid overwhelming the system)
                from polytrader.data.storage.models import MarketModel
                active_markets = session.query(MarketModel).filter(
                    MarketModel.status == "open"
                ).limit(50).all()

                subscribed_count = 0
                for market in active_markets:
                    # Get outcomes for this market
                    from polytrader.data.storage.repositories import OutcomeRepository
                    outcome_repo = OutcomeRepository(session)
                    outcomes = outcome_repo.get_by_market(market.id)

                    # Subscribe to each outcome's orderbook
                    for outcome in outcomes:
                        key = (market.id, outcome.id)
                        if key not in self.orderbook_streaming.subscribed_markets:
                            self.orderbook_streaming.subscribe_orderbook(market.id, outcome.id)
                            subscribed_count += 1

                logger.info("orderbook_markets_subscribed", count=subscribed_count)

        except Exception as e:
            logger.error("orderbook_subscription_failed", error=str(e), exc_info=True)

    async def _discover_markets_task(self) -> None:
        """Scheduled task for market discovery."""
        await self._discover_markets()

    async def _generate_signals_and_execute(self) -> None:
        """Generate signals and execute trades."""
        logger.debug("signal_generation_started")

        try:
            # Get account equity from account service
            try:
                account = self.account_service.get_account("default")
                account_equity = account.equity
            except Exception as e:
                logger.warning("failed_to_get_account_equity", error=str(e), using_default=True)
                # Fallback to default if account not found
                account_equity = Decimal("10000")

            # Plan trades (async call with unified signals support)
            # NOTE: min_signal_strength lowered to 0.05 for paper trading phase
            # to allow statistical arbitrage signals through (strength = deviation * 10)
            orders = await self.trade_planner.plan_trades(
                account_equity=account_equity,
                max_trades=10,
                min_signal_strength=0.05,
            )

            # Phase 3.4: Removed self.last_signal_generation tracking - scheduler handles timing

            # Filter orders by resolution path analysis (avoid near-resolution markets)
            if orders and self.resolution_path_service:
                orders = await self._filter_orders_by_resolution_path(orders)

            if orders:
                logger.info("orders_planned", count=len(orders))

                # Get markets for execution
                markets = {}
                with self.database.session() as session:
                    market_repo = MarketRepository(session)
                    for order in orders:
                        if order.market_id:
                            db_market = market_repo.get(order.market_id)
                            if db_market:
                                # Convert to Market model
                                from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
                                market = Market(
                                    id=db_market.id,
                                    slug=db_market.slug,
                                    question=db_market.question,
                                    description=db_market.description,
                                    category=db_market.category,
                                    status=MarketStatus(db_market.status),
                                    market_type=MarketType(db_market.market_type) if db_market.market_type else None,
                                    start_date=db_market.start_date,
                                    end_date=db_market.end_date,
                                    resolution_date=db_market.resolution_date,
                                    resolved_outcome_id=db_market.resolved_outcome_id,
                                    volume_total=db_market.volume_total,
                                    volume_24h=db_market.volume_24h,
                                    liquidity=db_market.liquidity,
                                )
                                markets[order.market_id] = market

                # Execute orders
                executed_orders = await asyncio.to_thread(
                    self.trade_planner.execute_planned_trades,
                    orders=orders,
                    markets=markets,
                )

                logger.info("orders_executed", count=len(executed_orders))

                # PHASE 1: Track trade outcomes with autonomous monitoring
                await self._track_trade_outcomes(executed_orders)

                # Publish events
                for order in executed_orders:
                    await self.event_bus.publish(
                        EventType.ORDER_SUBMITTED,
                        {
                            "order_id": str(order.id) if order.id else None,
                            "market_id": order.market_id,
                            "outcome_id": order.outcome_id,
                        },
                        source="orchestrator",
                    )

            await self.event_bus.publish(
                EventType.SIGNAL_GENERATED,
                {"count": len(orders), "timestamp": datetime.now(timezone.utc).isoformat()},
                source="orchestrator",
            )

            logger.debug("signal_generation_completed", orders_planned=len(orders))

        except Exception as e:
            logger.error("signal_generation_failed", error=str(e), exc_info=True)
            await self.event_bus.publish(
                EventType.ERROR,
                {"error": str(e), "source": "signal_generation"},
                source="orchestrator",
            )

    async def _generate_signals_task(self) -> None:
        """Scheduled task for signal generation."""
        await self._generate_signals_and_execute()

    async def _filter_orders_by_resolution_path(self, orders: list) -> list:
        """Filter orders using resolution path analysis.
        
        Removes orders for markets in extreme states (near resolution)
        or with poor time-to-resolution characteristics.
        
        Args:
            orders: List of planned orders.
            
        Returns:
            Filtered list of orders suitable for execution.
        """
        if not self.resolution_path_service:
            return orders
        
        filtered_orders = []
        
        for order in orders:
            try:
                # Get market info for resolution analysis
                market_price = 0.5  # Default
                category = None
                
                # Try to get market details
                with self.database.session() as session:
                    market_repo = MarketRepository(session)
                    db_market = market_repo.get(order.market_id)
                    if db_market:
                        # Use last known price or default
                        if hasattr(db_market, 'last_price') and db_market.last_price:
                            market_price = float(db_market.last_price)
                        category = db_market.category
                
                # Analyze resolution path
                analysis = self.resolution_path_service.analyze_market(
                    market_id=order.market_id,
                    current_price=market_price,
                    category=category,
                )
                
                if analysis.should_enter:
                    # Add resolution info to order metadata
                    if not hasattr(order, 'metadata') or order.metadata is None:
                        order.metadata = {}
                    order.metadata['resolution_state'] = analysis.current_state.value
                    order.metadata['time_to_resolution_hours'] = analysis.time_to_resolution_hours
                    order.metadata['position_size_multiplier'] = analysis.position_size_multiplier
                    
                    # Apply position size adjustment
                    if analysis.position_size_multiplier < 1.0:
                        original_quantity = order.quantity
                        order.quantity = order.quantity * Decimal(str(analysis.position_size_multiplier))
                        logger.info(
                            "order_quantity_adjusted_by_resolution_path",
                            market_id=order.market_id,
                            original_quantity=str(original_quantity),
                            adjusted_quantity=str(order.quantity),
                            multiplier=analysis.position_size_multiplier,
                            resolution_state=analysis.current_state.value,
                        )
                    
                    filtered_orders.append(order)
                else:
                    logger.info(
                        "order_filtered_by_resolution_path",
                        market_id=order.market_id,
                        reason=analysis.reasoning,
                        resolution_state=analysis.current_state.value,
                        time_to_resolution_hours=analysis.time_to_resolution_hours,
                    )
                    
            except Exception as e:
                logger.warning(
                    "resolution_path_analysis_failed",
                    market_id=order.market_id,
                    error=str(e),
                    including_order=True,
                )
                # Include order if analysis fails (fail open for resilience)
                filtered_orders.append(order)
        
        if len(filtered_orders) < len(orders):
            logger.info(
                "orders_filtered_by_resolution_path",
                original_count=len(orders),
                filtered_count=len(filtered_orders),
                removed_count=len(orders) - len(filtered_orders),
            )
        
        return filtered_orders

    async def _monitor_resolutions(self) -> None:
        """Monitor market resolutions."""
        logger.debug("resolution_monitoring_started")

        try:
            # Initialize resolution monitor if not already initialized
            if self.resolution_monitor is None:
                # Get kelly_engine from trade_planner if available
                kelly_engine = None
                if hasattr(self, 'trade_planner') and self.trade_planner and hasattr(self.trade_planner, 'kelly_engine'):
                    kelly_engine = self.trade_planner.kelly_engine
                
                self.resolution_monitor = ResolutionMonitor(
                    database=self.database,
                    kelly_engine=kelly_engine,
                )
                logger.info("resolution_monitor_initialized")
            
            # Get markets that are pending resolution
            pending_market_ids = await asyncio.to_thread(
                self.resolution_monitor.get_pending_resolutions
            ) if self.resolution_monitor else []

            # Also check some open markets (in case status changed)
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                open_markets = market_repo.list_open(limit=50)
                open_market_ids = [m.id for m in open_markets]

            # Combine and deduplicate
            market_ids = list(set(pending_market_ids + open_market_ids))

            if market_ids:
                # Run in thread since it's sync
                resolved_count = await asyncio.to_thread(
                    self.resolution_monitor.monitor_resolutions if self.resolution_monitor else lambda x: 0,
                    market_ids=market_ids,
                )

                # Phase 3.4: Removed self.last_resolution_check tracking - scheduler handles timing

                if resolved_count > 0:
                    logger.info("markets_resolved", count=resolved_count)
                    await self.event_bus.publish(
                        EventType.MARKET_RESOLVED,
                        {"count": resolved_count, "timestamp": datetime.now(timezone.utc).isoformat()},
                        source="orchestrator",
                    )

            logger.debug("resolution_monitoring_completed", checked=len(market_ids))

        except asyncio.CancelledError:
            # Graceful cancellation - log and re-raise for proper cleanup
            logger.warning(
                "resolution_monitoring_cancelled",
                message="Task cancelled mid-operation - unsettled markets will be retried",
            )
            raise  # Re-raise to propagate cancellation properly
        except Exception as e:
            logger.error("resolution_monitoring_failed", error=str(e), exc_info=True)
            await self.event_bus.publish(
                EventType.ERROR,
                {"error": str(e), "source": "resolution_monitoring"},
                source="orchestrator",
            )

    async def _monitor_resolutions_task(self) -> None:
        """Scheduled task for resolution monitoring with timeout protection."""
        timeout_seconds = 300  # 5 minute timeout
        try:
            await asyncio.wait_for(self._monitor_resolutions(), timeout=timeout_seconds)
        except asyncio.TimeoutError:
            logger.warning(
                "resolution_monitoring_timeout",
                timeout_seconds=timeout_seconds,
                message="Task timed out - unsettled markets will be retried next run",
            )
        except asyncio.CancelledError:
            logger.info("resolution_monitoring_cancelled_gracefully")
            raise  # Re-raise to let scheduler handle cleanup properly

    async def _health_check_task(self) -> None:
        """Scheduled task for health checks."""
        health = await self.lifecycle.check_health()
        await self.event_bus.publish(
            EventType.HEALTH_CHECK,
            health,
            source="orchestrator",
        )

    async def _deliver_alerts_task(self) -> None:
        """Scheduled task for delivering pending alerts to external channels.

        Delivers alerts from the database to:
        - Slack webhooks
        - Email (SendGrid/AWS SES)
        - PagerDuty/Opsgenie (if configured)

        Runs every 30 seconds to ensure timely notification delivery.
        """
        try:
            stats = await self.alert_delivery_service.deliver_pending_alerts()

            if stats["delivered"] > 0 or stats["failed"] > 0:
                logger.info(
                    "alert_delivery_completed",
                    delivered=stats["delivered"],
                    failed=stats["failed"],
                    skipped=stats["skipped"],
                )

            # Log errors if any failed
            if stats["failed"] > 0:
                logger.warning(
                    "alert_delivery_failures",
                    failed_count=stats["failed"],
                    message="Some alerts failed to deliver - check alert_delivery logs for details",
                )

        except Exception as e:
            logger.error("alert_delivery_task_failed", error=str(e), exc_info=True)

    async def _update_position_prices_task(self) -> None:
        """Scheduled task for updating position prices."""
        try:
            from polytrader.execution.polymarket.position_price_update import PositionPriceUpdateService

            service = PositionPriceUpdateService(database=self.database)
            updated = await asyncio.to_thread(service.update_all_positions)

            if updated > 0:
                # Trigger equity recalculation after price updates
                await self._refresh_equity_task()

            logger.debug("position_prices_updated", count=updated)

        except Exception as e:
            logger.error("position_price_update_failed", error=str(e), exc_info=True)

    async def _reconcile_orders_task(self) -> None:
        """Scheduled task for order reconciliation."""
        try:
            from polytrader.execution.polymarket.order_reconciliation import OrderReconciliationService

            service = OrderReconciliationService(database=self.database)
            reconciled = await asyncio.to_thread(service.reconcile_pending_orders)

            if reconciled > 0:
                logger.info("orders_reconciled", count=reconciled)

        except Exception as e:
            logger.error("order_reconciliation_failed", error=str(e), exc_info=True)

    async def _refresh_equity_task(self) -> None:
        """Scheduled task for refreshing account equity."""
        try:
            equity = await asyncio.to_thread(self.account_service.calculate_equity, "default")

            # Update account equity
            await asyncio.to_thread(
                self.account_service.update_equity,
                "default",
                equity,
                reason="Periodic equity refresh",
            )

            logger.debug("equity_refreshed", equity=str(equity))

        except Exception as e:
            logger.error("equity_refresh_failed", error=str(e), exc_info=True)

    async def _sync_positions_task(self) -> None:
        """Scheduled task for position synchronization with broker."""
        try:
            # Skip position sync in paper trading mode without broker credentials
            # This avoids spamming error logs when POLYMARKET_USERNAME is not set
            if self.settings.paper_trading:
                polymarket_username = getattr(self.settings, "polymarket_username", None)
                if not polymarket_username:
                    logger.debug("position_sync_skipped_paper_mode", reason="no_polymarket_username")
                    return

            from polytrader.execution.polymarket.position_sync import PositionSyncService

            service = PositionSyncService(database=self.database)
            stats = await asyncio.to_thread(service.sync_positions_from_broker)

            if stats.get("synced", 0) > 0:
                logger.info("positions_synced", **stats)
                # Refresh equity after sync
                await self._refresh_equity_task()

        except Exception as e:
            logger.error("position_sync_failed", error=str(e), exc_info=True)

    async def _reconcile_account_task(self) -> None:
        """Scheduled task for account reconciliation."""
        try:
            from polytrader.core.account_reconciliation import AccountReconciliationService

            service = AccountReconciliationService(database=self.database)
            report = await asyncio.to_thread(service.reconcile_account, "default")

            if not report.is_balanced:
                logger.warning(
                    "account_reconciliation_discrepancy",
                    account_id=report.account_id,
                    balance_discrepancy=str(report.balance_discrepancy),
                    equity_discrepancy=str(report.equity_discrepancy),
                )
            else:
                logger.info("account_reconciliation_passed", account_id=report.account_id)

        except Exception as e:
            logger.error("account_reconciliation_failed", error=str(e), exc_info=True)

    async def _position_valuation_task(self) -> None:
        """CONSOLIDATED: Position prices + equity refresh (runs every 2 minutes).
        
        Combines:
        - Position price updates (was: every 30s)
        - Equity refresh (was: every 5min)
        
        Performance improvement: 2 tasks → 1 task, reduced DB connection pressure.
        """
        try:
            # Step 1: Update position prices
            from polytrader.execution.polymarket.position_price_update import PositionPriceUpdateService
            
            price_service = PositionPriceUpdateService(database=self.database)
            updated = await asyncio.to_thread(price_service.update_all_positions)
            
            # Step 2: Refresh equity (always run after price updates)
            equity = await asyncio.to_thread(self.account_service.calculate_equity, "default")
            await asyncio.to_thread(
                self.account_service.update_equity,
                "default",
                equity,
                reason="Periodic position valuation",
            )
            
            logger.debug(
                "position_valuation_complete",
                positions_updated=updated,
                equity=str(equity),
            )
            
        except Exception as e:
            logger.error("position_valuation_failed", error=str(e), exc_info=True)
    
    async def _reconciliation_task(self) -> None:
        """CONSOLIDATED: Order + account + position reconciliation (runs every 5 minutes).

        Combines:
        - Order reconciliation (pending orders with broker)
        - Account reconciliation (balance check)
        - Position reconciliation (internal vs broker positions - CRITICAL)

        Position reconciliation triggers kill switch on critical mismatch.
        """
        try:
            # Step 1: Reconcile pending orders
            from polytrader.execution.polymarket.order_reconciliation import OrderReconciliationService

            order_service = OrderReconciliationService(database=self.database)
            reconciled = await asyncio.to_thread(order_service.reconcile_pending_orders)

            # Step 2: Full account reconciliation
            from polytrader.core.account_reconciliation import AccountReconciliationService

            account_service = AccountReconciliationService(database=self.database)
            account_report = await asyncio.to_thread(account_service.reconcile_account, "default")

            # Step 3: CRITICAL - Position reconciliation with broker
            # This checks if our internal position records match what broker reports
            # Triggers kill switch if there's a critical mismatch
            # In paper trading mode without broker credentials, we still do internal
            # consistency checks but skip the broker comparison

            from polytrader.execution.reconciliation_service import (
                get_reconciliation_service,
                get_kill_switch,
                KillSwitchTrigger,
            )

            skip_broker_reconciliation = False
            if self.settings.paper_trading:
                polymarket_username = getattr(self.settings, "polymarket_username", None)
                if not polymarket_username:
                    skip_broker_reconciliation = True
                    logger.info(
                        "broker_reconciliation_limited_paper_mode",
                        reason="no_polymarket_username",
                        message="Running internal reconciliation only - broker position check skipped",
                    )

            position_service = get_reconciliation_service()

            if skip_broker_reconciliation:
                # In paper mode without credentials, still log reconciliation status
                # but don't attempt broker API calls that would fail
                logger.info(
                    "reconciliation_completed_paper_mode",
                    orders_reconciled=reconciled,
                    account_balanced=account_report.is_balanced,
                    broker_check="skipped",
                )
                return

            position_report = position_service.reconcile_positions()

            if position_report.has_critical_mismatch:
                logger.critical(
                    "position_mismatch_detected",
                    total_positions=position_report.total_positions,
                    mismatch_count=position_report.mismatch_count,
                    mismatches=[
                        {
                            "market_id": m.market_id[:16],
                            "difference_pct": f"{m.difference_pct:.2f}%",
                        }
                        for m in position_report.mismatches[:5]
                    ],
                )

                # Trigger kill switch immediately - this is a CRITICAL safety mechanism
                kill_switch = get_kill_switch()
                mismatch_details = ", ".join(
                    [
                        f"{m.market_id[:8]}... ({m.difference_pct:.2f}%)"
                        for m in position_report.mismatches[:3]
                    ]
                )
                kill_switch.activate(
                    reason=f"Position mismatch detected: {position_report.mismatch_count} positions differ. Details: {mismatch_details}",
                    triggered_by=KillSwitchTrigger.RECONCILIATION,
                )

                # Emit event for alerting
                await self.event_bus.publish(
                    EventType.ERROR,
                    {
                        "type": "position_mismatch",
                        "severity": "CRITICAL",
                        "mismatch_count": position_report.mismatch_count,
                        "total_positions": position_report.total_positions,
                        "action": "kill_switch_activated",
                    },
                    source="reconciliation_service",
                )

            # Log results
            if reconciled > 0 or not account_report.is_balanced or position_report.total_positions > 0:
                logger.info(
                    "reconciliation_complete",
                    orders_reconciled=reconciled,
                    account_balanced=account_report.is_balanced,
                    positions_checked=position_report.total_positions,
                    positions_matched=position_report.total_positions - position_report.mismatch_count,
                    balance_discrepancy=str(account_report.balance_discrepancy) if not account_report.is_balanced else None,
                )

            if not account_report.is_balanced:
                logger.warning(
                    "account_reconciliation_discrepancy",
                    account_id=account_report.account_id,
                    balance_discrepancy=str(account_report.balance_discrepancy),
                    equity_discrepancy=str(account_report.equity_discrepancy),
                )

        except Exception as e:
            logger.error("reconciliation_failed", error=str(e), exc_info=True)

    async def _check_ohlcv_health(self) -> None:
        """Monitor OHLCV data collection health (scheduled task - every 30 minutes).
        
        This task verifies that OHLCV data is being collected for Agent 05 (Timing Master).
        Real-time collection should run via scripts/start_realtime_collection.py.
        """
        try:
            from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
            from datetime import datetime, timedelta, timezone
            
            with self.database.session() as session:
                ohlcv_repo = OHLCVBarRepository(session)
                
                # Check for recent OHLCV bars (last 15 minutes)
                since = datetime.now(timezone.utc) - timedelta(minutes=15)
                
                # Sample a few markets to check (use same session)
                from polytrader.data.storage.repositories import MarketRepository
                market_repo = MarketRepository(session)
                sample_markets = market_repo.list_open(limit=5)
                
                if not sample_markets:
                    logger.warning("ohlcv_health_check_no_markets")
                    return
                
                markets_with_recent_data = 0
                total_recent_bars = 0
                
                for market in sample_markets:
                    recent_bars = ohlcv_repo.get_recent(
                        market_id=market.id,
                        since=since,
                        limit=10
                    )
                    if recent_bars:
                        markets_with_recent_data += 1
                        total_recent_bars += len(recent_bars)
                
                if markets_with_recent_data == 0:
                    logger.warning(
                        "ohlcv_collection_stalled",
                        message="No OHLCV bars in last 15 minutes. Check if start_realtime_collection.py is running."
                    )
                else:
                    logger.info(
                        "ohlcv_collection_healthy",
                        markets_with_data=markets_with_recent_data,
                        total_markets_checked=len(sample_markets),
                        recent_bars=total_recent_bars
                    )
                        
        except Exception as e:
            logger.error("ohlcv_health_check_failed", error=str(e), exc_info=True)
    
    async def _check_drawdown_protection_task(self) -> None:
        """Scheduled task for drawdown protection monitoring."""
        try:
            from polytrader.risk.polymarket.max_drawdown_protector import MaximumDrawdownProtector

            drawdown_protector = MaximumDrawdownProtector(
                account_service=self.account_service,
                execution_service=self.execution_service,
                database=self.database,
                account_id="default",
                lifecycle_manager=self.position_lifecycle_manager,
            )

            # Check and protect
            drawdown_state = await asyncio.to_thread(drawdown_protector.check_and_protect)

            # Log if in warning or breach state
            if drawdown_state.status.value in ["warning", "breached", "cooldown"]:
                logger.warning(
                    "drawdown_protection_active",
                    status=drawdown_state.status.value,
                    current_drawdown=drawdown_state.current_drawdown,
                    threshold=drawdown_state.max_drawdown_threshold,
                )

                # Emit event
                await self.event_bus.publish(
                    EventType.ERROR,
                    {
                        "type": "drawdown_protection",
                        "status": drawdown_state.status.value,
                        "current_drawdown": drawdown_state.current_drawdown,
                        "threshold": drawdown_state.max_drawdown_threshold,
                    },
                    source="drawdown_protector",
                )

        except Exception as e:
            logger.error("drawdown_protection_check_failed", error=str(e), exc_info=True)

    async def _track_trade_outcomes(self, executed_orders: list) -> None:
        """Track trade outcomes with autonomous monitoring system.
        
        Converts executed orders to TradeOutcome format and tracks them
        with the autonomous monitoring system for performance analysis.
        
        Args:
            executed_orders: List of executed Order objects.
        """
        if not executed_orders or not self.autonomous_system:
            return
        
        try:
            # Import TradeOutcome
            from polytrader.signals.polymarket.strategies.base_strategy import TradeOutcome
            from polytrader.core.models import Signal
            from polytrader.core.types import SignalDirection, OrderStatus
            
            # Process each executed order
            for order in executed_orders:
                # Only track filled or partially filled orders
                if order.status not in [OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED]:
                    continue
                
                # Get strategy name from signal or metadata
                strategy_name = "unknown"
                signal = None
                
                # Try to extract strategy from order metadata or signal
                if hasattr(order, 'metadata') and order.metadata:
                    strategy_name = order.metadata.get('strategy', 'unknown')
                
                # Try to get signal from order
                if hasattr(order, 'signal') and order.signal:
                    signal = order.signal
                    if hasattr(signal, 'source'):
                        strategy_name = signal.source or strategy_name
                else:
                    # Create a dummy signal for tracking
                    signal = Signal(
                        market_id=order.market_id or "unknown",
                        outcome_id=order.outcome_id or "unknown",
                        direction=SignalDirection.LONG if order.side.name == "BUY" else SignalDirection.SHORT,
                        strength=0.7,  # Default strength
                        source=strategy_name,
                    )
                
                # Calculate PnL (will be updated later when position closes)
                # For now, use filled quantity * price as a proxy
                filled_qty = order.filled_quantity or order.quantity
                pnl = 0.0  # Will be calculated when position is closed
                
                # Create TradeOutcome
                outcome = TradeOutcome(
                    market_id=order.market_id or "unknown",
                    outcome_id=order.outcome_id or "unknown",
                    signal=signal,
                    entry_price=float(order.price or 0.5),
                    exit_price=float(order.price or 0.5),  # Same for now
                    pnl=pnl,
                    was_profitable=True,  # Assume profitable for now (will update later)
                )
                
                # Track with autonomous system
                self.autonomous_system.on_trade_completed(strategy_name, outcome)
                
                logger.debug(
                    "trade_outcome_tracked",
                    strategy=strategy_name,
                    order_id=order.id,
                    market_id=order.market_id,
                )
        
        except Exception as e:
            logger.warning(
                "trade_outcome_tracking_failed",
                error=str(e),
                exc_info=True,
            )
    
    async def _check_tail_positions_task(self) -> None:
        """Scheduled task for tail position monitoring (Taleb-style optionality exits).
        
        This implements Taleb/Spitznagel's principle:
        - NO price-based exits (stop-loss defeats the purpose of tail positions)
        - Exit based on optionality exhaustion
        - Monitor portfolio-level theta bleed
        """
        if not self.tail_position_monitor:
            return
        
        try:
            logger.debug("tail_position_check_starting")
            
            # Get account equity for bleed calculations
            try:
                account = self.account_service.get_account("default")
                total_capital = float(account.equity)
            except Exception as e:
                logger.warning("failed_to_get_account_equity", error=str(e), using_default=True)
                total_capital = 10000.0  # Fallback
            
            # Run the check
            status = await self.tail_position_monitor.check_tail_positions(
                total_capital=total_capital
            )
            
            # Log high-priority exit triggers
            for trigger in status.exit_triggers:
                if trigger.urgency == "HIGH":
                    logger.warning(
                        "tail_position_exit_recommended",
                        market_id=trigger.market_id,
                        exit_reason=trigger.exit_reason,
                        trigger_type=trigger.trigger_type,
                        optionality_theta_ratio=trigger.optionality_theta_ratio,
                        days_to_resolution=trigger.days_to_resolution,
                    )
            
            # Log bleed alerts
            if status.bleed_alert:
                logger.warning(
                    "tail_portfolio_bleed_alert",
                    daily_bleed_pct=f"{status.daily_bleed_pct:.4%}",
                    message=status.bleed_alert_message,
                    positions_affected=status.total_tail_positions,
                )
            
            logger.debug(
                "tail_position_check_completed",
                total_positions=status.total_tail_positions,
                positions_to_exit=status.positions_to_exit,
                daily_bleed_pct=f"{status.daily_bleed_pct:.4%}",
            )
            
        except Exception as e:
            logger.error("tail_position_check_failed", error=str(e), exc_info=True)

    # =========================================================================
    # IC COMPUTATION TASK (Agent 12 — Signal Quality Measurement)
    # =========================================================================

    async def _compute_daily_ic_task(self) -> None:
        """Scheduled task for daily IC (Information Coefficient) computation.

        Measures signal quality per strategy by comparing predicted vs realized
        outcomes. Results feed into strategy weighting and recalibration.
        """
        if not self.ic_service:
            return

        try:
            logger.debug("ic_computation_daily_starting")

            results = await self.ic_service.compute_all_strategy_ic(
                lookback_days=90,
                min_samples=80,
            )

            logger.debug(
                "ic_computation_daily_completed",
                strategies_computed=results.get("strategies_computed", 0),
                strategies_skipped=results.get("strategies_skipped", 0),
                errors=results.get("errors", 0),
            )

        except Exception as e:
            logger.error("ic_computation_daily_failed", error=str(e), exc_info=True)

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

    # =========================================
    # Market Context Service Scheduled Tasks
    # =========================================

    async def _calculate_market_context_tier1_task(self) -> None:
        """Scheduled task for Tier 1 market context calculation (every 15 min).
        
        Calculates unified context (factors + metrics + exploitability) for top 100 markets by volume.
        """
        if not self.market_context_service:
            return
        
        try:
            # Ensure service is initialized
            if not self.market_context_service.is_initialized():
                await self.market_context_service.initialize()
            
            logger.debug("market_context_tier1_calculation_starting")
            
            count = await self.market_context_service.calculate_tier1_markets()
            
            logger.debug(
                "market_context_tier1_calculation_completed",
                markets_processed=count,
            )
            
        except Exception as e:
            logger.error("market_context_tier1_calculation_failed", error=str(e), exc_info=True)

    async def _calculate_market_context_tier2(self) -> None:
        """Inner implementation for Tier 2 market context calculation."""
        if not self.market_context_service:
            return

        # Ensure service is initialized
        if not self.market_context_service.is_initialized():
            await self.market_context_service.initialize()

        logger.debug("market_context_tier2_calculation_starting")

        count = await self.market_context_service.calculate_tier2_markets()

        logger.debug(
            "market_context_tier2_calculation_completed",
            markets_processed=count,
        )

    async def _calculate_market_context_tier2_task(self) -> None:
        """Scheduled task for Tier 2 market context calculation with timeout protection.

        Calculates unified context for all active markets (every 60 min).
        """
        timeout_seconds = 600  # 10 minute timeout for Tier2 (more markets than Tier1)
        try:
            await asyncio.wait_for(
                self._calculate_market_context_tier2(),
                timeout=timeout_seconds
            )
        except asyncio.TimeoutError:
            logger.warning(
                "market_context_tier2_timeout",
                timeout_seconds=timeout_seconds,
                message="Task timed out - will retry next scheduled run",
            )
        except asyncio.CancelledError:
            logger.info("market_context_tier2_cancelled_gracefully")
            raise  # Re-raise to let scheduler handle cleanup properly
        except Exception as e:
            logger.error("market_context_tier2_calculation_failed", error=str(e), exc_info=True)

    async def _cleanup_market_context_task(self) -> None:
        """Scheduled task for daily cleanup of old market context records.
        
        Removes context records older than 90 days to manage database size.
        """
        if not self.market_context_service:
            return
        
        try:
            logger.debug("market_context_cleanup_starting")
            
            # Default retention of 90 days
            retention_days = getattr(self.settings, 'market_context_retention_days', 90)
            
            count = await self.market_context_service.cleanup_old_records(retention_days)
            
            logger.debug(
                "market_context_cleanup_completed",
                records_deleted=count,
                retention_days=retention_days,
            )
            
        except Exception as e:
            logger.error("market_context_cleanup_failed", error=str(e), exc_info=True)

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
