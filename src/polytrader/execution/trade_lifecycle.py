"""
Trade lifecycle management.

Captures trade outcomes and triggers learning feedback for autonomous agents.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.data.storage.database import get_engine

logger = get_logger(__name__)


@dataclass
class TradeMetadata:
    """Metadata about a trade at entry."""

    strategy_name: str
    agent_name: str
    original_signal: Signal

    entry_timestamp: datetime
    entry_price: Decimal
    position_size: Decimal

    market_id: str
    outcome_id: str
    regime: Optional[str] = None


@dataclass
class PositionClosure:
    """Trade closure event with outcome."""

    metadata: TradeMetadata
    exit_timestamp: datetime
    exit_price: Decimal
    realized_pnl: Decimal
    was_profitable: bool


@dataclass
class TradeOutcome:
    """Complete trade outcome for learning."""

    trade_id: str
    strategy_name: str
    agent_name: str

    # Entry
    entry_timestamp: datetime
    entry_price: Decimal
    position_size: Decimal
    original_signal: Signal

    # Exit
    exit_timestamp: datetime
    exit_price: Decimal
    realized_pnl: Decimal
    return_pct: Decimal

    # Outcome
    was_profitable: bool
    hold_duration_hours: float

    # Context
    market_id: str
    outcome_id: str
    regime: Optional[str] = None


class TradeLifecycleManager:
    """Manages trade lifecycle and learning feedback."""

    def __init__(self):
        """Initialize trade lifecycle manager."""
        self.engine = get_engine()

        # Track open trades (trade_id -> metadata)
        self._open_trades: dict[str, TradeMetadata] = {}

    def on_trade_opened(
        self,
        trade_id: str,
        metadata: TradeMetadata,
    ) -> None:
        """Record trade opening.

        Args:
            trade_id: Unique trade identifier.
            metadata: Trade metadata.
        """
        self._open_trades[trade_id] = metadata

        logger.debug(
            "trade_opened",
            trade_id=trade_id,
            strategy=metadata.strategy_name,
            agent=metadata.agent_name,
        )

    def on_trade_closed(
        self,
        closure: PositionClosure,
    ) -> Optional[TradeOutcome]:
        """Handle trade closure and trigger learning.

        Args:
            closure: Position closure event.

        Returns:
            TradeOutcome if processed, None otherwise.
        """
        # Calculate outcome metrics
        hold_duration = (
            closure.exit_timestamp - closure.metadata.entry_timestamp
        )
        hold_duration_hours = hold_duration.total_seconds() / 3600

        return_pct = (
            (closure.exit_price - closure.metadata.entry_price)
            / closure.metadata.entry_price
            * Decimal("100")
        )

        outcome = TradeOutcome(
            trade_id=f"{closure.metadata.agent_name}_{closure.metadata.entry_timestamp.isoformat()}",
            strategy_name=closure.metadata.strategy_name,
            agent_name=closure.metadata.agent_name,
            entry_timestamp=closure.metadata.entry_timestamp,
            entry_price=closure.metadata.entry_price,
            position_size=closure.metadata.position_size,
            original_signal=closure.metadata.original_signal,
            exit_timestamp=closure.exit_timestamp,
            exit_price=closure.exit_price,
            realized_pnl=closure.realized_pnl,
            return_pct=return_pct,
            was_profitable=closure.was_profitable,
            hold_duration_hours=hold_duration_hours,
            market_id=closure.metadata.market_id,
            outcome_id=closure.metadata.outcome_id,
            regime=closure.metadata.regime,
        )

        # Persist outcome
        self._persist_outcome(outcome)

        # Trigger learning update
        self._trigger_learning_update(outcome)

        logger.info(
            "trade_outcome_captured",
            trade_id=outcome.trade_id,
            strategy=outcome.strategy_name,
            agent=outcome.agent_name,
            pnl=float(outcome.realized_pnl),
            return_pct=float(outcome.return_pct),
            profitable=outcome.was_profitable,
        )

        return outcome

    def _persist_outcome(self, outcome: TradeOutcome) -> None:
        """Persist trade outcome to database.

        Args:
            outcome: Trade outcome to persist.
        """
        with self.engine.connect() as conn:
            # Build metadata dict
            metadata_dict = {
                "trade_id": outcome.trade_id,
                "realized_pnl": str(outcome.realized_pnl),
                "return_pct": str(outcome.return_pct),
                "was_profitable": outcome.was_profitable,
                "hold_duration_hours": outcome.hold_duration_hours,
                "market_id": outcome.market_id,
                "outcome_id": outcome.outcome_id,
                "regime": outcome.regime,
                "signal_strength": outcome.original_signal.strength,
                "signal_direction": outcome.original_signal.direction.value,
            }

            # JSON serialize for PostgreSQL JSONB
            metadata_json = json.dumps(metadata_dict)

            # Record as a learning event
            conn.execute(
                text("""
                    INSERT INTO agent_learning_events (
                        agent_name, event_time, event_type, trigger_reason,
                        strategy_name, num_new_trades, performance_before, performance_after,
                        was_successful, metadata
                    ) VALUES (
                        :agent_name, :event_time, 'online_update', 'trade_outcome',
                        :strategy_name, 1, NULL, NULL,
                        TRUE, CAST(:metadata AS jsonb)
                    )
                """),
                {
                    "agent_name": outcome.agent_name,
                    "event_time": outcome.exit_timestamp,
                    "strategy_name": outcome.strategy_name,
                    "metadata": metadata_json,
                },
            )
            conn.commit()

    def _trigger_learning_update(self, outcome: TradeOutcome) -> None:
        """Trigger learning update for strategy.

        Args:
            outcome: Trade outcome.
        """
        try:
            # Get agent from registry
            from polytrader.agents.autonomous_registry import get_autonomous_agent_registry

            registry = get_autonomous_agent_registry()
            agent = registry.get_agent(outcome.agent_name)

            if not agent:
                logger.warning(
                    "agent_not_found_for_learning",
                    agent=outcome.agent_name,
                )
                return

            # Find matching strategy
            strategy = None
            for s in agent.strategies:
                if s.__class__.__name__ == outcome.strategy_name:
                    strategy = s
                    break

            if not strategy:
                logger.warning(
                    "strategy_not_found_for_learning",
                    agent=outcome.agent_name,
                    strategy=outcome.strategy_name,
                )
                return

            # Call update_state if available
            if hasattr(strategy, "update_state"):
                strategy.update_state(outcome)
                logger.debug(
                    "strategy_state_updated",
                    strategy=outcome.strategy_name,
                    agent=outcome.agent_name,
                )

            # Save agent state
            agent.save_state()

        except Exception as e:
            logger.error(
                "learning_update_failed",
                agent=outcome.agent_name,
                strategy=outcome.strategy_name,
                error=str(e),
                exc_info=True,
            )

    def get_recent_outcomes(
        self,
        agent_name: str,
        strategy_name: Optional[str] = None,
        limit: int = 100,
    ) -> list[TradeOutcome]:
        """Get recent trade outcomes for an agent.

        Args:
            agent_name: Agent name.
            strategy_name: Optional strategy filter.
            limit: Maximum number of outcomes to return.

        Returns:
            List of recent trade outcomes.
        """
        with self.engine.connect() as conn:
            if strategy_name:
                result = conn.execute(
                    text("""
                        SELECT * FROM agent_learning_events
                        WHERE agent_name = :agent_name
                          AND strategy_name = :strategy_name
                          AND event_type = 'online_update'
                          AND trigger_reason = 'trade_outcome'
                        ORDER BY event_time DESC
                        LIMIT :limit
                    """),
                    {
                        "agent_name": agent_name,
                        "strategy_name": strategy_name,
                        "limit": limit,
                    },
                )
            else:
                result = conn.execute(
                    text("""
                        SELECT * FROM agent_learning_events
                        WHERE agent_name = :agent_name
                          AND event_type = 'online_update'
                          AND trigger_reason = 'trade_outcome'
                        ORDER BY event_time DESC
                        LIMIT :limit
                    """),
                    {
                        "agent_name": agent_name,
                        "limit": limit,
                    },
                )

            outcomes = []
            for row in result.fetchall():
                row_dict = dict(row._mapping)
                metadata = row_dict.get("metadata", {}) or {}

                # Reconstruct outcome (simplified, some fields unavailable)
                outcome = TradeOutcome(
                    trade_id=metadata.get("trade_id", "unknown"),
                    strategy_name=row_dict["strategy_name"],
                    agent_name=row_dict["agent_name"],
                    entry_timestamp=row_dict["event_time"],  # Approximation
                    entry_price=Decimal("0"),  # Not stored
                    position_size=Decimal("0"),  # Not stored
                    original_signal=None,  # Not stored
                    exit_timestamp=row_dict["event_time"],
                    exit_price=Decimal("0"),  # Not stored
                    realized_pnl=Decimal(metadata.get("realized_pnl", "0")),
                    return_pct=Decimal(metadata.get("return_pct", "0")),
                    was_profitable=metadata.get("was_profitable", False),
                    hold_duration_hours=metadata.get("hold_duration_hours", 0.0),
                    market_id=metadata.get("market_id", ""),
                    outcome_id=metadata.get("outcome_id", ""),
                    regime=metadata.get("regime"),
                )
                outcomes.append(outcome)

            return outcomes


# Global singleton
_trade_lifecycle_manager: Optional[TradeLifecycleManager] = None


def get_trade_lifecycle_manager() -> TradeLifecycleManager:
    """Get global trade lifecycle manager singleton.

    Returns:
        TradeLifecycleManager instance.
    """
    global _trade_lifecycle_manager
    if _trade_lifecycle_manager is None:
        _trade_lifecycle_manager = TradeLifecycleManager()
    return _trade_lifecycle_manager
