"""
Smart Order Routing.

Implements TWAP/VWAP execution, order splitting, and market impact minimization
to optimize order execution and reduce market impact.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderType

logger = get_logger(__name__)


class ExecutionStrategy(str, Enum):
    """Order execution strategy."""

    IMMEDIATE = "immediate"
    """Execute immediately (default)."""

    TWAP = "twap"
    """Time-Weighted Average Price - execute evenly over time window."""

    VWAP = "vwap"
    """Volume-Weighted Average Price - execute based on volume profile."""


@dataclass
class MarketImpactEstimate:
    """Market impact estimation."""

    estimated_impact_bps: float
    """Estimated market impact in basis points."""

    estimated_slippage_bps: float
    """Estimated slippage in basis points."""

    orderbook_depth_utilization: float
    """Fraction of orderbook depth that would be consumed [0.0, 1.0]."""

    recommended_split: bool
    """Whether order should be split."""

    recommended_chunk_size: Optional[Decimal]
    """Recommended chunk size if splitting."""

    estimated_fill_price: Decimal
    """Estimated average fill price."""


@dataclass
class RoutedOrder:
    """Order routing decision."""

    original_order: Order
    """Original order."""

    execution_strategy: ExecutionStrategy
    """Execution strategy to use."""

    child_orders: list[Order]
    """Child orders if splitting (empty if not splitting)."""

    market_impact: MarketImpactEstimate
    """Market impact estimate."""

    execution_window_seconds: Optional[int]
    """Execution window in seconds (for TWAP/VWAP)."""


class SmartOrderRouter:
    """Smart order router for optimized execution.
    
    Implements:
    - Order splitting for large orders
    - TWAP execution (time-weighted)
    - VWAP execution (volume-weighted)
    - Market impact estimation
    - Liquidity-aware routing
    """

    def __init__(
        self,
        min_split_size: Decimal = Decimal("1000"),  # Split orders larger than this
        max_chunk_size: Decimal = Decimal("5000"),  # Maximum chunk size
        twap_window_seconds: int = 300,  # 5 minutes default
        vwap_window_seconds: int = 300,  # 5 minutes default
        max_orderbook_utilization: float = 0.2,  # Don't consume more than 20% of orderbook
    ):
        """Initialize smart order router.
        
        Args:
            min_split_size: Minimum order size to trigger splitting.
            max_chunk_size: Maximum size for each chunk.
            twap_window_seconds: Default TWAP execution window.
            vwap_window_seconds: Default VWAP execution window.
            max_orderbook_utilization: Maximum fraction of orderbook to consume.
        """
        self.min_split_size = min_split_size
        self.max_chunk_size = max_chunk_size
        self.twap_window_seconds = twap_window_seconds
        self.vwap_window_seconds = vwap_window_seconds
        self.max_orderbook_utilization = max_orderbook_utilization

    def route_order(
        self,
        order: Order,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        execution_strategy: Optional[ExecutionStrategy] = None,
    ) -> RoutedOrder:
        """Route an order for optimal execution.
        
        Args:
            order: Order to route.
            market: Market being traded.
            orderbook: Current orderbook snapshot.
            execution_strategy: Optional execution strategy (auto-selects if None).
        
        Returns:
            RoutedOrder with routing decision.
        """
        # Estimate market impact
        market_impact = self.estimate_market_impact(order, orderbook, market)

        # Determine execution strategy
        if execution_strategy is None:
            execution_strategy = self._select_execution_strategy(order, market_impact)

        # Generate child orders if splitting
        child_orders = []
        if market_impact.recommended_split:
            child_orders = self._split_order(
                order, market_impact, execution_strategy
            )

        # Determine execution window
        execution_window = None
        if execution_strategy == ExecutionStrategy.TWAP:
            execution_window = self.twap_window_seconds
        elif execution_strategy == ExecutionStrategy.VWAP:
            execution_window = self.vwap_window_seconds

        logger.info(
            "order_routed",
            order_id=order.id,
            strategy=execution_strategy.value,
            split=market_impact.recommended_split,
            chunks=len(child_orders),
            estimated_impact_bps=market_impact.estimated_impact_bps,
        )

        return RoutedOrder(
            original_order=order,
            execution_strategy=execution_strategy,
            child_orders=child_orders,
            market_impact=market_impact,
            execution_window_seconds=execution_window,
        )

    def estimate_market_impact(
        self,
        order: Order,
        orderbook: Optional[OrderbookSnapshot],
        market: Market,
    ) -> MarketImpactEstimate:
        """Estimate market impact of an order.
        
        Args:
            order: Order to estimate impact for.
            orderbook: Current orderbook snapshot.
            market: Market being traded.
        
        Returns:
            MarketImpactEstimate with impact analysis.
        """
        if not orderbook:
            # No orderbook data, conservative estimate
            # When no orderbook is available, use order price or default 0.5 for binary markets
            estimated_fill_price = order.price or Decimal("0.5")
            return MarketImpactEstimate(
                estimated_impact_bps=50.0,  # Assume 0.5% impact
                estimated_slippage_bps=20.0,  # Assume 0.2% slippage
                orderbook_depth_utilization=0.0,
                recommended_split=float(order.quantity) > float(self.min_split_size),
                recommended_chunk_size=self.max_chunk_size if float(order.quantity) > float(self.min_split_size) else None,
                estimated_fill_price=estimated_fill_price,
            )

        # Calculate available liquidity
        if order.side == OrderSide.BUY:
            available_liquidity = self._calculate_ask_liquidity(orderbook)
            best_price = orderbook.best_ask_price or orderbook.midpoint
        else:  # SELL
            available_liquidity = self._calculate_bid_liquidity(orderbook)
            best_price = orderbook.best_bid_price or orderbook.midpoint

        if available_liquidity is None:
            available_liquidity = Decimal("1000000")  # Assume infinite

        # Calculate orderbook depth utilization
        utilization = float(order.quantity / available_liquidity) if available_liquidity > 0 else 1.0

        # Estimate market impact (increases with utilization)
        # Simple model: impact = base_slippage + utilization_penalty
        base_slippage_bps = 10.0  # Base 0.1% slippage
        utilization_penalty_bps = utilization * 100.0  # Additional 1% per 100% utilization
        estimated_slippage_bps = base_slippage_bps + utilization_penalty_bps

        # Market impact is typically 2-3x slippage for large orders
        estimated_impact_bps = estimated_slippage_bps * 2.0

        # Estimate fill price (worse with higher utilization)
        price_adjustment = Decimal(str(utilization * 0.01))  # 1% price impact at 100% utilization
        if order.side == OrderSide.BUY:
            estimated_fill_price = best_price + price_adjustment
        else:
            estimated_fill_price = best_price - price_adjustment

        # Clamp to valid range [0, 1]
        estimated_fill_price = max(Decimal("0"), min(Decimal("1"), estimated_fill_price))

        # Recommend splitting if:
        # 1. Order is large enough
        # 2. Utilization exceeds threshold
        # 3. Impact is high
        should_split = (
            float(order.quantity) > float(self.min_split_size)
            or utilization > self.max_orderbook_utilization
            or estimated_impact_bps > 50.0
        )

        recommended_chunk_size = None
        if should_split:
            # Calculate optimal chunk size
            if utilization > self.max_orderbook_utilization:
                # Size chunks to stay under utilization threshold
                recommended_chunk_size = available_liquidity * Decimal(str(self.max_orderbook_utilization))
            else:
                recommended_chunk_size = min(self.max_chunk_size, order.quantity)

        return MarketImpactEstimate(
            estimated_impact_bps=estimated_impact_bps,
            estimated_slippage_bps=estimated_slippage_bps,
            orderbook_depth_utilization=utilization,
            recommended_split=should_split,
            recommended_chunk_size=recommended_chunk_size,
            estimated_fill_price=estimated_fill_price,
        )

    def _calculate_ask_liquidity(self, orderbook: OrderbookSnapshot) -> Optional[Decimal]:
        """Calculate available liquidity on ask side.
        
        Args:
            orderbook: Orderbook snapshot.
        
        Returns:
            Total available liquidity or None.
        """
        if not orderbook.asks:
            # Fallback to best_ask_size if available
            if orderbook.best_ask_size:
                return orderbook.best_ask_size
            return None

        total_liquidity = Decimal("0")
        for ask in orderbook.asks:
            # Handle dict format: {"price": ..., "size": ...} or {"quantity": ...}
            if isinstance(ask, dict):
                size = ask.get("size") or ask.get("quantity") or Decimal("0")
                total_liquidity += Decimal(str(size))
            else:
                # Assume it has a quantity attribute
                total_liquidity += getattr(ask, "quantity", Decimal("0"))

        return total_liquidity if total_liquidity > 0 else None

    def _calculate_bid_liquidity(self, orderbook: OrderbookSnapshot) -> Optional[Decimal]:
        """Calculate available liquidity on bid side.
        
        Args:
            orderbook: Orderbook snapshot.
        
        Returns:
            Total available liquidity or None.
        """
        if not orderbook.bids:
            # Fallback to best_bid_size if available
            if orderbook.best_bid_size:
                return orderbook.best_bid_size
            return None

        total_liquidity = Decimal("0")
        for bid in orderbook.bids:
            # Handle dict format: {"price": ..., "size": ...} or {"quantity": ...}
            if isinstance(bid, dict):
                size = bid.get("size") or bid.get("quantity") or Decimal("0")
                total_liquidity += Decimal(str(size))
            else:
                # Assume it has a quantity attribute
                total_liquidity += getattr(bid, "quantity", Decimal("0"))

        return total_liquidity if total_liquidity > 0 else None

    def _select_execution_strategy(
        self, order: Order, market_impact: MarketImpactEstimate
    ) -> ExecutionStrategy:
        """Select optimal execution strategy.
        
        Args:
            order: Order to execute.
            market_impact: Market impact estimate.
        
        Returns:
            ExecutionStrategy to use.
        """
        # Use immediate execution for small orders
        if float(order.quantity) <= float(self.min_split_size):
            return ExecutionStrategy.IMMEDIATE

        # Use TWAP for large orders with high impact
        if market_impact.estimated_impact_bps > 50.0:
            return ExecutionStrategy.TWAP

        # Use VWAP if we have volume data (future enhancement)
        # For now, default to TWAP for large orders
        if market_impact.recommended_split:
            return ExecutionStrategy.TWAP

        return ExecutionStrategy.IMMEDIATE

    def _split_order(
        self,
        order: Order,
        market_impact: MarketImpactEstimate,
        strategy: ExecutionStrategy,
    ) -> list[Order]:
        """Split order into child orders.
        
        Args:
            order: Original order.
            market_impact: Market impact estimate.
            strategy: Execution strategy.
        
        Returns:
            List of child orders.
        """
        if not market_impact.recommended_split or not market_impact.recommended_chunk_size:
            return []

        chunk_size = market_impact.recommended_chunk_size
        total_quantity = order.quantity
        num_chunks = int(float(total_quantity / chunk_size))
        if num_chunks == 0:
            num_chunks = 1

        # Adjust chunk size to evenly divide
        actual_chunk_size = total_quantity / Decimal(str(num_chunks))

        child_orders = []
        remaining = total_quantity

        for i in range(num_chunks):
            chunk_qty = min(actual_chunk_size, remaining)
            if chunk_qty <= 0:
                break

            # Create child order (defensive: generate UUID if parent has no ID)
            parent_id = order.id or str(uuid.uuid4())
            child_order = Order(
                id=f"{parent_id}_chunk_{i+1}",
                market_id=order.market_id,
                outcome_id=order.outcome_id,
                side=order.side,
                order_type=order.order_type,
                quantity=chunk_qty,
                price=order.price,
                symbol=order.symbol,
            )

            child_orders.append(child_order)
            remaining -= chunk_qty

        logger.debug(
            "order_split",
            order_id=order.id,
            num_chunks=len(child_orders),
            chunk_size=float(actual_chunk_size),
        )

        return child_orders

    def calculate_twap_schedule(
        self,
        order: Order,
        window_seconds: int,
        num_chunks: Optional[int] = None,
    ) -> list[tuple[datetime, Decimal]]:
        """Calculate TWAP execution schedule.
        
        Args:
            order: Order to schedule.
            window_seconds: Execution window in seconds.
            num_chunks: Number of chunks (auto-calculated if None).
        
        Returns:
            List of (timestamp, quantity) tuples for execution schedule.
        """
        if num_chunks is None:
            # Default: execute in 5-10 chunks
            num_chunks = max(5, min(10, int(float(order.quantity) / float(self.max_chunk_size))))

        chunk_size = order.quantity / Decimal(str(num_chunks))
        interval_seconds = window_seconds / num_chunks

        schedule = []
        start_time = datetime.now(timezone.utc)

        remaining = order.quantity
        for i in range(num_chunks):
            qty = min(chunk_size, remaining)
            if qty <= 0:
                break

            timestamp = start_time + timedelta(seconds=i * interval_seconds)
            schedule.append((timestamp, qty))
            remaining -= qty

        return schedule

    def calculate_vwap_schedule(
        self,
        order: Order,
        orderbook: Optional[OrderbookSnapshot],
        window_seconds: int,
    ) -> list[tuple[datetime, Decimal]]:
        """Calculate execution schedule (TWAP placeholder, not true VWAP).
        
        WARNING: Current implementation is TWAP (time-weighted), not true VWAP.
        True VWAP would use historical volume patterns to weight execution.
        This is a placeholder for future enhancement.
        
        Args:
            order: Order to schedule.
            orderbook: Orderbook snapshot for volume analysis.
            window_seconds: Execution window in seconds.
        
        Returns:
            List of (timestamp, quantity) tuples for execution schedule.
        """
        # For now, use TWAP as fallback
        # Future: analyze historical volume patterns to optimize timing
        if not orderbook:
            return self.calculate_twap_schedule(order, window_seconds)

        # Simple VWAP: execute more when liquidity is higher
        # This is a simplified version - full VWAP would use historical volume data
        num_chunks = 10
        chunk_size = order.quantity / Decimal(str(num_chunks))
        interval_seconds = window_seconds / num_chunks

        schedule = []
        start_time = datetime.now(timezone.utc)

        # Weight chunks by available liquidity (simplified)
        # In practice, would use historical volume patterns
        remaining = order.quantity
        for i in range(num_chunks):
            qty = min(chunk_size, remaining)
            if qty <= 0:
                break

            timestamp = start_time + timedelta(seconds=i * interval_seconds)
            schedule.append((timestamp, qty))
            remaining -= qty

        return schedule
