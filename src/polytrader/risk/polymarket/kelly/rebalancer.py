"""
Rebalancer and scheduler for Kelly bet sizing.

Determines when to recalculate bet sizes based on triggers:
- New high-edge signals
- Time-based rebalancing
- Bankroll changes
- Hysteresis to prevent over-churn
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet

logger = get_logger(__name__)


@dataclass
class RebalanceTrigger:
    """Represents a rebalancing trigger."""

    trigger_type: str
    """Type of trigger (e.g., 'time', 'bankroll', 'signal', 'settlement')."""
    
    reason: str
    """Human-readable reason for rebalance."""
    
    timestamp: datetime
    """When the trigger occurred."""


class Rebalancer:
    """Manage rebalancing triggers and scheduling.
    
    Prevents over-churn by using hysteresis and minimum time intervals.
    """

    def __init__(self, config: KellyConfig):
        """Initialize rebalancer.
        
        Args:
            config: Kelly configuration.
        """
        self.config = config
        self._last_rebalance: Optional[datetime] = None
        self._last_bankroll: Optional[Decimal] = None
        self._min_rebalance_interval = timedelta(seconds=60)  # Minimum 1 minute between rebalances

    def should_rebalance(
        self,
        new_signal_edge: Optional[float] = None,
        current_bankroll: Optional[Decimal] = None,
        active_bets: Optional[list[ActiveBet]] = None,
        settled_bet_ids: Optional[list[str]] = None,
    ) -> tuple[bool, Optional[RebalanceTrigger]]:
        """Check if rebalancing should occur.
        
        Args:
            new_signal_edge: Edge of new signal (if any).
            current_bankroll: Current bankroll.
            active_bets: Current active bets.
            settled_bet_ids: List of recently settled bet IDs.
        
        Returns:
            Tuple of (should_rebalance, trigger).
        """
        now = datetime.now(timezone.utc)
        
        # Check minimum interval (hysteresis)
        if self._last_rebalance:
            time_since_last = now - self._last_rebalance
            if time_since_last < self._min_rebalance_interval:
                return False, None
        
        # 1. Check for settled bets
        if settled_bet_ids:
            return True, RebalanceTrigger(
                trigger_type="settlement",
                reason=f"Settled bets: {', '.join(settled_bet_ids)}",
                timestamp=now,
            )
        
        # 2. Check for high-edge new signal
        if new_signal_edge is not None:
            min_edge = self.config.min_edge_threshold
            if new_signal_edge > min_edge * 2:  # Signal with 2x minimum edge
                return True, RebalanceTrigger(
                    trigger_type="signal",
                    reason=f"High-edge signal: {new_signal_edge:.4f}",
                    timestamp=now,
                )
        
        # 3. Check bankroll change
        if current_bankroll is not None and self._last_bankroll is not None:
            if current_bankroll > 0:
                change = abs(
                    float((current_bankroll - self._last_bankroll) / self._last_bankroll)
                )
                threshold = self.config.bankroll_change_threshold
                
                if change >= threshold:
                    return True, RebalanceTrigger(
                        trigger_type="bankroll",
                        reason=f"Bankroll changed by {change:.2%}",
                        timestamp=now,
                    )
        
        # 4. Check time-based rebalancing
        if self._last_rebalance:
            interval = timedelta(seconds=self.config.rebalance_interval_seconds)
            if now - self._last_rebalance >= interval:
                return True, RebalanceTrigger(
                    trigger_type="time",
                    reason=f"Time-based rebalance (interval: {interval})",
                    timestamp=now,
                )
        
        return False, None

    def record_rebalance(
        self,
        bankroll: Optional[Decimal] = None,
        trigger: Optional[RebalanceTrigger] = None,
    ) -> None:
        """Record that a rebalance occurred.
        
        Args:
            bankroll: Current bankroll (to track for next change detection).
            trigger: Rebalance trigger.
        """
        self._last_rebalance = datetime.now(timezone.utc)
        
        if bankroll is not None:
            self._last_bankroll = bankroll
        
        if trigger:
            logger.debug(
                "rebalance_recorded",
                trigger_type=trigger.trigger_type,
                reason=trigger.reason,
            )

    def reset(self) -> None:
        """Reset rebalancer state."""
        self._last_rebalance = None
        self._last_bankroll = None

    def get_time_until_next_rebalance(self) -> Optional[timedelta]:
        """Get time until next scheduled rebalance.
        
        Returns:
            Time until next rebalance or None if not scheduled.
        """
        if not self._last_rebalance:
            return None
        
        interval = timedelta(seconds=self.config.rebalance_interval_seconds)
        next_rebalance = self._last_rebalance + interval
        now = datetime.now(timezone.utc)
        
        if next_rebalance > now:
            return next_rebalance - now
        
        return timedelta(0)  # Overdue

    def should_rebalance_for_settlement(
        self, settled_bet_ids: list[str]
    ) -> bool:
        """Check if settlement of bets should trigger rebalance.
        
        Args:
            settled_bet_ids: List of settled bet IDs.
        
        Returns:
            True if should rebalance.
        """
        return len(settled_bet_ids) > 0
