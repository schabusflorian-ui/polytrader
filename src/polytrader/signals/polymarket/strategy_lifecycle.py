"""
Strategy Lifecycle Tracker - Track ALL strategies including failures.

This module provides survivorship bias prevention at the strategy level by
tracking the complete lifecycle of strategies:
- Registration attempts (success/failure)
- Backtest attempts (success/failure)
- Execution attempts (success/failure)
- Strategy retirement/unregistration

Key Principle: Track failures, not just successes. This prevents survivorship
bias where we only see strategies that "worked" and lose information about
strategies that were attempted but failed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import Column, DateTime, Float, Integer, String, Text, Boolean
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import Base

logger = get_logger(__name__)


class LifecycleEventType(str, Enum):
    """Types of strategy lifecycle events."""
    
    # Registration events
    REGISTERED = "registered"
    REGISTRATION_FAILED = "registration_failed"
    UNREGISTERED = "unregistered"
    
    # Backtest events
    BACKTEST_STARTED = "backtest_started"
    BACKTEST_COMPLETED = "backtest_completed"
    BACKTEST_FAILED = "backtest_failed"
    
    # Execution events
    EXECUTION_STARTED = "execution_started"
    EXECUTION_COMPLETED = "execution_completed"
    EXECUTION_FAILED = "execution_failed"
    
    # Validation events
    VALIDATION_PASSED = "validation_passed"
    VALIDATION_FAILED = "validation_failed"
    
    # Deployment events
    DEPLOYED_LIVE = "deployed_live"
    DEPLOYED_PAPER = "deployed_paper"
    RETIRED = "retired"


class StrategyLifecycleModel(Base):
    """Database model for strategy lifecycle events."""
    
    __tablename__ = "strategy_lifecycle_events"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    strategy_name = Column(String(255), nullable=False, index=True)
    strategy_version = Column(String(50), nullable=True)
    event_type = Column(String(50), nullable=False, index=True)
    timestamp = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    success = Column(Boolean, nullable=False, default=True)
    
    # Error details (for failures)
    error_message = Column(Text, nullable=True)
    error_type = Column(String(255), nullable=True)
    
    # Performance metrics (for backtest/execution completions)
    sharpe_ratio = Column(Float, nullable=True)
    total_return = Column(Float, nullable=True)
    win_rate = Column(Float, nullable=True)
    total_trades = Column(Integer, nullable=True)
    
    # Metadata (JSON)
    metadata_json = Column(Text, nullable=True)
    
    # Who/what triggered this event
    triggered_by = Column(String(255), nullable=True)  # e.g., "agent_03", "backtest_runner"


@dataclass
class LifecycleEvent:
    """A strategy lifecycle event."""
    
    strategy_name: str
    event_type: LifecycleEventType
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    success: bool = True
    strategy_version: Optional[str] = None
    
    # Error details
    error_message: Optional[str] = None
    error_type: Optional[str] = None
    
    # Performance metrics
    sharpe_ratio: Optional[float] = None
    total_return: Optional[float] = None
    win_rate: Optional[float] = None
    total_trades: Optional[int] = None
    
    # Metadata
    metadata: Dict[str, Any] = field(default_factory=dict)
    triggered_by: Optional[str] = None


@dataclass
class StrategySurvivorshipStats:
    """Statistics about strategy survivorship."""
    
    total_strategies_attempted: int
    """Total number of unique strategies that have been attempted."""
    
    strategies_currently_active: int
    """Number of strategies currently active (not retired)."""
    
    strategies_retired: int
    """Number of strategies that have been retired."""
    
    registration_success_rate: float
    """Percentage of registration attempts that succeeded."""
    
    backtest_success_rate: float
    """Percentage of backtest attempts that succeeded."""
    
    execution_success_rate: float
    """Percentage of execution attempts that succeeded."""
    
    survivorship_bias_risk: str
    """Risk level: 'low', 'medium', 'high'."""
    
    top_failure_reasons: List[tuple[str, int]]
    """Most common failure reasons with counts."""
    
    avg_strategy_lifespan_days: float
    """Average lifespan of strategies (registration to retirement)."""


class StrategyLifecycleTracker:
    """Tracks the complete lifecycle of trading strategies.
    
    This tracker prevents survivorship bias by recording:
    - All attempted registrations (including failures)
    - All backtest runs (including failures)
    - All execution attempts (including failures)
    - Strategy retirements
    
    Usage:
        ```python
        tracker = StrategyLifecycleTracker()
        
        # Record registration attempt
        tracker.record_registration(
            strategy_name="momentum_v1",
            version="1.0.0",
            success=True,
            triggered_by="agent_03",
        )
        
        # Record backtest result
        tracker.record_backtest_completed(
            strategy_name="momentum_v1",
            success=True,
            sharpe_ratio=1.5,
            total_return=0.12,
            win_rate=0.55,
            total_trades=100,
        )
        
        # Record backtest failure
        tracker.record_backtest_failed(
            strategy_name="momentum_v2",
            error_message="Insufficient data",
            error_type="DataError",
        )
        
        # Get survivorship statistics
        stats = tracker.get_survivorship_stats()
        print(f"Backtest success rate: {stats.backtest_success_rate:.1%}")
        ```
    """
    
    def __init__(
        self,
        database=None,
        persistence_path: Optional[Path] = None,
    ):
        """Initialize the lifecycle tracker.
        
        Args:
            database: Database instance (uses global if None).
            persistence_path: Optional path for JSON persistence (backup).
        """
        self.database = database or get_database()
        self.persistence_path = persistence_path
        
        # In-memory cache for quick lookups
        self._strategy_status: Dict[str, str] = {}  # strategy_name -> current status
    
    def record_event(self, event: LifecycleEvent) -> None:
        """Record a lifecycle event.
        
        Args:
            event: The lifecycle event to record.
        """
        try:
            with self.database.session() as session:
                model = StrategyLifecycleModel(
                    strategy_name=event.strategy_name,
                    strategy_version=event.strategy_version,
                    event_type=event.event_type.value,
                    timestamp=event.timestamp,
                    success=event.success,
                    error_message=event.error_message,
                    error_type=event.error_type,
                    sharpe_ratio=event.sharpe_ratio,
                    total_return=event.total_return,
                    win_rate=event.win_rate,
                    total_trades=event.total_trades,
                    metadata_json=json.dumps(event.metadata) if event.metadata else None,
                    triggered_by=event.triggered_by,
                )
                session.add(model)
                session.commit()
            
            # Update in-memory cache
            self._strategy_status[event.strategy_name] = event.event_type.value
            
            logger.info(
                "strategy_lifecycle_event_recorded",
                strategy_name=event.strategy_name,
                event_type=event.event_type.value,
                success=event.success,
                triggered_by=event.triggered_by,
            )
            
        except Exception as e:
            logger.error(
                "failed_to_record_lifecycle_event",
                strategy_name=event.strategy_name,
                event_type=event.event_type.value,
                error=str(e),
            )
            # Persist to file as backup
            self._persist_to_file(event)
    
    def _persist_to_file(self, event: LifecycleEvent) -> None:
        """Persist event to file as backup."""
        if not self.persistence_path:
            return
        
        try:
            self.persistence_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Load existing events
            events = []
            if self.persistence_path.exists():
                with open(self.persistence_path, 'r') as f:
                    events = json.load(f)
            
            # Add new event
            events.append({
                "strategy_name": event.strategy_name,
                "strategy_version": event.strategy_version,
                "event_type": event.event_type.value,
                "timestamp": event.timestamp.isoformat(),
                "success": event.success,
                "error_message": event.error_message,
                "error_type": event.error_type,
                "triggered_by": event.triggered_by,
            })
            
            # Save
            with open(self.persistence_path, 'w') as f:
                json.dump(events, f, indent=2)
                
        except Exception as e:
            logger.error("failed_to_persist_lifecycle_event", error=str(e))
    
    # Convenience methods for common events
    
    def record_registration(
        self,
        strategy_name: str,
        version: Optional[str] = None,
        success: bool = True,
        error_message: Optional[str] = None,
        error_type: Optional[str] = None,
        triggered_by: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record a strategy registration attempt."""
        event_type = (
            LifecycleEventType.REGISTERED if success
            else LifecycleEventType.REGISTRATION_FAILED
        )
        
        self.record_event(LifecycleEvent(
            strategy_name=strategy_name,
            strategy_version=version,
            event_type=event_type,
            success=success,
            error_message=error_message,
            error_type=error_type,
            triggered_by=triggered_by,
            metadata=metadata or {},
        ))
    
    def record_backtest_started(
        self,
        strategy_name: str,
        version: Optional[str] = None,
        triggered_by: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record that a backtest has started."""
        self.record_event(LifecycleEvent(
            strategy_name=strategy_name,
            strategy_version=version,
            event_type=LifecycleEventType.BACKTEST_STARTED,
            success=True,
            triggered_by=triggered_by,
            metadata=metadata or {},
        ))
    
    def record_backtest_completed(
        self,
        strategy_name: str,
        sharpe_ratio: Optional[float] = None,
        total_return: Optional[float] = None,
        win_rate: Optional[float] = None,
        total_trades: Optional[int] = None,
        version: Optional[str] = None,
        triggered_by: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record a successful backtest completion."""
        self.record_event(LifecycleEvent(
            strategy_name=strategy_name,
            strategy_version=version,
            event_type=LifecycleEventType.BACKTEST_COMPLETED,
            success=True,
            sharpe_ratio=sharpe_ratio,
            total_return=total_return,
            win_rate=win_rate,
            total_trades=total_trades,
            triggered_by=triggered_by,
            metadata=metadata or {},
        ))
    
    def record_backtest_failed(
        self,
        strategy_name: str,
        error_message: str,
        error_type: Optional[str] = None,
        version: Optional[str] = None,
        triggered_by: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record a backtest failure."""
        self.record_event(LifecycleEvent(
            strategy_name=strategy_name,
            strategy_version=version,
            event_type=LifecycleEventType.BACKTEST_FAILED,
            success=False,
            error_message=error_message,
            error_type=error_type,
            triggered_by=triggered_by,
            metadata=metadata or {},
        ))
    
    def record_execution_started(
        self,
        strategy_name: str,
        version: Optional[str] = None,
        triggered_by: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record that execution has started."""
        self.record_event(LifecycleEvent(
            strategy_name=strategy_name,
            strategy_version=version,
            event_type=LifecycleEventType.EXECUTION_STARTED,
            success=True,
            triggered_by=triggered_by,
            metadata=metadata or {},
        ))
    
    def record_execution_completed(
        self,
        strategy_name: str,
        sharpe_ratio: Optional[float] = None,
        total_return: Optional[float] = None,
        win_rate: Optional[float] = None,
        total_trades: Optional[int] = None,
        version: Optional[str] = None,
        triggered_by: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record successful execution completion."""
        self.record_event(LifecycleEvent(
            strategy_name=strategy_name,
            strategy_version=version,
            event_type=LifecycleEventType.EXECUTION_COMPLETED,
            success=True,
            sharpe_ratio=sharpe_ratio,
            total_return=total_return,
            win_rate=win_rate,
            total_trades=total_trades,
            triggered_by=triggered_by,
            metadata=metadata or {},
        ))
    
    def record_execution_failed(
        self,
        strategy_name: str,
        error_message: str,
        error_type: Optional[str] = None,
        version: Optional[str] = None,
        triggered_by: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record an execution failure."""
        self.record_event(LifecycleEvent(
            strategy_name=strategy_name,
            strategy_version=version,
            event_type=LifecycleEventType.EXECUTION_FAILED,
            success=False,
            error_message=error_message,
            error_type=error_type,
            triggered_by=triggered_by,
            metadata=metadata or {},
        ))
    
    def record_validation_result(
        self,
        strategy_name: str,
        success: bool,
        error_message: Optional[str] = None,
        version: Optional[str] = None,
        triggered_by: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record a validation result (walk-forward, bias detection, etc.)."""
        event_type = (
            LifecycleEventType.VALIDATION_PASSED if success
            else LifecycleEventType.VALIDATION_FAILED
        )
        
        self.record_event(LifecycleEvent(
            strategy_name=strategy_name,
            strategy_version=version,
            event_type=event_type,
            success=success,
            error_message=error_message,
            triggered_by=triggered_by,
            metadata=metadata or {},
        ))
    
    def record_deployment(
        self,
        strategy_name: str,
        is_live: bool,
        version: Optional[str] = None,
        triggered_by: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record a strategy deployment."""
        event_type = (
            LifecycleEventType.DEPLOYED_LIVE if is_live
            else LifecycleEventType.DEPLOYED_PAPER
        )
        
        self.record_event(LifecycleEvent(
            strategy_name=strategy_name,
            strategy_version=version,
            event_type=event_type,
            success=True,
            triggered_by=triggered_by,
            metadata=metadata or {},
        ))
    
    def record_retirement(
        self,
        strategy_name: str,
        reason: Optional[str] = None,
        version: Optional[str] = None,
        triggered_by: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record a strategy retirement."""
        self.record_event(LifecycleEvent(
            strategy_name=strategy_name,
            strategy_version=version,
            event_type=LifecycleEventType.RETIRED,
            success=True,
            error_message=reason,  # Use error_message field for retirement reason
            triggered_by=triggered_by,
            metadata=metadata or {},
        ))
    
    def get_strategy_history(
        self,
        strategy_name: str,
        limit: int = 100,
    ) -> List[LifecycleEvent]:
        """Get the lifecycle history for a strategy.
        
        Args:
            strategy_name: Name of the strategy.
            limit: Maximum number of events to return.
            
        Returns:
            List of lifecycle events, most recent first.
        """
        events = []
        
        try:
            with self.database.session() as session:
                models = (
                    session.query(StrategyLifecycleModel)
                    .filter(StrategyLifecycleModel.strategy_name == strategy_name)
                    .order_by(StrategyLifecycleModel.timestamp.desc())
                    .limit(limit)
                    .all()
                )
                
                for m in models:
                    events.append(LifecycleEvent(
                        strategy_name=m.strategy_name,
                        strategy_version=m.strategy_version,
                        event_type=LifecycleEventType(m.event_type),
                        timestamp=m.timestamp,
                        success=m.success,
                        error_message=m.error_message,
                        error_type=m.error_type,
                        sharpe_ratio=m.sharpe_ratio,
                        total_return=m.total_return,
                        win_rate=m.win_rate,
                        total_trades=m.total_trades,
                        metadata=json.loads(m.metadata_json) if m.metadata_json else {},
                        triggered_by=m.triggered_by,
                    ))
                    
        except Exception as e:
            logger.error(
                "failed_to_get_strategy_history",
                strategy_name=strategy_name,
                error=str(e),
            )
        
        return events
    
    def get_survivorship_stats(self) -> StrategySurvivorshipStats:
        """Get statistics about strategy survivorship.
        
        Returns:
            StrategySurvivorshipStats with survivorship metrics.
        """
        try:
            with self.database.session() as session:
                # Get all unique strategies
                all_strategies = (
                    session.query(StrategyLifecycleModel.strategy_name)
                    .distinct()
                    .count()
                )
                
                # Get registration stats
                reg_success = (
                    session.query(StrategyLifecycleModel)
                    .filter(StrategyLifecycleModel.event_type == LifecycleEventType.REGISTERED.value)
                    .count()
                )
                reg_failed = (
                    session.query(StrategyLifecycleModel)
                    .filter(StrategyLifecycleModel.event_type == LifecycleEventType.REGISTRATION_FAILED.value)
                    .count()
                )
                
                # Get backtest stats
                bt_success = (
                    session.query(StrategyLifecycleModel)
                    .filter(StrategyLifecycleModel.event_type == LifecycleEventType.BACKTEST_COMPLETED.value)
                    .count()
                )
                bt_failed = (
                    session.query(StrategyLifecycleModel)
                    .filter(StrategyLifecycleModel.event_type == LifecycleEventType.BACKTEST_FAILED.value)
                    .count()
                )
                
                # Get execution stats
                exec_success = (
                    session.query(StrategyLifecycleModel)
                    .filter(StrategyLifecycleModel.event_type == LifecycleEventType.EXECUTION_COMPLETED.value)
                    .count()
                )
                exec_failed = (
                    session.query(StrategyLifecycleModel)
                    .filter(StrategyLifecycleModel.event_type == LifecycleEventType.EXECUTION_FAILED.value)
                    .count()
                )
                
                # Get retired count
                retired = (
                    session.query(StrategyLifecycleModel.strategy_name)
                    .filter(StrategyLifecycleModel.event_type == LifecycleEventType.RETIRED.value)
                    .distinct()
                    .count()
                )
                
                # Get top failure reasons
                failure_reasons = (
                    session.query(
                        StrategyLifecycleModel.error_message,
                    )
                    .filter(StrategyLifecycleModel.success == False)
                    .filter(StrategyLifecycleModel.error_message.isnot(None))
                    .all()
                )
                
                # Count failure reasons
                reason_counts: Dict[str, int] = {}
                for (reason,) in failure_reasons:
                    if reason:
                        # Truncate long reasons
                        short_reason = reason[:100]
                        reason_counts[short_reason] = reason_counts.get(short_reason, 0) + 1
                
                top_failures = sorted(
                    reason_counts.items(),
                    key=lambda x: x[1],
                    reverse=True,
                )[:5]
                
                # Calculate rates
                reg_rate = reg_success / (reg_success + reg_failed) if (reg_success + reg_failed) > 0 else 1.0
                bt_rate = bt_success / (bt_success + bt_failed) if (bt_success + bt_failed) > 0 else 1.0
                exec_rate = exec_success / (exec_success + exec_failed) if (exec_success + exec_failed) > 0 else 1.0
                
                # Determine survivorship bias risk
                if bt_rate > 0.8 and bt_success > 10:
                    risk = "high"  # Many backtests succeed - might be cherry-picking
                elif bt_rate > 0.6 and bt_success > 5:
                    risk = "medium"
                else:
                    risk = "low"
                
                return StrategySurvivorshipStats(
                    total_strategies_attempted=all_strategies,
                    strategies_currently_active=all_strategies - retired,
                    strategies_retired=retired,
                    registration_success_rate=reg_rate,
                    backtest_success_rate=bt_rate,
                    execution_success_rate=exec_rate,
                    survivorship_bias_risk=risk,
                    top_failure_reasons=top_failures,
                    avg_strategy_lifespan_days=0.0,  # TODO: Calculate from registration to retirement
                )
                
        except Exception as e:
            logger.error("failed_to_get_survivorship_stats", error=str(e))
            return StrategySurvivorshipStats(
                total_strategies_attempted=0,
                strategies_currently_active=0,
                strategies_retired=0,
                registration_success_rate=0.0,
                backtest_success_rate=0.0,
                execution_success_rate=0.0,
                survivorship_bias_risk="unknown",
                top_failure_reasons=[],
                avg_strategy_lifespan_days=0.0,
            )
    
    def generate_report(self) -> str:
        """Generate a human-readable survivorship report."""
        stats = self.get_survivorship_stats()
        
        lines = [
            "=" * 60,
            "STRATEGY SURVIVORSHIP REPORT",
            f"Generated: {datetime.now(timezone.utc).isoformat()}",
            "=" * 60,
            "",
            "SUMMARY",
            f"  Total Strategies Attempted: {stats.total_strategies_attempted}",
            f"  Currently Active: {stats.strategies_currently_active}",
            f"  Retired: {stats.strategies_retired}",
            "",
            "SUCCESS RATES",
            f"  Registration: {stats.registration_success_rate:.1%}",
            f"  Backtest: {stats.backtest_success_rate:.1%}",
            f"  Execution: {stats.execution_success_rate:.1%}",
            "",
            f"SURVIVORSHIP BIAS RISK: {stats.survivorship_bias_risk.upper()}",
            "",
        ]
        
        if stats.top_failure_reasons:
            lines.append("TOP FAILURE REASONS")
            for reason, count in stats.top_failure_reasons:
                lines.append(f"  - {reason}: {count}")
        
        return "\n".join(lines)


# Singleton instance
_lifecycle_tracker: Optional[StrategyLifecycleTracker] = None


def get_lifecycle_tracker() -> StrategyLifecycleTracker:
    """Get the global strategy lifecycle tracker instance."""
    global _lifecycle_tracker
    
    if _lifecycle_tracker is None:
        _lifecycle_tracker = StrategyLifecycleTracker()
    
    return _lifecycle_tracker
