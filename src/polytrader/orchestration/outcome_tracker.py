"""
Outcome tracker for recording trade results.

Records outcomes for Agent 10 (Edge Estimation), Agent 12 (IC Analysis),
and Strategy Performance (Kelly calibrator track record).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Trade, Position, Signal

logger = get_logger(__name__)


class OutcomeTracker:
    """Tracks trade outcomes for adaptive learning and IC calculation."""
    
    def __init__(self, kelly_engine=None, ic_outcome_store=None, performance_tracker=None):
        """Initialize outcome tracker.

        Args:
            kelly_engine: Kelly bet sizing engine (for Agent 10 outcome recording).
            ic_outcome_store: IC outcome store (for Agent 12 outcome recording).
            performance_tracker: Strategy performance tracker (for Kelly calibrator track record).
        """
        self.kelly_engine = kelly_engine
        self.ic_outcome_store = ic_outcome_store
        self.performance_tracker = performance_tracker
        self._outcome_count = 0
    
    def record_trade_outcome(
        self,
        trade: Trade,
        original_signal: Optional[Signal] = None,
        position: Optional[Position] = None,
        edge_estimate = None,
    ) -> None:
        """Record outcome when trade closes or position settles.
        
        This records outcomes for:
        1. Agent 10 (Edge Estimation) - for Bayesian calibration
        2. Agent 12 (IC Analysis) - for IC computation
        3. Strategy Performance - for Kelly calibrator track record
        
        Args:
            trade: Completed trade.
            original_signal: Original signal that triggered the trade.
            position: Position information (if available).
            edge_estimate: Edge estimate from Agent 10 (if available).
        """
        try:
            self._outcome_count += 1
            
            # Record for Agent 10 (Edge Estimation adaptive learning)
            if self.kelly_engine is not None and edge_estimate is not None:
                self._record_edge_outcome(trade, original_signal, edge_estimate)
            
            # Record for Agent 12 (IC Analysis)
            if self.ic_outcome_store is not None and original_signal is not None:
                self._record_ic_outcome(trade, original_signal)

            # Record for Strategy Performance (Kelly calibrator track record)
            if self.performance_tracker is not None:
                self._record_strategy_performance(trade, original_signal)

            logger.debug(
                "outcome_recorded",
                trade_id=trade.id if hasattr(trade, 'id') else None,
                strategy=original_signal.source if original_signal else "unknown",
                pnl=f"${float(trade.pnl):.2f}" if hasattr(trade, 'pnl') else "N/A",
                outcome_count=self._outcome_count,
            )
            
        except Exception as e:
            logger.error(
                "outcome_recording_failed",
                error=str(e),
                trade_id=trade.id if hasattr(trade, 'id') else None,
            )
    
    def _record_edge_outcome(self, trade: Trade, original_signal: Optional[Signal], edge_estimate) -> None:
        """Record outcome for Agent 10 edge estimation.
        
        Args:
            trade: Completed trade.
            original_signal: Original signal.
            edge_estimate: Edge estimate object.
        """
        try:
            # Get required fields
            strategy_name = original_signal.source if original_signal else "unknown"
            
            # Calculate realized P&L
            if hasattr(trade, 'pnl'):
                realized_pnl = float(trade.pnl)
            else:
                # Fallback calculation
                realized_pnl = float(
                    (trade.exit_price - trade.entry_price) * trade.quantity
                )
            
            # Calculate position size (entry value)
            position_size = float(trade.entry_price * trade.quantity)
            
            # Get regime from trade metadata or use default
            regime = getattr(trade, 'regime', 'normal')
            
            # Record via Kelly engine's edge integration
            if hasattr(self.kelly_engine, 'edge_integration'):
                self.kelly_engine.edge_integration.record_bet_outcome(
                    strategy_name=strategy_name,
                    estimated_edge=edge_estimate.adjusted_edge,
                    realized_pnl=realized_pnl,
                    position_size=position_size,
                    regime=regime,
                )
                
                logger.info(
                    "edge_outcome_recorded",
                    strategy=strategy_name,
                    estimated_edge=f"{edge_estimate.adjusted_edge:.4f}",
                    realized_pnl=f"${realized_pnl:.2f}",
                    position_size=f"${position_size:.2f}",
                    regime=regime,
                )
        
        except Exception as e:
            logger.error(
                "edge_outcome_recording_failed",
                error=str(e),
                strategy=strategy_name if 'strategy_name' in locals() else "unknown",
            )
    
    def _record_ic_outcome(self, trade: Trade, original_signal: Signal) -> None:
        """Record outcome for Agent 12 IC analysis.
        
        Args:
            trade: Completed trade.
            original_signal: Original signal.
        """
        try:
            # Calculate return percentage
            if hasattr(trade, 'entry_price') and hasattr(trade, 'exit_price'):
                return_pct = float(
                    (trade.exit_price - trade.entry_price) / trade.entry_price
                )
            else:
                return_pct = 0.0
            
            # Create outcome object
            from polytrader.analytics.ic_calculator import TradeOutcome
            
            outcome = TradeOutcome(
                market_id=trade.market_id,
                signal_timestamp=original_signal.timestamp,
                entry_price=float(trade.entry_price),
                exit_price=float(trade.exit_price) if hasattr(trade, 'exit_price') else float(trade.entry_price),
                return_pct=return_pct,
                pnl=float(trade.pnl) if hasattr(trade, 'pnl') else 0.0,
                exit_timestamp=getattr(trade, 'exit_timestamp', datetime.now(timezone.utc)),
                strategy_name=original_signal.source,
            )
            
            # Store via IC outcome store
            if hasattr(self.ic_outcome_store, 'save_outcome'):
                self.ic_outcome_store.save_outcome(outcome)
                
                logger.info(
                    "ic_outcome_recorded",
                    strategy=original_signal.source,
                    market_id=trade.market_id,
                    return_pct=f"{return_pct*100:.2f}%",
                    pnl=f"${float(trade.pnl):.2f}" if hasattr(trade, 'pnl') else "N/A",
                )
        
        except Exception as e:
            logger.error(
                "ic_outcome_recording_failed",
                error=str(e),
                strategy=original_signal.source if original_signal else "unknown",
            )
    
    def _record_strategy_performance(self, trade: Trade, original_signal: Optional[Signal]) -> None:
        """Record outcome for strategy performance tracking (Kelly calibrator).

        Feeds trade results into StrategyPerformanceTracker so the Kelly
        calibrator's sample_size grows and conservative bounds relax.

        Args:
            trade: Completed trade.
            original_signal: Original signal that triggered the trade.
        """
        try:
            from polytrader.signals.polymarket.strategies.base_strategy import TradeOutcome

            strategy_name = (
                original_signal.source if original_signal and original_signal.source
                else getattr(trade, "strategy_name", "unknown")
            )

            pnl = float(trade.pnl) if hasattr(trade, "pnl") else 0.0

            outcome = TradeOutcome(
                market_id=str(trade.market_id),
                outcome_id=str(getattr(trade, "outcome_id", "")),
                signal=original_signal,
                entry_price=float(trade.entry_price),
                exit_price=float(trade.exit_price) if hasattr(trade, "exit_price") else float(trade.entry_price),
                pnl=pnl,
                was_profitable=pnl > 0,
            )

            self.performance_tracker.record_trade_outcome(strategy_name, outcome)

            logger.info(
                "strategy_performance_recorded",
                strategy=strategy_name,
                pnl=f"${pnl:.2f}",
                was_profitable=pnl > 0,
            )

        except Exception as e:
            logger.error(
                "strategy_performance_recording_failed",
                error=str(e),
                exc_info=True,
            )

    def get_stats(self) -> dict:
        """Get outcome tracking statistics.

        Returns:
            Dict with outcome counts and status.
        """
        return {
            "total_outcomes_recorded": self._outcome_count,
            "edge_tracking_enabled": self.kelly_engine is not None,
            "ic_tracking_enabled": self.ic_outcome_store is not None,
            "performance_tracking_enabled": self.performance_tracker is not None,
        }


# Global instance (initialized by trading orchestrator)
_outcome_tracker: Optional[OutcomeTracker] = None


def initialize_outcome_tracker(
    kelly_engine=None, ic_outcome_store=None, performance_tracker=None,
) -> OutcomeTracker:
    """Initialize global outcome tracker.

    Args:
        kelly_engine: Kelly engine for Agent 10.
        ic_outcome_store: Outcome store for Agent 12.
        performance_tracker: Strategy performance tracker for Kelly calibrator.

    Returns:
        Initialized outcome tracker.
    """
    global _outcome_tracker
    _outcome_tracker = OutcomeTracker(
        kelly_engine=kelly_engine,
        ic_outcome_store=ic_outcome_store,
        performance_tracker=performance_tracker,
    )
    logger.info(
        "outcome_tracker_initialized",
        performance_tracking=performance_tracker is not None,
    )
    return _outcome_tracker


def get_outcome_tracker() -> Optional[OutcomeTracker]:
    """Get global outcome tracker instance.
    
    Returns:
        Outcome tracker or None if not initialized.
    """
    return _outcome_tracker
