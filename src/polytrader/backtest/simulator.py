"""
Order fill simulator for backtesting.

Simulates realistic order execution with slippage, partial fills, and fees.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Order, Trade
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderType

logger = get_logger(__name__)


@dataclass
class SlippageModel:
    """Slippage model configuration."""

    slippage_bps: int = 10  # Slippage in basis points (default 0.1%)
    use_orderbook_depth: bool = True  # Use orderbook depth for slippage calculation
    market_impact_factor: float = 0.001  # Market impact per unit of order size
    volatility_factor: float = 1.0  # Volatility multiplier for dynamic slippage
    market_impact_factor: float = 0.001  # Market impact per unit of order size
    volatility_factor: float = 1.0  # Volatility multiplier for dynamic slippage


@dataclass
class FillResult:
    """Result of order fill simulation."""

    trade: Optional[Trade] = None
    filled_quantity: Decimal = Decimal("0")
    fill_price: Optional[Decimal] = None
    fee: Decimal = Decimal("0")
    slippage: Decimal = Decimal("0")
    is_partial: bool = False


class Simulator:
    """Simulates order execution with slippage and fees."""

    def __init__(
        self,
        slippage_bps: int = 10,
        fee_rate: Decimal = Decimal("0.025"),
        enable_slippage: bool = True,
        enable_fees: bool = True,
        enable_market_impact: bool = False,
        enable_twap: bool = False,
        latency_ms: int = 0,
        gas_fee_per_trade: Decimal = Decimal("0"),
    ) -> None:
        """Initialize simulator.

        Args:
            slippage_bps: Slippage in basis points (default 10 = 0.1%).
            fee_rate: Trading fee rate (default 0.025 = 2.5%).
            enable_slippage: Enable slippage simulation.
            enable_fees: Enable fee calculation.
            enable_market_impact: Enable market impact modeling.
            enable_twap: Enable TWAP execution for large orders.
            latency_ms: Order latency in milliseconds.
            gas_fee_per_trade: Gas fee per trade (default $0.05 for Polygon).
        """
        self.slippage_bps = slippage_bps
        self.fee_rate = fee_rate
        self.enable_slippage = enable_slippage
        self.enable_fees = enable_fees
        self.enable_market_impact = enable_market_impact
        self.enable_twap = enable_twap
        self.latency_ms = latency_ms
        self.gas_fee_per_trade = gas_fee_per_trade
        self.slippage_model = SlippageModel(slippage_bps=slippage_bps)

    def simulate_fill(
        self,
        order: Order,
        orderbook_snapshot: Optional[OrderbookSnapshot],
        current_price: Optional[Decimal] = None,
    ) -> FillResult:
        """Simulate order fill with slippage and fees.

        Args:
            order: Order to fill.
            orderbook_snapshot: Current orderbook snapshot (for fill price).
            current_price: Current market price (fallback if no orderbook).

        Returns:
            FillResult with trade details.
        """
        if order.order_type == OrderType.MARKET:
            return self._simulate_market_fill(order, orderbook_snapshot, current_price)
        elif order.order_type == OrderType.LIMIT:
            return self._simulate_limit_fill(order, orderbook_snapshot, current_price)
        else:
            logger.warning(
                "unsupported_order_type",
                order_type=order.order_type.value,
                order_id=order.id,
            )
            return FillResult()

    def _simulate_market_fill(
        self,
        order: Order,
        orderbook_snapshot: Optional[OrderbookSnapshot],
        current_price: Optional[Decimal],
    ) -> FillResult:
        """Simulate market order fill.

        Market orders fill immediately at best available price + slippage.
        """
        # Determine fill price
        fill_price = self._get_fill_price(
            order.side, orderbook_snapshot, current_price
        )

        if fill_price is None:
            logger.warning(
                "no_fill_price_available",
                order_id=order.id,
                market_id=order.market_id,
            )
            return FillResult()

        # Calculate slippage (with dynamic model if enabled)
        slippage = Decimal("0")
        if self.enable_slippage and orderbook_snapshot:
            slippage = self.calculate_slippage(
                order, orderbook_snapshot, fill_price
            )
            
            # Add market impact if enabled
            if self.enable_market_impact:
                market_impact = self._calculate_market_impact(order, orderbook_snapshot, fill_price)
                slippage += market_impact
            
            fill_price = fill_price + slippage

        # Ensure fill price is within valid range [0, 1] for Polymarket
        if fill_price < Decimal("0"):
            fill_price = Decimal("0")
        elif fill_price > Decimal("1"):
            fill_price = Decimal("1")

        # Check available liquidity
        available_liquidity = self._get_available_liquidity(
            order.side, orderbook_snapshot
        )

        # Determine fill quantity
        filled_quantity = order.quantity
        is_partial = False

        if available_liquidity is not None and order.quantity > available_liquidity:
            filled_quantity = available_liquidity
            is_partial = True
            logger.debug(
                "partial_fill",
                order_id=order.id,
                requested=order.quantity,
                filled=filled_quantity,
            )

        # Calculate fee
        trade_value = filled_quantity * fill_price
        fee = self.calculate_fee(trade_value) if self.enable_fees else Decimal("0")

        # Create trade
        trade = Trade(
            order_id=order.id or "",
            market_id=order.market_id,
            outcome_id=order.outcome_id,
            side=order.side,
            quantity=filled_quantity,
            price=fill_price,
            fee=fee,
        )

        return FillResult(
            trade=trade,
            filled_quantity=filled_quantity,
            fill_price=fill_price,
            fee=fee,
            slippage=slippage,
            is_partial=is_partial,
        )

    def _simulate_limit_fill(
        self,
        order: Order,
        orderbook_snapshot: Optional[OrderbookSnapshot],
        current_price: Optional[Decimal],
    ) -> FillResult:
        """Simulate limit order fill.

        Limit orders only fill if limit price is better than market price.
        """
        if order.price is None:
            logger.warning("limit_order_without_price", order_id=order.id)
            return FillResult()

        # Determine market price
        market_price = self._get_market_price(
            order.side, orderbook_snapshot, current_price
        )

        if market_price is None:
            logger.warning(
                "no_market_price_for_limit_order",
                order_id=order.id,
            )
            return FillResult()

        # Check if limit price is better than market price
        if order.side == OrderSide.BUY:
            # Buy order: limit price must be >= market price (or we can get better)
            if order.price < market_price:
                # Limit price is worse than market - won't fill
                return FillResult()
            fill_price = min(order.price, market_price)
        else:  # SELL
            # Sell order: limit price must be <= market price (or we can get better)
            if order.price > market_price:
                # Limit price is worse than market - won't fill
                return FillResult()
            fill_price = max(order.price, market_price)

        # Apply slippage if enabled
        slippage = Decimal("0")
        if self.enable_slippage:
            slippage = self.calculate_slippage(order, orderbook_snapshot, fill_price)
            fill_price = fill_price + slippage

        # Ensure fill price is within valid range [0, 1] for Polymarket
        if fill_price < Decimal("0"):
            fill_price = Decimal("0")
        elif fill_price > Decimal("1"):
            fill_price = Decimal("1")

        # Check available liquidity
        available_liquidity = self._get_available_liquidity(
            order.side, orderbook_snapshot
        )

        # Determine fill quantity
        filled_quantity = order.quantity
        is_partial = False

        if available_liquidity is not None and order.quantity > available_liquidity:
            filled_quantity = available_liquidity
            is_partial = True

        # Calculate fee
        trade_value = filled_quantity * fill_price
        fee = self.calculate_fee(trade_value) if self.enable_fees else Decimal("0")

        # Create trade
        trade = Trade(
            order_id=order.id or "",
            market_id=order.market_id,
            outcome_id=order.outcome_id,
            side=order.side,
            quantity=filled_quantity,
            price=fill_price,
            fee=fee,
        )

        return FillResult(
            trade=trade,
            filled_quantity=filled_quantity,
            fill_price=fill_price,
            fee=fee,
            slippage=slippage,
            is_partial=is_partial,
        )

    def calculate_slippage(
        self,
        order: Order,
        orderbook_snapshot: Optional[OrderbookSnapshot],
        base_price: Decimal,
    ) -> Decimal:
        """Calculate slippage based on order size and orderbook depth.

        Args:
            order: Order to calculate slippage for.
            orderbook_snapshot: Current orderbook snapshot.
            base_price: Base price before slippage.

        Returns:
            Slippage amount (positive for additional cost).
        """
        if not self.enable_slippage or not orderbook_snapshot:
            return Decimal("0")

        if self.slippage_model.use_orderbook_depth:
            # Calculate slippage based on orderbook depth
            slippage = self._calculate_orderbook_slippage(
                order, orderbook_snapshot, base_price
            )
        else:
            # Simple fixed slippage
            slippage = base_price * Decimal(str(self.slippage_bps)) / Decimal("10000")

        return slippage

    def _calculate_orderbook_slippage(
        self,
        order: Order,
        orderbook_snapshot: OrderbookSnapshot,
        base_price: Decimal,
    ) -> Decimal:
        """Calculate slippage based on orderbook depth.

        Uses orderbook depth to estimate how much the price will move
        when executing the order.
        """
        if order.side == OrderSide.BUY:
            # Buying: price goes up as we consume asks
            if orderbook_snapshot.asks:
                # Calculate average price if we consume asks up to order size
                total_cost = Decimal("0")
                remaining_qty = order.quantity
                levels_consumed = 0

                for ask in orderbook_snapshot.asks:
                    if remaining_qty <= 0:
                        break
                    price = Decimal(str(ask.get("price", 0)))
                    size = Decimal(str(ask.get("size", 0)))
                    qty_to_take = min(remaining_qty, size)
                    total_cost += price * qty_to_take
                    remaining_qty -= qty_to_take
                    levels_consumed += 1

                if order.quantity > 0:
                    avg_price = total_cost / order.quantity
                    slippage = avg_price - base_price
                    return max(slippage, Decimal("0"))
        else:  # SELL
            # Selling: price goes down as we consume bids
            if orderbook_snapshot.bids:
                # Calculate average price if we consume bids up to order size
                total_cost = Decimal("0")
                remaining_qty = order.quantity
                levels_consumed = 0

                for bid in orderbook_snapshot.bids:
                    if remaining_qty <= 0:
                        break
                    price = Decimal(str(bid.get("price", 0)))
                    size = Decimal(str(bid.get("size", 0)))
                    qty_to_take = min(remaining_qty, size)
                    total_cost += price * qty_to_take
                    remaining_qty -= qty_to_take
                    levels_consumed += 1

                if order.quantity > 0:
                    avg_price = total_cost / order.quantity
                    slippage = base_price - avg_price
                    return max(slippage, Decimal("0"))

        # Fallback: simple percentage-based slippage
        return base_price * Decimal(str(self.slippage_bps)) / Decimal("10000")

    def calculate_fee(self, trade_value: Decimal) -> Decimal:
        """Calculate trading fee including gas fees.

        Args:
            trade_value: Trade value (quantity * price).

        Returns:
            Total fee amount (trading fee + gas fee).
        """
        total_fee = Decimal("0")
        
        if self.enable_fees:
            total_fee += trade_value * self.fee_rate
        
        # Add gas fee
        total_fee += self.gas_fee_per_trade
        
        return total_fee

    def _get_fill_price(
        self,
        side: OrderSide,
        orderbook_snapshot: Optional[OrderbookSnapshot],
        current_price: Optional[Decimal],
    ) -> Optional[Decimal]:
        """Get fill price for an order.

        Args:
            side: Order side (BUY or SELL).
            orderbook_snapshot: Current orderbook snapshot.
            current_price: Current market price (fallback).

        Returns:
            Fill price or None if unavailable.
        """
        if orderbook_snapshot:
            if side == OrderSide.BUY:
                # Buying: use ask price
                if orderbook_snapshot.best_ask_price:
                    return orderbook_snapshot.best_ask_price
                elif orderbook_snapshot.midpoint:
                    return orderbook_snapshot.midpoint
            else:  # SELL
                # Selling: use bid price
                if orderbook_snapshot.best_bid_price:
                    return orderbook_snapshot.best_bid_price
                elif orderbook_snapshot.midpoint:
                    return orderbook_snapshot.midpoint

        # Fallback to current price
        if current_price:
            return current_price

        return None

    def _get_market_price(
        self,
        side: OrderSide,
        orderbook_snapshot: Optional[OrderbookSnapshot],
        current_price: Optional[Decimal],
    ) -> Optional[Decimal]:
        """Get current market price.

        Args:
            side: Order side (for determining which side of book to use).
            orderbook_snapshot: Current orderbook snapshot.
            current_price: Current market price (fallback).

        Returns:
            Market price or None if unavailable.
        """
        if orderbook_snapshot:
            if side == OrderSide.BUY:
                # For buy orders, market price is ask price
                if orderbook_snapshot.best_ask_price:
                    return orderbook_snapshot.best_ask_price
            else:  # SELL
                # For sell orders, market price is bid price
                if orderbook_snapshot.best_bid_price:
                    return orderbook_snapshot.best_bid_price

            # Fallback to midpoint
            if orderbook_snapshot.midpoint:
                return orderbook_snapshot.midpoint

        # Fallback to current price
        return current_price

    def _get_available_liquidity(
        self,
        side: OrderSide,
        orderbook_snapshot: Optional[OrderbookSnapshot],
    ) -> Optional[Decimal]:
        """Get available liquidity for an order.

        Args:
            side: Order side (BUY or SELL).
            orderbook_snapshot: Current orderbook snapshot.

        Returns:
            Available liquidity or None if unlimited.
        """
        if not orderbook_snapshot:
            return None

        if side == OrderSide.BUY:
            # Buying: liquidity is sum of ask sizes
            if orderbook_snapshot.asks:
                total = sum(
                    Decimal(str(ask.get("size", 0)))
                    for ask in orderbook_snapshot.asks
                )
                return total
            elif orderbook_snapshot.best_ask_size:
                return orderbook_snapshot.best_ask_size
        else:  # SELL
            # Selling: liquidity is sum of bid sizes
            if orderbook_snapshot.bids:
                total = sum(
                    Decimal(str(bid.get("size", 0)))
                    for bid in orderbook_snapshot.bids
                )
                return total
            elif orderbook_snapshot.best_bid_size:
                return orderbook_snapshot.best_bid_size

        return None

    def _calculate_market_impact(
        self,
        order: Order,
        orderbook_snapshot: Optional[OrderbookSnapshot],
        base_price: Decimal,
    ) -> Decimal:
        """Calculate market impact for large orders.

        Args:
            order: Order to calculate impact for.
            orderbook_snapshot: Current orderbook snapshot.
            base_price: Base price before impact.

        Returns:
            Market impact (price movement).
        """
        if not self.enable_market_impact or not orderbook_snapshot:
            return Decimal("0")

        # Market impact = order_size * impact_factor / available_liquidity
        available_liquidity = self._get_available_liquidity(order.side, orderbook_snapshot)
        
        if available_liquidity is None or available_liquidity == 0:
            # No liquidity - high impact
            return base_price * Decimal(str(self.slippage_model.market_impact_factor)) * Decimal("10")

        # Impact increases with order size relative to liquidity
        size_ratio = float(order.quantity / available_liquidity)
        impact = base_price * Decimal(str(self.slippage_model.market_impact_factor)) * Decimal(str(size_ratio))

        return impact

    def simulate_twap_fill(
        self,
        order: Order,
        orderbook_snapshots: list[OrderbookSnapshot],
        duration_minutes: int = 5,
        slices: int = 5,
    ) -> list[FillResult]:
        """Simulate TWAP (Time-Weighted Average Price) execution.

        Args:
            order: Large order to execute.
            orderbook_snapshots: List of orderbook snapshots over time.
            duration_minutes: Execution duration in minutes.
            slices: Number of execution slices.

        Returns:
            List of FillResult for each slice.
        """
        if not self.enable_twap:
            # Fallback to regular fill
            if orderbook_snapshots:
                return [self.simulate_fill(order, orderbook_snapshots[0])]
            return []

        slice_size = order.quantity / Decimal(str(slices))
        fill_results = []

        for i in range(slices):
            # Create slice order
            slice_order = Order(
                id=f"{order.id}_slice_{i}" if order.id else None,
                market_id=order.market_id,
                outcome_id=order.outcome_id,
                side=order.side,
                order_type=order.order_type,
                quantity=slice_size,
                price=order.price,
            )

            # Use corresponding orderbook snapshot
            snapshot_idx = min(i, len(orderbook_snapshots) - 1)
            snapshot = orderbook_snapshots[snapshot_idx]

            # Simulate fill for slice
            fill_result = self.simulate_fill(slice_order, snapshot)
            fill_results.append(fill_result)

        return fill_results
