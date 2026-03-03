"""
Signal monitor for unified signals system.

Monitors unified signal performance in production, tracks outcomes, and emits alerts.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional
from uuid import uuid4

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database
from polytrader.orchestration.events import EventBus, EventType

logger = get_logger(__name__)


class SignalMonitor:
    """Monitor unified signal performance in production.
    
    DESIGN PRINCIPLES:
    - Integrates with existing EventBus (no new alerting system)
    - Tracks outcomes in signal_outcomes table
    - Generates daily reports
    - Emits alerts for quality degradation
    """
    
    def __init__(
        self,
        database: Database,
        event_bus: Optional[EventBus] = None,
    ):
        """Initialize signal monitor.
        
        Args:
            database: Database instance.
            event_bus: Optional EventBus for alerts.
        """
        self.database = database
        self.event_bus = event_bus
        self.logger = get_logger(__name__)
    
    async def track_signal_outcome(
        self,
        signal_id: str,
        trade_result: Dict[str, Any],
    ) -> None:
        """Record outcome of acting on signal.
        
        Args:
            signal_id: Signal ID.
            trade_result: Dictionary with trade outcome data.
        """
        try:
            from polytrader.data.storage.models import SignalOutcomeModel
            
            async with self.database.async_session() as session:
                outcome = SignalOutcomeModel(
                    id=str(uuid4()),
                    signal_id=signal_id,
                    trade_id=trade_result.get("trade_id"),
                    executed_at=trade_result.get("executed_at"),
                    closed_at=trade_result.get("closed_at"),
                    realized_pnl=trade_result.get("realized_pnl"),
                    actual_edge=trade_result.get("actual_edge"),
                    was_profitable=trade_result.get("was_profitable"),
                )
                
                session.add(outcome)
                await session.commit()
                
                self.logger.info(
                    "signal_outcome_tracked",
                    signal_id=signal_id[:16],
                    profitable=trade_result.get("was_profitable"),
                )
            
            # Emit event to existing EventBus
            if self.event_bus:
                await self.event_bus.publish(
                    EventType.SIGNAL_OUTCOME_RECORDED,
                    data={
                        "signal_id": signal_id,
                        "was_profitable": trade_result.get("was_profitable"),
                        "pnl": str(trade_result.get("realized_pnl", 0)),
                    },
                    source="signal_monitor"
                )
        
        except Exception as e:
            self.logger.error(
                "signal_outcome_tracking_failed",
                signal_id=signal_id,
                error=str(e),
            )
    
    async def check_quality_degradation(self) -> None:
        """Alert if signal quality degrades.
        
        Checks recent win rate and alerts if below threshold.
        """
        try:
            async with self.database.async_session() as session:
                # Query last 50 closed signals
                result = await session.execute(
                    text("""
                        SELECT was_profitable 
                        FROM signal_outcomes 
                        WHERE closed_at IS NOT NULL 
                        AND was_profitable IS NOT NULL
                        ORDER BY closed_at DESC 
                        LIMIT 50
                    """)
                )
                
                outcomes = [row[0] for row in result if row[0] is not None]
                
                if len(outcomes) < 30:
                    self.logger.debug(
                        "insufficient_outcomes_for_quality_check",
                        count=len(outcomes),
                    )
                    return
                
                win_rate = sum(outcomes) / len(outcomes)
                
                self.logger.info(
                    "signal_quality_check",
                    win_rate=round(win_rate, 3),
                    sample_size=len(outcomes),
                )
                
                # Alert if below 55%
                if win_rate < 0.55:
                    if self.event_bus:
                        await self.event_bus.publish(
                            EventType.ALERT_GENERATED,
                            data={
                                "alert_type": "signal_quality_degradation",
                                "win_rate": win_rate,
                                "sample_size": len(outcomes),
                                "severity": "high",
                            },
                            source="signal_monitor"
                        )
                    
                    self.logger.error(
                        "signal_quality_degradation_detected",
                        win_rate=win_rate,
                        sample_size=len(outcomes),
                        threshold=0.55,
                    )
        
        except Exception as e:
            self.logger.error(
                "quality_degradation_check_failed",
                error=str(e),
            )
    
    async def get_performance_summary(
        self,
        lookback_days: int = 30,
    ) -> Dict[str, Any]:
        """Get performance summary for unified signals.
        
        Args:
            lookback_days: Lookback period in days.
            
        Returns:
            Dictionary with performance metrics.
        """
        try:
            async with self.database.async_session() as session:
                # Query outcomes in lookback period
                result = await session.execute(
                    text("""
                        SELECT 
                            COUNT(*) as total,
                            SUM(CASE WHEN was_profitable THEN 1 ELSE 0 END) as wins,
                            AVG(realized_pnl) as avg_pnl,
                            AVG(actual_edge) as avg_edge,
                            MIN(closed_at) as first_trade,
                            MAX(closed_at) as last_trade
                        FROM signal_outcomes 
                        WHERE closed_at IS NOT NULL 
                        AND closed_at >= NOW() - make_interval(days => :days)
                    """),
                    {"days": lookback_days}
                )
                
                row = result.fetchone()
                
                if not row or row[0] == 0:
                    return {
                        "total_signals": 0,
                        "win_rate": 0.0,
                        "avg_pnl": 0.0,
                        "avg_edge": 0.0,
                    }
                
                total = row[0] or 0
                wins = row[1] or 0
                
                summary = {
                    "total_signals": total,
                    "win_rate": wins / total if total > 0 else 0.0,
                    "avg_pnl": float(row[2] or 0.0),
                    "avg_edge": float(row[3] or 0.0),
                    "first_trade": row[4],
                    "last_trade": row[5],
                }
                
                self.logger.info(
                    "performance_summary_generated",
                    **{k: v for k, v in summary.items() if k not in ['first_trade', 'last_trade']}
                )
                
                return summary
        
        except Exception as e:
            self.logger.error(
                "performance_summary_failed",
                error=str(e),
            )
            return {
                "total_signals": 0,
                "win_rate": 0.0,
                "avg_pnl": 0.0,
                "avg_edge": 0.0,
            }
