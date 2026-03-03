"""
Maximum Drawdown Protection.

Implements hard stop-loss at maximum drawdown threshold as recommended by Nassim Taleb.
When drawdown exceeds threshold, automatically closes all positions and enters cooldown period.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Position

logger = get_logger(__name__)

# Database keys for persistent state
DRAWDOWN_STATE_KEY = "drawdown_protection_state"


class DrawdownStatus(str, Enum):
    """Drawdown protection status."""

    NORMAL = "normal"
    """Normal operation, no drawdown protection active."""

    WARNING = "warning"
    """Drawdown approaching threshold, reduce positions."""

    BREACHED = "breached"
    """Maximum drawdown breached, positions closed, cooldown active."""

    COOLDOWN = "cooldown"
    """Cooldown period after breach, no new positions allowed."""

    RECOVERED = "recovered"
    """Recovered from drawdown, normal operation resumed."""


@dataclass
class DrawdownState:
    """Current drawdown protection state."""

    status: DrawdownStatus
    """Current protection status."""

    peak_equity: Decimal
    """Peak equity value (highest equity seen)."""

    current_equity: Decimal
    """Current equity value."""

    current_drawdown: float
    """Current drawdown as fraction [0.0, 1.0]."""

    max_drawdown_threshold: float
    """Maximum drawdown threshold (e.g., 0.20 for 20%)."""

    breach_time: Optional[datetime]
    """Time when drawdown was breached (if breached)."""

    cooldown_end_time: Optional[datetime]
    """Time when cooldown period ends (if in cooldown)."""

    positions_closed: bool
    """Whether positions were closed due to breach."""

    recovery_threshold: float
    """Recovery threshold (e.g., 0.15 for 15% - must recover to this before resuming)."""


class DrawdownProtection:
    """Maximum drawdown protection with hard stop-loss.
    
    Implements Taleb's recommendation for hard stop-loss at maximum drawdown:
    - Tracks peak equity and current drawdown
    - Closes all positions when drawdown exceeds threshold
    - Enforces cooldown period after breach
    - Requires recovery before resuming trading
    """

    # Maximum cooldown duration (prevents infinite extension)
    MAX_COOLDOWN_HOURS = 168  # 7 days maximum cooldown

    def __init__(
        self,
        max_drawdown_threshold: float = 0.20,  # 20% default
        hard_stop_threshold: float = 0.25,  # 25% hard stop (above max)
        cooldown_hours: int = 24,  # 24 hour cooldown after breach
        recovery_threshold: float = 0.15,  # Must recover to 15% before resuming
        warning_threshold: float = 0.15,  # Warning at 15% drawdown
        database: Any = None,  # Optional database for state persistence
        max_cooldown_hours: Optional[int] = None,  # Maximum cooldown duration
    ):
        """Initialize drawdown protection.

        Args:
            max_drawdown_threshold: Maximum drawdown threshold (e.g., 0.20 for 20%).
            hard_stop_threshold: Hard stop threshold (e.g., 0.25 for 25%).
            cooldown_hours: Hours to wait after breach before allowing new positions.
            recovery_threshold: Drawdown must recover to this level before resuming.
            warning_threshold: Warning threshold (e.g., 0.15 for 15%).
            database: Optional database instance for state persistence.
                     If provided, state survives restarts.
            max_cooldown_hours: Maximum cooldown duration in hours (default: 168 = 7 days).
                               Prevents indefinite cooldown extension.
        """
        self.max_drawdown_threshold = max_drawdown_threshold
        self.hard_stop_threshold = hard_stop_threshold
        self.cooldown_hours = cooldown_hours
        self.recovery_threshold = recovery_threshold
        self.warning_threshold = warning_threshold
        self._database = database
        self.max_cooldown_hours = max_cooldown_hours or self.MAX_COOLDOWN_HOURS

        # State tracking (initialized to defaults, then loaded from DB if available)
        self._peak_equity: Optional[Decimal] = None
        self._breach_time: Optional[datetime] = None
        self._cooldown_end_time: Optional[datetime] = None
        self._positions_closed: bool = False
        self._equity_history: list[tuple[datetime, Decimal]] = []

        # CRITICAL: Load persisted state from database on startup
        # This ensures we remember drawdown breaches and cooldowns across restarts
        if self._database:
            self._load_state_from_db()

    def _load_state_from_db(self) -> None:
        """Load persisted state from database.

        CRITICAL: This ensures we remember:
        - Peak equity (prevents artificial reset on restart)
        - Breach time (prevents bypassing cooldown via restart)
        - Cooldown end time (enforces cooldown across restarts)
        - Positions closed flag (prevents double-closure)
        """
        try:
            from polytrader.data.storage.repositories import SystemStateRepository

            with self._database.session() as session:
                repo = SystemStateRepository(session)
                state_json = repo.get(DRAWDOWN_STATE_KEY)

                if state_json:
                    state = json.loads(state_json)

                    # Restore peak equity
                    if state.get("peak_equity"):
                        self._peak_equity = Decimal(state["peak_equity"])

                    # Restore breach time
                    if state.get("breach_time"):
                        self._breach_time = datetime.fromisoformat(state["breach_time"])

                    # Restore cooldown end time
                    if state.get("cooldown_end_time"):
                        self._cooldown_end_time = datetime.fromisoformat(state["cooldown_end_time"])

                    # Restore positions closed flag
                    self._positions_closed = state.get("positions_closed", False)

                    logger.info(
                        "drawdown_state_loaded_from_db",
                        peak_equity=str(self._peak_equity) if self._peak_equity else None,
                        breach_time=str(self._breach_time) if self._breach_time else None,
                        cooldown_end_time=str(self._cooldown_end_time) if self._cooldown_end_time else None,
                        positions_closed=self._positions_closed,
                    )
                else:
                    logger.info("drawdown_state_no_persisted_state", message="Starting fresh")

        except Exception as e:
            logger.error(
                "drawdown_state_load_failed",
                error=str(e),
                exc_info=True,
                message="Starting with default state - may have lost drawdown memory",
            )

    def _save_state_to_db(self) -> None:
        """Save current state to database for persistence across restarts."""
        if not self._database:
            return

        try:
            from polytrader.data.storage.repositories import SystemStateRepository

            with self._database.session() as session:
                repo = SystemStateRepository(session)

                state = {
                    "peak_equity": str(self._peak_equity) if self._peak_equity else None,
                    "breach_time": self._breach_time.isoformat() if self._breach_time else None,
                    "cooldown_end_time": self._cooldown_end_time.isoformat() if self._cooldown_end_time else None,
                    "positions_closed": self._positions_closed,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }

                repo.set(
                    key=DRAWDOWN_STATE_KEY,
                    value=json.dumps(state),
                    value_type="json",
                    description="Drawdown protection state - peak equity, breach time, cooldown",
                    updated_by="drawdown_protection",
                    metadata={"version": 1},
                )

                logger.debug(
                    "drawdown_state_saved_to_db",
                    peak_equity=str(self._peak_equity) if self._peak_equity else None,
                    breach_time=str(self._breach_time) if self._breach_time else None,
                    cooldown_end_time=str(self._cooldown_end_time) if self._cooldown_end_time else None,
                    positions_closed=self._positions_closed,
                )

        except Exception as e:
            logger.error(
                "drawdown_state_save_failed",
                error=str(e),
                exc_info=True,
                message="State not persisted - may lose drawdown memory on restart",
            )

    def update_equity(self, current_equity: Decimal) -> DrawdownState:
        """Update equity and check drawdown protection.
        
        Args:
            current_equity: Current account equity.
        
        Returns:
            DrawdownState with current protection status.
        """
        now = datetime.now(timezone.utc)

        # Update peak equity
        if self._peak_equity is None or current_equity > self._peak_equity:
            self._peak_equity = current_equity
            # Reset breach if we've recovered above peak
            if self._breach_time is not None:
                logger.info(
                    "drawdown_recovered_above_peak",
                    peak_equity=float(self._peak_equity),
                    current_equity=float(current_equity),
                )
                self._breach_time = None
                self._positions_closed = False

        # Calculate current drawdown
        if self._peak_equity and self._peak_equity > 0:
            current_drawdown = float((self._peak_equity - current_equity) / self._peak_equity)
        else:
            current_drawdown = 0.0

        # Record equity history
        self._equity_history.append((now, current_equity))
        if len(self._equity_history) > 1000:
            self._equity_history = self._equity_history[-1000:]

        # Determine status
        status = self._determine_status(current_drawdown, now)

        # Check if cooldown has expired
        if status == DrawdownStatus.COOLDOWN and self._cooldown_end_time:
            if now >= self._cooldown_end_time:
                # Check if recovered
                if current_drawdown <= self.recovery_threshold:
                    status = DrawdownStatus.RECOVERED
                    logger.info(
                        "drawdown_protection_recovered",
                        current_drawdown=current_drawdown,
                        recovery_threshold=self.recovery_threshold,
                    )
                else:
                    # Still in drawdown, extend cooldown (with max limit)
                    if self._breach_time:
                        max_cooldown_end = self._breach_time + timedelta(hours=self.max_cooldown_hours)
                        new_cooldown_end = now + timedelta(hours=self.cooldown_hours)

                        if new_cooldown_end > max_cooldown_end:
                            # Max cooldown reached - force recovery and log critical warning
                            logger.critical(
                                "drawdown_max_cooldown_reached",
                                current_drawdown=current_drawdown,
                                recovery_threshold=self.recovery_threshold,
                                max_cooldown_hours=self.max_cooldown_hours,
                                breach_time=str(self._breach_time),
                                message="Max cooldown duration reached. Forcing recovery status. "
                                        "MANUAL INTERVENTION MAY BE REQUIRED.",
                            )
                            status = DrawdownStatus.RECOVERED
                        else:
                            self._cooldown_end_time = new_cooldown_end
                            logger.warning(
                                "drawdown_cooldown_extended",
                                current_drawdown=current_drawdown,
                                recovery_threshold=self.recovery_threshold,
                                cooldown_remaining_hours=(max_cooldown_end - now).total_seconds() / 3600,
                            )
                    else:
                        # No breach time recorded (shouldn't happen), just extend
                        self._cooldown_end_time = now + timedelta(hours=self.cooldown_hours)
                        logger.warning(
                            "drawdown_cooldown_extended",
                            current_drawdown=current_drawdown,
                            recovery_threshold=self.recovery_threshold,
                        )

        # Check if hard stop breached
        if current_drawdown >= self.hard_stop_threshold:
            if not self._positions_closed:
                self._breach_time = now
                self._cooldown_end_time = now + timedelta(hours=self.cooldown_hours)
                self._positions_closed = True
                status = DrawdownStatus.BREACHED
                logger.critical(
                    "drawdown_hard_stop_breached",
                    current_drawdown=current_drawdown,
                    hard_stop_threshold=self.hard_stop_threshold,
                    peak_equity=float(self._peak_equity) if self._peak_equity else 0,
                    current_equity=float(current_equity),
                )

        # CRITICAL: Persist state to database after any updates
        # This ensures we remember drawdown state across restarts
        # Only save if database is configured (to avoid overhead in tests)
        if self._database:
            self._save_state_to_db()

        return DrawdownState(
            status=status,
            peak_equity=self._peak_equity or current_equity,
            current_equity=current_equity,
            current_drawdown=current_drawdown,
            max_drawdown_threshold=self.max_drawdown_threshold,
            breach_time=self._breach_time,
            cooldown_end_time=self._cooldown_end_time,
            positions_closed=self._positions_closed,
            recovery_threshold=self.recovery_threshold,
        )

    def _determine_status(
        self, current_drawdown: float, now: datetime
    ) -> DrawdownStatus:
        """Determine current protection status.
        
        Args:
            current_drawdown: Current drawdown.
            now: Current time.
        
        Returns:
            DrawdownStatus.
        """
        # Check if in cooldown
        if self._cooldown_end_time and now < self._cooldown_end_time:
            return DrawdownStatus.COOLDOWN

        # Check if breached
        if current_drawdown >= self.hard_stop_threshold:
            return DrawdownStatus.BREACHED

        # Check if at warning level
        if current_drawdown >= self.warning_threshold:
            return DrawdownStatus.WARNING

        # Check if recovered
        if self._breach_time is not None and current_drawdown <= self.recovery_threshold:
            return DrawdownStatus.RECOVERED

        # Normal operation
        return DrawdownStatus.NORMAL

    def should_close_positions(self, state: DrawdownState) -> bool:
        """Check if positions should be closed.
        
        Args:
            state: Current drawdown state.
        
        Returns:
            True if positions should be closed.
        """
        return (
            state.status == DrawdownStatus.BREACHED
            or state.current_drawdown >= self.hard_stop_threshold
        )

    def should_allow_new_positions(self, state: DrawdownState) -> bool:
        """Check if new positions are allowed.
        
        Args:
            state: Current drawdown state.
        
        Returns:
            True if new positions are allowed.
        """
        return state.status in [
            DrawdownStatus.NORMAL,
            DrawdownStatus.RECOVERED,
        ]

    def should_reduce_positions(self, state: DrawdownState) -> bool:
        """Check if positions should be reduced.
        
        Args:
            state: Current drawdown state.
        
        Returns:
            True if positions should be reduced.
        """
        return state.status == DrawdownStatus.WARNING

    def get_position_size_multiplier(self, state: DrawdownState) -> float:
        """Get position size multiplier based on drawdown state.
        
        Args:
            state: Current drawdown state.
        
        Returns:
            Multiplier [0.0, 1.0] for position sizing.
        """
        if state.status == DrawdownStatus.BREACHED or state.status == DrawdownStatus.COOLDOWN:
            return 0.0  # No new positions

        if state.status == DrawdownStatus.WARNING:
            # Reduce positions proportionally
            # At warning threshold, reduce by 50%
            # At max threshold, reduce by 90%
            reduction = (state.current_drawdown - self.warning_threshold) / (
                self.max_drawdown_threshold - self.warning_threshold
            )
            reduction = max(0.0, min(1.0, reduction))
            return max(0.1, 1.0 - (reduction * 0.9))  # 10% to 100% of normal size

        return 1.0  # Normal sizing

    def reset(self) -> None:
        """Reset drawdown protection state.

        Use with caution - only for testing or manual intervention.
        """
        self._peak_equity = None
        self._breach_time = None
        self._cooldown_end_time = None
        self._positions_closed = False
        # Persist reset to database so state survives restarts
        if self._database:
            self._save_state_to_db()
        logger.warning("drawdown_protection_reset")
