"""
Real-time statistical arbitrage detector.

Monitors WebSocket price updates and detects arbitrage opportunities
in real-time when outcome prices don't sum to 1.0.

Enhanced with E2E latency tracking for performance measurement.
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable, Optional, Awaitable
import uuid

from polytrader.core.latency_tracker import get_e2e_latency_tracker
from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


@dataclass
class ArbitrageOpportunity:
    """Detected arbitrage opportunity."""

    market_id: str
    total_price: Decimal
    deviation: Decimal
    direction: SignalDirection
    outcomes: dict[str, Decimal]  # outcome_id -> price
    detected_at: datetime
    urgency: str = "HIGH"

    # Latency tracking fields
    trace_id: Optional[str] = None
    """E2E trace ID for latency measurement (from WebSocket to execution)."""

    entry_timestamp_ns: Optional[int] = None
    """Nanosecond timestamp when price update was received (time.perf_counter_ns)."""

    server_timestamp: Optional[datetime] = None
    """Timestamp from WebSocket server (for external latency calculation)."""


@dataclass
class MarketPriceState:
    """Tracks current prices for all outcomes in a market."""

    market_id: str
    outcome_prices: dict[str, Decimal] = field(default_factory=dict)
    last_update: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    outcome_count: int = 0  # Expected number of outcomes


class RealtimeArbitrageDetector:
    """Real-time detector for statistical arbitrage opportunities.

    Monitors WebSocket price updates and immediately detects when
    outcome prices deviate from summing to 1.0.

    This bypasses the batch signal generation (60s) and cache (5min)
    to capture ephemeral arbitrage opportunities.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        min_deviation: Decimal = Decimal("0.003"),  # 0.3% minimum
        min_outcomes: int = 2,
        cooldown_seconds: float = 5.0,  # Prevent signal spam
        on_opportunity: Optional[Callable[[ArbitrageOpportunity], Awaitable[None]]] = None,
    ) -> None:
        """Initialize the real-time arbitrage detector.

        Args:
            database: Database instance for loading outcome metadata.
            min_deviation: Minimum price sum deviation to trigger (default 0.3%).
            min_outcomes: Minimum outcomes required for detection.
            cooldown_seconds: Minimum seconds between signals for same market.
            on_opportunity: Async callback when opportunity detected.
        """
        self.database = database or get_database()
        self.min_deviation = min_deviation
        self.min_outcomes = min_outcomes
        self.cooldown_seconds = cooldown_seconds
        self.on_opportunity = on_opportunity

        # In-memory state: market_id -> MarketPriceState
        self._market_states: dict[str, MarketPriceState] = {}

        # Track last signal time per market to avoid spam
        self._last_signal_time: dict[str, datetime] = {}

        # Statistics
        self._opportunities_detected = 0
        self._price_updates_processed = 0

        logger.info(
            "realtime_arbitrage_detector_initialized",
            min_deviation=str(min_deviation),
            min_outcomes=min_outcomes,
            cooldown_seconds=cooldown_seconds,
        )

    async def on_price_update(
        self,
        data: dict,
        entry_timestamp_ns: Optional[int] = None,
    ) -> Optional[ArbitrageOpportunity]:
        """Handle a price update from WebSocket.

        Args:
            data: Price update with keys: market, outcome_id, price, timestamp
            entry_timestamp_ns: Optional entry timestamp from caller (time.perf_counter_ns).
                               If not provided, captured here.

        Returns:
            ArbitrageOpportunity if detected, None otherwise.
        """
        # Capture entry timestamp for latency tracking
        if entry_timestamp_ns is None:
            entry_timestamp_ns = time.perf_counter_ns()

        self._price_updates_processed += 1

        market_id = data.get("market")
        outcome_id = data.get("outcome_id")
        price = data.get("price")

        # Reject hex market IDs (condition_id format) - must be canonicalized first
        # Hex IDs cannot be used as foreign keys and indicate the market hasn't been discovered yet
        if market_id and str(market_id).strip().lower().startswith("0x"):
            logger.debug(
                "arbitrage_detector_skipped_hex_market_id",
                market_id=market_id[:42] if len(str(market_id)) > 42 else market_id,  # Log safely
                reason="Condition IDs must be canonicalized to numeric market ID before trading"
            )
            return None

        # Parse server timestamp if available (for external latency calculation)
        server_timestamp = None
        if "timestamp" in data:
            try:
                # Polymarket sends ISO format timestamps
                ts = data["timestamp"]
                if isinstance(ts, str):
                    server_timestamp = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                elif isinstance(ts, (int, float)):
                    server_timestamp = datetime.fromtimestamp(ts / 1000, tz=timezone.utc)
            except (ValueError, TypeError):
                pass  # Ignore invalid timestamps

        if not all([market_id, outcome_id, price]):
            return None

        # Convert price to Decimal
        try:
            price_decimal = Decimal(str(price))
        except (ValueError, TypeError, ArithmeticError) as e:
            logger.warning(
                "invalid_price_format",
                market_id=market_id,
                outcome_id=outcome_id,
                price=price,
                error=str(e),
            )
            return None

        # Update in-memory state
        if market_id not in self._market_states:
            # Load outcome metadata for this market
            outcome_count = await self._load_market_outcomes(market_id)
            if outcome_count < self.min_outcomes:
                return None

            self._market_states[market_id] = MarketPriceState(
                market_id=market_id,
                outcome_count=outcome_count,
            )

        state = self._market_states[market_id]
        state.outcome_prices[outcome_id] = price_decimal
        state.last_update = datetime.now(timezone.utc)

        # Check if we have prices for all outcomes
        if len(state.outcome_prices) < state.outcome_count:
            # Not enough data yet
            return None

        # Check for arbitrage opportunity
        opportunity = self._check_arbitrage(state)

        if opportunity:
            # Check cooldown
            last_signal = self._last_signal_time.get(market_id)
            if last_signal:
                elapsed = (datetime.now(timezone.utc) - last_signal).total_seconds()
                if elapsed < self.cooldown_seconds:
                    logger.debug(
                        "arbitrage_cooldown_active",
                        market_id=market_id,
                        elapsed=elapsed,
                        cooldown=self.cooldown_seconds,
                    )
                    return None

            # Start E2E latency trace
            e2e_tracker = get_e2e_latency_tracker()
            trace_id = e2e_tracker.start_trace(
                path="arbitrage",
                metadata={
                    "market_id": market_id,
                    "deviation": str(opportunity.deviation),
                    "direction": opportunity.direction.value,
                },
            )

            # Record initial checkpoints
            e2e_tracker.checkpoint(
                trace_id, "websocket_received", timestamp_ns=entry_timestamp_ns
            )
            e2e_tracker.checkpoint(trace_id, "arbitrage_detected")

            # Attach latency tracking to opportunity
            opportunity.trace_id = trace_id
            opportunity.entry_timestamp_ns = entry_timestamp_ns
            opportunity.server_timestamp = server_timestamp

            self._last_signal_time[market_id] = datetime.now(timezone.utc)
            self._opportunities_detected += 1

            # Calculate external latency if server timestamp available
            external_latency_ms = None
            if server_timestamp:
                external_latency_ms = (
                    datetime.now(timezone.utc) - server_timestamp
                ).total_seconds() * 1000

            logger.info(
                "realtime_arbitrage_detected",
                market_id=market_id,
                deviation=str(opportunity.deviation),
                direction=opportunity.direction.value,
                total_price=str(opportunity.total_price),
                outcomes=len(opportunity.outcomes),
                trace_id=trace_id,
                external_latency_ms=round(external_latency_ms, 2) if external_latency_ms else None,
            )

            # Call callback if set
            if self.on_opportunity:
                try:
                    e2e_tracker.checkpoint(trace_id, "callback_invoked")
                    await self.on_opportunity(opportunity)
                except Exception as e:
                    logger.error(
                        "arbitrage_callback_failed",
                        market_id=market_id,
                        trace_id=trace_id,
                        error=str(e),
                    )

            return opportunity

        return None

    def _check_arbitrage(self, state: MarketPriceState) -> Optional[ArbitrageOpportunity]:
        """Check if current prices indicate arbitrage opportunity.

        Args:
            state: Current price state for the market.

        Returns:
            ArbitrageOpportunity if deviation exceeds threshold, None otherwise.
        """
        # Calculate total price sum
        total_price = sum(state.outcome_prices.values())

        # Calculate deviation from 1.0
        deviation = abs(total_price - Decimal("1.0"))

        if deviation < self.min_deviation:
            return None

        # Determine direction
        if total_price < Decimal("1.0"):
            # Underpriced - BUY opportunity
            direction = SignalDirection.LONG
        else:
            # Overpriced - SELL opportunity
            direction = SignalDirection.SHORT

        return ArbitrageOpportunity(
            market_id=state.market_id,
            total_price=total_price,
            deviation=deviation,
            direction=direction,
            outcomes=dict(state.outcome_prices),
            detected_at=datetime.now(timezone.utc),
            urgency="HIGH",
        )

    async def _load_market_outcomes(self, market_id: str) -> int:
        """Load outcome count for a market from database.

        Args:
            market_id: Market ID to load.

        Returns:
            Number of outcomes for the market.
        """
        try:
            from polytrader.data.storage.repositories import OutcomeRepository

            with self.database.session() as session:
                repo = OutcomeRepository(session)
                outcomes = repo.get_by_market(market_id)

                # Pre-populate prices if available
                if market_id not in self._market_states:
                    self._market_states[market_id] = MarketPriceState(
                        market_id=market_id,
                        outcome_count=len(outcomes),
                    )

                state = self._market_states[market_id]
                for outcome in outcomes:
                    if outcome.price and outcome.price > 0:
                        state.outcome_prices[outcome.id] = outcome.price

                return len(outcomes)

        except Exception as e:
            logger.warning(
                "load_market_outcomes_failed",
                market_id=market_id,
                error=str(e),
            )
            return 0

    def create_signal_from_opportunity(
        self,
        opportunity: ArbitrageOpportunity,
    ) -> Signal:
        """Create a Signal from an arbitrage opportunity.

        Args:
            opportunity: Detected arbitrage opportunity.

        Returns:
            Signal ready for execution.
        """
        # Pick the best outcome to trade
        if opportunity.direction == SignalDirection.LONG:
            # Buy the highest-priced outcome
            best_outcome_id = max(
                opportunity.outcomes.keys(),
                key=lambda k: opportunity.outcomes[k]
            )
        else:
            # Sell the lowest-priced outcome (most overpriced)
            best_outcome_id = min(
                opportunity.outcomes.keys(),
                key=lambda k: opportunity.outcomes[k] if opportunity.outcomes[k] > 0 else Decimal("1.0")
            )

        # Calculate strength and confidence
        # Higher deviation = stronger signal
        strength = min(1.0, 0.10 + float(opportunity.deviation) * 10.0)

        metadata = {
            "total_price": str(opportunity.total_price),
            "deviation": str(opportunity.deviation),
            "num_outcomes": str(len(opportunity.outcomes)),
            "urgency": opportunity.urgency,
            "detection_type": "realtime",
            "detected_at": opportunity.detected_at.isoformat(),
        }

        # Include latency tracking info if available
        if opportunity.trace_id:
            metadata["trace_id"] = opportunity.trace_id
        if opportunity.entry_timestamp_ns:
            metadata["entry_timestamp_ns"] = str(opportunity.entry_timestamp_ns)

        return Signal(
            market_id=opportunity.market_id,
            outcome_id=best_outcome_id,
            direction=opportunity.direction,
            strength=strength,
            source="realtime_statistical_arbitrage",
            metadata=metadata,
        )

    def get_stats(self) -> dict:
        """Get detector statistics.

        Returns:
            Dict with detection statistics.
        """
        return {
            "opportunities_detected": self._opportunities_detected,
            "price_updates_processed": self._price_updates_processed,
            "markets_tracked": len(self._market_states),
            "min_deviation": str(self.min_deviation),
        }

    def clear_state(self) -> None:
        """Clear all in-memory state."""
        self._market_states.clear()
        self._last_signal_time.clear()
        logger.info("realtime_arbitrage_detector_state_cleared")
