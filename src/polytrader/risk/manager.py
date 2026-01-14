"""Risk management for PolyTrader."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import structlog

from polytrader.core import (
    Balance,
    DrawdownLimitError,
    Order,
    OrderSide,
    Position,
    PositionLimitError,
    Quote,
    RiskLimitError,
)


log = structlog.get_logger()


@dataclass
class RiskLimits:
    """Configuration for risk limits."""

    # Position limits
    max_position_size: Decimal = Decimal("1000")
    max_position_value: Decimal = Decimal("10000")
    max_positions: int = 10

    # Order limits
    max_order_size: Decimal = Decimal("500")
    max_order_value: Decimal = Decimal("5000")
    min_order_size: Decimal = Decimal("1")

    # Portfolio limits
    max_portfolio_value: Decimal = Decimal("100000")
    max_concentration: Decimal = Decimal("0.25")  # Max % of portfolio in single position

    # Drawdown limits
    max_daily_drawdown: Decimal = Decimal("0.05")  # 5%
    max_total_drawdown: Decimal = Decimal("0.20")  # 20%

    # Exposure limits
    max_gross_exposure: Decimal = Decimal("1.5")  # 150% of portfolio
    max_net_exposure: Decimal = Decimal("1.0")  # 100% of portfolio


@dataclass
class RiskState:
    """Current risk state for tracking."""

    starting_balance: Decimal = Decimal("0")
    high_water_mark: Decimal = Decimal("0")
    daily_starting_balance: Decimal = Decimal("0")
    current_balance: Decimal = Decimal("0")
    gross_exposure: Decimal = Decimal("0")
    net_exposure: Decimal = Decimal("0")
    position_count: int = 0

    @property
    def total_drawdown(self) -> Decimal:
        """Calculate total drawdown from high water mark."""
        if self.high_water_mark == 0:
            return Decimal("0")
        return (self.high_water_mark - self.current_balance) / self.high_water_mark

    @property
    def daily_drawdown(self) -> Decimal:
        """Calculate daily drawdown."""
        if self.daily_starting_balance == 0:
            return Decimal("0")
        return (self.daily_starting_balance - self.current_balance) / self.daily_starting_balance


class RiskManager:
    """Risk manager for validating orders and managing exposure.

    All orders must pass through the risk manager before submission
    to the exchange.
    """

    def __init__(self, limits: RiskLimits | None = None) -> None:
        """Initialize risk manager with limits.

        Args:
            limits: Risk limits configuration. Uses defaults if not provided.
        """
        self.limits = limits or RiskLimits()
        self._state = RiskState()
        self._positions: dict[str, Position] = {}
        self._quotes: dict[str, Quote] = {}

    @property
    def state(self) -> RiskState:
        """Return current risk state."""
        return self._state

    def initialize(self, balance: Balance, positions: list[Position]) -> None:
        """Initialize risk state with current account state.

        Args:
            balance: Current account balance.
            positions: Current positions.
        """
        self._state.starting_balance = balance.total
        self._state.high_water_mark = balance.total
        self._state.daily_starting_balance = balance.total
        self._state.current_balance = balance.total

        self._positions = {p.market_id: p for p in positions}
        self._update_exposure()

        log.info(
            "Risk manager initialized",
            balance=float(balance.total),
            positions=len(positions),
        )

    def update_balance(self, balance: Balance) -> None:
        """Update current balance and track drawdown.

        Args:
            balance: New balance.
        """
        self._state.current_balance = balance.total
        if balance.total > self._state.high_water_mark:
            self._state.high_water_mark = balance.total

    def update_position(self, position: Position) -> None:
        """Update position tracking.

        Args:
            position: Updated position.
        """
        if position.is_flat:
            self._positions.pop(position.market_id, None)
        else:
            self._positions[position.market_id] = position
        self._update_exposure()

    def update_quote(self, quote: Quote) -> None:
        """Update market quote for exposure calculations.

        Args:
            quote: Market quote.
        """
        self._quotes[quote.market_id] = quote
        self._update_exposure()

    def reset_daily(self) -> None:
        """Reset daily tracking (call at start of each trading day)."""
        self._state.daily_starting_balance = self._state.current_balance
        log.info("Daily risk tracking reset", balance=float(self._state.current_balance))

    def _update_exposure(self) -> None:
        """Recalculate gross and net exposure."""
        gross = Decimal("0")
        net = Decimal("0")

        for market_id, position in self._positions.items():
            quote = self._quotes.get(market_id)
            if quote and quote.mid_price:
                value = abs(position.size) * quote.mid_price
            else:
                # Estimate value using average entry price
                if position.average_entry_price:
                    value = abs(position.size) * position.average_entry_price
                else:
                    value = abs(position.size) * Decimal("0.5")  # Default for prediction markets

            gross += value
            net += value if position.size > 0 else -value

        self._state.gross_exposure = gross
        self._state.net_exposure = net
        self._state.position_count = len(self._positions)

    def validate_order(
        self,
        order: Order,
        balance: Balance,
        current_position: Position | None = None,
    ) -> None:
        """Validate an order against risk limits.

        Args:
            order: Order to validate.
            balance: Current account balance.
            current_position: Current position in the market (if any).

        Raises:
            RiskLimitError: If order violates risk limits.
        """
        # Check drawdown limits
        self._check_drawdown_limits()

        # Check order size limits
        self._check_order_limits(order)

        # Check position limits
        self._check_position_limits(order, current_position)

        # Check portfolio concentration
        self._check_concentration_limits(order, balance)

        # Check exposure limits
        self._check_exposure_limits(order)

        log.debug(
            "Order validated",
            market_id=order.market_id,
            side=order.side.value,
            size=float(order.size),
        )

    def _check_drawdown_limits(self) -> None:
        """Check if drawdown limits are exceeded."""
        if self._state.daily_drawdown > self.limits.max_daily_drawdown:
            raise DrawdownLimitError(
                f"Daily drawdown {self._state.daily_drawdown:.2%} exceeds limit "
                f"{self.limits.max_daily_drawdown:.2%}"
            )

        if self._state.total_drawdown > self.limits.max_total_drawdown:
            raise DrawdownLimitError(
                f"Total drawdown {self._state.total_drawdown:.2%} exceeds limit "
                f"{self.limits.max_total_drawdown:.2%}"
            )

    def _check_order_limits(self, order: Order) -> None:
        """Check order-level limits."""
        if order.size < self.limits.min_order_size:
            raise RiskLimitError(
                f"Order size {order.size} below minimum {self.limits.min_order_size}"
            )

        if order.size > self.limits.max_order_size:
            raise RiskLimitError(
                f"Order size {order.size} exceeds maximum {self.limits.max_order_size}"
            )

        if order.price:
            order_value = order.size * order.price
            if order_value > self.limits.max_order_value:
                raise RiskLimitError(
                    f"Order value {order_value} exceeds maximum {self.limits.max_order_value}"
                )

    def _check_position_limits(
        self, order: Order, current_position: Position | None
    ) -> None:
        """Check position-level limits."""
        current_size = current_position.size if current_position else Decimal("0")

        # Calculate new position size after order
        if order.side == OrderSide.BUY:
            new_size = current_size + order.size
        else:
            new_size = current_size - order.size

        if abs(new_size) > self.limits.max_position_size:
            raise PositionLimitError(
                f"Resulting position size {abs(new_size)} exceeds "
                f"maximum {self.limits.max_position_size}"
            )

        # Check position count (only if opening new position)
        if current_position is None or current_position.is_flat:
            if self._state.position_count >= self.limits.max_positions:
                raise PositionLimitError(
                    f"Maximum positions ({self.limits.max_positions}) reached"
                )

    def _check_concentration_limits(self, order: Order, balance: Balance) -> None:
        """Check portfolio concentration limits."""
        if balance.total == 0:
            return

        # Estimate position value after order
        order_value = order.size * (order.price or Decimal("0.5"))
        current_position = self._positions.get(order.market_id)

        if current_position and current_position.average_entry_price:
            current_value = abs(current_position.size) * current_position.average_entry_price
        else:
            current_value = Decimal("0")

        if order.side == OrderSide.BUY:
            new_value = current_value + order_value
        else:
            new_value = max(Decimal("0"), current_value - order_value)

        concentration = new_value / balance.total
        if concentration > self.limits.max_concentration:
            raise RiskLimitError(
                f"Position concentration {concentration:.2%} exceeds "
                f"maximum {self.limits.max_concentration:.2%}"
            )

    def _check_exposure_limits(self, order: Order) -> None:
        """Check exposure limits."""
        if self._state.current_balance == 0:
            return

        order_value = order.size * (order.price or Decimal("0.5"))

        # Estimate new gross exposure
        new_gross = self._state.gross_exposure + order_value
        gross_ratio = new_gross / self._state.current_balance

        if gross_ratio > self.limits.max_gross_exposure:
            raise RiskLimitError(
                f"Gross exposure {gross_ratio:.2%} would exceed "
                f"maximum {self.limits.max_gross_exposure:.2%}"
            )

    def calculate_position_size(
        self,
        market_id: str,
        signal_strength: Decimal,
        price: Decimal,
        balance: Balance,
    ) -> Decimal:
        """Calculate appropriate position size based on risk parameters.

        Args:
            market_id: Market identifier.
            signal_strength: Strategy signal strength (0-1).
            price: Current market price.
            balance: Current account balance.

        Returns:
            Recommended position size.
        """
        # Base size as percentage of available balance
        base_allocation = balance.available * self.limits.max_concentration
        base_size = base_allocation / price

        # Scale by signal strength
        sized = base_size * signal_strength

        # Apply position limit
        sized = min(sized, self.limits.max_position_size)

        # Apply order limit
        sized = min(sized, self.limits.max_order_size)

        # Round to reasonable precision
        return sized.quantize(Decimal("0.01"))

    def get_risk_report(self) -> dict[str, Any]:
        """Generate risk report.

        Returns:
            Dictionary with current risk metrics.
        """
        return {
            "balance": {
                "current": float(self._state.current_balance),
                "high_water_mark": float(self._state.high_water_mark),
                "daily_starting": float(self._state.daily_starting_balance),
            },
            "drawdown": {
                "daily": float(self._state.daily_drawdown),
                "daily_limit": float(self.limits.max_daily_drawdown),
                "total": float(self._state.total_drawdown),
                "total_limit": float(self.limits.max_total_drawdown),
            },
            "exposure": {
                "gross": float(self._state.gross_exposure),
                "net": float(self._state.net_exposure),
                "gross_limit": float(self.limits.max_gross_exposure),
            },
            "positions": {
                "count": self._state.position_count,
                "limit": self.limits.max_positions,
            },
        }
