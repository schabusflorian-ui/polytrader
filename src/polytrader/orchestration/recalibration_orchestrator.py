"""
Recalibration Orchestrator - Automated Strategy Recalibration Pipeline.

Connects existing recalibration components into an automated pipeline that
continuously adapts strategy parameters and factor weights based on performance.

Inspired by Bill Benter's horse racing system: Continuous model recalibration
based on recent performance data.

Pipeline Components:
1. IC Monitor - Track factor IC performance, trigger retirement
2. Weight Optimizer - Adjust factor weights based on IC
3. Online Learning Engine - Gradient-based parameter updates
4. Feedback Controller - Strategy pause/resume

Schedule:
- Hourly: IC monitoring for active factors
- Daily: Weight optimization if IC drift detected
- Weekly: Factor retirement check
- Per-trade: Online learning parameter updates (via FeedbackController)
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Callable, Dict, List, Optional, TYPE_CHECKING

from polytrader.analytics.factors.ic_monitor import ICMonitor
from polytrader.analytics.factors.weight_optimizer import FactorWeightOptimizer
from polytrader.backtest.signal_decay_tracker import SignalDecayTracker, DecayMetrics
from polytrader.core.logging import get_logger
from polytrader.optimization.online_learning_engine import (
    OnlineLearningEngine,
    OnlineLearningConfig,
)
from polytrader.orchestration.feedback_controller import (
    FeedbackController,
    FeedbackConfig,
)

if TYPE_CHECKING:
    from polytrader.data.storage import Database
    from polytrader.orchestration.live_performance_monitor import LivePerformanceMonitor
    from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy, TradeOutcome
    from polytrader.optimization.online_learning_engine import ParameterUpdate

logger = get_logger(__name__)


# ============================================================================
# FACTOR REGISTRY - All trackable factors and their metadata
# ============================================================================

@dataclass
class FactorMetadata:
    """Metadata about a factor for recalibration."""
    name: str
    category: str  # "core", "whale", "flow", "microstructure", "sharp_money"
    default_weight: float
    ic_trackable: bool = True  # Whether IC can be calculated for this factor
    higher_is_better: bool = True  # For IC interpretation
    description: str = ""


# All factors available in the system
FACTOR_REGISTRY: Dict[str, FactorMetadata] = {
    # Core factors (original)
    "momentum_factor": FactorMetadata(
        name="momentum_factor",
        category="core",
        default_weight=0.20,
        description="7-day price change percentage",
    ),
    "liquidity_factor": FactorMetadata(
        name="liquidity_factor",
        category="core",
        default_weight=0.15,
        higher_is_better=False,  # Contrarian - low liquidity = opportunity
        description="Market depth (log scale)",
    ),
    "volume_factor": FactorMetadata(
        name="volume_factor",
        category="core",
        default_weight=0.15,
        description="24h trading volume (log scale)",
    ),
    "volatility_factor": FactorMetadata(
        name="volatility_factor",
        category="core",
        default_weight=0.10,
        description="7-day annualized volatility",
    ),
    "time_to_close_factor": FactorMetadata(
        name="time_to_close_factor",
        category="core",
        default_weight=0.05,
        description="Days until market resolution",
    ),
    
    # Whale/Smart Money factors
    "smart_money_factor": FactorMetadata(
        name="smart_money_factor",
        category="whale",
        default_weight=0.10,
        description="Presence of profitable/whale traders",
    ),
    "whale_activity_factor": FactorMetadata(
        name="whale_activity_factor",
        category="whale",
        default_weight=0.08,
        description="Large trader activity level",
    ),
    "sentiment_divergence_factor": FactorMetadata(
        name="sentiment_divergence_factor",
        category="whale",
        default_weight=0.05,
        description="Whale vs retail positioning divergence",
    ),
    "smart_money_momentum_factor": FactorMetadata(
        name="smart_money_momentum_factor",
        category="whale",
        default_weight=0.05,
        description="Recent whale accumulation/distribution",
    ),
    "tier_performance_factor": FactorMetadata(
        name="tier_performance_factor",
        category="whale",
        default_weight=0.03,
        description="Whale win rate in this category",
    ),
    "crowding_risk_factor": FactorMetadata(
        name="crowding_risk_factor",
        category="whale",
        default_weight=0.02,
        higher_is_better=False,  # Lower crowding = better
        description="Position concentration risk",
    ),
    
    # Flow factors
    "flow_imbalance_factor": FactorMetadata(
        name="flow_imbalance_factor",
        category="flow",
        default_weight=0.05,
        description="Buy vs sell pressure",
    ),
    "orderbook_pressure_factor": FactorMetadata(
        name="orderbook_pressure_factor",
        category="flow",
        default_weight=0.05,
        description="Bid vs ask depth imbalance",
    ),
    
    # Sharp Money factors (sports betting inspired)
    "steam_move_factor": FactorMetadata(
        name="steam_move_factor",
        category="sharp_money",
        default_weight=0.05,
        description="Rapid price movement (sharp action)",
    ),
    "reverse_line_factor": FactorMetadata(
        name="reverse_line_factor",
        category="sharp_money",
        default_weight=0.05,
        description="Price vs public flow divergence",
    ),
    
    # Microstructure factors
    "toxicity_score": FactorMetadata(
        name="toxicity_score",
        category="microstructure",
        default_weight=0.02,
        higher_is_better=False,  # Lower toxicity = better
        description="Flow toxicity/adverse selection",
    ),
    "liquidity_score": FactorMetadata(
        name="liquidity_score",
        category="microstructure",
        default_weight=0.02,
        description="Overall liquidity quality",
    ),
    "price_impact_asymmetry": FactorMetadata(
        name="price_impact_asymmetry",
        category="microstructure",
        default_weight=0.01,
        ic_trackable=False,  # Hard to correlate with outcomes
        description="Buy vs sell price impact ratio",
    ),
    
    # Quality factors
    "quality_factor": FactorMetadata(
        name="quality_factor",
        category="quality",
        default_weight=0.03,
        description="Market resolution quality",
    ),
    "manipulation_risk_factor": FactorMetadata(
        name="manipulation_risk_factor",
        category="quality",
        default_weight=0.02,
        higher_is_better=False,
        description="Suspicious pattern detection",
    ),
    "market_profitability_factor": FactorMetadata(
        name="market_profitability_factor",
        category="quality",
        default_weight=0.02,
        description="Historical edge in this market",
    ),
    
    # Cross-market factors
    "correlation_factor": FactorMetadata(
        name="correlation_factor",
        category="cross_market",
        default_weight=0.02,
        ic_trackable=False,
        description="Correlation to related markets",
    ),
    "category_momentum_factor": FactorMetadata(
        name="category_momentum_factor",
        category="cross_market",
        default_weight=0.02,
        description="Category trend strength",
    ),
}


def get_factors_by_category(category: str) -> List[str]:
    """Get factor names for a specific category."""
    return [
        name for name, meta in FACTOR_REGISTRY.items()
        if meta.category == category
    ]


def get_ic_trackable_factors() -> List[str]:
    """Get factors that can have IC calculated."""
    return [
        name for name, meta in FACTOR_REGISTRY.items()
        if meta.ic_trackable
    ]


def get_default_weights() -> Dict[str, float]:
    """Get default weights for all factors, normalized to sum to 1."""
    weights = {name: meta.default_weight for name, meta in FACTOR_REGISTRY.items()}
    total = sum(weights.values())
    return {name: w / total for name, w in weights.items()}


class RecalibrationEventType(Enum):
    """Types of recalibration events."""
    IC_CHECK = "ic_check"
    IC_DRIFT_DETECTED = "ic_drift_detected"
    WEIGHT_UPDATE = "weight_update"
    FACTOR_RETIREMENT = "factor_retirement"
    FACTOR_REINSTATEMENT = "factor_reinstatement"
    PARAM_UPDATE = "param_update"
    STRATEGY_PAUSED = "strategy_paused"
    STRATEGY_RESUMED = "strategy_resumed"
    RERANKING_TRIGGERED = "reranking_triggered"
    ERROR = "error"


@dataclass
class RecalibrationEvent:
    """Record of a recalibration event."""
    timestamp: datetime
    event_type: RecalibrationEventType
    details: Dict
    changes_made: List[str] = field(default_factory=list)
    success: bool = True
    error_message: Optional[str] = None

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "event_type": self.event_type.value,
            "details": self.details,
            "changes_made": self.changes_made,
            "success": self.success,
            "error_message": self.error_message,
        }


@dataclass
class RecalibrationConfig:
    """Configuration for the recalibration orchestrator."""
    
    # Schedule intervals
    ic_check_interval_hours: float = 1.0  # Hourly IC check
    weight_update_interval_hours: float = 24.0  # Daily weight optimization
    factor_retirement_interval_hours: float = 168.0  # Weekly retirement check
    
    # IC drift thresholds
    ic_drift_threshold: float = 0.15  # 15% drift triggers weight update
    ic_retirement_threshold: float = 0.05  # IC below 5% triggers retirement
    consecutive_low_ic_weeks: int = 3  # Weeks before retirement
    
    # Weight optimization
    max_weight_adjustment: float = 0.10  # Max 10% weight change per update
    save_weights_to_config: bool = True  # Persist optimized weights
    
    # Online learning
    enable_online_learning: bool = True
    online_learning_rate: float = 0.01
    online_learning_batch_size: int = 10
    
    # Feedback control
    enable_feedback_control: bool = True
    pause_sharpe_threshold: float = 0.3
    pause_drawdown_threshold: float = 0.30
    
    # Feature flags
    enabled: bool = True
    dry_run: bool = False  # If True, log changes but don't apply


@dataclass
class RecalibrationStatus:
    """Current status of the recalibration system."""
    timestamp: datetime
    is_running: bool
    
    # Last execution times
    last_ic_check: Optional[datetime]
    last_weight_update: Optional[datetime]
    last_retirement_check: Optional[datetime]
    
    # Current state
    retired_factors: List[str]
    at_risk_factors: List[str]
    paused_strategies: List[str]
    
    # Metrics
    total_ic_checks: int
    total_weight_updates: int
    total_retirements: int
    total_param_updates: int
    
    # Recent events
    recent_events: List[RecalibrationEvent] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "is_running": self.is_running,
            "last_ic_check": self.last_ic_check.isoformat() if self.last_ic_check else None,
            "last_weight_update": self.last_weight_update.isoformat() if self.last_weight_update else None,
            "last_retirement_check": self.last_retirement_check.isoformat() if self.last_retirement_check else None,
            "retired_factors": self.retired_factors,
            "at_risk_factors": self.at_risk_factors,
            "paused_strategies": self.paused_strategies,
            "total_ic_checks": self.total_ic_checks,
            "total_weight_updates": self.total_weight_updates,
            "total_retirements": self.total_retirements,
            "total_param_updates": self.total_param_updates,
            "recent_events": [e.to_dict() for e in self.recent_events[-10:]],
        }


class RecalibrationOrchestrator:
    """
    Orchestrates continuous strategy recalibration.
    
    Connects IC monitoring, weight optimization, online learning, and feedback
    control into an automated pipeline.
    
    Bill Benter's Key Insight:
    "The model that works today may not work tomorrow. Continuous recalibration
    based on recent data is essential."
    
    Pipeline Flow:
    1. Hourly: Check IC for all factors, detect drift
    2. If drift > threshold: Trigger weight optimization
    3. Daily: Run full IC analysis and weight optimization (global + per-category)
    4. Weekly: Check for factor retirement
    5. Per-trade: Online learning updates (via callback)
    6. Continuous: Feedback control monitors performance
    
    Category-Specific Recalibration:
    - Tracks IC and optimizes weights separately for each category (crypto, politics, sports)
    - Different categories have different factor importance (sports: momentum higher, crypto: volatility matters)
    - Live weight injection to active strategies
    
    Example:
        ```python
        orchestrator = RecalibrationOrchestrator(
            database=database,
            config=RecalibrationConfig(
                ic_drift_threshold=0.15,
                enable_online_learning=True,
            ),
        )
        
        # Start the pipeline
        await orchestrator.start()
        
        # Or run individual tasks
        await orchestrator.run_hourly_ic_check()
        await orchestrator.run_daily_recalibration()
        await orchestrator.run_weekly_retirement_check()
        
        # Get category-specific weights
        weights = orchestrator.get_weights_for_category("crypto")
        ```
    """
    
    # Supported categories for category-specific optimization
    SUPPORTED_CATEGORIES = ["crypto", "politics", "sports", "entertainment", "business"]
    
    def __init__(
        self,
        database: "Database",
        config: Optional[RecalibrationConfig] = None,
        performance_monitor: Optional["LivePerformanceMonitor"] = None,
        event_callback: Optional[Callable[[RecalibrationEvent], None]] = None,
    ):
        """
        Initialize the recalibration orchestrator.
        
        Args:
            database: Database connection
            config: RecalibrationConfig (uses defaults if None)
            performance_monitor: LivePerformanceMonitor for metrics
            event_callback: Optional callback for events
        """
        self.database = database
        self.config = config or RecalibrationConfig()
        self.event_callback = event_callback
        
        # Initialize components (will be created when session is available)
        self.ic_monitor: Optional[ICMonitor] = None
        self.weight_optimizer: Optional[FactorWeightOptimizer] = None
        self.online_learning: Optional[OnlineLearningEngine] = None
        self.feedback_controller: Optional[FeedbackController] = None
        self.performance_monitor = performance_monitor

        # Signal decay tracker for decay-adjusted IC (Project 1.1)
        self.decay_tracker = SignalDecayTracker(
            min_samples_for_ic=30,
            lookback_windows=[7, 14, 30, 60, 90],
        )

        # Cache decay metrics per factor (updated during IC checks)
        self.factor_decay_metrics: Dict[str, DecayMetrics] = {}
        
        # Current factor weights - GLOBAL (all factors from registry)
        self.current_weights: Dict[str, float] = get_default_weights()
        
        # Category-specific weight adjustments (multipliers on top of global)
        # These are RELATIVE adjustments, not absolute weights
        # 1.0 = use global weight, 1.5 = 50% more weight, 0.5 = 50% less
        self.category_weight_adjustments: Dict[str, Dict[str, float]] = {
            "crypto": {
                "momentum_factor": 0.8,  # Crypto: less momentum (noise)
                "volume_factor": 1.5,    # Volume matters more
                "volatility_factor": 1.3,
                "smart_money_factor": 1.2,
            },
            "politics": {
                "momentum_factor": 1.2,  # Politics: momentum matters
                "liquidity_factor": 1.3,
                "smart_money_factor": 1.4,  # Insiders matter
                "tier_performance_factor": 1.5,
            },
            "sports": {
                "momentum_factor": 1.5,  # Sports: momentum highest
                "steam_move_factor": 1.8,  # Sharp money concept from sports betting
                "reverse_line_factor": 1.8,
                "flow_imbalance_factor": 1.3,
            },
            "entertainment": {},  # Use global weights
            "business": {
                "liquidity_factor": 1.2,
                "smart_money_factor": 1.3,
            },
        }
        
        # Resolved category weights (computed from global + adjustments)
        self.category_weights: Dict[str, Dict[str, float]] = {}
        self._compute_category_weights()
        
        # Category-specific IC history (for per-category optimization)
        self.category_ic_history: Dict[str, Dict[str, List[float]]] = {
            cat: {} for cat in self.SUPPORTED_CATEGORIES
        }
        
        # Global IC history for all factors
        self.global_ic_history: Dict[str, List[float]] = {}
        
        # Subscribers for live weight updates (strategies that want to receive updates)
        self._weight_subscribers: List[Callable[[str, Dict[str, float]], None]] = []
        
        # State tracking
        self.is_running = False
        self.last_ic_check: Optional[datetime] = None
        self.last_weight_update: Optional[datetime] = None
        self.last_retirement_check: Optional[datetime] = None
        
        # Metrics
        self.total_ic_checks = 0
        self.total_weight_updates = 0
        self.total_retirements = 0
        self.total_param_updates = 0
        
        # Event history
        self.event_history: List[RecalibrationEvent] = []
        
        logger.info(
            "recalibration_orchestrator_initialized",
            ic_check_interval=f"{self.config.ic_check_interval_hours}h",
            weight_update_interval=f"{self.config.weight_update_interval_hours}h",
            retirement_interval=f"{self.config.factor_retirement_interval_hours}h",
            dry_run=self.config.dry_run,
            categories=self.SUPPORTED_CATEGORIES,
        )
    
    def _compute_category_weights(self) -> None:
        """
        Compute category-specific weights from global weights + adjustments.
        
        This applies the category adjustment multipliers to the global weights
        and renormalizes.
        """
        for category in self.SUPPORTED_CATEGORIES:
            adjustments = self.category_weight_adjustments.get(category, {})
            
            # Start with global weights
            cat_weights = self.current_weights.copy()
            
            # Apply adjustments
            for factor, multiplier in adjustments.items():
                if factor in cat_weights:
                    cat_weights[factor] *= multiplier
            
            # Renormalize to sum to 1
            total = sum(cat_weights.values())
            if total > 0:
                cat_weights = {f: w / total for f, w in cat_weights.items()}
            
            self.category_weights[category] = cat_weights
        
        logger.debug("category_weights_computed", categories=list(self.category_weights.keys()))
    
    async def initialize_components(self, session) -> None:
        """
        Initialize all recalibration components.
        
        Args:
            session: Database session
        """
        # Initialize IC Monitor
        self.ic_monitor = ICMonitor(
            session=session,
            alert_threshold=self.config.ic_drift_threshold,
            enable_auto_retirement=True,
            retirement_ic_threshold=self.config.ic_retirement_threshold,
            retirement_weeks=self.config.consecutive_low_ic_weeks,
        )
        
        # Initialize Weight Optimizer
        self.weight_optimizer = FactorWeightOptimizer(
            max_adjustment=self.config.max_weight_adjustment,
        )
        
        # Initialize Online Learning Engine
        if self.config.enable_online_learning:
            self.online_learning = OnlineLearningEngine(
                config=OnlineLearningConfig(
                    learning_rate=self.config.online_learning_rate,
                    batch_size=self.config.online_learning_batch_size,
                    update_frequency="batch",
                    enabled=True,
                ),
                database=self.database,
            )
        
        # Initialize Feedback Controller
        if self.config.enable_feedback_control and self.performance_monitor:
            self.feedback_controller = FeedbackController(
                monitor=self.performance_monitor,
                config=FeedbackConfig(
                    pause_sharpe_threshold=self.config.pause_sharpe_threshold,
                    pause_drawdown_threshold=self.config.pause_drawdown_threshold,
                ),
            )
        
        logger.info("recalibration_components_initialized")
    
    async def start(self) -> None:
        """Start the recalibration orchestrator."""
        if not self.config.enabled:
            logger.info("recalibration_orchestrator_disabled")
            return
        
        if self.is_running:
            logger.warning("recalibration_orchestrator_already_running")
            return
        
        self.is_running = True
        logger.info("recalibration_orchestrator_started")
        
        # Start feedback controller if available
        if self.feedback_controller and self.config.enable_feedback_control:
            asyncio.create_task(self.feedback_controller.start())
    
    async def stop(self) -> None:
        """Stop the recalibration orchestrator."""
        self.is_running = False
        
        # Stop feedback controller
        if self.feedback_controller:
            await self.feedback_controller.stop()
        
        logger.info("recalibration_orchestrator_stopped")
    
    # =========================================================================
    # HOURLY: IC Monitoring
    # =========================================================================
    
    async def run_hourly_ic_check(self) -> RecalibrationEvent:
        """
        Run hourly IC check.
        
        1. Calculate IC for all active factors
        2. Detect IC drift (recent vs baseline)
        3. If drift > threshold, trigger weight optimization
        4. Log alerts for degrading factors
        
        Returns:
            RecalibrationEvent with results
        """
        logger.info("hourly_ic_check_started")
        
        changes_made = []
        details = {}
        
        try:
            async with self.database.async_session() as session:
                if self.ic_monitor is None:
                    await self.initialize_components(session)
                
                # Check IC drift
                drift = await self.ic_monitor.check_ic_drift(lookback_days=30)
                details["ic_drift"] = drift
                
                # Get alert status
                alerts = self.ic_monitor.get_alert_status(drift)
                details["alerts"] = alerts
                
                # Check if weight update is needed
                should_update, reason = self.weight_optimizer.should_update_weights(
                    drift, self.config.ic_drift_threshold
                )
                details["should_update_weights"] = should_update
                details["update_reason"] = reason
                
                if should_update:
                    # Calculate recent ICs for optimization
                    recent_ics = await self.ic_monitor._calculate_recent_ics(lookback_days=30)
                    
                    if recent_ics:
                        # Optimize weights
                        new_weights = self.weight_optimizer.optimize_weights(
                            recent_ics=recent_ics,
                            current_weights=self.current_weights,
                        )
                        
                        if not self.config.dry_run:
                            old_weights = self.current_weights.copy()
                            self.current_weights = new_weights
                            
                            # Save to config if enabled
                            if self.config.save_weights_to_config:
                                self.weight_optimizer.save_weights_to_config(new_weights)
                            
                            changes_made.append(f"Updated weights: {old_weights} -> {new_weights}")
                            self.total_weight_updates += 1
                        else:
                            changes_made.append(f"[DRY RUN] Would update weights to: {new_weights}")
                        
                        details["new_weights"] = new_weights
                
                # Log degraded factors
                for factor, status in alerts.items():
                    if status == "DEGRADED":
                        logger.warning(
                            "factor_degraded",
                            factor=factor,
                            drift_pct=f"{drift.get(factor, 0)*100:.1f}%"
                        )
            
            self.last_ic_check = datetime.now(timezone.utc)
            self.total_ic_checks += 1
            
            event = RecalibrationEvent(
                timestamp=datetime.now(timezone.utc),
                event_type=RecalibrationEventType.IC_CHECK,
                details=details,
                changes_made=changes_made,
                success=True,
            )
            
        except Exception as e:
            logger.error("hourly_ic_check_failed", error=str(e), exc_info=True)
            event = RecalibrationEvent(
                timestamp=datetime.now(timezone.utc),
                event_type=RecalibrationEventType.ERROR,
                details={"error": str(e)},
                success=False,
                error_message=str(e),
            )
        
        self._record_event(event)
        return event
    
    # =========================================================================
    # DAILY: Full Recalibration
    # =========================================================================
    
    async def run_daily_recalibration(self) -> RecalibrationEvent:
        """
        Run daily comprehensive recalibration.
        
        1. Run full IC analysis
        2. Optimize factor weights
        3. Check for at-risk factors
        4. Update strategy parameters via online learning insights
        
        Returns:
            RecalibrationEvent with results
        """
        logger.info("daily_recalibration_started")
        
        changes_made = []
        details = {}
        
        try:
            async with self.database.async_session() as session:
                if self.ic_monitor is None:
                    await self.initialize_components(session)
                
                # 1. Full IC analysis (longer lookback)
                drift_30d = await self.ic_monitor.check_ic_drift(lookback_days=30)
                drift_90d = await self.ic_monitor.check_ic_drift(lookback_days=90)
                
                details["ic_drift_30d"] = drift_30d
                details["ic_drift_90d"] = drift_90d
                
                # 2. Calculate recent ICs
                recent_ics = await self.ic_monitor._calculate_recent_ics(lookback_days=30)
                details["recent_ics"] = recent_ics

                # 2.5. Update IC history for decay tracking
                for factor, ic in recent_ics.items():
                    if factor not in self.global_ic_history:
                        self.global_ic_history[factor] = []
                    self.global_ic_history[factor].append(ic)
                    # Keep last 52 weeks (1 year)
                    self.global_ic_history[factor] = self.global_ic_history[factor][-52:]

                # 3. Update decay metrics and apply decay adjustment (Project 1.1)
                await self.update_factor_decay_metrics(session, lookback_days=90)
                decay_adjusted_ics = self.compute_decay_adjusted_ics(recent_ics)
                details["decay_adjusted_ics"] = decay_adjusted_ics
                details["decay_metrics"] = {
                    f: {"half_life_days": m.half_life_days, "status": m.decay_status}
                    for f, m in self.factor_decay_metrics.items()
                }

                if decay_adjusted_ics:
                    # 4. Optimize weights using DECAY-ADJUSTED ICs
                    new_weights = self.weight_optimizer.optimize_weights(
                        recent_ics=decay_adjusted_ics,  # Use decay-adjusted, not raw
                        current_weights=self.current_weights,
                    )
                    
                    if not self.config.dry_run:
                        old_weights = self.current_weights.copy()
                        self.current_weights = new_weights
                        
                        if self.config.save_weights_to_config:
                            self.weight_optimizer.save_weights_to_config(new_weights)
                        
                        changes_made.append(f"Updated weights: {old_weights} -> {new_weights}")
                        self.total_weight_updates += 1
                    
                    details["optimized_weights"] = new_weights

                # 5. Get retirement report
                retirement_report = self.ic_monitor.get_retirement_report()
                details["retirement_report"] = retirement_report
                
                # Log at-risk factors
                for factor_data in retirement_report.get("at_risk_factors", []):
                    logger.warning(
                        "factor_at_risk_of_retirement",
                        factor=factor_data["factor"],
                        weeks_to_retirement=factor_data.get("weeks_to_retirement", "unknown"),
                    )
            
            self.last_weight_update = datetime.now(timezone.utc)
            
            event = RecalibrationEvent(
                timestamp=datetime.now(timezone.utc),
                event_type=RecalibrationEventType.WEIGHT_UPDATE,
                details=details,
                changes_made=changes_made,
                success=True,
            )
            
        except Exception as e:
            logger.error("daily_recalibration_failed", error=str(e), exc_info=True)
            event = RecalibrationEvent(
                timestamp=datetime.now(timezone.utc),
                event_type=RecalibrationEventType.ERROR,
                details={"error": str(e)},
                success=False,
                error_message=str(e),
            )
        
        self._record_event(event)
        return event

    # =========================================================================
    # DECAY-ADJUSTED IC CALCULATION (Project 1.1)
    # =========================================================================

    def compute_decay_adjusted_ics(
        self,
        raw_ics: Dict[str, float],
        decay_half_life_threshold_days: float = 90.0,
    ) -> Dict[str, float]:
        """
        Adjust IC values based on signal decay metrics.

        Factors with faster decay (shorter half-life) get penalized.
        This prevents over-weighting factors that are losing predictive power.

        Formula: adjusted_ic = raw_ic * decay_penalty

        Where decay_penalty is:
        - 1.0 if half_life >= threshold (healthy signal)
        - half_life / threshold if half_life < threshold (decaying signal)
        - 0.1 if signal is "dead" or "critical"

        Args:
            raw_ics: Dictionary of raw factor ICs
            decay_half_life_threshold_days: Half-life threshold for full weight

        Returns:
            Dictionary of decay-adjusted ICs
        """
        adjusted_ics = {}

        for factor, raw_ic in raw_ics.items():
            decay_metrics = self.factor_decay_metrics.get(factor)

            if decay_metrics is None:
                # No decay data yet - use raw IC
                adjusted_ics[factor] = raw_ic
                continue

            # Apply penalty based on decay status
            if decay_metrics.decay_status in ("dead", "critical"):
                # Severely penalize dying signals
                decay_penalty = 0.1
                logger.warning(
                    "factor_decay_penalized",
                    factor=factor,
                    decay_status=decay_metrics.decay_status,
                    penalty=decay_penalty,
                )
            elif decay_metrics.half_life_days < decay_half_life_threshold_days:
                # Proportional penalty for decaying signals
                decay_penalty = min(
                    1.0,
                    decay_metrics.half_life_days / decay_half_life_threshold_days
                )
                logger.info(
                    "factor_decay_adjustment",
                    factor=factor,
                    half_life_days=f"{decay_metrics.half_life_days:.1f}",
                    decay_penalty=f"{decay_penalty:.2f}",
                )
            else:
                # Healthy signal - no penalty
                decay_penalty = 1.0

            adjusted_ics[factor] = raw_ic * decay_penalty

        logger.info(
            "decay_adjusted_ics_computed",
            raw_ics=raw_ics,
            adjusted_ics=adjusted_ics,
            factors_penalized=sum(
                1 for f in raw_ics
                if adjusted_ics.get(f, raw_ics[f]) < raw_ics[f]
            ),
        )

        return adjusted_ics

    async def update_factor_decay_metrics(
        self,
        session,
        lookback_days: int = 90,
    ) -> Dict[str, DecayMetrics]:
        """
        Update decay metrics for all tracked factors.

        Queries historical IC values and fits decay curves.

        Args:
            session: Database session
            lookback_days: Historical lookback period

        Returns:
            Dictionary of factor -> DecayMetrics
        """
        from polytrader.backtest.signal_decay_tracker import ICTimeSeries

        logger.info("updating_factor_decay_metrics", lookback_days=lookback_days)

        for factor in get_ic_trackable_factors():
            # Get IC history for this factor from our stored history
            ic_history = self.global_ic_history.get(factor, [])

            if len(ic_history) < 5:
                # Not enough history to calculate decay
                logger.debug(
                    "insufficient_decay_history",
                    factor=factor,
                    history_length=len(ic_history),
                )
                continue

            # Create time series (assume weekly observations)
            now = datetime.now(timezone.utc)
            timestamps = [
                now - timedelta(weeks=len(ic_history) - i - 1)
                for i in range(len(ic_history))
            ]

            ic_timeseries = ICTimeSeries(
                timestamps=timestamps,
                ic_values=ic_history,
                sample_sizes=[30] * len(ic_history),  # Assumed
                p_values=[0.05] * len(ic_history),  # Placeholder
            )

            # Calculate decay metrics
            decay_metrics = self.decay_tracker.calculate_decay_half_life(ic_timeseries)
            self.factor_decay_metrics[factor] = decay_metrics

            logger.info(
                "factor_decay_metrics_updated",
                factor=factor,
                half_life_days=f"{decay_metrics.half_life_days:.1f}",
                decay_status=decay_metrics.decay_status,
                ic_decay_pct=f"{decay_metrics.ic_decay_pct:.1f}%",
            )

        return self.factor_decay_metrics

    # =========================================================================
    # WEEKLY: Factor Retirement
    # =========================================================================

    async def run_weekly_retirement_check(self) -> RecalibrationEvent:
        """
        Run weekly factor retirement check.
        
        1. Check IC for each factor
        2. Retire factors with consecutive low IC
        3. Consider reinstating previously retired factors
        
        Returns:
            RecalibrationEvent with results
        """
        logger.info("weekly_retirement_check_started")
        
        changes_made = []
        details = {}
        
        try:
            async with self.database.async_session() as session:
                if self.ic_monitor is None:
                    await self.initialize_components(session)
                
                # Get recent ICs
                recent_ics = await self.ic_monitor._calculate_recent_ics(lookback_days=30)
                details["recent_ics"] = recent_ics
                
                retired_this_check = []
                
                # Check each factor for retirement
                for factor, ic in recent_ics.items():
                    current_weight = self.current_weights.get(factor, 0.0)
                    
                    retirement_status = await self.ic_monitor.check_auto_retirement(
                        factor_name=factor,
                        current_ic=ic,
                        current_weight=current_weight,
                    )
                    
                    if retirement_status and retirement_status.retired:
                        if not self.config.dry_run:
                            # Set weight to 0 for retired factor
                            if factor in self.current_weights:
                                old_weight = self.current_weights[factor]
                                self.current_weights[factor] = 0.0
                                changes_made.append(f"Retired {factor}: weight {old_weight} -> 0")
                                self.total_retirements += 1
                        else:
                            changes_made.append(f"[DRY RUN] Would retire {factor}")
                        
                        retired_this_check.append(factor)
                
                details["retired_this_check"] = retired_this_check
                
                # Get full retirement report
                retirement_report = self.ic_monitor.get_retirement_report()
                details["total_retired_factors"] = retirement_report.get("retired_factors", [])
                details["at_risk_factors"] = retirement_report.get("at_risk_factors", [])
                
                # Renormalize weights if factors were retired
                if retired_this_check and not self.config.dry_run:
                    active_weights = {f: w for f, w in self.current_weights.items() if w > 0}
                    total = sum(active_weights.values())
                    if total > 0:
                        self.current_weights = {f: w / total for f, w in active_weights.items()}
                        if self.config.save_weights_to_config:
                            self.weight_optimizer.save_weights_to_config(self.current_weights)
                        changes_made.append(f"Renormalized weights after retirement: {self.current_weights}")
            
            self.last_retirement_check = datetime.now(timezone.utc)
            
            event = RecalibrationEvent(
                timestamp=datetime.now(timezone.utc),
                event_type=RecalibrationEventType.FACTOR_RETIREMENT,
                details=details,
                changes_made=changes_made,
                success=True,
            )
            
        except Exception as e:
            logger.error("weekly_retirement_check_failed", error=str(e), exc_info=True)
            event = RecalibrationEvent(
                timestamp=datetime.now(timezone.utc),
                event_type=RecalibrationEventType.ERROR,
                details={"error": str(e)},
                success=False,
                error_message=str(e),
            )
        
        self._record_event(event)
        return event
    
    # =========================================================================
    # ON-DEMAND: Manual Triggers
    # =========================================================================
    
    async def trigger_immediate_recalibration(self) -> RecalibrationEvent:
        """
        Trigger immediate full recalibration.
        
        Use when:
        - Significant market regime change detected
        - Major performance degradation
        - Manual intervention needed
        
        Returns:
            RecalibrationEvent with results
        """
        logger.info("immediate_recalibration_triggered")
        
        # Run full daily recalibration
        event = await self.run_daily_recalibration()
        
        return event
    
    async def reinstate_factor(self, factor_name: str) -> RecalibrationEvent:
        """
        Manually reinstate a retired factor.
        
        Args:
            factor_name: Factor to reinstate
            
        Returns:
            RecalibrationEvent with results
        """
        logger.info("factor_reinstatement_triggered", factor=factor_name)
        
        changes_made = []
        details = {"factor": factor_name}
        
        try:
            async with self.database.async_session() as session:
                if self.ic_monitor is None:
                    await self.initialize_components(session)
                
                success = self.ic_monitor.reinstate_factor(factor_name)
                details["reinstatement_success"] = success
                
                if success and not self.config.dry_run:
                    # Restore original weight or use default
                    status = self.ic_monitor.retirement_status.get(factor_name)
                    restored_weight = status.original_weight if status else 0.1
                    
                    self.current_weights[factor_name] = restored_weight
                    
                    # Renormalize
                    total = sum(self.current_weights.values())
                    if total > 0:
                        self.current_weights = {f: w / total for f, w in self.current_weights.items()}
                    
                    changes_made.append(f"Reinstated {factor_name} with weight {restored_weight}")
                    
                    if self.config.save_weights_to_config:
                        self.weight_optimizer.save_weights_to_config(self.current_weights)
            
            event = RecalibrationEvent(
                timestamp=datetime.now(timezone.utc),
                event_type=RecalibrationEventType.FACTOR_REINSTATEMENT,
                details=details,
                changes_made=changes_made,
                success=True,
            )
            
        except Exception as e:
            logger.error("factor_reinstatement_failed", factor=factor_name, error=str(e))
            event = RecalibrationEvent(
                timestamp=datetime.now(timezone.utc),
                event_type=RecalibrationEventType.ERROR,
                details={"factor": factor_name, "error": str(e)},
                success=False,
                error_message=str(e),
            )
        
        self._record_event(event)
        return event
    
    # =========================================================================
    # SCHEDULE HELPERS
    # =========================================================================
    
    def should_run_ic_check(self) -> bool:
        """Check if IC check should run."""
        if self.last_ic_check is None:
            return True
        elapsed = (datetime.now(timezone.utc) - self.last_ic_check).total_seconds() / 3600
        return elapsed >= self.config.ic_check_interval_hours
    
    def should_run_weight_update(self) -> bool:
        """Check if weight update should run."""
        if self.last_weight_update is None:
            return True
        elapsed = (datetime.now(timezone.utc) - self.last_weight_update).total_seconds() / 3600
        return elapsed >= self.config.weight_update_interval_hours
    
    def should_run_retirement_check(self) -> bool:
        """Check if retirement check should run."""
        if self.last_retirement_check is None:
            return True
        elapsed = (datetime.now(timezone.utc) - self.last_retirement_check).total_seconds() / 3600
        return elapsed >= self.config.factor_retirement_interval_hours
    
    # =========================================================================
    # STATUS AND REPORTING
    # =========================================================================
    
    def get_status(self) -> RecalibrationStatus:
        """Get current recalibration status."""
        retired_factors = []
        at_risk_factors = []
        paused_strategies = []
        
        if self.ic_monitor:
            retired_factors = self.ic_monitor.get_retired_factors()
            report = self.ic_monitor.get_retirement_report()
            at_risk_factors = [f["factor"] for f in report.get("at_risk_factors", [])]
        
        if self.feedback_controller:
            paused_strategies = list(self.feedback_controller.get_paused_strategies())
        
        return RecalibrationStatus(
            timestamp=datetime.now(timezone.utc),
            is_running=self.is_running,
            last_ic_check=self.last_ic_check,
            last_weight_update=self.last_weight_update,
            last_retirement_check=self.last_retirement_check,
            retired_factors=retired_factors,
            at_risk_factors=at_risk_factors,
            paused_strategies=paused_strategies,
            total_ic_checks=self.total_ic_checks,
            total_weight_updates=self.total_weight_updates,
            total_retirements=self.total_retirements,
            total_param_updates=self.total_param_updates,
            recent_events=self.event_history[-10:],
        )
    
    def get_current_weights(self) -> Dict[str, float]:
        """Get current global factor weights."""
        return self.current_weights.copy()
    
    def get_weights_for_category(self, category: str) -> Dict[str, float]:
        """
        Get factor weights for a specific category.
        
        Args:
            category: Market category (crypto, politics, sports, etc.)
            
        Returns:
            Category-specific weights, or global weights if category unknown
        """
        category_lower = category.lower() if category else "default"
        
        if category_lower in self.category_weights:
            return self.category_weights[category_lower].copy()
        
        # Fallback to global weights
        return self.current_weights.copy()
    
    def get_all_category_weights(self) -> Dict[str, Dict[str, float]]:
        """Get weights for all categories."""
        return {
            "global": self.current_weights.copy(),
            **{cat: weights.copy() for cat, weights in self.category_weights.items()}
        }
    
    # =========================================================================
    # WEIGHT SUBSCRIPTION (Live Updates)
    # =========================================================================
    
    def subscribe_to_weight_updates(
        self,
        callback: Callable[[str, Dict[str, float]], None]
    ) -> None:
        """
        Subscribe to receive weight updates.
        
        Strategies can subscribe to receive live weight updates when
        recalibration changes weights.
        
        Args:
            callback: Function(category: str, weights: Dict) to call on update.
                      category="global" for global weights.
        """
        self._weight_subscribers.append(callback)
        logger.info("weight_subscriber_added", total_subscribers=len(self._weight_subscribers))
    
    def unsubscribe_from_weight_updates(
        self,
        callback: Callable[[str, Dict[str, float]], None]
    ) -> None:
        """Unsubscribe from weight updates."""
        if callback in self._weight_subscribers:
            self._weight_subscribers.remove(callback)
            logger.info("weight_subscriber_removed", total_subscribers=len(self._weight_subscribers))
    
    def _notify_weight_subscribers(self, category: str, weights: Dict[str, float]) -> None:
        """Notify all subscribers of weight update."""
        for callback in self._weight_subscribers:
            try:
                callback(category, weights)
            except Exception as e:
                logger.warning("weight_subscriber_callback_failed", error=str(e))
        
        logger.info(
            "weight_subscribers_notified",
            category=category,
            subscribers=len(self._weight_subscribers),
            weights=weights,
        )
    
    # =========================================================================
    # CATEGORY-SPECIFIC IC CALCULATION
    # =========================================================================
    
    async def run_category_ic_check(self, category: str) -> RecalibrationEvent:
        """
        Run IC check for a specific category.
        
        Args:
            category: Market category (crypto, politics, sports)
            
        Returns:
            RecalibrationEvent with results
        """
        logger.info("category_ic_check_started", category=category)
        
        changes_made = []
        details = {"category": category}
        
        try:
            async with self.database.async_session() as session:
                if self.ic_monitor is None:
                    await self.initialize_components(session)
                
                # Calculate IC for this category's resolved markets
                category_ics = await self._calculate_category_ics(session, category, lookback_days=30)
                details["category_ics"] = category_ics
                
                if not category_ics:
                    logger.info("no_ic_data_for_category", category=category)
                    return RecalibrationEvent(
                        timestamp=datetime.now(timezone.utc),
                        event_type=RecalibrationEventType.IC_CHECK,
                        details=details,
                        success=True,
                    )
                
                # Store IC history for this category
                for factor, ic in category_ics.items():
                    if factor not in self.category_ic_history[category]:
                        self.category_ic_history[category][factor] = []
                    self.category_ic_history[category][factor].append(ic)
                    # Keep last 12 weeks
                    self.category_ic_history[category][factor] = \
                        self.category_ic_history[category][factor][-12:]
                
                # Check for drift in this category
                category_drift = await self._calculate_category_drift(category, category_ics)
                details["category_drift"] = category_drift
                
                # Optimize weights if drift detected
                should_update = any(
                    abs(d) > self.config.ic_drift_threshold
                    for d in category_drift.values()
                )
                
                if should_update:
                    new_weights = self.weight_optimizer.optimize_weights(
                        recent_ics=category_ics,
                        current_weights=self.category_weights.get(category, self.current_weights),
                    )
                    
                    if not self.config.dry_run:
                        old_weights = self.category_weights.get(category, {}).copy()
                        self.category_weights[category] = new_weights
                        
                        # Save to config
                        if self.config.save_weights_to_config:
                            self.weight_optimizer.save_weights_to_config(
                                new_weights, category=category
                            )
                        
                        # Notify subscribers
                        self._notify_weight_subscribers(category, new_weights)
                        
                        changes_made.append(f"Updated {category} weights: {old_weights} -> {new_weights}")
                        self.total_weight_updates += 1
                    else:
                        changes_made.append(f"[DRY RUN] Would update {category} weights to: {new_weights}")
                    
                    details["new_weights"] = new_weights
            
            event = RecalibrationEvent(
                timestamp=datetime.now(timezone.utc),
                event_type=RecalibrationEventType.IC_CHECK,
                details=details,
                changes_made=changes_made,
                success=True,
            )
            
        except Exception as e:
            logger.error("category_ic_check_failed", category=category, error=str(e), exc_info=True)
            event = RecalibrationEvent(
                timestamp=datetime.now(timezone.utc),
                event_type=RecalibrationEventType.ERROR,
                details={"category": category, "error": str(e)},
                success=False,
                error_message=str(e),
            )
        
        self._record_event(event)
        return event
    
    async def _calculate_category_ics(
        self,
        session,
        category: str,
        lookback_days: int = 30
    ) -> Dict[str, float]:
        """
        Calculate factor ICs for a specific category.
        
        Args:
            session: Database session
            category: Market category
            lookback_days: Lookback period
            
        Returns:
            Dictionary of factor ICs for this category
        """
        from sqlalchemy import select, text
        from polytrader.data.storage.models import MarketModel
        
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        # Get resolved markets in this category
        query = text("""
            SELECT 
                m.id,
                m.category,
                mfs.momentum_factor,
                mfs.liquidity_factor,
                mfs.volume_factor,
                CASE WHEN o.id = m.resolved_outcome_id THEN 1.0 ELSE 0.0 END as outcome
            FROM markets m
            JOIN market_factor_scores mfs ON m.id = mfs.market_id
            JOIN outcomes o ON m.id = o.market_id AND o.name ILIKE '%yes%'
            WHERE m.resolved_outcome_id IS NOT NULL
              AND m.resolution_date >= :cutoff_date
              AND LOWER(m.category) = LOWER(:category)
              AND mfs.momentum_factor IS NOT NULL
        """)
        
        try:
            result = await session.execute(query, {
                "cutoff_date": cutoff_date,
                "category": category
            })
            rows = result.fetchall()
            
            if len(rows) < 10:
                logger.info("insufficient_category_data", category=category, count=len(rows))
                return {}
            
            # Calculate IC for each factor
            momentum_values = [r.momentum_factor for r in rows]
            liquidity_values = [r.liquidity_factor for r in rows]
            volume_values = [r.volume_factor for r in rows]
            outcomes = [r.outcome for r in rows]
            
            ics = {}
            if self.ic_monitor:
                ics["momentum_factor"] = self.ic_monitor._calculate_spearman(momentum_values, outcomes)
                ics["liquidity_factor"] = self.ic_monitor._calculate_spearman(liquidity_values, outcomes)
                ics["volume_factor"] = self.ic_monitor._calculate_spearman(volume_values, outcomes)
            
            logger.info(
                "category_ics_calculated",
                category=category,
                sample_size=len(rows),
                ics=ics,
            )
            
            return ics
            
        except Exception as e:
            logger.warning("category_ic_calculation_failed", category=category, error=str(e))
            return {}
    
    async def _calculate_category_drift(
        self,
        category: str,
        current_ics: Dict[str, float]
    ) -> Dict[str, float]:
        """
        Calculate IC drift for a category vs historical average.
        
        Args:
            category: Market category
            current_ics: Current IC values
            
        Returns:
            Dictionary of drift percentages
        """
        drift = {}
        
        for factor, current_ic in current_ics.items():
            history = self.category_ic_history.get(category, {}).get(factor, [])
            
            if len(history) >= 3:
                # Compare to historical average
                historical_avg = sum(history) / len(history)
                if historical_avg != 0:
                    drift[factor] = (current_ic - historical_avg) / abs(historical_avg)
                else:
                    drift[factor] = 0.0
            else:
                # Not enough history, use global baseline
                baseline = self.ic_monitor.baseline_ics.get(factor, 0) if self.ic_monitor else 0
                if baseline != 0:
                    drift[factor] = (current_ic - baseline) / abs(baseline)
                else:
                    drift[factor] = 0.0
        
        return drift
    
    async def run_all_category_recalibration(self) -> Dict[str, RecalibrationEvent]:
        """
        Run recalibration for all supported categories.
        
        Returns:
            Dictionary of category -> RecalibrationEvent
        """
        logger.info("all_category_recalibration_started")
        
        results = {}
        
        for category in self.SUPPORTED_CATEGORIES:
            event = await self.run_category_ic_check(category)
            results[category] = event
        
        # Also run global
        global_event = await self.run_daily_recalibration()
        results["global"] = global_event
        
        logger.info(
            "all_category_recalibration_completed",
            categories=len(results),
            updates=[cat for cat, e in results.items() if e.changes_made],
        )
        
        return results
    
    def get_event_history(self, limit: int = 50) -> List[RecalibrationEvent]:
        """Get event history."""
        return self.event_history[-limit:]
    
    def _record_event(self, event: RecalibrationEvent) -> None:
        """Record an event and trigger callback."""
        self.event_history.append(event)
        
        # Keep history reasonable
        if len(self.event_history) > 500:
            self.event_history = self.event_history[-500:]
        
        # Trigger callback
        if self.event_callback:
            try:
                self.event_callback(event)
            except Exception as e:
                logger.warning("event_callback_failed", error=str(e))
        
        # Log event
        logger.info(
            "recalibration_event",
            event_type=event.event_type.value,
            success=event.success,
            changes=len(event.changes_made),
        )
    
    # =========================================================================
    # ONLINE LEARNING INTEGRATION
    # =========================================================================
    
    def register_strategy_for_online_learning(
        self,
        strategy: "BaseStrategy",
    ) -> bool:
        """
        Register a strategy for online learning parameter updates.
        
        Strategies must have `is_stateful=True` to be eligible.
        
        Args:
            strategy: Strategy instance to register
            
        Returns:
            True if registered successfully
        """
        if not self.online_learning:
            logger.warning("online_learning_not_enabled")
            return False
        
        if not getattr(strategy, "is_stateful", False):
            logger.warning(
                "strategy_not_stateful",
                strategy=strategy.name,
                hint="Set is_stateful=True to enable online learning",
            )
            return False
        
        logger.info(
            "strategy_registered_for_online_learning",
            strategy=strategy.name,
        )
        return True
    
    def on_trade_completed(
        self,
        strategy: "BaseStrategy",
        trade_outcome: "TradeOutcome",
    ) -> None:
        """
        Handle trade completion for online learning.
        
        Call this after each trade to enable gradient-based parameter updates.
        
        Args:
            strategy: Strategy that generated the trade
            trade_outcome: Outcome of the trade
        """
        if not self.online_learning:
            return
        
        if not self.config.enable_online_learning:
            return
        
        try:
            self.online_learning.on_trade_completed(strategy, trade_outcome)
            self.total_param_updates += 1
        except Exception as e:
            logger.warning(
                "online_learning_update_failed",
                strategy=strategy.name,
                error=str(e),
            )
    
    def get_online_learning_history(
        self,
        strategy_name: Optional[str] = None,
        limit: int = 100,
    ) -> List["ParameterUpdate"]:
        """
        Get online learning parameter update history.
        
        Args:
            strategy_name: Optional filter by strategy
            limit: Maximum records to return
            
        Returns:
            List of ParameterUpdate records
        """
        if not self.online_learning:
            return []
        
        return self.online_learning.get_update_history(strategy_name, limit)


# Factory function
def create_recalibration_orchestrator(
    database: "Database",
    config: Optional[RecalibrationConfig] = None,
    performance_monitor: Optional["LivePerformanceMonitor"] = None,
    **kwargs,
) -> RecalibrationOrchestrator:
    """
    Create a RecalibrationOrchestrator instance.
    
    Args:
        database: Database connection
        config: Optional configuration
        performance_monitor: Optional performance monitor
        **kwargs: Additional config overrides
        
    Returns:
        Configured RecalibrationOrchestrator
    """
    if config is None:
        config = RecalibrationConfig(**kwargs)
    
    return RecalibrationOrchestrator(
        database=database,
        config=config,
        performance_monitor=performance_monitor,
    )
