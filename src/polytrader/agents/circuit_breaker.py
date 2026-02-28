"""
Circuit breaker for agent safety.

Monitors agent performance and triggers emergency stops when risk thresholds are exceeded.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from sqlalchemy import text

from polytrader.agents.autonomous_agent import AutonomousAgent
from polytrader.core.logging import get_logger
from polytrader.data.storage.database import get_engine

logger = get_logger(__name__)


class CircuitBreakerTrigger(str, Enum):
    """Circuit breaker trigger types."""

    CONSECUTIVE_LOSSES = "consecutive_losses"
    MAX_DRAWDOWN = "max_drawdown"
    DIVERGENCE = "divergence"
    MANUAL = "manual"


@dataclass
class CircuitBreakerConfig:
    """Configuration for circuit breaker."""

    # Loss limits
    max_consecutive_losses: int = 5
    max_consecutive_losses_live: int = 10  # More lenient for live agents

    # Drawdown limits
    max_drawdown_pct: Decimal = Decimal("15.0")  # Warning level
    max_drawdown_pct_critical: Decimal = Decimal("20.0")  # Auto-stop

    # Divergence limits (live vs backtest performance)
    max_divergence_pct: Decimal = Decimal("50.0")

    # Auto-close settings
    auto_close_after_hours: int = 24  # Auto-close breaker after this time if resolved


@dataclass
class CircuitBreakerEvent:
    """Circuit breaker event."""

    agent_name: str
    trigger_time: datetime
    trigger_type: CircuitBreakerTrigger
    trigger_value: Decimal
    threshold_value: Decimal

    breaker_opened: bool = True
    breaker_closed_time: Optional[datetime] = None
    auto_closed: bool = False

    trades_halted: int = 0
    capital_protected: Decimal = Decimal("0")

    resolution_action: Optional[str] = None
    resolved_by: Optional[str] = None
    resolution_notes: Optional[str] = None


class AgentCircuitBreaker:
    """Circuit breaker for agent safety."""

    def __init__(self, config: Optional[CircuitBreakerConfig] = None):
        """Initialize circuit breaker.

        Args:
            config: Circuit breaker configuration.
        """
        self.config = config or CircuitBreakerConfig()
        self.engine = get_engine()

        # Track open breakers in memory (agent_name -> event)
        self._open_breakers: dict[str, CircuitBreakerEvent] = {}

    def check_agent(self, agent: AutonomousAgent) -> Optional[CircuitBreakerEvent]:
        """Check if agent should trigger circuit breaker.

        Args:
            agent: Agent to check.

        Returns:
            CircuitBreakerEvent if triggered, None otherwise.
        """
        # Check consecutive losses
        if agent.metrics.consecutive_losses >= self.config.max_consecutive_losses:
            return self._trigger_breaker(
                agent=agent,
                trigger_type=CircuitBreakerTrigger.CONSECUTIVE_LOSSES,
                trigger_value=Decimal(str(agent.metrics.consecutive_losses)),
                threshold_value=Decimal(str(self.config.max_consecutive_losses)),
            )

        # Check max drawdown (critical)
        if agent.metrics.current_drawdown_pct >= self.config.max_drawdown_pct_critical:
            return self._trigger_breaker(
                agent=agent,
                trigger_type=CircuitBreakerTrigger.MAX_DRAWDOWN,
                trigger_value=agent.metrics.current_drawdown_pct,
                threshold_value=self.config.max_drawdown_pct_critical,
            )

        return None

    def _trigger_breaker(
        self,
        agent: AutonomousAgent,
        trigger_type: CircuitBreakerTrigger,
        trigger_value: Decimal,
        threshold_value: Decimal,
    ) -> CircuitBreakerEvent:
        """Trigger circuit breaker for agent.

        Args:
            agent: Agent to halt.
            trigger_type: Type of trigger.
            trigger_value: Actual value that triggered breaker.
            threshold_value: Threshold that was exceeded.

        Returns:
            CircuitBreakerEvent.
        """
        event = CircuitBreakerEvent(
            agent_name=agent.name,
            trigger_time=datetime.now(timezone.utc),
            trigger_type=trigger_type,
            trigger_value=trigger_value,
            threshold_value=threshold_value,
            breaker_opened=True,
            capital_protected=agent.allocated_capital,
        )

        # Pause agent
        agent.pause(f"Circuit breaker: {trigger_type.value}")

        # Store event
        self._open_breakers[agent.name] = event
        self._persist_event(event)

        logger.critical(
            "circuit_breaker_triggered",
            agent=agent.name,
            trigger=trigger_type.value,
            trigger_value=float(trigger_value),
            threshold=float(threshold_value),
        )

        return event

    def close_breaker(
        self,
        agent_name: str,
        resolution_action: str,
        resolved_by: str,
        resolution_notes: Optional[str] = None,
        auto_closed: bool = False,
    ) -> bool:
        """Close circuit breaker for agent.

        Args:
            agent_name: Name of agent.
            resolution_action: Action taken to resolve (e.g., 'auto_retire', 'manual_fix').
            resolved_by: Who resolved it.
            resolution_notes: Optional notes.
            auto_closed: Whether automatically closed.

        Returns:
            True if breaker was open and closed, False otherwise.
        """
        if agent_name not in self._open_breakers:
            logger.warning(
                "circuit_breaker_not_open",
                agent=agent_name,
            )
            return False

        event = self._open_breakers[agent_name]
        event.breaker_opened = False
        event.breaker_closed_time = datetime.now(timezone.utc)
        event.auto_closed = auto_closed
        event.resolution_action = resolution_action
        event.resolved_by = resolved_by
        event.resolution_notes = resolution_notes

        # Update database
        self._update_event(event)

        # Remove from open breakers
        del self._open_breakers[agent_name]

        logger.info(
            "circuit_breaker_closed",
            agent=agent_name,
            resolution=resolution_action,
            resolved_by=resolved_by,
        )

        return True

    def is_breaker_open(self, agent_name: str) -> bool:
        """Check if circuit breaker is open for agent.

        Args:
            agent_name: Name of agent.

        Returns:
            True if breaker is open, False otherwise.
        """
        return agent_name in self._open_breakers

    def get_open_breaker(self, agent_name: str) -> Optional[CircuitBreakerEvent]:
        """Get open circuit breaker event for agent.

        Args:
            agent_name: Name of agent.

        Returns:
            CircuitBreakerEvent if open, None otherwise.
        """
        return self._open_breakers.get(agent_name)

    def list_open_breakers(self) -> list[CircuitBreakerEvent]:
        """List all open circuit breakers.

        Returns:
            List of open circuit breaker events.
        """
        return list(self._open_breakers.values())

    def _persist_event(self, event: CircuitBreakerEvent) -> None:
        """Persist circuit breaker event to database.

        Args:
            event: Event to persist.
        """
        with self.engine.connect() as conn:
            conn.execute(
                text("""
                    INSERT INTO circuit_breaker_events (
                        agent_name, trigger_time, trigger_type, trigger_value,
                        threshold_value, breaker_opened, breaker_closed_time,
                        auto_closed, trades_halted, capital_protected,
                        resolution_action, resolved_by, resolution_notes
                    ) VALUES (
                        :agent_name, :trigger_time, :trigger_type, :trigger_value,
                        :threshold_value, :breaker_opened, :breaker_closed_time,
                        :auto_closed, :trades_halted, :capital_protected,
                        :resolution_action, :resolved_by, :resolution_notes
                    )
                """),
                {
                    "agent_name": event.agent_name,
                    "trigger_time": event.trigger_time,
                    "trigger_type": event.trigger_type.value,
                    "trigger_value": event.trigger_value,
                    "threshold_value": event.threshold_value,
                    "breaker_opened": event.breaker_opened,
                    "breaker_closed_time": event.breaker_closed_time,
                    "auto_closed": event.auto_closed,
                    "trades_halted": event.trades_halted,
                    "capital_protected": event.capital_protected,
                    "resolution_action": event.resolution_action,
                    "resolved_by": event.resolved_by,
                    "resolution_notes": event.resolution_notes,
                },
            )
            conn.commit()

    def _update_event(self, event: CircuitBreakerEvent) -> None:
        """Update circuit breaker event in database.

        Args:
            event: Event to update.
        """
        with self.engine.connect() as conn:
            conn.execute(
                text("""
                    UPDATE circuit_breaker_events
                    SET breaker_opened = :breaker_opened,
                        breaker_closed_time = :breaker_closed_time,
                        auto_closed = :auto_closed,
                        resolution_action = :resolution_action,
                        resolved_by = :resolved_by,
                        resolution_notes = :resolution_notes
                    WHERE agent_name = :agent_name
                      AND trigger_time = :trigger_time
                      AND breaker_closed_time IS NULL
                """),
                {
                    "agent_name": event.agent_name,
                    "trigger_time": event.trigger_time,
                    "breaker_opened": event.breaker_opened,
                    "breaker_closed_time": event.breaker_closed_time,
                    "auto_closed": event.auto_closed,
                    "resolution_action": event.resolution_action,
                    "resolved_by": event.resolved_by,
                    "resolution_notes": event.resolution_notes,
                },
            )
            conn.commit()

    def load_open_breakers(self) -> None:
        """Load open circuit breakers from database on startup."""
        with self.engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT * FROM circuit_breaker_events
                    WHERE breaker_opened = TRUE
                      AND breaker_closed_time IS NULL
                    ORDER BY trigger_time DESC
                """)
            )

            for row in result.fetchall():
                row_dict = dict(row._mapping)
                event = CircuitBreakerEvent(
                    agent_name=row_dict["agent_name"],
                    trigger_time=row_dict["trigger_time"],
                    trigger_type=CircuitBreakerTrigger(row_dict["trigger_type"]),
                    trigger_value=row_dict["trigger_value"],
                    threshold_value=row_dict["threshold_value"],
                    breaker_opened=row_dict["breaker_opened"],
                    breaker_closed_time=row_dict["breaker_closed_time"],
                    auto_closed=row_dict["auto_closed"],
                    trades_halted=row_dict["trades_halted"] or 0,
                    capital_protected=row_dict["capital_protected"] or Decimal("0"),
                    resolution_action=row_dict["resolution_action"],
                    resolved_by=row_dict["resolved_by"],
                    resolution_notes=row_dict["resolution_notes"],
                )
                self._open_breakers[event.agent_name] = event

        logger.info(
            "circuit_breakers_loaded",
            open_breakers=len(self._open_breakers),
        )
