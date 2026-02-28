"""
Recalibration Models - Data classes for the recalibration pipeline.

Extracted from recalibration_orchestrator.py for reuse across
orchestration, monitoring, and API layers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional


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
