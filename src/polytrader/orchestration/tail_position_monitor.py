"""
Tail Position Monitor - Optionality-Based Exit Management.

Implements Taleb/Spitznagel principles for tail position management:
- NO price-based stop-losses (by default)
- Exit based on optionality exhaustion, not price decline
- Portfolio-level bleed monitoring
- Automatic exit recommendations when theta > remaining optionality

This service integrates ThetaDecayManager into the trading loop for:
1. Periodic position reviews (check remaining optionality)
2. Exit recommendations (when to close tail positions)
3. Portfolio bleed alerts (when aggregate theta too high)
4. Position-level exit triggers (optionality exhausted)

Key Principle:
"Never stop out of a tail position based on price."
Exit only when the optionality value no longer justifies the holding cost.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.portfolio.theta_decay_manager import (
    ThetaDecayManager,
    Position,
    ThetaAnalysis,
    PortfolioThetaMetrics,
)

if TYPE_CHECKING:
    from polytrader.data.storage import Database
    from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
    from polytrader.orchestration.events import EventBus

logger = get_logger(__name__)


@dataclass
class TailPositionExitTrigger:
    """Exit trigger for a tail position based on optionality analysis."""
    position_id: str
    market_id: str
    outcome_id: str
    trigger_type: str  # "optionality_exhausted", "bleed_exceeded", "time_exit"
    exit_reason: str
    urgency: str  # "HIGH", "MEDIUM", "LOW"
    
    # Analysis details
    remaining_optionality: float
    expected_daily_theta: float
    optionality_theta_ratio: float
    days_to_resolution: float
    
    # Position info
    position_size: float
    current_price: float
    unrealized_pnl: float
    
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    
    def to_dict(self) -> Dict:
        return {
            "position_id": self.position_id,
            "market_id": self.market_id,
            "outcome_id": self.outcome_id,
            "trigger_type": self.trigger_type,
            "exit_reason": self.exit_reason,
            "urgency": self.urgency,
            "remaining_optionality": self.remaining_optionality,
            "expected_daily_theta": self.expected_daily_theta,
            "optionality_theta_ratio": self.optionality_theta_ratio,
            "days_to_resolution": self.days_to_resolution,
            "position_size": self.position_size,
            "current_price": self.current_price,
            "unrealized_pnl": self.unrealized_pnl,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class TailPortfolioStatus:
    """Portfolio-level status for tail positions."""
    timestamp: datetime
    
    # Position counts
    total_tail_positions: int
    positions_to_exit: int
    positions_healthy: int
    
    # Bleed metrics
    daily_bleed_amount: float
    daily_bleed_pct: float  # As % of portfolio
    weekly_bleed_amount: float
    
    # Alerts
    bleed_alert: bool
    bleed_alert_message: Optional[str]
    
    # Exit triggers
    exit_triggers: List[TailPositionExitTrigger] = field(default_factory=list)
    
    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "total_tail_positions": self.total_tail_positions,
            "positions_to_exit": self.positions_to_exit,
            "positions_healthy": self.positions_healthy,
            "daily_bleed_amount": self.daily_bleed_amount,
            "daily_bleed_pct": self.daily_bleed_pct,
            "weekly_bleed_amount": self.weekly_bleed_amount,
            "bleed_alert": self.bleed_alert,
            "bleed_alert_message": self.bleed_alert_message,
            "exit_triggers": [t.to_dict() for t in self.exit_triggers],
        }


class TailPositionMonitorService:
    """
    Service for monitoring tail positions and recommending optionality-based exits.
    
    Integrates ThetaDecayManager into the trading loop.
    
    Key Features:
    1. Periodic position reviews (every N minutes)
    2. Exit recommendations based on optionality, not price
    3. Portfolio-level bleed monitoring
    4. Automatic exit execution (optional)
    
    Taleb Principles:
    - Accept small, steady losses (theta decay)
    - Exit when optionality_value < expected_theta_cost
    - Never exit just because price dropped
    """
    
    def __init__(
        self,
        database: "Database",
        event_bus: Optional["EventBus"] = None,
        execution_service: Optional["PolymarketExecutionService"] = None,
        # Bleed thresholds
        max_daily_bleed_pct: float = 0.002,  # 0.2% max daily bleed
        bleed_alert_threshold: float = 0.001,  # Alert at 0.1% daily bleed
        # Optionality thresholds
        min_optionality_theta_ratio: float = 5.0,  # Exit when ratio < 5
        exit_before_resolution_days: float = 2.0,  # Exit 2 days before resolution
        # Automation
        auto_execute_exits: bool = False,  # If True, automatically execute exit orders
        # Tail position identification
        tail_strategy_names: Optional[List[str]] = None,
    ):
        """
        Initialize the tail position monitor.
        
        Args:
            database: Database connection
            event_bus: Event bus for publishing events
            execution_service: Execution service for auto-exits
            max_daily_bleed_pct: Maximum acceptable daily bleed
            bleed_alert_threshold: Threshold for bleed alerts
            min_optionality_theta_ratio: Minimum ratio to keep position
            exit_before_resolution_days: Days before resolution to exit
            auto_execute_exits: Whether to auto-execute exit orders
            tail_strategy_names: List of strategy names that produce tail positions
        """
        self.database = database
        self.event_bus = event_bus
        self.execution_service = execution_service
        
        self.max_daily_bleed_pct = max_daily_bleed_pct
        self.bleed_alert_threshold = bleed_alert_threshold
        self.min_optionality_theta_ratio = min_optionality_theta_ratio
        self.exit_before_resolution_days = exit_before_resolution_days
        self.auto_execute_exits = auto_execute_exits
        
        # Default tail strategy names
        self.tail_strategy_names = tail_strategy_names or [
            "tail_risk_optionality",
            "tail_risk_taleb_style",
            "tail_risk_taleb_conservative",
            "universa_tail_risk",
            "tail_risk_vol_scaled",
            "tail_risk_financed",
        ]
        
        # Initialize ThetaDecayManager
        self.theta_manager = ThetaDecayManager(
            max_daily_bleed_pct=max_daily_bleed_pct,
            bleed_alert_threshold=bleed_alert_threshold,
            min_optionality_theta_ratio=min_optionality_theta_ratio,
        )
        
        # State tracking
        self.last_check: Optional[datetime] = None
        self.last_status: Optional[TailPortfolioStatus] = None
        
        logger.info(
            "tail_position_monitor_initialized",
            max_daily_bleed_pct=max_daily_bleed_pct,
            min_optionality_theta_ratio=min_optionality_theta_ratio,
            auto_execute_exits=auto_execute_exits,
            tail_strategies=self.tail_strategy_names,
        )
    
    async def check_tail_positions(
        self,
        total_capital: float,
    ) -> TailPortfolioStatus:
        """
        Check all tail positions and generate exit recommendations.
        
        This is the main entry point, called periodically by the trading loop.
        
        Args:
            total_capital: Total portfolio capital
            
        Returns:
            TailPortfolioStatus with position analysis and exit triggers
        """
        logger.info("tail_position_check_starting")
        
        try:
            # Get tail positions from database
            tail_positions = await self._get_tail_positions()
            
            if not tail_positions:
                return TailPortfolioStatus(
                    timestamp=datetime.now(timezone.utc),
                    total_tail_positions=0,
                    positions_to_exit=0,
                    positions_healthy=0,
                    daily_bleed_amount=0.0,
                    daily_bleed_pct=0.0,
                    weekly_bleed_amount=0.0,
                    bleed_alert=False,
                    bleed_alert_message=None,
                )
            
            # Calculate portfolio theta metrics
            portfolio_metrics = self.theta_manager.calculate_portfolio_theta(
                positions=tail_positions,
                total_capital=total_capital,
            )
            
            # Generate exit triggers for positions that should be exited
            exit_triggers = await self._generate_exit_triggers(
                tail_positions,
                portfolio_metrics,
            )
            
            # Build status
            status = TailPortfolioStatus(
                timestamp=datetime.now(timezone.utc),
                total_tail_positions=len(tail_positions),
                positions_to_exit=len(exit_triggers),
                positions_healthy=len(tail_positions) - len(exit_triggers),
                daily_bleed_amount=portfolio_metrics.total_daily_theta,
                daily_bleed_pct=portfolio_metrics.theta_to_capital_ratio,
                weekly_bleed_amount=portfolio_metrics.total_weekly_theta,
                bleed_alert=portfolio_metrics.bleed_alert,
                bleed_alert_message=portfolio_metrics.alert_message,
                exit_triggers=exit_triggers,
            )
            
            # Store for reference
            self.last_check = datetime.now(timezone.utc)
            self.last_status = status
            
            # Log results
            logger.info(
                "tail_position_check_completed",
                total_positions=len(tail_positions),
                positions_to_exit=len(exit_triggers),
                daily_bleed_pct=f"{status.daily_bleed_pct:.4%}",
                bleed_alert=status.bleed_alert,
            )
            
            # Publish events if needed
            await self._publish_events(status)
            
            # Auto-execute exits if enabled
            if self.auto_execute_exits and exit_triggers:
                await self._execute_exits(exit_triggers)
            
            return status
            
        except Exception as e:
            logger.error(
                "tail_position_check_failed",
                error=str(e),
                exc_info=True,
            )
            raise
    
    def _get_tail_positions_sync(self) -> List[Position]:
        """
        Sync implementation: load tail positions from DB (run in thread to avoid blocking event loop).
        """
        positions: List[Position] = []
        try:
            from polytrader.data.storage.repositories import PositionRepository

            with self.database.session() as session:
                position_repo = PositionRepository(session)
                db_positions = position_repo.get_all_active_positions()

                for db_pos in db_positions:
                    # PositionModel has strategy_id and updated_at; no metadata column (db_pos.metadata is SQLAlchemy MetaData)
                    meta = getattr(db_pos, "metadata", None)
                    strategy = (
                        meta.get("strategy", getattr(db_pos, "strategy_id", None) or "")
                        if isinstance(meta, dict)
                        else (getattr(db_pos, "strategy_id", None) or "")
                    )
                    category = (
                        meta.get("category", "")
                        if isinstance(meta, dict)
                        else ""
                    )

                    is_tail = False
                    if strategy:
                        is_tail = any(
                            tail_name in strategy.lower()
                            for tail_name in ["tail", "universa", "optionality"]
                        )
                    if not is_tail and db_pos.current_price:
                        if float(db_pos.current_price) <= 0.15:
                            is_tail = True
                    if not is_tail:
                        continue

                    time_to_resolution = 30.0
                    if hasattr(db_pos, "market") and db_pos.market and db_pos.market.end_date:
                        end_date = db_pos.market.end_date
                        if isinstance(end_date, str):
                            from dateutil.parser import parse
                            end_date = parse(end_date)
                        if end_date and getattr(end_date, "tzinfo", None) is None:
                            end_date = end_date.replace(tzinfo=timezone.utc)
                        time_to_resolution = max(
                            1.0,
                            (end_date - datetime.now(timezone.utc)).total_seconds() / 86400,
                        )

                    # PositionModel has no side/created_at: infer direction from quantity, use updated_at
                    qty = getattr(db_pos, "quantity", None)
                    direction = "YES" if (qty is not None and float(qty) > 0) else "NO"
                    entry_date = (
                        getattr(db_pos, "created_at", None)
                        or getattr(db_pos, "updated_at", None)
                        or datetime.now(timezone.utc)
                    )
                    if callable(entry_date):
                        entry_date = datetime.now(timezone.utc)

                    position = Position(
                        market_id=db_pos.market_id,
                        outcome_id=db_pos.outcome_id,
                        direction=direction,
                        size=float(db_pos.quantity * db_pos.entry_price) if db_pos.quantity and db_pos.entry_price else 0.0,
                        entry_price=float(db_pos.entry_price) if db_pos.entry_price else 0.5,
                        current_price=float(db_pos.current_price) if db_pos.current_price else 0.5,
                        entry_date=entry_date,
                        time_to_resolution_days=time_to_resolution,
                        category=category,
                    )
                    positions.append(position)
        except Exception as e:
            logger.warning(
                "get_tail_positions_failed",
                error=str(e),
                using_empty_list=True,
            )
        return positions

    async def _get_tail_positions(self) -> List[Position]:
        """
        Get all tail positions from the database (runs DB work in thread pool to avoid blocking).
        """
        return await asyncio.to_thread(self._get_tail_positions_sync)
    
    async def _generate_exit_triggers(
        self,
        positions: List[Position],
        portfolio_metrics: PortfolioThetaMetrics,
    ) -> List[TailPositionExitTrigger]:
        """
        Generate exit triggers for positions that should be exited.
        
        Exit criteria (Taleb-style):
        1. Optionality exhausted (optionality/theta ratio too low)
        2. Too close to resolution with no catalyst
        3. Cumulative theta exceeds remaining optionality
        
        NOT an exit trigger:
        - Price dropped (this is expected for tail positions)
        """
        triggers = []
        
        for analysis in portfolio_metrics.position_analyses:
            if not analysis.should_exit:
                continue
            
            # Find the matching position
            matching_position = next(
                (p for p in positions 
                 if p.market_id == analysis.market_id and p.outcome_id == analysis.outcome_id),
                None
            )
            
            if not matching_position:
                continue
            
            # Determine trigger type and urgency
            trigger_type = "optionality_exhausted"
            urgency = "MEDIUM"
            
            if analysis.optionality_to_theta_ratio < 2:
                urgency = "HIGH"
                trigger_type = "optionality_exhausted"
            elif analysis.days_to_resolution < self.exit_before_resolution_days:
                trigger_type = "time_exit"
                urgency = "HIGH" if analysis.days_to_resolution < 1 else "MEDIUM"
            elif analysis.expected_daily_theta * analysis.days_to_resolution > analysis.remaining_optionality:
                trigger_type = "bleed_exceeded"
            
            trigger = TailPositionExitTrigger(
                position_id=f"{matching_position.market_id}_{matching_position.outcome_id}",
                market_id=matching_position.market_id,
                outcome_id=matching_position.outcome_id,
                trigger_type=trigger_type,
                exit_reason=analysis.exit_reason or "Optionality exhausted",
                urgency=urgency,
                remaining_optionality=analysis.remaining_optionality,
                expected_daily_theta=analysis.expected_daily_theta,
                optionality_theta_ratio=analysis.optionality_to_theta_ratio,
                days_to_resolution=analysis.days_to_resolution,
                position_size=matching_position.size,
                current_price=matching_position.current_price,
                unrealized_pnl=matching_position.unrealized_pnl,
            )
            
            triggers.append(trigger)
        
        # Sort by urgency (HIGH first)
        triggers.sort(key=lambda t: (t.urgency != "HIGH", -t.position_size))
        
        return triggers
    
    async def _publish_events(self, status: TailPortfolioStatus) -> None:
        """Publish events for significant status changes."""
        if not self.event_bus:
            return
        
        try:
            from polytrader.orchestration.events import EventType
            
            # Publish bleed alert
            if status.bleed_alert:
                await self.event_bus.publish(
                    EventType.ANOMALY_DETECTED,
                    data={
                        "type": "tail_portfolio_bleed_alert",
                        "daily_bleed_pct": status.daily_bleed_pct,
                        "message": status.bleed_alert_message,
                        "positions_affected": status.total_tail_positions,
                    },
                    source="tail_position_monitor",
                )
            
            # Publish high-urgency exit triggers
            for trigger in status.exit_triggers:
                if trigger.urgency == "HIGH":
                    await self.event_bus.publish(
                        EventType.RISK_ALERT,
                        data={
                            "type": "tail_position_exit_trigger",
                            "market_id": trigger.market_id,
                            "trigger_type": trigger.trigger_type,
                            "exit_reason": trigger.exit_reason,
                            "optionality_theta_ratio": trigger.optionality_theta_ratio,
                        },
                        source="tail_position_monitor",
                    )
                    
        except Exception as e:
            logger.warning(
                "event_publish_failed",
                error=str(e),
            )
    
    async def _execute_exits(
        self,
        triggers: List[TailPositionExitTrigger],
    ) -> None:
        """
        Execute exit orders for triggered positions.
        
        Only called if auto_execute_exits is True.
        """
        if not self.execution_service:
            logger.warning("auto_exit_skipped_no_execution_service")
            return
        
        for trigger in triggers:
            if trigger.urgency != "HIGH":
                continue  # Only auto-exit HIGH urgency
            
            try:
                logger.info(
                    "auto_executing_tail_exit",
                    market_id=trigger.market_id,
                    outcome_id=trigger.outcome_id,
                    trigger_type=trigger.trigger_type,
                    exit_reason=trigger.exit_reason,
                )
                
                # Create exit order (implementation depends on execution service)
                # This is a placeholder - actual implementation would create a SELL order
                # await self.execution_service.close_position(
                #     market_id=trigger.market_id,
                #     outcome_id=trigger.outcome_id,
                #     reason=f"Tail exit: {trigger.exit_reason}",
                # )
                
            except Exception as e:
                logger.error(
                    "auto_exit_failed",
                    market_id=trigger.market_id,
                    error=str(e),
                )
    
    def get_last_status(self) -> Optional[TailPortfolioStatus]:
        """Get the last check status."""
        return self.last_status
    
    def should_check_positions(self, check_interval_minutes: int = 30) -> bool:
        """Check if it's time to check positions again."""
        if self.last_check is None:
            return True
        last = self.last_check
        if getattr(last, "tzinfo", None) is None:
            last = last.replace(tzinfo=timezone.utc)
        elapsed = (datetime.now(timezone.utc) - last).total_seconds() / 60
        return elapsed >= check_interval_minutes


# Factory function for easy integration
def create_tail_position_monitor(
    database: "Database",
    event_bus: Optional["EventBus"] = None,
    execution_service: Optional["PolymarketExecutionService"] = None,
    **kwargs,
) -> TailPositionMonitorService:
    """
    Create a TailPositionMonitorService instance.
    
    Args:
        database: Database connection
        event_bus: Event bus for events
        execution_service: Execution service for auto-exits
        **kwargs: Additional configuration
        
    Returns:
        Configured TailPositionMonitorService
    """
    return TailPositionMonitorService(
        database=database,
        event_bus=event_bus,
        execution_service=execution_service,
        **kwargs,
    )
