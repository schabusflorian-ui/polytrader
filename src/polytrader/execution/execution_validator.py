"""
Execution validator for realistic order pricing.

Validates signals against actual orderbook prices before order creation.
Ensures edge remains positive after accounting for spread and execution costs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.types import SignalDirection
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.repositories import OrderbookSnapshotRepository

logger = get_logger(__name__)


@dataclass
class ExecutionEstimate:
    """Estimate of execution price and costs."""

    execution_price: Decimal
    """Price at which order would execute (best_ask for BUY, best_bid for SELL)."""

    spread: Decimal
    """Current bid-ask spread."""

    spread_cost_pct: float
    """Spread cost as percentage of execution price."""

    available_liquidity: Decimal
    """Available liquidity at execution price."""

    orderbook_age_seconds: float
    """Age of orderbook snapshot in seconds."""

    is_stale: bool
    """Whether orderbook data is too old to trust."""


@dataclass
class ValidationResult:
    """Result of execution validation."""

    is_valid: bool
    """Whether the signal passes execution validation."""

    rejection_reason: Optional[str]
    """Reason for rejection if not valid."""

    execution_price: Optional[Decimal]
    """Validated execution price if valid."""

    gross_edge_pct: Optional[float]
    """Gross edge percentage (before costs)."""

    net_edge_pct: Optional[float]
    """Net edge percentage (after spread/fees)."""

    spread_cost_pct: Optional[float]
    """Spread cost as percentage."""

    fee_cost_pct: Optional[float]
    """Fee cost as percentage (2.5% default)."""

    @classmethod
    def reject(cls, reason: str) -> "ValidationResult":
        """Create a rejection result."""
        return cls(
            is_valid=False,
            rejection_reason=reason,
            execution_price=None,
            gross_edge_pct=None,
            net_edge_pct=None,
            spread_cost_pct=None,
            fee_cost_pct=None,
        )

    @classmethod
    def accept(
        cls,
        execution_price: Decimal,
        gross_edge_pct: float,
        net_edge_pct: float,
        spread_cost_pct: float,
        fee_cost_pct: float,
    ) -> "ValidationResult":
        """Create an acceptance result."""
        return cls(
            is_valid=True,
            rejection_reason=None,
            execution_price=execution_price,
            gross_edge_pct=gross_edge_pct,
            net_edge_pct=net_edge_pct,
            spread_cost_pct=spread_cost_pct,
            fee_cost_pct=fee_cost_pct,
        )


class ExecutionValidator:
    """Validates signals against real orderbook prices.

    Ensures that after accounting for:
    - Spread (half-spread cost to cross)
    - Trading fees (2.5% default)
    - Slippage buffer

    The net edge is still positive and above threshold.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        min_net_edge_pct: float = 3.0,
        max_spread_pct: float = 10.0,
        max_orderbook_age_seconds: float = 30.0,
        fee_rate: float = 0.025,
        min_execution_price: float = 0.03,
        max_execution_price: float = 0.97,
    ):
        """Initialize execution validator.

        Args:
            database: Database instance for orderbook queries.
            min_net_edge_pct: Minimum net edge after costs (default 3%).
            max_spread_pct: Maximum acceptable spread (default 10%).
            max_orderbook_age_seconds: Maximum orderbook age (default 30s).
            fee_rate: Trading fee rate (default 2.5%).
            min_execution_price: Minimum price to trade (default 0.03).
            max_execution_price: Maximum price to trade (default 0.97).
        """
        self.database = database or get_database()
        self.min_net_edge_pct = min_net_edge_pct
        self.max_spread_pct = max_spread_pct
        self.max_orderbook_age_seconds = max_orderbook_age_seconds
        self.fee_rate = fee_rate
        self.min_execution_price = min_execution_price
        self.max_execution_price = max_execution_price

    def get_orderbook(
        self,
        market_id: str,
        outcome_id: str,
    ) -> Optional[OrderbookSnapshot]:
        """Get latest orderbook snapshot for a market/outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            Latest orderbook snapshot or None if not available.
        """
        try:
            with self.database.session() as session:
                repo = OrderbookSnapshotRepository(session)
                snapshot = repo.get_latest(market_id=market_id, outcome_id=outcome_id)
                if snapshot:
                    # Eagerly load all attributes before session closes
                    # to prevent DetachedInstanceError
                    session.refresh(snapshot)
                    # Make a detached copy that won't need the session
                    session.expunge(snapshot)
                return snapshot
        except Exception as e:
            logger.warning(
                "orderbook_fetch_failed",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
            )
            return None

    def get_execution_estimate(
        self,
        orderbook: OrderbookSnapshot,
        direction: SignalDirection,
    ) -> Optional[ExecutionEstimate]:
        """Get execution price estimate from orderbook.

        Args:
            orderbook: Orderbook snapshot.
            direction: Trade direction (LONG=buy, SHORT=sell).

        Returns:
            ExecutionEstimate or None if no liquidity.
        """
        # Get execution price based on direction
        if direction == SignalDirection.LONG:
            # Buying: pay the ask
            execution_price = orderbook.best_ask_price
            available_liquidity = orderbook.best_ask_size or Decimal("0")
        else:
            # Selling: receive the bid
            execution_price = orderbook.best_bid_price
            available_liquidity = orderbook.best_bid_size or Decimal("0")

        if execution_price is None:
            return None

        # Calculate spread
        if orderbook.best_bid_price and orderbook.best_ask_price:
            spread = orderbook.best_ask_price - orderbook.best_bid_price
            midpoint = (orderbook.best_ask_price + orderbook.best_bid_price) / 2
            spread_cost_pct = float(spread / midpoint * 100) if midpoint > 0 else 0
        elif orderbook.spread:
            spread = orderbook.spread
            spread_cost_pct = float(spread / execution_price * 100) if execution_price > 0 else 0
        else:
            spread = Decimal("0")
            spread_cost_pct = 0.0

        # Calculate orderbook age
        age_seconds = (datetime.utcnow() - orderbook.timestamp).total_seconds()
        is_stale = age_seconds > self.max_orderbook_age_seconds

        return ExecutionEstimate(
            execution_price=execution_price,
            spread=spread,
            spread_cost_pct=spread_cost_pct,
            available_liquidity=available_liquidity,
            orderbook_age_seconds=age_seconds,
            is_stale=is_stale,
        )

    def validate(
        self,
        signal: Signal,
        fair_value: Optional[float] = None,
        orderbook: Optional[OrderbookSnapshot] = None,
    ) -> ValidationResult:
        """Validate a signal against real execution conditions.

        Args:
            signal: Trading signal to validate.
            fair_value: Strategy's fair value estimate (from signal metadata if not provided).
            orderbook: Optional orderbook (fetched if not provided).

        Returns:
            ValidationResult indicating if trade should proceed.
        """
        # Get fair value from signal metadata if not provided
        if fair_value is None:
            # Use getattr for safety - AggregatedSignal may not have metadata attribute
            signal_metadata = getattr(signal, "metadata", None)
            if signal_metadata and "fair_value" in signal_metadata:
                try:
                    fair_value = float(signal_metadata["fair_value"])
                except (ValueError, TypeError):
                    pass

        if fair_value is None:
            # Fall back to using strength as a fair value proxy for paper trading
            # For BUY signals (direction=1), estimate fair_value as current + (strength * 0.5)
            # For SELL signals (direction=-1), estimate fair_value as current - (strength * 0.5)
            # This is a rough approximation for paper trading validation
            logger.debug(
                "estimating_fair_value_from_strength",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                strength=signal.strength,
                direction=signal.direction,
            )
            # Use signal strength scaled to estimate fair value
            # For paper trading, assume strength represents confidence in price movement
            direction_value = signal.direction if isinstance(signal.direction, int) else signal.direction.value
            fair_value = 0.5 + (direction_value * signal.strength * 0.3)
            fair_value = max(0.01, min(0.99, fair_value))  # Clamp to valid price range

        # Fetch orderbook if not provided
        if orderbook is None:
            orderbook = self.get_orderbook(signal.market_id, signal.outcome_id)

        if orderbook is None:
            logger.debug(
                "no_orderbook_available",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
            )
            return ValidationResult.reject("no_orderbook")

        # Get execution estimate
        direction = SignalDirection(signal.direction) if isinstance(signal.direction, int) else signal.direction
        estimate = self.get_execution_estimate(orderbook, direction)

        if estimate is None:
            logger.debug(
                "no_liquidity",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                direction=direction.name,
            )
            return ValidationResult.reject("no_liquidity")

        # Check orderbook staleness
        if estimate.is_stale:
            logger.debug(
                "orderbook_stale",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                age_seconds=estimate.orderbook_age_seconds,
                max_age=self.max_orderbook_age_seconds,
            )
            return ValidationResult.reject("orderbook_stale")

        # Check spread
        if estimate.spread_cost_pct > self.max_spread_pct:
            logger.debug(
                "spread_too_wide",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                spread_pct=estimate.spread_cost_pct,
                max_spread=self.max_spread_pct,
            )
            return ValidationResult.reject("spread_too_wide")

        # Check extreme prices
        exec_price_float = float(estimate.execution_price)
        if exec_price_float < self.min_execution_price:
            logger.debug(
                "price_too_low",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                execution_price=exec_price_float,
                min_price=self.min_execution_price,
            )
            return ValidationResult.reject("price_too_low")

        if exec_price_float > self.max_execution_price:
            logger.debug(
                "price_too_high",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                execution_price=exec_price_float,
                max_price=self.max_execution_price,
            )
            return ValidationResult.reject("price_too_high")

        # Calculate gross edge (fair_value vs execution_price)
        if direction == SignalDirection.LONG:
            # Buying: edge = fair_value - execution_price
            gross_edge = fair_value - exec_price_float
        else:
            # Selling: edge = execution_price - fair_value
            gross_edge = exec_price_float - fair_value

        gross_edge_pct = (gross_edge / exec_price_float * 100) if exec_price_float > 0 else 0

        # Calculate costs
        # Half-spread cost (we cross the spread)
        spread_cost_pct = estimate.spread_cost_pct / 2
        # Fee cost
        fee_cost_pct = self.fee_rate * 100

        # Net edge after costs
        total_cost_pct = spread_cost_pct + fee_cost_pct
        net_edge_pct = gross_edge_pct - total_cost_pct

        # Check minimum net edge
        if net_edge_pct < self.min_net_edge_pct:
            logger.debug(
                "insufficient_net_edge",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                gross_edge_pct=gross_edge_pct,
                spread_cost_pct=spread_cost_pct,
                fee_cost_pct=fee_cost_pct,
                net_edge_pct=net_edge_pct,
                min_net_edge=self.min_net_edge_pct,
            )
            return ValidationResult.reject("insufficient_net_edge")

        logger.info(
            "execution_validated",
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            direction=direction.name,
            fair_value=fair_value,
            execution_price=exec_price_float,
            gross_edge_pct=round(gross_edge_pct, 2),
            spread_cost_pct=round(spread_cost_pct, 2),
            fee_cost_pct=round(fee_cost_pct, 2),
            net_edge_pct=round(net_edge_pct, 2),
        )

        return ValidationResult.accept(
            execution_price=estimate.execution_price,
            gross_edge_pct=gross_edge_pct,
            net_edge_pct=net_edge_pct,
            spread_cost_pct=spread_cost_pct,
            fee_cost_pct=fee_cost_pct,
        )
