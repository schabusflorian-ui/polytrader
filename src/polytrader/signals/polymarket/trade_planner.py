"""
Trade planning orchestrator.

Orchestrates the complete trade planning workflow:
1. Market discovery and filtering
2. Market condition analysis
3. Strategy selection (meta-strategy)
4. Signal generation
5. Signal aggregation
6. Risk validation
7. Order creation

Note: The legacy signal generator framework (use_new_framework=False) is DEPRECATED
and will be removed in a future version. Please migrate to the new strategy framework.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
import warnings
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional, Tuple, TYPE_CHECKING

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger, sampled_debug, sampled_warning
from polytrader.core.models import Order, Signal
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderStatus, OrderType, SignalDirection
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.repositories import OrderbookSnapshotRepository
from polytrader.signals.polymarket.market_conditions import MarketConditionAnalyzer

if TYPE_CHECKING:
    from polytrader.risk.polymarket import PolymarketRiskManager
    from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline
    from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
    from polytrader.signals.polymarket.signal_aggregator import SignalAggregator

from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.signal_generator import (
    PolymarketSignalGenerator,  # Keep for backward compatibility
)
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategy_selector import StrategySelector

# Phase 4.4: Safety controls
from polytrader.safety import SafetyConfig, get_audit_logger, get_safety_controls

# Phase 2: Regime-adjusted position sizing and capacity constraints
from polytrader.core.regime_service import RegimeService
# Note: CapacityAnalyzer imported lazily below to avoid circular import

logger = get_logger(__name__)

# Module-level reference for diagnostics API access
_trade_planner_instance: Optional["TradePlanner"] = None

# System state key for cross-process diagnostics (DB-backed, works across all services)
_DIAGNOSTICS_STATE_KEY = "trade_planner:last_cycle_diagnostics"


def _store_diagnostics_cross_process(diagnostics: dict) -> None:
    """Store cycle diagnostics in database for cross-process access.

    Called from _stage_finalize() in the trading loop service so
    the API service can read diagnostics via /health/trade-planning-debug.
    Uses the system_state table (shared PostgreSQL, always available).
    """
    try:
        import json
        from polytrader.data.storage.database import get_database
        from polytrader.data.storage.repositories.system_state_repository import (
            SystemStateRepository,
        )

        db = get_database()
        with db.session() as session:
            repo = SystemStateRepository(session)
            repo.set(
                key=_DIAGNOSTICS_STATE_KEY,
                value=json.dumps(diagnostics),
                value_type="json",
                description="Last signal generation cycle diagnostics",
                updated_by="trading_loop",
            )
    except Exception as e:
        logger.warning(
            "diagnostics_store_failed",
            error=str(e),
            hint="Pipeline diagnostics not visible via /health/trade-planning-debug",
        )


def get_last_cycle_diagnostics() -> dict:
    """Get diagnostics from the last signal generation cycle.

    Reads from database system_state table (works cross-process since
    all services share PostgreSQL). Falls back to in-process instance.
    Used by /health/trade-planning-debug endpoint.

    Returns:
        Dict with funnel, skip_counters, timings, rejection_reasons,
        or status: "NO_DATA" if no cycle has completed yet.
    """
    # Try database first (cross-process: API reads what trading loop writes)
    try:
        import json
        from polytrader.data.storage.database import get_database
        from polytrader.data.storage.repositories.system_state_repository import (
            SystemStateRepository,
        )

        db = get_database()
        with db.session() as session:
            repo = SystemStateRepository(session)
            value = repo.get(_DIAGNOSTICS_STATE_KEY)
            if value:
                return json.loads(value)
    except Exception:
        pass

    # Fallback: in-process instance (works if API and trading share a process)
    tp = _trade_planner_instance
    if tp is None:
        return {"status": "NOT_INITIALIZED", "note": "No diagnostics in database yet (trading loop may not have completed a cycle)"}

    funnel = getattr(tp, "_last_plan_trades_funnel", None)
    if funnel is None:
        return {"status": "NO_DATA", "note": "No signal generation cycle completed yet"}

    return {
        "status": "OK",
        "pipeline_funnel": funnel,
        "skip_counters": getattr(tp, "_last_plan_trades_skip_counters", {}),
        "timings_ms": getattr(tp, "_last_plan_trades_timings", {}),
        "rejection_reasons": getattr(tp, "_last_plan_trades_rejection_reasons", {}),
        "rejection_details": getattr(tp, "_last_plan_trades_rejection_details", []),
        "market_ids_processed": getattr(tp, "_last_plan_trades_market_ids", []),
    }


def _request_orderbook_coverage(
    database: "Database", market_ids: list[str]
) -> int:
    """Batch-write uncovered markets to orderbook_coverage_requests for OB collection to pick up.

    When the trading loop discovers markets (via insider/arb/rotation signals) that lack
    orderbook data, it writes them here. The orderbook-collection service reads this table
    per-cycle and starts collecting snapshots. Markets graduate from "no data" to "tradeable"
    within one OB collection cycle (~60s). See G-066, DL-045.

    Loads outcomes directly from DB because domain Market objects from _db_to_domain()
    don't include outcomes (they're left as None).

    Returns:
        Number of markets written.
    """
    from sqlalchemy import text as sa_text

    from polytrader.data.storage.repositories.market_repository import OutcomeRepository

    if not market_ids:
        return 0

    mids: list[str] = []
    oids: list[str] = []
    with database.session() as session:
        outcome_repo = OutcomeRepository(session)
        outcomes_by_market = outcome_repo.get_by_markets_batch(market_ids)
        for mid in market_ids:
            market_outcomes = outcomes_by_market.get(mid, [])
            outcome_ids = [o.clob_token_id for o in market_outcomes if o.clob_token_id]
            if not outcome_ids:
                continue
            mids.append(mid)
            oids.append(json.dumps(outcome_ids))
    if not mids:
        return 0
    with database.session() as session:
        session.execute(sa_text("""
            INSERT INTO orderbook_coverage_requests (market_id, outcome_ids, requested_at, source)
            SELECT unnest(CAST(:mids AS text[])), unnest(CAST(:oids AS jsonb[])), NOW(), 'trading_loop'
            ON CONFLICT (market_id) DO UPDATE SET requested_at = NOW()
        """), {"mids": mids, "oids": oids})
        session.commit()
    return len(mids)


class TradePlanner:
    """Orchestrates the complete trade planning workflow."""

    def __init__(
        self,
        database: Optional[Database] = None,
        event_bus: Optional["EventBus"] = None,
        use_new_framework: bool = True,
        enable_factor_analysis: bool = True,
        enable_hrp: bool = False,
        hrp_config: Optional[dict] = None,
        enable_unified_signals: bool = False,
        orderbook_analyzer=None,
        entry_timing_optimizer=None,
        regime_service: Optional[RegimeService] = None,
        capacity_analyzer=None,  # Optional[CapacityAnalyzer] - lazy import to avoid circular
    ) -> None:
        """Initialize trade planner.

        Args:
            database: Database instance (uses global if None).
            event_bus: Event bus for publishing events (uses global if None).
            use_new_framework: Whether to use new strategy framework (default: True).
                DEPRECATED: Setting to False is deprecated and will be removed.
                The legacy signal generator will be removed in a future version.
            enable_factor_analysis: Enable factor analysis enrichment (default: True).
            enable_hrp: Enable HRP portfolio optimization (default: False).
            hrp_config: HRP configuration dict (uses defaults if None).
            enable_unified_signals: Enable unified signal fusion engine (default: False).
            orderbook_analyzer: Optional OrderbookAnalyzer instance for microstructure signals.
            entry_timing_optimizer: Optional EntryTimingOptimizer for Agent 08 timing (ENTER/WAIT/SKIP).
            regime_service: Optional RegimeService for regime-adjusted position sizing.
            capacity_analyzer: Optional CapacityAnalyzer for market impact limits.
        """
        self.database = database or get_database()
        self.event_bus = event_bus
        self.market_filter = MarketFilter(database)
        self.enable_factor_analysis = enable_factor_analysis
        self.enable_hrp = enable_hrp
        self.enable_unified_signals = enable_unified_signals
        self.orderbook_analyzer = orderbook_analyzer
        self.entry_timing_optimizer = entry_timing_optimizer

        # Phase 2: Initialize regime service for regime-adjusted position sizing
        # If not provided, create with default settings
        if regime_service is not None:
            self.regime_service = regime_service
        else:
            self.regime_service = RegimeService(
                database=database,
                stability_minutes=15.0,
                stability_count=3,
            )
        logger.info(
            "regime_service_configured",
            stability_minutes=self.regime_service.stability_minutes,
            stability_count=self.regime_service.stability_count,
        )

        # Phase 2: Initialize capacity analyzer for market impact limits
        # Lazy import to avoid circular import
        from polytrader.backtest.capacity_analyzer import CapacityAnalyzer

        if capacity_analyzer is not None:
            self.capacity_analyzer = capacity_analyzer
        else:
            self.capacity_analyzer = CapacityAnalyzer(
                target_impact_pct=0.01,  # 1% target impact
                max_impact_pct=0.02,  # Max 2% price impact
                min_fill_rate=0.90,  # 90% min fill rate
            )
        logger.info(
            "capacity_analyzer_configured",
            target_impact_pct=self.capacity_analyzer.target_impact_pct,
            max_impact_pct=self.capacity_analyzer.max_impact_pct,
        )

        # Lazy imports to avoid circular dependencies
        from polytrader.risk.polymarket import PolymarketRiskManager
        from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
        from polytrader.execution.execution_validator import ExecutionValidator

        self.risk_manager = PolymarketRiskManager(database)
        self.execution_service = PolymarketExecutionService(database)

        # Initialize execution validator for orderbook-aware edge validation
        # Orderbook staleness: 180s threshold matches 60s collection interval + 2x buffer
        # Optional config overrides (paper can set looser limits via env)
        settings = get_settings()

        # Config overrides with explicit None checking (0 is valid, None falls back to default)
        _min_net_edge_pct = getattr(settings, "execution_validator_min_net_edge_pct", None)
        if _min_net_edge_pct is None:
            _min_net_edge_pct = 0.5

        _max_spread_pct = getattr(settings, "execution_validator_max_spread_pct", None)
        if _max_spread_pct is None:
            _max_spread_pct = 50.0  # High cap — net_edge check is the real filter for value strategies

        _min_execution_price = getattr(settings, "execution_validator_min_execution_price", None)
        if _min_execution_price is None:
            _min_execution_price = 0.03

        _max_execution_price = getattr(settings, "execution_validator_max_execution_price", None)
        if _max_execution_price is None:
            _max_execution_price = 0.97
        self.execution_validator = ExecutionValidator(
            database=self.database,
            min_net_edge_pct=_min_net_edge_pct,
            max_spread_pct=_max_spread_pct,
            max_orderbook_age_seconds=180.0,  # 3 min - matches 60s collection + buffer
            fee_rate=0.02,                # 2% on profits (Polymarket fee structure)
            min_execution_price=_min_execution_price,
            max_execution_price=_max_execution_price,
            min_liquidity_ratio=1.0,      # Require 1x liquidity vs order size
            max_slippage_pct=5.0,         # Reject if slippage > 5%
            min_market_quality=0.3,       # Minimum market quality score
        )
        logger.info(
            "execution_validator_initialized",
            min_net_edge_pct=_min_net_edge_pct,
            max_spread_pct=_max_spread_pct,
            max_orderbook_age_seconds=180.0,
            min_execution_price=_min_execution_price,
            max_execution_price=_max_execution_price,
            min_liquidity_ratio=1.0,
            max_slippage_pct=5.0,
            min_market_quality=0.3,
        )

        # Initialize factor service if enabled
        self.factor_service = None
        if enable_factor_analysis:
            try:
                from polytrader.analytics.factor_service import FactorService
                self.factor_service = FactorService(
                    database=self.database,
                    enable_caching=True,
                    cache_ttl_minutes=60,
                    include_phase2_factors=True,
                )
                logger.info("factor_analysis_enabled", cache_ttl_minutes=60)
            except Exception as e:
                logger.warning(
                    "factor_service_initialization_failed",
                    error=str(e),
                    continuing_without_factors=True,
                )
                self.factor_service = None
        
        # Initialize UMA signal service if enabled
        self.uma_signal_service = None
        self.enable_uma_signals = os.environ.get("USE_UMA_RESOLUTION_INTELLIGENCE", "false").lower() == "true"
        if self.enable_uma_signals:
            try:
                from polytrader.data.uma.signal_generator import UMASignalService, UMASignalGenerator
                self.uma_signal_service = UMASignalService(UMASignalGenerator())
                logger.info("uma_signal_service_enabled")
            except Exception as e:
                logger.warning("uma_signal_service_initialization_failed", error=str(e))
                self.uma_signal_service = None
        
        # Initialize Open Interest factor service (subgraph-based)
        self.oi_factor_service = None
        self.enable_oi_factors = os.environ.get("USE_OPEN_INTEREST_FACTORS", "true").lower() == "true"
        if self.enable_oi_factors:
            try:
                from polytrader.analytics.factors.open_interest_factor import OpenInterestFactor
                self.oi_factor_service = OpenInterestFactor()
                logger.info("oi_factor_service_enabled", source="subgraph")
            except Exception as e:
                logger.warning("oi_factor_service_initialization_failed", error=str(e))
                self.oi_factor_service = None
        
        # Initialize HRP components if enabled
        if enable_hrp:
            try:
                from polytrader.portfolio.hrp_engine import HRPEngine
                from polytrader.portfolio.models import PortfolioConstraints
                from polytrader.portfolio.rebalancing_manager import RebalancingManager
                from polytrader.portfolio.category_diversification import CategoryDiversificationFilter
                from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
                from polytrader.risk.polymarket.kelly.config import KellyConfig
                
                hrp_settings = hrp_config or {}
                self.hrp_engine = HRPEngine()
                self.hrp_constraints = PortfolioConstraints(
                    min_weight=hrp_settings.get('min_weight', 0.02),
                    max_weight=hrp_settings.get('max_weight', 0.25),
                )
                kelly_config = KellyConfig()
                self.correlation_estimator = CorrelationEstimator(kelly_config)
                
                # Add rebalancing manager
                rebalancing_config = hrp_settings.get('rebalancing', {})
                self.rebalancing_manager = RebalancingManager(
                    rebalance_interval_days=rebalancing_config.get('interval_days', 7),
                    variance_threshold=rebalancing_config.get('variance_threshold', 0.20),
                    drift_threshold=rebalancing_config.get('drift_threshold', 0.10),
                )
                
                # Add category diversification filter
                category_limits = hrp_settings.get('category_limits', {})
                self.category_filter = CategoryDiversificationFilter(
                    max_category_exposure=category_limits,
                    default_max_exposure=category_limits.get('default', 0.40),
                )
                
                logger.info(
                    "hrp_enabled",
                    min_weight=self.hrp_constraints.min_weight,
                    max_weight=self.hrp_constraints.max_weight,
                    rebalance_interval=self.rebalancing_manager.rebalance_interval,
                )
            except Exception as e:
                logger.warning(
                    "hrp_initialization_failed",
                    error=str(e),
                    continuing_without_hrp=True,
                )
                self.enable_hrp = False
        
        # New strategy framework components
        self.use_new_framework = use_new_framework
        
        # Emit deprecation warning if using legacy framework
        if not use_new_framework:
            warnings.warn(
                "The legacy signal generator framework (use_new_framework=False) is deprecated "
                "and will be removed in a future version. Please migrate to the new strategy "
                "framework by setting use_new_framework=True (the default).",
                DeprecationWarning,
                stacklevel=2,
            )
            logger.warning(
                "legacy_framework_deprecated",
                message="Legacy signal generator framework is deprecated. Migrate to new framework.",
            )
        
        if use_new_framework:
            self.strategy_registry = StrategyRegistry()
            
            # Register available strategies
            try:
                from polytrader.signals.polymarket.strategies.register_orderflow_strategy import (
                    register_orderflow_strategy,
                )
                register_orderflow_strategy(self.strategy_registry)
            except Exception as e:
                logger.warning("failed_to_register_orderflow_strategy", error=str(e))

            # Register Agent 08 time decay strategy (paper trading and production)
            try:
                from polytrader.signals.polymarket.strategies.time_decay_strategy import (
                    TimeDecayStrategy,
                )
                self.strategy_registry.register(
                    strategy_class=TimeDecayStrategy,
                    default_config={
                        "min_signal_strength": 0.6,
                        "min_time_to_close_hours": 1.0,
                        "early_entry_days": 7.0,
                        "exit_before_hours": 1.0,
                        "time_decay_threshold": 0.6,
                        "use_config_thresholds": True,
                    },
                    description="Agent 08: Time decay and convergence modeling - optimizes entry/exit timing",
                    tags=["time-decay", "agent-08"],
                    min_time_to_close_hours=0.5,
                    max_time_to_close_hours=168.0,
                    categories_preferred=["sports", "crypto", "entertainment"],
                )
                logger.info("time_decay_strategy_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_time_decay_strategy", error=str(e))

            # Value Hunter (Agent 01)
            try:
                from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import (
                    register_value_hunter_strategies,
                )
                register_value_hunter_strategies(self.strategy_registry)
                logger.info("value_hunter_strategies_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_value_hunter_strategies", error=str(e))

            # Open Interest Strategy (Subgraph-based)
            try:
                from polytrader.signals.polymarket.strategies.open_interest_strategy import (
                    register_open_interest_strategy,
                )
                register_open_interest_strategy(self.strategy_registry)
                logger.info("open_interest_strategy_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_open_interest_strategy", error=str(e))

            # Sentiment Trader (Agent 02)
            try:
                from polytrader.signals.polymarket.strategies.register_sentiment_strategies import (
                    register_sentiment_strategies,
                )
                register_sentiment_strategies(self.strategy_registry)
                logger.info("sentiment_strategies_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_sentiment_strategies", error=str(e))

            # Arbitrage (Agent 03)
            try:
                from polytrader.signals.polymarket.strategies.register_arbitrage_strategies import (
                    register_arbitrage_strategies,
                )
                register_arbitrage_strategies(self.strategy_registry)
                logger.info("arbitrage_strategies_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_arbitrage_strategies", error=str(e))

            # Information Edge (Agent 04)
            try:
                from polytrader.signals.polymarket.strategies.register_agent04_strategies import (
                    register_agent04_strategies,
                )
                register_agent04_strategies(self.strategy_registry)
                logger.info("agent04_strategies_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_agent04_strategies", error=str(e))

            # Temporal Timing (Agent 05)
            try:
                from polytrader.signals.polymarket.strategies.temporal_pattern_strategy import (
                    TemporalPatternStrategy,
                )
                from polytrader.signals.polymarket.strategies.optimal_timing_strategy import (
                    OptimalTimingStrategy,
                )
                from polytrader.signals.polymarket.strategies.agent_05_enhanced import (
                    Agent05Enhanced,
                )

                self.strategy_registry.register(
                    strategy_class=TemporalPatternStrategy,
                    default_config={
                        "min_signal_strength": 0.65,
                        "min_pattern_confidence": 0.60,
                    },
                    description="Temporal pattern recognition using time-of-day and day-of-week signals",
                    tags=["timing", "patterns", "temporal", "agent05"],
                )
                self.strategy_registry.register(
                    strategy_class=OptimalTimingStrategy,
                    default_config={
                        "min_signal_strength": 0.65,
                        "min_timing_quality": 0.60,
                        "min_expected_return": 0.05,
                        "max_hold_days": 5.0,
                    },
                    description="Optimal timing strategy using convergence models",
                    tags=["timing", "optimization", "convergence", "agent05"],
                )
                self.strategy_registry.register(
                    strategy_class=Agent05Enhanced,
                    default_config={
                        "enable_smart_money": True,
                        "enable_quality_filter": True,
                        "enable_ensemble": True,
                        "enable_calibration": True,
                        "min_quality_score": 0.4,
                    },
                    description="Enhanced Agent 5 meta-strategy with smart money, quality filter, ensemble, and calibration",
                    tags=["timing", "agent05", "enhanced"],
                )
                logger.info("agent05_strategies_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_agent05_strategies", error=str(e))

            # Technical Execution
            try:
                from polytrader.signals.polymarket.strategies.register_technical_execution_strategies import (
                    register_technical_execution_strategies,
                )
                register_technical_execution_strategies(self.strategy_registry)
                logger.info("technical_execution_strategies_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_technical_execution_strategies", error=str(e))

            # Market Maker (Agent 06) - orderflow already registered above
            try:
                from polytrader.signals.polymarket.strategies.register_agent06_strategies import (
                    register_agent06_strategies,
                )
                register_agent06_strategies(self.strategy_registry)
                logger.info("agent06_strategies_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_agent06_strategies", error=str(e))

            # Market Efficiency (Agent 07)
            try:
                from polytrader.signals.polymarket.strategies.register_agent07_strategies import (
                    register_agent07_strategies,
                )
                register_agent07_strategies(self.strategy_registry)
                logger.info("agent07_strategies_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_agent07_strategies", error=str(e))

            # Agent 08 Universa Tail Risk (optionality strategy; time decay already registered above)
            try:
                from polytrader.signals.polymarket.strategies.tail_risk_strategy import (
                    TailRiskOptionalityStrategy,
                )
                self.strategy_registry.register(
                    strategy_class=TailRiskOptionalityStrategy,
                    default_config={
                        "tail_probability_threshold": 0.10,
                        "optionality_multiplier": 10.0,
                        "min_time_to_close_hours": 24.0,
                        "max_time_to_close_days": 90.0,
                        "require_high_vol_regime": False,
                    },
                    description="Universa-style tail risk optionality: small bets on low-probability outcomes with large payoffs",
                    tags=["tail-risk", "optionality", "universa", "agent08"],
                )
                logger.info("agent08_tail_risk_strategy_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_agent08_tail_risk_strategy", error=str(e))

            # Systematic Portfolio (Agent 09)
            try:
                from polytrader.signals.polymarket.strategies.register_agent09_strategies import (
                    register_agent09_strategies,
                )
                register_agent09_strategies(self.strategy_registry)
                logger.info("agent09_strategies_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_agent09_strategies", error=str(e))

            # Microstructure (Agent 15)
            try:
                from polytrader.signals.polymarket.strategies.register_microstructure_strategies import (
                    register_microstructure_strategies,
                )
                register_microstructure_strategies(self.strategy_registry)
                logger.info("microstructure_strategies_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_microstructure_strategies", error=str(e))

            # Counter Strategy (Agent 22) — fades momentum bots and crowded archetypes
            try:
                from polytrader.signals.polymarket.strategies.counter_strategy import CounterStrategy
                self.strategy_registry.register(
                    CounterStrategy,
                    default_config={
                        "min_confidence": 0.55,
                        "regime_confirmation_required": True,
                    },
                    description="Fades predictable participant strategies: momentum bots in mean-reverting regimes and overcrowded archetypes",
                    tags=["contrarian", "mean-reversion", "competitive-intelligence", "agent22"],
                )
                logger.info("counter_strategy_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_counter_strategy", error=str(e))

            # Weather Forecast Strategy (Agent 23) — NWP ensemble vs market prices
            try:
                from polytrader.signals.polymarket.strategies.weather_forecast_strategy import WeatherForecastStrategy
                self.strategy_registry.register(
                    WeatherForecastStrategy,
                    default_config={},
                    description="NWP ensemble probabilities vs Polymarket prices for daily temperature markets",
                    tags=["weather", "value", "ensemble", "agent23"],
                )
                logger.info("weather_forecast_strategy_registered_for_planner")
            except Exception as e:
                logger.warning("failed_to_register_weather_forecast_strategy", error=str(e))

            self.market_condition_analyzer = MarketConditionAnalyzer()
            
            # Initialize IC calculator for Agent 12 integration
            from polytrader.analytics.ic_calculator import ICCalculator
            self.ic_calculator = ICCalculator(
                min_samples=80,
                strong_ic_threshold=0.08,
                weak_ic_threshold=0.03,
            )
            
            # Initialize strategy selector with IC calculator
            self.strategy_selector = StrategySelector(
                self.strategy_registry,
                database=self.database,
                ic_calculator=self.ic_calculator,
            )
            
            self.signal_engine = SignalEngine(
                database=self.database,
                persist_results=True,  # Enable result persistence
                factor_service=self.factor_service,  # Pass factor service for context enrichment
            )
            # Lazy import to avoid circular dependency
            from polytrader.signals.polymarket.signal_aggregator import SignalAggregator, AggregationMethod
            settings = get_settings()
            agg_method_str = getattr(settings, "signal_aggregation_method", "max_confidence")
            try:
                agg_method = AggregationMethod(agg_method_str)
            except (ValueError, KeyError):
                agg_method = AggregationMethod.MAX_CONFIDENCE
            self.signal_aggregator = SignalAggregator(
                method=agg_method,
                orderbook_weight=0.15,  # 15% weight for orderbook signals
            )
            
            # Initialize performance and health trackers with persistence FIRST
            # (needed by other components)
            from polytrader.signals.polymarket.strategy_performance import StrategyPerformanceTracker
            from polytrader.signals.polymarket.strategy_health import StrategyHealthMonitor
            
            self.performance_tracker = StrategyPerformanceTracker(
                database=self.database,
                persist_to_db=True,
            )
            self.health_monitor = StrategyHealthMonitor(
                database=self.database,
                persist_to_db=True,
            )
            
            # Load historical data on startup
            self.performance_tracker.load_from_database()
            self.health_monitor.load_from_database()
            
            # Initialize integrated strategy evaluator (world-class features)
            # Uses existing Kelly engine if available, otherwise falls back to simple calculations
            from polytrader.risk.polymarket.edge_calculator import EdgeCalculator
            from polytrader.signals.polymarket.integrated_strategy_evaluator import (
                IntegratedStrategyEvaluator,
            )
            
            # Initialize Kelly engine (enabled by default for Agent 10 edge estimation)
            kelly_engine = None
            use_kelly = os.getenv("USE_KELLY_BET_SIZING", "true").lower() == "true"
            
            if use_kelly:
                try:
                    from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
                    from polytrader.risk.polymarket.kelly.config import KellyConfig
                    
                    kelly_config = KellyConfig()  # Use default config

                    # Try to create correlation monitor for batch-computed cache
                    correlation_monitor = None
                    try:
                        from polytrader.risk.polymarket.kelly.correlation_monitor import CorrelationMonitorService
                        correlation_monitor = CorrelationMonitorService(
                            config=kelly_config,
                            database=self.database,
                        )
                    except Exception as e:
                        logger.debug("correlation_monitor_init_skipped", error=str(e))

                    kelly_engine = KellyBetSizingEngine(
                        config=kelly_config,
                        risk_manager=self.risk_manager,
                        performance_tracker=self.performance_tracker,
                        database=self.database,
                        correlation_monitor=correlation_monitor,
                    )
                    self.kelly_engine = kelly_engine  # Store as instance variable for access
                    logger.info(
                        "kelly_engine_enabled",
                        base_fraction=kelly_config.base_fraction,
                        max_bet_fraction=kelly_config.max_bet_fraction,
                        using_portfolio_optimization=True,
                    )
                except Exception as e:
                    logger.error(
                        "kelly_engine_initialization_failed",
                        error=str(e),
                        falling_back_to_simple_sizing=True,
                        exc_info=True,
                    )
            else:
                self.kelly_engine = None  # Store None when disabled
                logger.info(
                    "kelly_engine_disabled",
                    feature_flag="USE_KELLY_BET_SIZING",
                    hint="Set USE_KELLY_BET_SIZING=true to enable",
                )
            
            # CRITICAL FIX: Use thresholds from config instead of hardcoded values
            from polytrader.core.threshold_config import get_threshold_config
            threshold_config = get_threshold_config()
            
            # Load thresholds from config
            config_min_edge = threshold_config.get_edge_calculation("min_edge_threshold")
            config_min_confidence = threshold_config.get_global("min_confidence")
            
            logger.info(
                "integrated_evaluator_initialized",
                min_edge_threshold=config_min_edge,
                min_confidence_score=config_min_confidence,
                using_config=True,
            )
            
            integrated_evaluator = IntegratedStrategyEvaluator(
                edge_calculator=EdgeCalculator(min_edge_threshold=config_min_edge),
                kelly_engine=kelly_engine,  # Use existing Kelly engine instead of duplicating
                performance_tracker=self.performance_tracker,
                min_edge_threshold=config_min_edge,
                min_confidence_score=config_min_confidence,
                use_config_thresholds=True,  # Use config thresholds
            )
            
            # Lazy import to avoid circular dependency
            from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline
            
            self.signal_to_order = SignalToOrderPipeline(
                bet_sizing_engine=kelly_engine,  # Pass Kelly engine to pipeline too
                risk_manager=self.risk_manager,
                integrated_evaluator=integrated_evaluator,
                use_integrated_evaluation=True,  # Enable integrated evaluation
            )
            
            # Initialize ExploitabilityService (Cluster 4 - poker/sports betting concepts)
            # This service provides market selection based on exploitability scores and
            # cascade detection for entry/exit timing
            self.exploitability_service = None
            enable_exploitability = os.environ.get("USE_EXPLOITABILITY_SERVICE", "true").lower() == "true"
            
            if enable_exploitability:
                try:
                    from polytrader.analytics.biases.exploitability_service import (
                        ExploitabilityService,
                    )
                    
                    # Get min exploitability score from config (default 30)
                    min_exploit_score = float(os.environ.get("MIN_EXPLOITABILITY_SCORE", "30.0"))
                    
                    self.exploitability_service = ExploitabilityService(
                        database=self.database,
                        min_exploitability_score=min_exploit_score,
                        enable_cascade_detection=True,
                    )
                    logger.info(
                        "exploitability_service_configured",
                        min_score=min_exploit_score,
                        cascade_detection=True,
                    )
                except Exception as e:
                    logger.warning(
                        "exploitability_service_initialization_failed",
                        error=str(e),
                        continuing_without_exploitability=True,
                    )
            
            # Initialize Unified MarketContextService (combines factors + metrics + exploitability)
            self.market_context_service = None
            enable_unified_context = os.environ.get("USE_MARKET_CONTEXT_SERVICE", "true").lower() == "true"
            
            if enable_unified_context:
                try:
                    from polytrader.analytics.context import (
                        MarketContextService,
                        create_market_context_service,
                    )
                    
                    cache_ttl = int(os.environ.get("CONTEXT_CACHE_TTL_SECONDS", "300"))
                    
                    self.market_context_service = create_market_context_service(
                        database=self.database,
                        cache_ttl_seconds=cache_ttl,
                        tier1_market_count=100,
                    )
                    logger.info(
                        "market_context_service_configured",
                        cache_ttl_seconds=cache_ttl,
                    )
                except Exception as e:
                    logger.warning(
                        "market_context_service_initialization_failed",
                        error=str(e),
                        continuing_without_unified_context=True,
                    )
        else:
            # Backward compatibility: use old signal generator
            self.signal_generator = PolymarketSignalGenerator(database)
        
        # Initialize unified signals components if enabled
        if enable_unified_signals:
            try:
                from polytrader.signals.polymarket.signal_collector import SignalCollector
                from polytrader.signals.polymarket.signal_fusion_engine import SignalFusionEngine
                from polytrader.signals.polymarket.signal_registry import SignalRegistry
                from polytrader.signals.polymarket.regime_detector import RegimeDetector
                from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
                from polytrader.data.intelligence.analyzer import IntelligenceAnalyzer
                
                self.signal_registry = SignalRegistry()
                self.regime_detector = RegimeDetector(database=self.database)
                self.orderbook_analyzer = OrderbookAnalyzer(database=self.database)
                self.intelligence_analyzer = IntelligenceAnalyzer(database=self.database)
                
                self.signal_collector = SignalCollector(
                    database=self.database,
                    orderbook_analyzer=self.orderbook_analyzer,
                    intelligence_analyzer=self.intelligence_analyzer,
                )
                self.signal_fusion_engine = SignalFusionEngine(
                    registry=self.signal_registry,
                    collector=self.signal_collector,
                    database=self.database,
                    regime_detector=self.regime_detector,
                    event_bus=self.event_bus,
                )
                logger.info(
                    "unified_signals_enabled",
                    min_sources=2,
                    staleness_threshold_seconds=300,
                )
            except Exception as e:
                logger.warning(
                    "unified_signals_initialization_failed",
                    error=str(e),
                    continuing_without_unified_signals=True,
                )
                self.enable_unified_signals = False
        else:
            self.signal_fusion_engine = None
            self.signal_collector = None

        # Phase 4.4: Initialize safety controls
        # Determine environment and use appropriate config
        # Check for paper trading mode first (PAPER_TRADING=true in Railway)
        paper_trading = os.environ.get("PAPER_TRADING", "").lower() == "true"
        self.paper_trading = paper_trading
        environment = os.environ.get("ENVIRONMENT", "development")

        if paper_trading:
            safety_config = SafetyConfig.paper_trading()
            config_name = "paper_trading"
        elif environment == "production":
            safety_config = SafetyConfig.production()
            config_name = "production"
        else:
            safety_config = SafetyConfig.testing()
            config_name = "testing"

        logger.info("safety_controls_initializing", config=config_name)
        self.safety_controls = get_safety_controls(safety_config)

        logger.info(
            "safety_controls_initialized",
            config=config_name,
            max_position_pct=safety_config.max_position_size_pct,
            max_total_exposure_pct=safety_config.max_total_exposure_pct,
            max_daily_drawdown=safety_config.max_daily_drawdown_pct,
            max_orders_per_minute=safety_config.max_orders_per_minute,
            kill_switch_active=self.safety_controls.is_kill_switch_active(),
        )
        # One WARNING so Railway (default WARNING level) sees safety is loaded
        logger.warning(
            "safety_controls_ready",
            config=config_name,
            kill_switch_active=self.safety_controls.is_kill_switch_active(),
        )

        # Register as module-level singleton for diagnostics API access
        global _trade_planner_instance
        _trade_planner_instance = self

    def _filter_markets_for_strategy(
        self,
        markets: list[Market],
        strategy_metadata: "StrategyMetadata",
    ) -> list[Market]:
        """Filter markets based on strategy preferences.
        
        Reduces computational waste by only analyzing markets that match
        the strategy's preferences (category, type, volume, liquidity, etc.).
        
        Args:
            markets: List of all markets.
            strategy_metadata: Strategy metadata with preferences.
        
        Returns:
            Filtered list of markets matching strategy preferences.
        """
        from datetime import datetime, timedelta
        
        # If no preferences set, return all markets
        if not strategy_metadata:
            return markets
        
        filtered = []
        
        for market in markets:
            # Category filters
            if strategy_metadata.categories_preferred:
                if market.category not in strategy_metadata.categories_preferred:
                    continue
            
            if strategy_metadata.categories_excluded:
                if market.category in strategy_metadata.categories_excluded:
                    continue
            
            # Market type filter
            if strategy_metadata.market_types_preferred:
                if market.market_type not in strategy_metadata.market_types_preferred:
                    continue
            
            # Volume filter - DISABLED: Gamma API doesn't provide volume_24h field
            # All markets have volume_24h = 0, so this filter would reject everything
            # if strategy_metadata.min_volume_24h:
            #     if market.volume_24h < strategy_metadata.min_volume_24h:
            #         continue
            
            # Liquidity filter
            if strategy_metadata.min_liquidity:
                if market.liquidity < strategy_metadata.min_liquidity:
                    continue
            
            # Time to close filters
            if market.end_date:
                now = datetime.now(timezone.utc)
                end_date_aware = market.end_date.replace(tzinfo=timezone.utc) if market.end_date.tzinfo is None else market.end_date
                time_to_close = (end_date_aware - now).total_seconds() / 3600  # hours
                
                if strategy_metadata.max_time_to_close_hours:
                    if time_to_close > strategy_metadata.max_time_to_close_hours:
                        continue
                
                if strategy_metadata.min_time_to_close_hours:
                    if time_to_close < strategy_metadata.min_time_to_close_hours:
                        continue
            
            # Market passed all filters
            filtered.append(market)
        
        sampled_debug(
            logger,
            "markets_filtered_for_strategy",
            strategy_name=strategy_metadata.name,
            input_count=len(markets),
            output_count=len(filtered),
            filter_rate=1.0 - (len(filtered) / len(markets)) if markets else 0.0,
        )
        
        return filtered

    async def plan_trades(
        self,
        account_equity: Decimal,
        max_trades: int = 10,
        min_signal_strength: float = 0.6,
    ) -> list[Order]:
        """Plan trades based on market analysis and signals.

        Workflow (new framework):
        1. Discover and filter markets
        2. Analyze market conditions
        3. Select optimal strategies (meta-strategy)
        4. Generate signals using selected strategies
        5. Aggregate signals from multiple strategies
        6. Convert signals to orders with risk validation

        Workflow (legacy):
        1. Discover and filter markets
        2. Generate signals using old signal generator
        3. Validate risk and create orders

        Args:
            account_equity: Current account equity.
            max_trades: Maximum number of trades to plan.
            min_signal_strength: Minimum signal strength to consider.

        Returns:
            List of planned orders (not yet executed).
        """
        logger.info(
            "trade_planning_started",
            max_trades=max_trades,
            min_signal_strength=min_signal_strength,
            use_new_framework=self.use_new_framework,
        )

        # Reset per-cycle orderbook collection (reused by execution to avoid re-fetch)
        self._validated_orderbooks: dict[tuple[str, str], object] = {}

        # Step 0: Guarantee markets with active insider signals are in the pool.
        # These markets may not rank in the top-100 by volume/liquidity but have
        # a concrete directional signal we want to trade — always include them.
        priority_market_ids: list[str] = []
        try:
            from sqlalchemy import text as sa_text
            with self.market_filter.database.session() as session:
                rows = session.execute(sa_text("""
                    SELECT DISTINCT market_id
                    FROM insider_trading_signals
                    WHERE status = 'active'
                      AND (expires_at IS NULL OR expires_at > NOW())
                    LIMIT 25
                """)).fetchall()
                priority_market_ids = [row[0] for row in rows if row[0]]
        except Exception as e:
            logger.warning("insider_priority_market_fetch_failed", error=str(e))

        # Step 1: Discover and filter markets
        markets = self.market_filter.filter_markets(
            min_volume_24h=None,             # Gamma API doesn't provide this field - MUST be None to override config default
            min_liquidity=None,              # Use tier system only (FILTER tier < $1)
            filter_illiquid=False,           # Allow all tiers (even FILTER tier < $1)
            max_time_to_close_hours=8760,  # 1 year — strategies apply their own time filters
            min_time_to_close_hours=0.1,  # 6 minutes — strategies apply their own minimums
            limit=100,
        )

        # Inject priority markets at the front (not counted against the 100 limit).
        # Uses the same repo+_db_to_domain pattern as Step 1c rotation markets.
        if priority_market_ids:
            try:
                existing_ids = {m.id for m in markets}
                priority_markets = []
                with self.market_filter.database.session() as session:
                    from polytrader.data.storage.repositories.market_repository import MarketRepository
                    repo = MarketRepository(session)
                    for mid in priority_market_ids:
                        if mid not in existing_ids:
                            db_market = repo.get(mid)
                            if db_market is not None:
                                priority_markets.append(self.market_filter._db_to_domain(db_market))
                if priority_markets:
                    markets = priority_markets + markets
                    logger.info(
                        "insider_priority_markets_injected",
                        injected=len(priority_markets),
                        total_after=len(markets),
                        market_ids=[m.id for m in priority_markets],
                    )
            except Exception as e:
                logger.warning("insider_priority_market_inject_failed", error=str(e))

        logger.debug("markets_filtered_basic", count=len(markets))

        # Step 1b: Add markets with statistical arbitrage opportunities
        # These may not be in the top 50 by volume but have exploitable price deviations
        try:
            arb_markets = self.market_filter.find_statistical_arbitrage_markets(
                min_deviation=Decimal("0.003"),  # 0.3% deviation
                limit=20,
            )
            if arb_markets:
                # Add arbitrage markets that aren't already in the selection
                existing_ids = {m.id for m in markets}
                new_arb_markets = [m for m, dev in arb_markets if m.id not in existing_ids]
                if new_arb_markets:
                    markets.extend(new_arb_markets)
                    logger.debug(
                        "statistical_arbitrage_markets_added",
                        added_count=len(new_arb_markets),
                        total_arb_found=len(arb_markets),
                        deviations=[f"{float(dev):.4f}" for _, dev in arb_markets[:5]],
                    )
        except Exception as e:
            logger.warning("statistical_arbitrage_scan_failed", error=str(e))

        # Step 1c: Add rotation markets (recently-changed, not in primary pool)
        # Ensures the pipeline eventually evaluates all open markets, not just
        # the top-N by volume. Ordered by updated_at DESC so recently-synced
        # markets (most likely to have actionable signals) come first.
        try:
            existing_ids = [m.id for m in markets]
            rotation_markets = []
            with self.market_filter.database.session() as session:
                from polytrader.data.storage.repositories.market_repository import MarketRepository
                repo = MarketRepository(session)
                rotation_db = repo.list_open_excluding(
                    exclude_ids=existing_ids, limit=10
                )
                rotation_markets = [
                    self.market_filter._db_to_domain(m) for m in rotation_db
                ]
            if rotation_markets:
                markets.extend(rotation_markets)
                logger.debug(
                    "rotation_markets_added",
                    count=len(rotation_markets),
                )
        except Exception as e:
            logger.warning("rotation_market_fetch_failed", error=str(e))

        # Remove markets whose end_date has already passed.
        # The main filter_markets() checks this, but bypass paths (insider
        # priority, statistical arbitrage, rotation) can inject markets
        # that skip the time-to-close guard.
        pre_expired_count = len(markets)
        markets = [
            m for m in markets
            if (ttc := m.time_until_close()) is None or ttc > 0
        ]
        if len(markets) < pre_expired_count:
            logger.info(
                "expired_markets_removed",
                removed=pre_expired_count - len(markets),
                remaining=len(markets),
            )

        # Remove near-resolved markets (all outcomes at extreme prices)
        pre_resolved_count = len(markets)
        try:
            markets = self.market_filter.filter_near_resolved_markets(markets)
        except Exception as e:
            logger.warning("near_resolved_filter_failed", error=str(e))
        if len(markets) < pre_resolved_count:
            logger.info(
                "near_resolved_markets_removed",
                removed=pre_resolved_count - len(markets),
                remaining=len(markets),
            )

        # Pre-filter: Only evaluate markets with recent orderbook data.
        # Markets without orderbook snapshots will be rejected at execution
        # (paper_execution.py Gate 4: "No orderbook or price data") — skip
        # them early to avoid wasted strategy evaluation and doomed orders.
        # Uncovered markets are written to orderbook_coverage_requests so
        # orderbook-collection picks them up next cycle (~60s). See G-066.
        pre_ob_count = len(markets)
        markets_without_ob: list[str] = []
        try:
            with self.database.session() as session:
                ob_repo = OrderbookSnapshotRepository(session)
                ob_coverage = ob_repo.get_latest_batch([m.id for m in markets])
                # Filter out stale snapshots (>30 min = OB collection no longer tracking)
                cutoff = datetime.now(timezone.utc) - timedelta(minutes=30)
                ob_coverage = {
                    mid: snap for mid, snap in ob_coverage.items()
                    if snap.timestamp and (
                        snap.timestamp.replace(tzinfo=timezone.utc)
                        if snap.timestamp.tzinfo is None
                        else snap.timestamp
                    ) >= cutoff
                }
                markets_without_ob = [m.id for m in markets if m.id not in ob_coverage]
                markets = [m for m in markets if m.id in ob_coverage]
                if markets_without_ob:
                    # Request orderbook coverage so OB collection starts tracking
                    coverage_requested = 0
                    coverage_error = None
                    try:
                        coverage_requested = _request_orderbook_coverage(
                            self.database, markets_without_ob,
                        )
                    except Exception as cov_err:
                        coverage_error = str(cov_err)
                    logger.info(
                        "markets_skipped_no_orderbook",
                        skipped=len(markets_without_ob),
                        remaining=len(markets),
                        total_before=pre_ob_count,
                        coverage_requested=coverage_requested,
                        coverage_error=coverage_error,
                        sample_ids=markets_without_ob[:5],
                    )
        except Exception as e:
            logger.warning("orderbook_prefilter_failed", error=str(e))
            # On failure, proceed with all markets (graceful degradation)

        # Apply factor-based sorting if enabled
        # Markets WITH factors are prioritized (sorted to top) but markets WITHOUT
        # factors are NOT excluded — only 6 of ~35 strategies use factors, and those
        # handle missing factors gracefully via _analyze_without_factors() fallbacks.
        pre_factor_count = len(markets)
        if self.enable_factor_analysis and markets:
            try:
                market_scores = self.market_filter.filter_by_factor_score(
                    markets,
                    min_score=0.0,
                    top_n=None,  # No pruning — all markets pass through, ordered by score
                    use_neutral_for_missing=True,  # Assign neutral score, let strategies decide
                )

                if market_scores:
                    avg_score = sum(score for _, score in market_scores) / len(market_scores)
                    markets = [m for m, s in market_scores]

                    logger.debug(
                        "markets_filtered_by_factors",
                        count=len(markets),
                        avg_score=f"{avg_score:.2f}",
                        min_score=0.0,
                        top_score=f"{market_scores[0][1]:.2f}" if market_scores else "N/A",
                        bottom_score=f"{market_scores[-1][1]:.2f}" if market_scores else "N/A"
                    )
                else:
                    # No markets available - continue in degraded mode
                    logger.warning(
                        "no_markets_passed_factor_filter",
                        original_count=pre_factor_count,
                        hint="FactorCalculationService may not be running. Continuing with unfiltered markets.",
                        degraded_mode=True,
                    )
            except Exception as e:
                logger.error("factor_filtering_failed", error=str(e), exc_info=True)
                # Continue with unfiltered markets on error

        logger.info(
            "market_filter_funnel",
            pre_orderbook_count=pre_ob_count,
            skipped_no_orderbook=len(markets_without_ob),
            pre_factor_count=pre_factor_count,
            post_factor_count=len(markets),
        )

        if self.use_new_framework:
            return await self._plan_trades_new_framework(
                markets=markets,
                account_equity=account_equity,
                max_trades=max_trades,
                min_signal_strength=min_signal_strength,
            )
        else:
            return self._plan_trades_legacy(
                markets=markets,
                account_equity=account_equity,
                max_trades=max_trades,
                min_signal_strength=min_signal_strength,
            )

    async def _plan_trades_new_framework(
        self,
        markets: list[Market],
        account_equity: Decimal,
        max_trades: int,
        min_signal_strength: float,
    ) -> list[Order]:
        """Plan trades using new strategy framework with strategy-specific market filtering."""

        # Stage 1: Initialize pipeline (positions, regime, context, caches)
        state = await self._stage_init_pipeline(
            markets, account_equity, max_trades, min_signal_strength,
        )

        # Preload insider signal cache (shared across all InsiderSignalStrategy instances)
        await self._preload_insider_signal_cache()

        planned_orders: list[Order] = []
        processed_markets: set[str] = set()

        try:
            funnel = state.accumulators.stage_funnel
            for market in state.markets_to_process:
                if len(planned_orders) >= state.max_trades:
                    break

                if market.id in processed_markets:
                    continue

                processed_markets.add(market.id)
                funnel["markets_offered"] += 1
                orders_before = len(planned_orders)

                try:
                    # Pre-check: skip market if no remaining capacity (saves Kelly compute)
                    remaining = self.safety_controls.position_limits.get_remaining_capacity(
                        signal_market_id=market.id,
                        current_positions=[
                            {
                                "market_id": p.market_id,
                                "outcome_id": p.outcome_id or "",
                                "value": float(
                                    p.quantity * (p.current_price or p.entry_price or Decimal("0"))
                                ),
                                "category": getattr(p, "category", None),
                            }
                            for p in state.current_positions.values()
                        ],
                        portfolio_value=float(state.account_equity),
                    )
                    if remaining < self.safety_controls.config.min_order_size:
                        # Allow markets with existing LONG positions through —
                        # exit signals need to reach _stage_create_orders
                        has_long_position = (
                            market.id in state.current_positions
                            and state.current_positions[market.id].quantity > 0
                        )
                        if not has_long_position:
                            state.accumulators.skip_counters["no_remaining_capacity"] = (
                                state.accumulators.skip_counters.get("no_remaining_capacity", 0) + 1
                            )
                            continue

                    # Stage 2: Enrich market context
                    enriched = await self._stage_enrich_market(market=market, state=state)
                    funnel["markets_enriched"] += 1

                    # Stage 3: Select and filter strategies
                    selected = self._stage_select_strategies(enriched=enriched, state=state)
                    if selected is None:
                        continue
                    funnel["markets_with_strategies"] += 1

                    # Stage 4: Generate signals
                    generated = self._stage_generate_signals(selected=selected, state=state)
                    if generated is None:
                        continue
                    funnel["markets_with_signals"] += 1

                    # Stage 5: Aggregate signals
                    aggregated = await self._stage_aggregate_signals(
                        generated=generated, planned_orders=planned_orders, state=state,
                    )
                    if not aggregated.aggregated_signals:
                        state.accumulators.skip_counters["aggregation_empty"] = (
                            state.accumulators.skip_counters.get("aggregation_empty", 0) + 1
                        )
                        continue
                    funnel["markets_with_aggregated"] += 1

                    # Stage 6: Convert signals to orders
                    self._stage_create_orders(
                        aggregated=aggregated, planned_orders=planned_orders, state=state,
                    )
                    if len(planned_orders) > orders_before:
                        funnel["markets_with_orders"] += 1

                except Exception as e:
                    import traceback
                    funnel["markets_errored"] += 1
                    logger.warning(
                        "market_processing_failed",
                        market_id=market.id,
                        error=str(e),
                        traceback=traceback.format_exc(),
                    )
                    continue

            planned_orders = self._stage_hrp_optimization(
                planned_orders=planned_orders, state=state,
            )
        except Exception as e:
            logger.error(
                "pipeline_loop_failed",
                error=str(e),
                markets_processed=len(processed_markets),
                exc_info=True,
            )

        return self._stage_finalize(
            planned_orders=planned_orders,
            state=state,
            markets_processed_count=len(processed_markets),
        )

    def _get_strategy_weights(self) -> Optional[dict[str, float]]:
        """Derive strategy weight multipliers from performance history.

        Returns weights normalized around 1.0:
        - Strategies with a positive track record get >1.0
        - Strategies with no data or a negative record get 1.0 (neutral, not penalized)
        - Returns None if no performance data is available

        Used by MAX_CONFIDENCE aggregation to break ties: when two strategies
        are similarly confident, the one with a proven track record wins.
        Weights only boost (floor at 1.0), never penalize — new strategies
        are not starved.
        """
        if not hasattr(self, "performance_tracker") or not self.performance_tracker:
            return None

        performances = self.performance_tracker._performances
        if not performances:
            return None

        weights: dict[str, float] = {}
        for name, perf in performances.items():
            if perf.total_trades == 0:
                weights[name] = 1.0  # No data — neutral weight
                continue
            # Scale by win_rate relative to 0.5 baseline
            # win_rate=0.6 → 1.2, win_rate=0.5 → 1.0, win_rate=0.3 → 1.0 (floor)
            weights[name] = max(1.0, perf.win_rate * 2.0)

        # Only return if at least one strategy has a non-default weight
        return weights if any(w != 1.0 for w in weights.values()) else None

    async def _stage_aggregate_signals(
        self,
        generated: "GeneratedSignals",
        planned_orders: list[Order],
        state: "PipelineState",
    ) -> "AggregatedSignals":
        """Stage 5: Aggregate signals with optional orderbook, UMA, and unified signals.

        1. Collects orderbook signals (if orderbook_analyzer available)
        2. Collects UMA signals (if uma_signal_service available)
        3. Uses unified signal path (if enabled) with fallback to standard aggregation
        4. Appends UMA signals to final aggregated list

        Returns:
            AggregatedSignals ready for order creation.
        """
        import time
        from polytrader.signals.polymarket.pipeline_types import AggregatedSignals

        market = generated.market
        results = generated.results
        total_signals_in_results = generated.total_signals
        timings = state.accumulators.timings

        t0 = time.time()

        # Collect orderbook signals if available
        orderbook_signals = {}
        if self.orderbook_analyzer:
            try:
                for outcome in (market.outcomes or []):
                    ob_signal = self.orderbook_analyzer.analyze(
                        market_id=market.id,
                        outcome_id=outcome.id,
                    )
                    if ob_signal:
                        orderbook_signals[(market.id, outcome.id)] = ob_signal

                if orderbook_signals:
                    logger.debug(
                        "orderbook_signals_collected",
                        market_id=market.id,
                        outcome_count=len(orderbook_signals),
                    )
            except Exception as e:
                logger.warning(
                    "orderbook_signal_collection_failed",
                    market_id=market.id,
                    error=str(e),
                )

        # Collect UMA signals if available
        uma_signals_list = []
        if self.uma_signal_service:
            try:
                from polytrader.data.storage import ResolutionRiskRepository

                # Get resolution risk assessment for this market
                with self.database.session() as session:
                    risk_repo = ResolutionRiskRepository(session)
                    risk_assessment = risk_repo.get_latest_for_market(market.id)

                if risk_assessment:
                    # Convert to domain model
                    from polytrader.data.uma.models import ResolutionRiskAssessment
                    assessment = ResolutionRiskAssessment(
                        market_id=risk_assessment.market_id,
                        assessed_at=risk_assessment.assessed_at,
                        dispute_probability=risk_assessment.dispute_probability,
                        ambiguity_score=risk_assessment.ambiguity_score,
                        controversy_level=risk_assessment.controversy_level,
                        predicted_outcome=risk_assessment.predicted_outcome,
                        outcome_confidence=risk_assessment.outcome_confidence,
                        risk_factors=risk_assessment.risk_factors or [],
                        protective_actions=risk_assessment.protective_actions or [],
                        objectivity_score=risk_assessment.objectivity_score,
                        measurability_score=risk_assessment.measurability_score,
                        data_availability_score=risk_assessment.data_availability_score,
                        precedent_score=risk_assessment.precedent_score,
                        metadata=risk_assessment.metadata or {},
                    )

                    # Generate UMA signals for each outcome
                    for outcome in (market.outcomes or []):
                        uma_signals = self.uma_signal_service.generate_signals_for_risk_assessment(
                            market_id=market.id,
                            outcome_id=outcome.id,
                            risk_assessment=assessment,
                            current_position=None,  # Would need to get from position repo
                        )
                        uma_signals_list.extend(uma_signals)

                if uma_signals_list:
                    logger.debug(
                        "uma_signals_collected",
                        market_id=market.id,
                        count=len(uma_signals_list),
                    )
            except Exception as e:
                logger.warning(
                    "uma_signal_collection_failed",
                    market_id=market.id,
                    error=str(e),
                )

        # Compute performance-based strategy weights for aggregation ranking
        strategy_weights = self._get_strategy_weights()

        if self.enable_unified_signals and self.signal_fusion_engine:
            # Generate unified signals for this market
            unified_signals_list = []
            for outcome in (market.outcomes or []):
                try:
                    unified_signal = await self.signal_fusion_engine.generate_unified_signal(
                        market_id=market.id,
                        outcome_id=outcome.id,
                        timeout_ms=750,
                    )
                    if unified_signal and unified_signal.is_actionable():
                        unified_signals_list.append(unified_signal)
                except Exception as e:
                    logger.warning(
                        "unified_signal_generation_failed",
                        market_id=market.id,
                        outcome_id=outcome.id,
                        error=str(e),
                    )

            # Convert unified signals to aggregated format
            if unified_signals_list:
                aggregated_signals = [us.to_aggregated_signal() for us in unified_signals_list]
                logger.debug(
                    "using_unified_signals",
                    market_id=market.id,
                    count=len(aggregated_signals),
                )
            else:
                # Fallback to strategy aggregation if no unified signals
                aggregated_signals = self.signal_aggregator.aggregate(
                    results,
                    orderbook_signals=orderbook_signals if orderbook_signals else None,
                    strategy_weights=strategy_weights,
                )
        else:
            # Standard aggregation
            aggregated_signals = self.signal_aggregator.aggregate(
                results,
                orderbook_signals=orderbook_signals if orderbook_signals else None,
                strategy_weights=strategy_weights,
            )

        # Add UMA signals to the aggregated signals
        if uma_signals_list:
            aggregated_signals.extend(uma_signals_list)
            logger.debug(
                "uma_signals_added_to_aggregation",
                uma_signals=len(uma_signals_list),
                total_signals=len(aggregated_signals),
            )

        timings["signal_aggregation"] += time.time() - t0

        # DIAGNOSTIC: Downgraded to DEBUG - diagnostic information for troubleshooting only
        if total_signals_in_results > 0:
            logger.debug(
                "aggregation_result_detail",
                market_id=market.id,
                input_signals=total_signals_in_results,
                output_signals=len(aggregated_signals),
                aggregated_details=[
                    {
                        "market_id": sig.market_id,
                        "outcome_id": sig.outcome_id,
                        "direction": sig.direction.value if hasattr(sig.direction, 'value') else str(sig.direction),
                        "strength": sig.strength,
                        "confidence": sig.confidence,
                    }
                    for sig in aggregated_signals
                ] if aggregated_signals else [],
            )

        # DIAGNOSTIC: Log aggregation results (upgraded to INFO for investigation)
        logger.info(
            "aggregation_complete",
            market_id=market.id,
            strategy_results_count=len(results),
            aggregated_signals_count=len(aggregated_signals),
            planned_orders_so_far=len(planned_orders),
        )

        return AggregatedSignals(
            market=market,
            context=generated.context,
            aggregated_signals=aggregated_signals,
            results=results,
        )

    def _stage_generate_signals(
        self,
        selected: "SelectedStrategies",
        state: "PipelineState",
    ) -> Optional["GeneratedSignals"]:
        """Stage 4: Generate signals using selected strategies.

        Uses pre-loaded market data and factor caches for performance.
        Filters out empty results.

        Returns:
            GeneratedSignals, or None if market should be skipped.
        """
        import time
        from polytrader.signals.polymarket.pipeline_types import GeneratedSignals

        market = selected.market
        context = selected.context
        skip_counters = state.accumulators.skip_counters
        timings = state.accumulators.timings

        t0 = time.time()
        # Use pre-loaded market data AND factors from batch cache for performance
        market_data_for_signal = {market.id: state.market_data_cache.get(market.id)} if market.id in state.market_data_cache else None
        factor_for_signal = {market.id: state.factor_cache.get(market.id)} if market.id in state.factor_cache else None
        results = self.signal_engine.generate_signals_sync(
            markets=[market],
            strategies=selected.strategies,
            context=context,
            market_data_override=market_data_for_signal,
            factor_cache=factor_for_signal,
        )
        timings["signal_generation"] += time.time() - t0

        # Trace signal flow from generation to aggregation
        total_signals_in_results = sum(len(r.signals) for r in results if r.signals)
        results_with_signals = [r for r in results if r.signals and len(r.signals) > 0]

        # DIAGNOSTIC: Log signal generation results (INFO level for investigation)
        logger.info(
            "signals_generated_for_market",
            market_id=market.id,
            strategy_count=len(selected.strategies),
            result_count=len(results),
            total_signals=total_signals_in_results,
            results_with_signals=len(results_with_signals),
        )

        if not results:
            skip_counters["no_signals_generated"] += 1
            logger.warning(
                "no_results_from_strategies",
                market_id=market.id,
                strategy_count=len(selected.strategies),
                skip_counter_value=skip_counters["no_signals_generated"],
            )
            return None

        if total_signals_in_results == 0:
            skip_counters["no_signals_generated"] += 1
            logger.warning(
                "no_signals_in_results",
                market_id=market.id,
                result_count=len(results),
                skip_counter_value=skip_counters["no_signals_generated"],
            )
            return None

        # Keep debug-level for troubleshooting only
        if total_signals_in_results > 0:
            logger.debug(
                "signals_before_aggregation",
                market_id=market.id,
                total_signals=total_signals_in_results,
                results_with_signals=len(results_with_signals),
            )

        return GeneratedSignals(
            market=market,
            context=context,
            results=results,
            total_signals=total_signals_in_results,
        )

    def _stage_select_strategies(
        self,
        enriched: "EnrichedMarketContext",
        state: "PipelineState",
    ) -> Optional["SelectedStrategies"]:
        """Stage 3: Select and filter strategies for a market.

        1. Uses strategy_selector to pick strategies matching market conditions
        2. Filters top-10 through per-strategy market preference checks
        3. Creates strategy instances for those that pass

        Returns:
            SelectedStrategies, or None if market should be skipped.
        """
        import time
        from polytrader.signals.polymarket.pipeline_types import SelectedStrategies

        market = enriched.market
        conditions = enriched.conditions
        skip_counters = state.accumulators.skip_counters
        timings = state.accumulators.timings

        t0 = time.time()
        strategy_selections = self.strategy_selector.select_strategies(
            market=market,
            market_conditions=conditions,
        )
        timings["strategy_selection"] += time.time() - t0

        # DIAGNOSTIC: Log strategy selection results
        all_names = [s.strategy_name for s in strategy_selections] if strategy_selections else []
        top10_names = all_names[:10]
        insider_rank = all_names.index("insider_signal") + 1 if "insider_signal" in all_names else None
        logger.info(
            "strategies_selected_for_market",
            market_id=market.id,
            strategy_count=len(strategy_selections) if strategy_selections else 0,
            top10=top10_names,
            insider_signal_rank=insider_rank,
            insider_signal_in_top10="insider_signal" in top10_names,
        )

        if not strategy_selections:
            skip_counters["no_strategies_selected"] += 1
            logger.info(
                "no_strategies_selected_for_market",
                market_id=market.id,
                skip_counter_value=skip_counters["no_strategies_selected"],
            )
            return None

        # Filter markets per strategy and check preferences
        selected_strategies = []
        selected_names: set[str] = set()
        # Paper trading: evaluate ALL strategies to maximize learning.
        # CANARY/LIVE: restrict to top 10 to control compute cost.
        top_n = len(strategy_selections) if self.paper_trading else 10
        for selection in strategy_selections[:top_n]:
            metadata = self.strategy_registry.get_metadata(selection.strategy_name)
            if metadata:
                # Filter this single market through strategy preferences
                filtered = self._filter_markets_for_strategy([market], metadata)
                if filtered:  # If market passes strategy filters
                    strategy_instance = self.strategy_registry.create_instance(selection.strategy_name)
                    selected_strategies.append(strategy_instance)
                    selected_names.add(selection.strategy_name)
            else:
                # No metadata, use strategy anyway (backward compatibility)
                strategy_instance = self.strategy_registry.create_instance(selection.strategy_name)
                selected_strategies.append(strategy_instance)
                selected_names.add(selection.strategy_name)

        # Force-include whale_following_enhanced when using top-N cutoff (CANARY/LIVE)
        # so it can build signal history. In paper trading all strategies evaluate anyway.
        if not self.paper_trading and "whale_following_enhanced" not in selected_names:
            try:
                whale_instance = self.strategy_registry.create_instance("whale_following_enhanced")
                selected_strategies.append(whale_instance)
                selected_names.add("whale_following_enhanced")
                logger.debug(
                    "whale_strategy_force_included",
                    market_id=market.id,
                    total_strategies=len(selected_strategies),
                )
            except Exception as e:
                logger.warning(
                    "whale_strategy_force_include_failed",
                    market_id=market.id,
                    error=str(e),
                )

        # DIAGNOSTIC: Log filtered strategy results
        logger.info(
            "strategies_after_preference_filter",
            market_id=market.id,
            before_filter=len(strategy_selections) if strategy_selections else 0,
            after_filter=len(selected_strategies),
            filtered_out=len(strategy_selections) - len(selected_strategies) if strategy_selections else 0,
        )

        if not selected_strategies:
            skip_counters["no_strategies_match_preferences"] += 1
            logger.debug(
                "no_strategies_match_market_preferences",
                market_id=market.id,
                skip_counter_value=skip_counters["no_strategies_match_preferences"],
            )
            return None

        return SelectedStrategies(
            market=market,
            context=enriched.context,
            strategies=selected_strategies,
            strategy_selections=strategy_selections,
        )

    async def _stage_enrich_market(
        self,
        market: Any,
        state: "PipelineState",
    ) -> "EnrichedMarketContext":
        """Stage 2: Enrich market with conditions, context, and OI factors.

        Analyzes market conditions, then fetches market context (or
        exploitability fallback) and OI factors in parallel. Mutates
        state.context in place with per-market fields.

        Returns:
            EnrichedMarketContext with market, conditions, and enriched context.
        """
        import time
        from polytrader.signals.polymarket.pipeline_types import EnrichedMarketContext

        context = state.context
        timings = state.accumulators.timings

        # Analyze market conditions
        conditions = self.market_condition_analyzer.analyze(market)
        context.market_conditions = conditions

        # Enrich context IN PARALLEL (market context + OI factors)
        t0_context = time.time()

        # Define async enrichment tasks
        async def fetch_market_context() -> Tuple[Any, Any]:
            """Fetch market context (or exploitability fallback)."""
            market_ctx = None
            exploit_metrics = None

            if self.market_context_service:
                try:
                    if not self.market_context_service.is_initialized():
                        await self.market_context_service.initialize()
                    market_ctx = await self.market_context_service.get_context(
                        market_id=market.id,
                        use_cache=True,
                    )
                except Exception as e:
                    sampled_warning(logger, "market_context_enrichment_failed", market_id=market.id, error=str(e))

            elif self.exploitability_service and self.exploitability_service.is_initialized():
                try:
                    outcome_id = market.outcomes[0].id if market.outcomes else None
                    exploit_metrics = await self.exploitability_service.get_market_exploitability(
                        market_id=market.id,
                        outcome_id=outcome_id,
                        category=getattr(market, 'category', None),
                    )
                except Exception as e:
                    sampled_warning(logger, "exploitability_enrichment_failed", market_id=market.id, error=str(e))

            return market_ctx, exploit_metrics

        async def fetch_oi_factors() -> Any:
            """Fetch Open Interest factors."""
            if not self.oi_factor_service:
                return None
            try:
                condition_id = getattr(market, 'condition_id', None)
                if not condition_id or not condition_id.startswith('0x'):
                    return None

                volume_24h = getattr(market, 'volume_24h', None)
                current_price = float(market.outcomes[0].price or 0.5) if market.outcomes else None

                return await self.oi_factor_service.get_factors(
                    condition_id=condition_id,
                    volume_24h=volume_24h,
                    current_price=current_price,
                )
            except Exception as e:
                sampled_warning(logger, "oi_factor_enrichment_failed", market_id=market.id, error=str(e))
                return None

        # Run both enrichment calls in PARALLEL
        (market_ctx, exploit_metrics), oi_factors = await asyncio.gather(
            fetch_market_context(),
            fetch_oi_factors(),
        )

        # Process market context result
        if market_ctx:
            context.market_context = market_ctx
            # Populate legacy exploitability_metrics for backward compatibility
            if market_ctx.exploitability:
                from polytrader.analytics.biases.exploitability_service import MarketExploitabilityMetrics
                context.exploitability_metrics = MarketExploitabilityMetrics(
                    market_id=market.id,
                    exploitability_score=market_ctx.exploitability.exploitability_score,
                    bias_score=market_ctx.exploitability.bias_score,
                    dominant_bias=market_ctx.exploitability.biases.dominant_bias,
                    cascade_active=market_ctx.exploitability.cascade.active,
                    cascade_direction=market_ctx.exploitability.cascade.direction,
                    cascade_stage=market_ctx.exploitability.cascade.stage,
                    cascade_recommended_action=market_ctx.get_recommended_action(),
                    squeeze_risk=market_ctx.exploitability.squeeze_risk,
                    crowding_risk=market_ctx.exploitability.crowding_risk,
                )
            if market_ctx.has_cascade():
                logger.info(
                    "cascade_detected_in_market",
                    market_id=market.id,
                    cascade_stage=market_ctx.exploitability.cascade.stage,
                    cascade_action=market_ctx.get_recommended_action(),
                )
        elif exploit_metrics:
            context.exploitability_metrics = exploit_metrics
            if exploit_metrics.cascade_active:
                logger.info(
                    "cascade_detected_in_market",
                    market_id=market.id,
                    cascade_stage=exploit_metrics.cascade_stage,
                    cascade_action=exploit_metrics.cascade_recommended_action,
                )

        # Process OI factors result
        if oi_factors:
            context.open_interest = oi_factors
            if oi_factors.is_crowded:
                logger.debug(
                    "crowded_market_detected",
                    market_id=market.id,
                    crowding_score=oi_factors.crowding_score,
                    oi_usd=float(oi_factors.current_oi_usd),
                )

        timings["exploitability_check"] += time.time() - t0_context

        # DIAGNOSTIC: Log market details before strategy selection
        logger.info(
            "processing_market_for_strategies",
            market_id=market.id,
            market_liquidity=float(market.liquidity) if market.liquidity else None,
            market_volume_24h=float(market.volume_24h) if market.volume_24h else None,
            time_to_close_hours=float(((market.end_date.replace(tzinfo=timezone.utc) if market.end_date.tzinfo is None else market.end_date) - datetime.now(timezone.utc)).total_seconds() / 3600) if market.end_date else None,
        )

        return EnrichedMarketContext(
            market=market,
            conditions=conditions,
            context=context,
        )

    def _stage_create_orders(
        self,
        aggregated: "AggregatedSignals",
        planned_orders: list[Order],
        state: "PipelineState",
    ) -> None:
        """Stage 6: Convert aggregated signals to orders.

        Iterates over aggregated signals and for each:
        1. Checks strength threshold (loss points #6, #7)
        2. Checks entry timing via Agent 08 (loss point #8)
        3. Validates execution against orderbook (loss point #9)
        4. Creates order via signal_to_order.process_signal()
        5. Applies regime position scaling
        6. Re-validates for slippage (loss point #10)
        7. Wires exit timing metadata (Agent 08)
        8. Appends to planned_orders, breaks if >= max_trades

        Mutates planned_orders and state.accumulators in place.
        """
        import time

        market = aggregated.market
        results = aggregated.results
        context = aggregated.context
        regime_position_scale = state.regime_position_scale
        skip_counters = state.accumulators.skip_counters
        timings = state.accumulators.timings
        max_trades = state.max_trades
        min_signal_strength = state.min_signal_strength

        t0 = time.time()
        for aggregated_signal in aggregated.aggregated_signals:
            # DIAGNOSTIC: Log each aggregated signal evaluation
            logger.info(
                "evaluating_aggregated_signal",
                market_id=market.id,
                outcome_id=aggregated_signal.outcome_id,
                strength=aggregated_signal.strength,
                confidence=aggregated_signal.confidence,
                min_threshold=min_signal_strength,
                has_strength=aggregated_signal.strength is not None,
                meets_threshold=aggregated_signal.strength >= min_signal_strength if aggregated_signal.strength is not None else False,
            )

            # Skip signals with None or insufficient strength
            if aggregated_signal.strength is None:
                logger.warning(
                    "signal_skipped_no_strength",
                    market_id=market.id,
                    outcome_id=aggregated_signal.outcome_id,
                )
                skip_counters["signals_rejected"] += 1
                continue
            if aggregated_signal.strength < min_signal_strength:
                skip_counters["signals_below_threshold"] += 1
                logger.warning(
                    "signal_below_threshold",
                    market_id=market.id,
                    outcome_id=aggregated_signal.outcome_id,
                    strength=aggregated_signal.strength,
                    min_threshold=min_signal_strength,
                    skip_counter_value=skip_counters["signals_below_threshold"],
                )
                continue

            # === EXIT SIGNAL HANDLING ===
            # SHORT signals in Polymarket = "exit your LONG position"
            # (we don't open shorts on binary markets — you buy the other outcome)
            if aggregated_signal.direction == SignalDirection.SHORT:
                position = context.current_positions.get(market.id)
                if position is None or position.quantity <= 0:
                    skip_counters["exit_signal_no_position"] = (
                        skip_counters.get("exit_signal_no_position", 0) + 1
                    )
                    logger.debug(
                        "short_signal_dropped_no_position",
                        market_id=market.id,
                        outcome_id=aggregated_signal.outcome_id,
                    )
                    continue

                # Guard: only exit the position we actually hold.
                # current_positions is keyed by market_id — in a binary market you
                # hold either Yes OR No. A SHORT signal for the OTHER outcome must
                # not trigger an exit for the outcome we hold.
                if (
                    aggregated_signal.outcome_id
                    and position.outcome_id
                    and aggregated_signal.outcome_id != position.outcome_id
                ):
                    skip_counters["exit_signal_outcome_mismatch"] = (
                        skip_counters.get("exit_signal_outcome_mismatch", 0) + 1
                    )
                    logger.debug(
                        "short_signal_dropped_outcome_mismatch",
                        market_id=market.id,
                        signal_outcome_id=aggregated_signal.outcome_id,
                        position_outcome_id=position.outcome_id,
                    )
                    continue

                # Create exit order: SELL the full position quantity
                exit_quantity = abs(position.quantity)
                exit_outcome_id = position.outcome_id or aggregated_signal.outcome_id or ""

                # Fetch live orderbook to get executable bid price.
                # Without this, exit orders use stale DB prices and get rejected
                # by paper execution when the gap exceeds 5%.
                _MIN_VIABLE_BID = Decimal("0.002")  # Below this = phantom bid, untradeable
                exit_orderbook = None
                try:
                    exit_orderbook = self.execution_validator.get_orderbook(
                        market_id=market.id,
                        outcome_id=exit_outcome_id,
                    )
                except Exception as e:
                    logger.debug(
                        "exit_orderbook_fetch_failed",
                        market_id=market.id,
                        error=str(e),
                    )

                if exit_orderbook and exit_orderbook.best_bid_price and exit_orderbook.best_bid_price > _MIN_VIABLE_BID:
                    exit_price = exit_orderbook.best_bid_price
                else:
                    # No executable bid — skip this exit order entirely.
                    # These would be rejected by paper execution anyway.
                    skip_counters["exit_no_bid"] = (
                        skip_counters.get("exit_no_bid", 0) + 1
                    )
                    logger.info(
                        "exit_order_skipped_no_bid",
                        market_id=market.id,
                        outcome_id=exit_outcome_id,
                        best_bid=str(exit_orderbook.best_bid_price) if exit_orderbook and exit_orderbook.best_bid_price else None,
                        position_price=str(position.current_price),
                    )
                    continue

                exit_order = Order(
                    id=str(uuid.uuid4()),
                    market_id=market.id,
                    outcome_id=exit_outcome_id,
                    side=OrderSide.SELL,
                    order_type=OrderType.LIMIT,
                    quantity=exit_quantity,
                    price=exit_price,
                    strategy_id=(
                        aggregated_signal.contributing_strategies[0]
                        if aggregated_signal.contributing_strategies
                        else None
                    ),
                    metadata={
                        "is_exit": True,
                        "exit_reason": "strategy_signal",
                        "signal_strength": aggregated_signal.strength,
                        "signal_confidence": aggregated_signal.confidence,
                        "contributing_strategies": list(aggregated_signal.contributing_strategies),
                        "position_quantity": str(position.quantity),
                        "position_entry_price": str(position.entry_price),
                        "orderbook_bid": str(exit_price),
                    },
                )

                planned_orders.append(exit_order)
                skip_counters["exit_orders_created"] = (
                    skip_counters.get("exit_orders_created", 0) + 1
                )
                logger.info(
                    "exit_order_created_from_signal",
                    market_id=market.id,
                    outcome_id=exit_order.outcome_id,
                    quantity=str(exit_quantity),
                    price=str(exit_price),
                    signal_strength=aggregated_signal.strength,
                    contributing_strategies=list(aggregated_signal.contributing_strategies),
                )

                if len(planned_orders) >= max_trades:
                    break
                continue  # Skip normal entry path

            # Entry timing (Agent 08): ENTER / WAIT / SKIP
            if self.entry_timing_optimizer:
                timing_decision = self.entry_timing_optimizer.should_enter_now(
                    signal=aggregated_signal,
                    market=market,
                    current_positions=context.current_positions,
                    account_equity=context.account_equity,
                    market_data=state.market_data_cache.get(market.id),
                )
                if timing_decision.action == "WAIT":
                    skip_counters["timing_deferred"] += 1
                    logger.info(
                        "signal_deferred",
                        market_id=market.id,
                        reason=timing_decision.reason,
                        wait_until=timing_decision.recommended_time,
                    )
                    continue
                if timing_decision.action == "SKIP":
                    skip_counters["timing_skipped"] += 1
                    logger.info(
                        "signal_skipped_timing",
                        market_id=market.id,
                        reason=timing_decision.reason,
                    )
                    continue

            # ===== EXECUTION VALIDATION (Priority 1) =====
            # Validate signal against real orderbook prices before order creation
            # This ensures edge remains positive after spread and fee costs.
            # Market-making strategies (spread_capture, liquidity_farming, etc.)
            # manage their own spread risk — skip spread/edge checks for those.
            # Tail-risk and arbitrage strategies intentionally trade at extreme
            # prices (penny markets, near-certain outcomes) — skip price checks.
            _MARKET_MAKING_STRATEGIES = {
                "spread_capture_strategy", "liquidity_farming_strategy",
                "bonding_strategy", "imbalance_reversion", "orderflow_strategy",
            }
            _EXTREME_PRICE_STRATEGIES = {
                "tail_risk_optionality", "tail_risk_vol_scaled",
                "tail_risk_financed", "tail_risk_taleb_style",
                "tail_risk_taleb_conservative", "tail_risk_optionality_conservative",
                "favorite_overpricing",
                "statistical_arbitrage", "sum_of_prob_arbitrage",
            }
            _contributing = set(aggregated_signal.contributing_strategies)
            _is_market_making = bool(_contributing & _MARKET_MAKING_STRATEGIES)
            _is_extreme_price = bool(_contributing & _EXTREME_PRICE_STRATEGIES)
            validation_result = self.execution_validator.validate(
                signal=aggregated_signal,
                fair_value=getattr(aggregated_signal, "fair_value", None),
                orderbook=None,   # Will fetch latest
                skip_spread_check=_is_market_making,
                skip_edge_check=_is_market_making or _is_extreme_price,
                skip_price_check=_is_extreme_price,
            )

            if not validation_result.is_valid:
                skip_counters["signals_rejected"] += 1
                reason = validation_result.rejection_reason or "unknown"
                rejection_reasons = state.accumulators.execution_rejection_reasons
                rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1
                # Capture rejection detail (capped at 20 to avoid bloat)
                if len(state.accumulators.execution_rejection_details) < 20:
                    detail = {
                        "reason": reason,
                        "market_id": market.id,
                        "contributing_strategies": list(aggregated_signal.contributing_strategies),
                        "skip_spread": _is_market_making,
                        "skip_edge": _is_market_making or _is_extreme_price,
                        "skip_price": _is_extreme_price,
                    }
                    if validation_result.rejection_detail:
                        detail.update(validation_result.rejection_detail)
                    state.accumulators.execution_rejection_details.append(detail)
                logger.info(
                    "signal_rejected_execution_validation",
                    market_id=market.id,
                    outcome_id=aggregated_signal.outcome_id,
                    rejection_reason=reason,
                    contributing_strategies=list(aggregated_signal.contributing_strategies),
                    skip_spread=_is_market_making,
                    skip_edge=_is_market_making or _is_extreme_price,
                    skip_price=_is_extreme_price,
                    **(validation_result.rejection_detail or {}),
                )
                continue

            # Use validated execution price instead of stale outcome.price
            entry_price = float(validation_result.execution_price)

            logger.debug(
                "execution_validated_price",
                market_id=market.id,
                outcome_id=aggregated_signal.outcome_id,
                execution_price=entry_price,
                gross_edge_pct=validation_result.gross_edge_pct,
                net_edge_pct=validation_result.net_edge_pct,
                spread_cost_pct=validation_result.spread_cost_pct,
            )

            # Pass representative strategy result so integrated evaluation (value-bet + Kelly) is used
            from polytrader.signals.polymarket.signal_to_order import get_representative_strategy_result
            representative_result = get_representative_strategy_result(
                aggregated_signal, results
            )
            order = self.signal_to_order.process_signal(
                signal=aggregated_signal,
                account_equity=float(context.account_equity),
                current_positions=context.current_positions,
                market=market,
                entry_price=entry_price,
                strategy_result=representative_result,
            )

            if not order:
                skip_counters["order_creation_failed"] += 1
                rejection_reason = getattr(self.signal_to_order, "last_rejection_reason", "unknown")
                logger.info(
                    "signal_rejected_order_creation",
                    market_id=market.id,
                    outcome_id=aggregated_signal.outcome_id,
                    strength=aggregated_signal.strength,
                    entry_price=entry_price,
                    rejection_reason=rejection_reason,
                )
                # Track rejection reason in diagnostics
                order_rejection_key = f"order_rejected:{rejection_reason}"
                rej_reasons = state.accumulators.execution_rejection_reasons
                rej_reasons[order_rejection_key] = rej_reasons.get(order_rejection_key, 0) + 1
                if len(state.accumulators.execution_rejection_details) < 20:
                    state.accumulators.execution_rejection_details.append({
                        "reason": order_rejection_key,
                        "market_id": market.id,
                        "contributing_strategies": list(aggregated_signal.contributing_strategies),
                    })
                continue

            if order:
                # Apply regime-adjusted position scaling (Phase 2)
                if regime_position_scale != 1.0 and order.quantity:
                    original_quantity = order.quantity
                    order.quantity = Decimal(str(float(order.quantity) * regime_position_scale))
                    logger.debug(
                        "regime_position_scaled",
                        market_id=market.id,
                        original_quantity=float(original_quantity),
                        scaled_quantity=float(order.quantity),
                        regime_scale=regime_position_scale,
                    )

                # ===== SLIPPAGE & LIQUIDITY CHECK (Priority 2 & 3) =====
                # Now that we know order size, check slippage and liquidity depth
                if order.quantity and order.quantity > 0:
                    slippage_validation = self.execution_validator.validate(
                        signal=aggregated_signal,
                        fair_value=getattr(aggregated_signal, "fair_value", None),
                        orderbook=validation_result.orderbook,  # Reuse checkpoint 1 orderbook
                        order_size=order.quantity,
                    )

                    if not slippage_validation.is_valid:
                        skip_counters["slippage_rejected"] += 1
                        reason = slippage_validation.rejection_reason or "unknown"
                        rejection_reasons = state.accumulators.execution_rejection_reasons
                        rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1
                        logger.info(
                            "order_rejected_slippage_validation",
                            market_id=market.id,
                            outcome_id=aggregated_signal.outcome_id,
                            order_size=float(order.quantity),
                            rejection_reason=reason,
                        )
                        continue  # Skip this order

                    # Log slippage info if available
                    if slippage_validation.slippage_cost_pct and slippage_validation.slippage_cost_pct > 0:
                        logger.debug(
                            "slippage_estimated",
                            market_id=market.id,
                            order_size=float(order.quantity),
                            slippage_pct=slippage_validation.slippage_cost_pct,
                            market_quality=slippage_validation.market_quality.tier if slippage_validation.market_quality else "unknown",
                        )

                # Wire factor attribution into order metadata for per-trade analysis
                if context.factor_scores and getattr(context.factor_scores, "factor_contributions", None):
                    order.metadata["factor_contributions"] = context.factor_scores.factor_contributions
                    order.metadata["factor_composite_score"] = context.factor_scores.composite_score

                # Wire recommend_exit_time into order metadata for execution (Agent 08 / expert panel)
                if self.entry_timing_optimizer and market.end_date:
                    exit_time = self.entry_timing_optimizer.recommend_exit_time_for_market(market)
                    if exit_time:
                        order.metadata["recommend_exit_time"] = exit_time.isoformat()
                        order.metadata["recommend_exit_reason"] = "exit_before_acceleration"
                # Stash validated orderbook for execution (avoids re-fetch)
                if validation_result.orderbook is not None:
                    self._validated_orderbooks[(market.id, aggregated_signal.outcome_id)] = validation_result.orderbook

                planned_orders.append(order)
                skip_counters["signals_processed"] += 1
                logger.info(
                    "trade_planned",
                    market_id=market.id,
                    outcome_id=aggregated_signal.outcome_id,
                    signal_strength=aggregated_signal.strength,
                    confidence=aggregated_signal.confidence,
                    regime_position_scale=regime_position_scale,
                    factor_contributions=order.metadata.get("factor_contributions"),
                    factor_composite_score=order.metadata.get("factor_composite_score"),
                )

                if len(planned_orders) >= max_trades:
                    break

        timings["order_creation"] += time.time() - t0

    async def _preload_insider_signal_cache(self) -> None:
        """Preload InsiderSignalStrategy's class-level signal cache from DB.

        Called once per planning cycle before the market loop so all per-market
        strategy instances share the same insider signal data.
        """
        try:
            from polytrader.signals.polymarket.strategies.insider_signal_strategy import (
                InsiderSignalStrategy,
            )
        except ImportError:
            return

        try:
            from sqlalchemy import text as sa_text

            async with self.database.async_session() as session:
                result = await session.execute(sa_text("""
                    SELECT
                        id, source_type, market_id, outcome_id, market_question,
                        direction, strength, confidence, expected_edge,
                        fresh_wallet_score, cluster_score, volume_anomaly_score,
                        timing_score, category_accuracy_score,
                        false_positive_probability, liquidity_risk,
                        suggested_position_pct, entry_price_target,
                        take_profit_price, stop_loss_price,
                        time_horizon_hours, expires_at
                    FROM insider_trading_signals
                    WHERE status = 'active'
                      AND (expires_at IS NULL OR expires_at > NOW())
                    ORDER BY strength DESC, confidence DESC
                """))

                signals: dict[str, dict] = {}
                for row in result.fetchall():
                    signals[row.market_id] = {
                        "id": row.id,
                        "source_type": row.source_type,
                        "market_id": row.market_id,
                        "outcome_id": row.outcome_id,
                        "market_question": row.market_question,
                        "direction": row.direction,
                        "strength": float(row.strength) if row.strength else 0,
                        "confidence": float(row.confidence) if row.confidence else 0,
                        "expected_edge": float(row.expected_edge) if row.expected_edge else 0.05,
                        "fresh_wallet_score": float(row.fresh_wallet_score) if row.fresh_wallet_score else None,
                        "cluster_score": float(row.cluster_score) if row.cluster_score else None,
                        "volume_anomaly_score": float(row.volume_anomaly_score) if row.volume_anomaly_score else None,
                        "timing_score": float(row.timing_score) if row.timing_score else None,
                        "category_accuracy_score": float(row.category_accuracy_score) if row.category_accuracy_score else None,
                        "false_positive_probability": float(row.false_positive_probability) if row.false_positive_probability else 0.15,
                        "liquidity_risk": float(row.liquidity_risk) if row.liquidity_risk else 0,
                        "suggested_position_pct": float(row.suggested_position_pct) if row.suggested_position_pct else 0.02,
                        "entry_price_target": float(row.entry_price_target) if row.entry_price_target else None,
                        "take_profit_price": float(row.take_profit_price) if row.take_profit_price else None,
                        "stop_loss_price": float(row.stop_loss_price) if row.stop_loss_price else None,
                        "time_horizon_hours": row.time_horizon_hours or 72,
                        "expires_at": row.expires_at,
                    }

                InsiderSignalStrategy.preload_signals(signals)
                logger.info(
                    "insider_signal_cache_preloaded",
                    signal_count=len(signals),
                    market_ids=list(signals.keys())[:10],
                )

                # Store preload status in system_state for diagnostics
                self._store_insider_preload_status({
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "signal_count": len(signals),
                    "market_ids": list(signals.keys())[:10],
                    "status": "success",
                })

        except Exception as e:
            logger.warning("insider_signal_cache_preload_failed", error=str(e))
            self._store_insider_preload_status({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "signal_count": 0,
                "status": "failed",
                "error": str(e),
                "error_type": type(e).__name__,
            })

    def _store_insider_preload_status(self, data: dict) -> None:
        """Store insider preload status in system_state for diagnostics."""
        try:
            from polytrader.data.storage.database import get_database
            from polytrader.data.storage.repositories.system_state_repository import (
                SystemStateRepository,
            )

            db = get_database()
            with db.session() as session:
                repo = SystemStateRepository(session)
                repo.set(
                    key="insider_signal:preload_status",
                    value=json.dumps(data),
                    value_type="json",
                    updated_by="trade_planner",
                )
        except Exception as e:
            logger.warning("insider_preload_status_store_failed", error=str(e))

    async def _stage_init_pipeline(
        self,
        markets: list[Market],
        account_equity: Decimal,
        max_trades: int,
        min_signal_strength: float,
    ) -> "PipelineState":
        """Stage 1: Initialize pipeline — load positions, compute regime scale,
        create base context, batch pre-load market data and factors.

        Returns PipelineState with all pipeline-level state needed by the market loop.
        """
        from polytrader.signals.polymarket.pipeline_types import PipelineAccumulators, PipelineState
        import time
        from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits
        from polytrader.data.storage import PositionRepository

        # ===== PERFORMANCE PROFILING =====
        acc = PipelineAccumulators()
        timings = acc.timings
        skip_counters = acc.skip_counters
        timings["total"] = time.time()

        # Initialize ExploitabilityService if configured but not yet initialized
        if self.exploitability_service and not self.exploitability_service.is_initialized():
            try:
                async with self.database.async_session() as session:
                    await self.exploitability_service.initialize(session)
                    logger.info("exploitability_service_initialized_for_planning")
            except Exception as e:
                logger.warning("exploitability_service_init_failed", error=str(e))

        # Get current positions (expunge from session so attributes remain accessible)
        t0 = time.time()
        current_positions: dict[str, Any] = {}
        with self.database.session() as session:
            position_repo = PositionRepository(session)
            positions = position_repo.get_all_active_positions()
            for pos in positions:
                if pos.market_id:
                    session.expunge(pos)
                    current_positions[pos.market_id] = pos
        timings["position_loading"] = time.time() - t0

        # Update regime from recent price returns if we have positions
        regime_position_scale = 1.0
        try:
            if current_positions:
                market_returns: dict[str, list[float]] = {}
                for market_id, pos in current_positions.items():
                    if pos.entry_price is not None and pos.current_price is not None and pos.quantity:
                        cost_basis = float(pos.quantity) * float(pos.entry_price)
                        unrealized_pnl = (float(pos.current_price) - float(pos.entry_price)) * float(pos.quantity)
                        if cost_basis > 0:
                            ret = unrealized_pnl / cost_basis
                            market_returns[market_id] = [ret]

                if market_returns:
                    self.regime_service.update_from_returns(market_returns)

            regime_state = self.regime_service.get_current_state()
            if regime_state:
                regime_adjustments = self.regime_service.get_regime_adjustments()
                regime_position_scale = regime_adjustments.position_scale
                logger.info(
                    "regime_position_scale_applied",
                    regime=regime_state.market_regime.value,
                    position_scale=regime_position_scale,
                    kelly_fraction=regime_adjustments.kelly_fraction,
                    volatility=regime_state.volatility,
                )
        except Exception as e:
            logger.warning("regime_update_failed", error=str(e))
            regime_position_scale = 1.0

        # Create portfolio state if HRP enabled
        portfolio_state = None
        if self.enable_hrp and hasattr(self, 'category_filter'):
            from polytrader.portfolio.strategy_context import get_portfolio_state_from_positions

            positions_list = list(current_positions.values())
            category_limits = self.category_filter.max_category_exposure if hasattr(self, 'category_filter') else {}

            portfolio_state = get_portfolio_state_from_positions(
                positions=positions_list,
                category_limits=category_limits,
            )

            logger.debug("portfolio_state_created", n_positions=portfolio_state.n_positions)

        # Create strategy context
        context = StrategyContext(
            account_equity=account_equity,
            current_positions=current_positions,
            risk_limits=RiskLimits(
                max_position_size=account_equity * Decimal("0.1"),
                max_category_exposure=account_equity * Decimal("0.5"),
                risk_per_trade=Decimal("0.02"),
                max_drawdown=Decimal("0.20"),
            ),
            market_conditions=None,  # Will be set per market
            available_capital=account_equity,
            portfolio_state=portfolio_state,
            capacity_analyzer=self.capacity_analyzer,
            max_factor_age_minutes=get_settings().max_factor_age_minutes,
        )

        # Optional cap on markets per cycle (0 = no cap)
        cap = get_settings().max_markets_per_signal_cycle
        if cap > 0:
            markets = markets[:cap]

        # Batch pre-load market data AND factors for ALL markets upfront
        markets_to_process = markets[:max_trades * 2]
        market_ids = [m.id for m in markets_to_process]

        # Pre-load market data
        t0_batch = time.time()
        market_data_cache = self.signal_engine._batch_load_market_data(markets_to_process)
        timings["batch_market_data_load"] = time.time() - t0_batch

        # Pre-load factors (convert ORM to plain MarketFactors inside session)
        t0_factors = time.time()
        factor_cache: dict[str, Any] = {}
        try:
            from polytrader.data.storage.repositories import CachedFactorRepository
            from polytrader.analytics.factors.factor_calculator import MarketFactors
            with self.database.session() as session:
                factor_repo = CachedFactorRepository(session)
                orm_cache = factor_repo.get_latest_market_factors_batch(
                    market_ids=market_ids,
                    max_age_hours=2.0,
                )
                for mid, _m in (orm_cache or {}).items():
                    if _m is None:
                        continue
                    try:
                        # Prefer updated_at (refreshed when factor service
                        # verifies data is still fresh) over score_date
                        # (original computation time).  Falls back to
                        # computed_at for MarketFactors from Redis warm_cache
                        # (which has neither updated_at nor score_date).
                        _computed_at = (
                            getattr(_m, "updated_at", None)
                            or getattr(_m, "score_date", None)
                            or getattr(_m, "computed_at", None)
                        )
                        if _computed_at is not None and getattr(_computed_at, "tzinfo", None) is None:
                            _computed_at = _computed_at.replace(tzinfo=timezone.utc)
                        factor_cache[mid] = MarketFactors(
                            market_id=mid,
                            liquidity_factor=getattr(_m, "liquidity_factor", None),
                            volume_factor=getattr(_m, "volume_factor", None),
                            momentum_factor=getattr(_m, "momentum_factor", None),
                            volatility_factor=getattr(_m, "volatility_factor", None),
                            time_to_close_factor=getattr(_m, "time_to_close_factor", None),
                            liquidity_percentile=getattr(_m, "liquidity_percentile", None),
                            volume_percentile=getattr(_m, "volume_percentile", None),
                            momentum_percentile=getattr(_m, "momentum_percentile", None),
                            volatility_percentile=getattr(_m, "volatility_percentile", None),
                            is_politics=float(getattr(_m, "category_politics", 0) or 0),
                            is_crypto=float(getattr(_m, "category_crypto", 0) or 0),
                            is_sports=float(getattr(_m, "category_sports", 0) or 0),
                            composite_score=getattr(_m, "composite_score", None),
                            smart_money_factor=getattr(_m, "smart_money_factor", None),
                            whale_activity_factor=getattr(_m, "whale_activity_factor", None),
                            market_profitability_factor=getattr(_m, "market_profitability_factor", None),
                            quality_factor=getattr(_m, "quality_factor", None),
                            manipulation_risk_factor=getattr(_m, "manipulation_risk_factor", None),
                            flow_imbalance_factor=getattr(_m, "flow_imbalance_factor", None),
                            orderbook_pressure_factor=getattr(_m, "orderbook_pressure_factor", None),
                            sentiment_divergence_factor=getattr(_m, "sentiment_divergence_factor", None),
                            crowding_risk_factor=getattr(_m, "crowding_risk_factor", None),
                            smart_money_momentum_factor=getattr(_m, "smart_money_momentum_factor", None),
                            tier_performance_factor=getattr(_m, "tier_performance_factor", None),
                            computed_at=_computed_at,
                        )
                    except Exception as e:
                        logger.debug("factor_cache_skip_market", market_id=mid, error=str(e))
        except Exception as e:
            logger.warning("batch_factor_preload_failed", error=str(e))
        timings["batch_factor_load"] = time.time() - t0_factors

        logger.info(
            "batch_preload_completed",
            markets_requested=len(markets_to_process),
            markets_loaded=len(market_data_cache),
            factors_loaded=len(factor_cache),
            data_latency_ms=(timings["batch_market_data_load"]) * 1000,
            factor_latency_ms=(timings["batch_factor_load"]) * 1000,
        )

        return PipelineState(
            current_positions=current_positions,
            regime_position_scale=regime_position_scale,
            context=context,
            market_data_cache=market_data_cache,
            factor_cache=factor_cache,
            markets_to_process=markets_to_process,
            account_equity=account_equity,
            max_trades=max_trades,
            min_signal_strength=min_signal_strength,
            markets=markets,
            accumulators=acc,
        )

    def _stage_hrp_optimization(
        self,
        planned_orders: list[Order],
        state: "PipelineState",
    ) -> list[Order]:
        """Stage 7: Apply HRP portfolio optimization if enabled and >1 order.

        Returns (possibly modified) order list. Passthrough when HRP is
        disabled or when there's only a single order.
        """
        import time

        if self.enable_hrp and len(planned_orders) > 1:
            t0 = time.time()
            logger.info(
                "applying_hrp_optimization",
                order_count=len(planned_orders),
                hrp_enabled=True,
            )

            # Build markets dictionary from orders
            markets_dict = {}
            for order in planned_orders:
                if order.market_id and order.market_id not in markets_dict:
                    for m in state.markets:
                        if m.id == order.market_id:
                            markets_dict[m.id] = m
                            break

            orders_before_hrp = len(planned_orders)
            planned_orders = self._apply_hrp_reweighting(
                orders=planned_orders,
                account_equity=state.account_equity,
                current_positions=state.current_positions,
                markets=markets_dict if markets_dict else None,
            )
            state.accumulators.timings["hrp_optimization"] = time.time() - t0

            logger.info(
                "hrp_optimization_completed",
                orders_before=orders_before_hrp,
                orders_after=len(planned_orders),
                filtered_out=orders_before_hrp - len(planned_orders),
            )
        elif self.enable_hrp and len(planned_orders) <= 1:
            logger.debug(
                "hrp_skipped_insufficient_orders",
                order_count=len(planned_orders),
                reason="HRP requires 2+ orders for optimization",
            )

        return planned_orders

    def _stage_finalize(
        self,
        planned_orders: list[Order],
        state: "PipelineState",
        markets_processed_count: int,
    ) -> list[Order]:
        """Stage 8: Calculate total time, log performance metrics, store diagnostics.

        This is the final pipeline stage. It logs the trade_planning_completed
        summary and exposes diagnostics for scripts and monitoring.

        Returns:
            The planned_orders list (unchanged).
        """
        import time

        timings = state.accumulators.timings
        skip_counters = state.accumulators.skip_counters
        funnel = state.accumulators.stage_funnel
        rejection_reasons = state.accumulators.execution_rejection_reasons

        # Calculate total time
        timings["total"] = time.time() - timings["total"]

        # ─── Stage funnel summary ───
        logger.info(
            "pipeline_funnel",
            markets_offered=funnel["markets_offered"],
            markets_enriched=funnel["markets_enriched"],
            markets_with_strategies=funnel["markets_with_strategies"],
            markets_with_signals=funnel["markets_with_signals"],
            markets_with_aggregated=funnel["markets_with_aggregated"],
            markets_with_orders=funnel["markets_with_orders"],
            markets_errored=funnel["markets_errored"],
            planned_count=len(planned_orders),
        )

        # ─── Execution rejection breakdown ───
        if rejection_reasons:
            logger.info(
                "execution_rejection_breakdown",
                **rejection_reasons,
                total_rejected=sum(rejection_reasons.values()),
            )

        # ─── Orderbook cache stats ───
        cache_stats = self.execution_validator.get_cache_stats()
        if cache_stats["hits"] > 0 or cache_stats["misses"] > 0:
            logger.info("orderbook_cache_stats", **cache_stats)
        self.execution_validator.reset_cache_stats()

        logger.info(
            "trade_planning_completed",
            planned_count=len(planned_orders),
            markets_processed=markets_processed_count,
            no_strategies_selected=skip_counters["no_strategies_selected"],
            no_strategies_match=skip_counters["no_strategies_match_preferences"],
            no_signals_generated=skip_counters["no_signals_generated"],
            signals_below_threshold=skip_counters["signals_below_threshold"],
            signals_rejected=skip_counters["signals_rejected"],
            signals_processed=skip_counters["signals_processed"],
            timing_deferred=skip_counters["timing_deferred"],
            timing_skipped=skip_counters["timing_skipped"],
            slippage_rejected=skip_counters["slippage_rejected"],
            order_creation_failed=skip_counters["order_creation_failed"],
            total_time_ms=round(timings["total"] * 1000, 1),
            position_loading_ms=round(timings["position_loading"] * 1000, 1),
            strategy_selection_ms=round(timings["strategy_selection"] * 1000, 1),
            signal_generation_ms=round(timings["signal_generation"] * 1000, 1),
            signal_aggregation_ms=round(timings["signal_aggregation"] * 1000, 1),
            order_creation_ms=round(timings["order_creation"] * 1000, 1),
            hrp_optimization_ms=round(timings["hrp_optimization"] * 1000, 1),
        )

        # Expose for diagnostics (e.g. scripts/diagnostic/plan_trades_one_cycle.py)
        self._last_plan_trades_skip_counters = dict(skip_counters)
        self._last_plan_trades_timings = {
            k: round(v * 1000, 1) if isinstance(v, (int, float)) else v
            for k, v in timings.items()
        }
        self._last_plan_trades_funnel = dict(funnel)
        self._last_plan_trades_rejection_reasons = dict(rejection_reasons)
        self._last_plan_trades_rejection_details = list(state.accumulators.execution_rejection_details)
        self._last_plan_trades_market_ids = [m.id for m in state.markets_to_process]

        # Publish to database for cross-process visibility (API reads this)
        _store_diagnostics_cross_process({
            "status": "OK",
            "pipeline_funnel": self._last_plan_trades_funnel,
            "skip_counters": self._last_plan_trades_skip_counters,
            "timings_ms": self._last_plan_trades_timings,
            "rejection_reasons": self._last_plan_trades_rejection_reasons,
            "rejection_details": self._last_plan_trades_rejection_details,
            "planned_orders": len(planned_orders),
            "markets_processed": markets_processed_count,
            "market_ids_processed": self._last_plan_trades_market_ids,
        })

        # Store insider signal analyze trace for debugging (separate key to avoid
        # being overwritten by next cycle's preload_status)
        try:
            from polytrader.signals.polymarket.strategies.insider_signal_strategy import (
                InsiderSignalStrategy,
            )
            trace = InsiderSignalStrategy._analyze_trace
            trace_data: dict = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "calls": len(trace) if trace else 0,
            }
            if trace:
                trace_data["trace"] = trace[:20]  # Cap at 20 entries
            else:
                trace_data["registered"] = "insider_signal" in self.strategy_registry.list_all()

            from polytrader.data.storage.database import get_database
            from polytrader.data.storage.repositories.system_state_repository import (
                SystemStateRepository,
            )
            db = get_database()
            with db.session() as session:
                repo = SystemStateRepository(session)
                repo.set(
                    key="insider_signal:analyze_trace",
                    value=json.dumps(trace_data, default=str),
                    value_type="json",
                    updated_by="trade_planner",
                )
        except Exception:
            pass

        return planned_orders

    def _plan_trades_legacy(
        self,
        markets: list[Market],
        account_equity: Decimal,
        max_trades: int,
        min_signal_strength: float,
    ) -> list[Order]:
        """Plan trades using legacy signal generator.
        
        .. deprecated::
            This method is deprecated and will be removed in a future version.
            Use the new strategy framework (_plan_trades_new_framework) instead.
        """
        warnings.warn(
            "_plan_trades_legacy is deprecated. Use use_new_framework=True",
            DeprecationWarning,
            stacklevel=2,
        )
        # Step 2: Generate signals
        signals = []
        for market in markets:
            # Get outcomes for market
            with self.database.session() as session:
                from polytrader.data.storage import OutcomeRepository

                outcome_repo = OutcomeRepository(session)
                outcomes = outcome_repo.get_by_market(market.id)

                for outcome in outcomes:
                    # Generate trend signal
                    signal = self.signal_generator.generate_trend_signal(
                        market.id,
                        outcome.id,
                        min_strength=min_signal_strength,
                    )

                    if signal and signal.is_actionable():
                        signals.append((market, outcome, signal))

                    # Also check for arbitrage
                    arb_signal = self.signal_generator.generate_arbitrage_signal(market)
                    if arb_signal and arb_signal.is_actionable():
                        signals.append((market, outcome, arb_signal))

        logger.debug("signals_generated", count=len(signals))

        # Step 3: Validate risk and create orders
        planned_orders = []

        for market, outcome, signal in signals[:max_trades]:
            try:
                # Calculate position size
                entry_price = outcome.price or Decimal("0.5")
                position_size = self.risk_manager.calculate_position_size(
                    signal_strength=signal.strength,
                    account_equity=account_equity,
                    market=market,
                    outcome_id=outcome.id,
                    entry_price=entry_price,
                )

                # Create order
                order = Order(
                    id=str(uuid.uuid4()),
                    market_id=market.id,
                    outcome_id=outcome.id,
                    side=OrderSide.BUY if signal.direction == 1 else OrderSide.SELL,
                    order_type=OrderType.LIMIT,
                    quantity=position_size,
                    price=entry_price,
                    status=None,  # Will be set when executed
                )

                # Validate risk
                _, adjusted_quantity = self.risk_manager.validate_order(order, market)
                # Apply adjusted quantity if drawdown protection reduced it
                if adjusted_quantity is not None:
                    order.quantity = adjusted_quantity

                planned_orders.append(order)

                logger.debug(
                    "trade_planned",
                    market_id=market.id,
                    outcome_id=outcome.id,
                    position_size=str(order.quantity),
                    signal_strength=signal.strength,
                )

            except Exception as e:
                logger.warning(
                    "trade_planning_failed",
                    market_id=market.id,
                    outcome_id=outcome.id,
                    error=str(e),
                )
                continue

        logger.debug("trade_planning_completed", planned_count=len(planned_orders))
        return planned_orders

    def execute_planned_trades(
        self,
        orders: list[Order],
        markets: dict[str, Market],
        fresh_orderbooks: Optional[dict] = None,
    ) -> list[Order]:
        """Execute a list of planned orders.

        Args:
            orders: List of orders to execute.
            markets: Dictionary of market_id -> Market for lookup.
            fresh_orderbooks: Pre-fetched orderbooks from CLOB API, keyed by
                (market_id, outcome_id). When provided, these are used instead
                of stale DB snapshots. Falls back to DB if a specific pair is
                missing from this dict.

        Returns:
            List of executed orders.
        """
        executed_orders = []
        execution_trace: list[dict] = []  # Track what happens to each order

        logger.warning(
            "execute_planned_trades_start",
            order_count=len(orders),
            markets_count=len(markets),
            order_market_ids=[o.market_id for o in orders],
        )

        # Phase 4.4: Get current positions and portfolio value for safety checks
        try:
            from polytrader.core.account_service import AccountService
            account_service = AccountService(self.database)
            current_positions = account_service.get_all_positions("default")
            portfolio_value = account_service.calculate_equity("default")

            # Convert positions to safety check format using mark-to-market.
            # MtM reflects actual current risk. The anti-martingale concern (buying
            # more of losers) is handled by PositionLimits._check_add_to_loser()
            # using per-market entry_price vs current_price comparison.
            # abs(quantity) ensures SHORT positions count as positive exposure.
            positions_for_safety = [
                {
                    "market_id": pos.market_id,
                    "outcome_id": pos.outcome_id,
                    "value": float(
                        abs(pos.quantity)
                        * (pos.current_price if pos.current_price is not None else (pos.entry_price or Decimal("0")))
                    ),
                    "category": markets.get(pos.market_id).category if markets.get(pos.market_id) else "unknown",
                    "entry_price": float(pos.entry_price) if pos.entry_price is not None else None,
                    "current_price": float(pos.current_price) if pos.current_price is not None else None,
                }
                for pos in current_positions
            ]
        except Exception as e:
            logger.error("failed_to_get_positions_for_safety_check", error=str(e))
            positions_for_safety = []
            portfolio_value = Decimal("10000")  # Fallback value

        for order in orders:
            market = markets.get(order.market_id or "")
            if not market:
                logger.warning("market_not_found_for_order", order_id=order.id, market_id=order.market_id)
                execution_trace.append({"market_id": order.market_id, "result": "market_not_found"})
                continue

            # Exit orders bypass safety checks — they reduce risk, not increase it
            is_exit_order = (order.metadata or {}).get("is_exit", False)
            if is_exit_order:
                logger.info(
                    "exit_order_bypassing_safety_check",
                    market_id=order.market_id,
                    outcome_id=order.outcome_id,
                    quantity=str(order.quantity),
                    exit_reason=(order.metadata or {}).get("exit_reason"),
                )
            else:
                # Phase 4.4: Pre-trade safety check (entry orders only)
                try:
                    allowed, reason = self.safety_controls.check_pre_trade_safety(
                        signal_market_id=order.market_id or "",
                        signal_outcome_id=order.outcome_id or "",
                        proposed_position_size=float(order.quantity * order.price) if order.quantity and order.price else 0.0,
                        current_positions=positions_for_safety,
                        portfolio_value=float(portfolio_value),
                    )

                    if not allowed:
                        logger.warning(
                            "trade_rejected_by_safety_controls",
                            reason=reason,
                            market_id=order.market_id,
                            outcome_id=order.outcome_id,
                            proposed_size=str(order.quantity),
                        )
                        try:
                            get_audit_logger().log_trade_decision(
                                signal_id=str(order.id),
                                market_id=order.market_id or "",
                                decision="reject",
                                reason=reason,
                                safety_checks={"pre_trade": False},
                                compliance_checks={},
                            )
                        except Exception:  # Do not block rejection path
                            pass
                        execution_trace.append({"market_id": order.market_id, "result": "safety_rejected", "reason": reason})
                        continue  # Skip this order

                    logger.info(
                        "pre_trade_safety_check_passed",
                        market_id=order.market_id,
                        outcome_id=order.outcome_id,
                        proposed_size=str(order.quantity),
                    )
                except Exception as e:
                    logger.error("safety_check_failed", error=str(e), market_id=order.market_id)
                    try:
                        get_audit_logger().log_trade_decision(
                            signal_id=str(order.id),
                            market_id=order.market_id or "",
                            decision="reject",
                            reason=f"Safety check failed: {e}",
                            safety_checks={},
                            compliance_checks={},
                        )
                    except Exception:  # Do not block rejection path
                        pass
                    # Fail safe: reject trade if safety check fails
                    execution_trace.append({"market_id": order.market_id, "result": "safety_exception", "error": str(e)})
                    continue

            # Fetch orderbook for fill simulation and liquidity checks.
            # Priority: pre-fetched CLOB data (fresh) > DB snapshot (stale).
            orderbook = None
            ob_source = "none"
            ob_key = (order.market_id or "", order.outcome_id or "")

            if fresh_orderbooks and ob_key in fresh_orderbooks:
                orderbook = fresh_orderbooks[ob_key]
                ob_source = "clob_live"
            else:
                # Fall back to DB snapshot (stale but better than nothing)
                try:
                    with self.database.session() as session:
                        orderbook_repo = OrderbookSnapshotRepository(session)
                        orderbook = orderbook_repo.get_latest(
                            market_id=order.market_id or "",
                            outcome_id=order.outcome_id or "",
                        )
                        if orderbook:
                            session.refresh(orderbook)
                            session.expunge(orderbook)
                            ob_source = "db_snapshot"
                except Exception as e:
                    logger.warning(
                        "orderbook_fetch_failed_for_execution",
                        market_id=order.market_id,
                        error=str(e),
                    )

            if not orderbook:
                logger.warning(
                    "no_orderbook_for_execution",
                    market_id=order.market_id,
                    outcome_id=order.outcome_id,
                    fresh_available=bool(fresh_orderbooks),
                )
            else:
                logger.info(
                    "orderbook_for_execution",
                    market_id=order.market_id,
                    outcome_id=order.outcome_id,
                    source=ob_source,
                    best_bid=str(orderbook.best_bid_price) if orderbook.best_bid_price else None,
                    best_ask=str(orderbook.best_ask_price) if orderbook.best_ask_price else None,
                    spread=str(orderbook.spread) if orderbook.spread else None,
                )

            # Execute the order with orderbook data
            try:
                executed_order = self.execution_service.execute_order(
                    order, market, orderbook=orderbook
                )
                executed_orders.append(executed_order)
                execution_trace.append({
                    "market_id": order.market_id,
                    "result": "executed",
                    "status": str(getattr(executed_order, "status", "unknown")),
                    "order_id": str(executed_order.id) if executed_order.id else None,
                })

                # Audit trail: order submitted (visible when RAILWAY_LOG_LEVEL=INFO)
                try:
                    qty = float(order.quantity) if order.quantity else 0.0
                    price_val = float(order.price) if order.price else 0.0
                    get_audit_logger().log_order_submitted(
                        order_id=str(executed_order.id),
                        market_id=order.market_id or "",
                        outcome_id=order.outcome_id or "",
                        side=order.side.name if hasattr(order.side, "name") else str(order.side),
                        quantity=qty,
                        price=price_val,
                        position_size=qty * price_val,
                    )
                except Exception:  # Do not block execution path
                    pass

                # Phase 4.4: Record order submission for rate limiting
                try:
                    self.safety_controls.record_order_submitted(float(order.quantity) if order.quantity else 0.0)
                    logger.info(
                        "order_recorded_for_rate_limiting",
                        market_id=order.market_id,
                        size=str(order.quantity),
                    )
                except Exception as e:
                    logger.error("failed_to_record_order_for_rate_limiting", error=str(e))

                # Update positions_for_safety so subsequent orders in this batch
                # see cumulative exposure (prevents exceeding limits within a batch)
                if (
                    executed_order.status == OrderStatus.FILLED
                    and executed_order.quantity
                    and executed_order.price
                ):
                    positions_for_safety.append({
                        "market_id": executed_order.market_id,
                        "outcome_id": executed_order.outcome_id,
                        "value": float(abs(executed_order.quantity) * executed_order.price),
                        "category": market.category if market else "unknown",
                    })

            except Exception as e:
                logger.error("order_execution_failed", order_id=order.id, error=str(e))
                try:
                    get_audit_logger().log_order_failed(
                        order_id=str(order.id),
                        market_id=order.market_id or "",
                        error=str(e),
                    )
                except Exception:  # Do not block error path
                    pass
                execution_trace.append({"market_id": order.market_id, "result": "execution_failed", "error": str(e)})
                continue

        # Store execution trace for remote observability
        logger.warning(
            "execute_planned_trades_complete",
            orders_received=len(orders),
            orders_executed=len(executed_orders),
            execution_trace=execution_trace,
        )

        # Also store to system_state (trade_planner store mechanism is proven to work)
        try:
            with self.database.session() as session:
                from polytrader.data.storage.repositories import SystemStateRepository
                repo = SystemStateRepository(session)
                repo.set(
                    key="trade_planner:execution_trace",
                    value=json.dumps({
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "orders_received": len(orders),
                        "orders_executed": len(executed_orders),
                        "trace": execution_trace,
                    }),
                    value_type="json",
                    updated_by="trade_planner",
                )
        except Exception as e:
            logger.warning("execution_trace_store_failed", error=str(e))

        return executed_orders

    def _apply_hrp_reweighting(
        self,
        orders: list[Order],
        account_equity: Decimal,
        current_positions: dict[str, "Position"],
        markets: Optional[dict[str, Market]] = None,
    ) -> list[Order]:
        """Apply HRP portfolio optimization to reweight orders.
        
        Includes rebalancing logic and category diversification.
        
        Args:
            orders: List of planned orders.
            account_equity: Account equity.
            current_positions: Current positions.
            markets: Optional markets dictionary for category filtering.
        
        Returns:
            Reweighted orders with HRP-optimized sizes.
        """
        if not self.enable_hrp or len(orders) <= 1:
            return orders
        
        # Check if rebalancing is needed (if RebalancingManager available)
        if hasattr(self, 'rebalancing_manager') and current_positions:
            positions_list = list(current_positions.values())
            portfolio_variance = self._calculate_portfolio_variance(current_positions, markets or {})
            
            should_rebalance, reason = self.rebalancing_manager.should_rebalance(
                current_positions=positions_list,
                current_portfolio_variance=portfolio_variance if portfolio_variance > 0 else None,
            )
            
            if not should_rebalance:
                logger.info("hrp_rebalancing_skipped", reason="within_thresholds")
                # Still apply HRP but log that we're not rebalancing
                pass  # Continue with HRP reweighting
            else:
                logger.info("hrp_rebalancing_triggered", reason=reason)
        
        try:
            import numpy as np
            from polytrader.portfolio.models import ActiveBet
            
            logger.info("applying_hrp_reweighting", order_count=len(orders))
            
            # Build active bets list (existing positions + new orders)
            active_bets = []
            bet_ids = []
            
            # Add existing positions as bets
            for market_id, position in current_positions.items():
                if position.quantity > 0:
                    bet_id = f"existing_{market_id}"
                    bet_ids.append(bet_id)
                    active_bets.append(ActiveBet(
                        bet_id=bet_id,
                        market_id=market_id,
                        outcome_id=position.outcome_id or "",
                        estimated_probability=float(position.entry_price or 0.5),
                        market_price=float(position.current_price or position.entry_price or 0.5),
                        position_size=float(position.quantity),
                    ))
            
            # Add new orders as bets
            for i, order in enumerate(orders):
                bet_id = f"new_{order.market_id}_{i}"
                bet_ids.append(bet_id)
                active_bets.append(ActiveBet(
                    bet_id=bet_id,
                    market_id=order.market_id or "",
                    outcome_id=order.outcome_id or "",
                    estimated_probability=float(order.price or 0.5),
                    market_price=float(order.price or 0.5),
                    position_size=float(order.quantity or 0),
                ))
            
            # Estimate correlations
            correlation_matrix = self.correlation_estimator.estimate_correlation_matrix(active_bets)
            
            # Calculate covariance matrix
            # For simplicity, assume equal variances (can be enhanced later)
            variances = np.ones(len(active_bets)) * 0.25  # Binary outcome variance = p*(1-p), max at p=0.5
            covariance_matrix = np.outer(np.sqrt(variances), np.sqrt(variances)) * correlation_matrix.matrix
            
            # Calculate HRP weights
            expected_returns = np.ones(len(active_bets)) * 0.05  # Placeholder returns
            hrp_weights = self.hrp_engine.calculate_weights(
                expected_returns=expected_returns,
                covariance_matrix=covariance_matrix,
                constraints=self.hrp_constraints,
            )
            
            # Apply HRP weights to new orders only
            total_new_capital = sum(float(order.quantity or 0) * float(order.price or 0.5) for order in orders)
            new_bet_start_idx = len(current_positions)
            
            reweighted_orders = []
            for i, order in enumerate(orders):
                hrp_weight = hrp_weights[new_bet_start_idx + i]
                
                # Calculate new position size based on HRP weight
                target_capital = hrp_weight * float(account_equity)
                entry_price = float(order.price or 0.5)
                new_quantity = Decimal(str(target_capital / entry_price)) if entry_price > 0 else Decimal("0")
                
                # Create updated order
                updated_order = Order(
                    id=order.id or str(uuid.uuid4()),
                    market_id=order.market_id,
                    outcome_id=order.outcome_id,
                    side=order.side,
                    order_type=order.order_type,
                    quantity=new_quantity,
                    price=order.price,
                    status=order.status,
                    metadata=order.metadata or {},
                )
                updated_order.metadata["hrp_weight"] = hrp_weight
                updated_order.metadata["original_quantity"] = float(order.quantity or 0)
                
                reweighted_orders.append(updated_order)
                
                logger.debug(
                    "hrp_reweighting_applied",
                    market_id=order.market_id,
                    original_quantity=float(order.quantity or 0),
                    hrp_quantity=float(new_quantity),
                    hrp_weight=hrp_weight,
                )
            
            logger.info(
                "hrp_reweighting_completed",
                order_count=len(reweighted_orders),
                total_weight=sum(hrp_weights[new_bet_start_idx:]),
            )
            
            # Apply category diversification if available
            if hasattr(self, 'category_filter') and markets:
                # Convert orders to portfolio allocation for filtering
                from polytrader.portfolio.models import PortfolioAllocation, PositionAllocation
                import numpy as np
                
                allocations = [
                    PositionAllocation(
                        market_id=order.market_id,
                        outcome_id=order.outcome_id,
                        size=Decimal(str(float(order.quantity or 0) * float(order.price or 0.5))),
                        hrp_weight=float(order.metadata.get("hrp_weight", 0)),
                        kelly_fraction=0.0,  # Not calculated here
                        category=markets.get(order.market_id).category if order.market_id in markets else None,
                    )
                    for order in reweighted_orders
                ]
                
                total_size = sum(a.size for a in allocations)
                allocation = PortfolioAllocation(
                    allocations=allocations,
                    total_size=total_size,
                    hrp_weights=hrp_weights[new_bet_start_idx:],
                )
                
                # Apply category limits
                filtered_allocation = self.category_filter.apply_category_limits(allocation, markets)
                
                # Convert back to orders with adjusted sizes
                for i, order in enumerate(reweighted_orders):
                    if i < len(filtered_allocation.allocations):
                        alloc = filtered_allocation.allocations[i]
                        # Recalculate quantity from size
                        entry_price = float(order.price or 0.5)
                        new_quantity = Decimal(str(float(alloc.size) / entry_price)) if entry_price > 0 else Decimal("0")
                        order.quantity = new_quantity
                
                logger.info("category_limits_applied", n_orders=len(reweighted_orders))
            
            # Record rebalance if manager available
            if hasattr(self, 'rebalancing_manager') and should_rebalance:
                portfolio_variance = self._calculate_portfolio_variance(current_positions, markets or {})
                self.rebalancing_manager.record_rebalance(
                    allocation=None,  # Would need full allocation object
                    portfolio_variance=portfolio_variance if portfolio_variance > 0 else None,
                )
            
            return reweighted_orders
        
        except Exception as e:
            logger.error(
                "hrp_reweighting_failed",
                error=str(e),
                returning_original_orders=True,
            )
            return orders
    
    def _calculate_portfolio_variance(
        self,
        positions: dict[str, "Position"],
        markets: dict[str, Market],
    ) -> float:
        """Calculate current portfolio variance.
        
        Uses correlation matrix and position weights.
        
        Args:
            positions: Current positions dictionary.
            markets: Markets dictionary.
        
        Returns:
            Portfolio variance.
        """
        if not positions or not self.enable_hrp:
            return 0.0
        
        try:
            import numpy as np
            from polytrader.portfolio.models import ActiveBet
            
            # Get position weights
            total_value = sum(float(p.quantity) * float(p.entry_price or 0.5) for p in positions.values())
            if total_value == 0:
                return 0.0
            
            # Convert positions to active bets for correlation estimation
            active_bets = []
            for market_id, position in positions.items():
                if position.quantity > 0:
                    active_bets.append(ActiveBet(
                        bet_id=market_id,
                        market_id=market_id,
                        outcome_id=position.outcome_id or "",
                        estimated_probability=float(position.entry_price or 0.5),
                        market_price=float(position.current_price or position.entry_price or 0.5),
                        position_size=float(position.quantity),
                    ))
            
            if not active_bets:
                return 0.0
            
            # Get correlation matrix
            corr_matrix = self.correlation_estimator.estimate_correlation_matrix(active_bets)
            
            # Calculate weights
            weights = np.array([
                float(p.quantity) * float(p.entry_price or 0.5) / total_value
                for p in positions.values() if p.quantity > 0
            ])
            
            # Estimate variances (binary outcome: p*(1-p))
            variances = np.array([
                float(p.entry_price or 0.5) * (1 - float(p.entry_price or 0.5))
                for p in positions.values() if p.quantity > 0
            ])
            
            # Calculate covariance matrix
            covariance = np.outer(np.sqrt(variances), np.sqrt(variances)) * corr_matrix.matrix
            
            # Portfolio variance: w^T * Cov * w
            portfolio_variance = float(np.dot(weights, np.dot(covariance, weights)))
            
            return portfolio_variance
        
        except Exception as e:
            logger.warning("portfolio_variance_calculation_failed", error=str(e))
            return 0.0
    
    def _get_price_history(
        self,
        market_ids: list[str],
        days: int = 7,
    ) -> dict[str, list[tuple[datetime, float]]]:
        """Retrieve price history from database.
        
        Args:
            market_ids: List of market IDs.
            days: Days of history to retrieve.
        
        Returns:
            Dictionary of market_id -> list[(timestamp, price)].
        """
        try:
            from polytrader.data.storage import PriceRepository
            from datetime import timedelta
            
            price_history = {}
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            
            with self.database.session() as session:
                price_repo = PriceRepository(session)
                
                for market_id in market_ids:
                    try:
                        prices = price_repo.get_recent_prices(
                            market_id=market_id,
                            since=cutoff,
                            limit=168,  # 7 days * 24 hours
                        )
                        if prices:
                            price_history[market_id] = [
                                (p.timestamp, float(p.price))
                                for p in prices
                            ]
                    except Exception as e:
                        logger.debug("price_history_fetch_failed", market_id=market_id, error=str(e))
            
            return price_history
        
        except Exception as e:
            logger.warning("price_history_retrieval_failed", error=str(e))
            return {}
    
