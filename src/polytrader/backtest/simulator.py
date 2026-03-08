"""
Order fill simulator for backtesting.

Simulates realistic order execution with slippage, partial fills, and fees.
Includes market impact feedback that affects subsequent prices.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Dict, Optional, List

from polytrader.core.logging import get_logger

if TYPE_CHECKING:
    from polytrader.backtest.data_provider import DataProvider
from polytrader.core.models import Order, Trade
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderType

logger = get_logger(__name__)


@dataclass
class SlippageModel:
    """Slippage model configuration."""

    slippage_bps: int = 20  # Slippage in basis points (default 0.2% - conservative)
    use_orderbook_depth: bool = True  # Use orderbook depth for slippage calculation
    market_impact_factor: float = 0.001  # Market impact per unit of order size
    volatility_factor: float = 1.0  # Volatility multiplier for dynamic slippage


@dataclass
class ImpactRecord:
    """Record of market impact from a trade."""
    market_id: str
    outcome_id: str
    timestamp: datetime
    impact_bps: float  # Impact in basis points
    direction: int  # +1 for upward pressure, -1 for downward
    remaining_impact: float  # Current remaining impact after decay


class MarketImpactTracker:
    """Tracks cumulative market impact from our trades.
    
    Implements second-order effects: our trades move prices, which affects
    future signals and trading decisions.
    
    Impact Model:
    - Each trade creates price impact proportional to size/liquidity
    - Impact decays exponentially over time (half-life configurable)
    - Cumulative impact affects subsequent fill prices
    
    This prevents backtests from assuming unlimited capacity in small markets
    and provides more realistic performance estimates.
    """
    
    def __init__(
        self,
        decay_half_life_minutes: int = 30,
        max_cumulative_impact_bps: float = 500,  # 5% max cumulative impact
    ):
        """Initialize market impact tracker.
        
        Args:
            decay_half_life_minutes: Half-life for impact decay (default 30 min).
            max_cumulative_impact_bps: Maximum cumulative impact in bps (default 500 = 5%).
        """
        self.decay_half_life_minutes = decay_half_life_minutes
        self.max_cumulative_impact_bps = max_cumulative_impact_bps
        
        # Impact records by market+outcome
        self.impact_records: Dict[str, List[ImpactRecord]] = {}
        
        # Statistics
        self.total_impact_created = 0.0
        self.trades_tracked = 0
    
    def _get_key(self, market_id: str, outcome_id: str) -> str:
        """Get dictionary key for market+outcome."""
        return f"{market_id}:{outcome_id}"
    
    def record_impact(
        self,
        market_id: str,
        outcome_id: str,
        timestamp: datetime,
        order_side: OrderSide,
        impact_bps: float,
    ) -> None:
        """Record market impact from a trade.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            timestamp: When the impact occurred.
            order_side: Order side (determines direction).
            impact_bps: Impact in basis points.
        """
        key = self._get_key(market_id, outcome_id)
        
        # Direction: BUY pushes price up (+1), SELL pushes down (-1)
        direction = 1 if order_side == OrderSide.BUY else -1
        
        record = ImpactRecord(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=timestamp,
            impact_bps=impact_bps,
            direction=direction,
            remaining_impact=impact_bps,
        )
        
        if key not in self.impact_records:
            self.impact_records[key] = []
        
        self.impact_records[key].append(record)
        self.total_impact_created += impact_bps
        self.trades_tracked += 1
        
        logger.debug(
            "market_impact_recorded",
            market_id=market_id,
            outcome_id=outcome_id,
            impact_bps=impact_bps,
            direction=direction,
        )
    
    def get_cumulative_impact(
        self,
        market_id: str,
        outcome_id: str,
        current_time: datetime,
    ) -> float:
        """Get cumulative remaining impact on a market.
        
        Applies exponential decay to past impacts.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            current_time: Current timestamp for decay calculation.
            
        Returns:
            Net cumulative impact in basis points (can be negative for net selling).
        """
        key = self._get_key(market_id, outcome_id)
        
        if key not in self.impact_records:
            return 0.0
        
        total_impact = 0.0
        
        for record in self.impact_records[key]:
            # Calculate time since impact
            time_diff = (current_time - record.timestamp).total_seconds() / 60.0
            
            if time_diff < 0:
                continue  # Future record (shouldn't happen)
            
            # Apply exponential decay: impact * (0.5)^(time/half_life)
            decay_factor = math.pow(0.5, time_diff / self.decay_half_life_minutes)
            remaining = record.impact_bps * decay_factor * record.direction
            
            record.remaining_impact = abs(remaining)
            total_impact += remaining
        
        # Cap at maximum
        return max(-self.max_cumulative_impact_bps, min(self.max_cumulative_impact_bps, total_impact))
    
    def apply_impact_to_price(
        self,
        market_id: str,
        outcome_id: str,
        base_price: Decimal,
        current_time: datetime,
    ) -> Decimal:
        """Apply cumulative impact to a price.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            base_price: Base price before impact.
            current_time: Current time.
            
        Returns:
            Adjusted price with impact applied.
        """
        impact_bps = self.get_cumulative_impact(market_id, outcome_id, current_time)
        
        if impact_bps == 0:
            return base_price
        
        # Convert bps to multiplier
        multiplier = Decimal(str(1 + impact_bps / 10000))
        adjusted_price = base_price * multiplier
        
        # Ensure within valid range [0, 1]
        if adjusted_price < Decimal("0"):
            adjusted_price = Decimal("0")
        elif adjusted_price > Decimal("1"):
            adjusted_price = Decimal("1")
        
        return adjusted_price
    
    def cleanup_old_records(
        self,
        current_time: datetime,
        max_age_hours: int = 24,
    ) -> int:
        """Remove old impact records to save memory.
        
        Args:
            current_time: Current time.
            max_age_hours: Maximum age of records to keep.
            
        Returns:
            Number of records removed.
        """
        cutoff = current_time - timedelta(hours=max_age_hours)
        removed = 0
        
        for key in list(self.impact_records.keys()):
            original_count = len(self.impact_records[key])
            self.impact_records[key] = [
                r for r in self.impact_records[key]
                if r.timestamp > cutoff
            ]
            removed += original_count - len(self.impact_records[key])
            
            # Remove empty lists
            if not self.impact_records[key]:
                del self.impact_records[key]
        
        return removed
    
    def get_statistics(self) -> Dict[str, float]:
        """Get impact tracking statistics."""
        return {
            "trades_tracked": self.trades_tracked,
            "total_impact_created_bps": self.total_impact_created,
            "avg_impact_per_trade_bps": (
                self.total_impact_created / self.trades_tracked
                if self.trades_tracked > 0 else 0
            ),
            "markets_with_active_impact": len(self.impact_records),
        }
    
    def reset(self) -> None:
        """Reset the tracker."""
        self.impact_records.clear()
        self.total_impact_created = 0.0
        self.trades_tracked = 0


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
    """Simulates order execution with slippage and fees.
    
    Includes market impact feedback: our trades affect subsequent prices
    through the MarketImpactTracker, modeling second-order effects.
    
    Optionally uses subgraph trade data for more accurate fill simulation:
    - Trade size distribution from OrderFilledEvents
    - Historical market impact modeling
    """

    def __init__(
        self,
        slippage_bps: int = 20,
        fee_rate: Decimal = Decimal("0.02"),
        enable_slippage: bool = True,
        enable_fees: bool = True,
        enable_market_impact: bool = True,
        enable_impact_feedback: bool = True,
        enable_twap: bool = False,
        latency_ms: int = 0,
        gas_fee_per_trade: Decimal = Decimal("0"),
        impact_decay_half_life_minutes: int = 30,
        data_provider: Optional["DataProvider"] = None,
        use_subgraph_impact: bool = False,
        fee_model: str = "notional",
    ) -> None:
        """Initialize simulator.

        Args:
            slippage_bps: Slippage in basis points (default 20 = 0.2% - conservative).
            fee_rate: Trading fee rate (default 0.02 = 2%).
            enable_slippage: Enable slippage simulation.
            enable_fees: Enable fee calculation.
            enable_market_impact: Enable market impact modeling.
            enable_impact_feedback: Enable market impact feedback loop.
            enable_twap: Enable TWAP execution for large orders.
            latency_ms: Order latency in milliseconds. DEFERRED: stored but not
                used in fill simulation. On H1 bars (standard resolution),
                500ms latency is <0.02% of bar duration — no impact.
                Latency-adjusted fills only matter at ≤5-minute resolution.
                See docs/ref/GOTCHAS.md G-062, docs/ref/DECISION_LOG.md DL-044.
            gas_fee_per_trade: Gas fee per trade (default $0.05 for Polygon).
            impact_decay_half_life_minutes: Half-life for impact decay.
            data_provider: Optional DataProvider for subgraph trade data.
            use_subgraph_impact: Use subgraph trade distribution for impact calc.
            fee_model: Fee model ("profit_based" or "notional"). When "profit_based",
                trading fees are deferred to position close and charged on profits only.
        """
        self.slippage_bps = slippage_bps
        self.fee_rate = fee_rate
        self.enable_slippage = enable_slippage
        self.enable_fees = enable_fees
        self.enable_market_impact = enable_market_impact
        self.enable_impact_feedback = enable_impact_feedback
        self.enable_twap = enable_twap
        self.latency_ms = latency_ms
        self.gas_fee_per_trade = gas_fee_per_trade
        self.fee_model = fee_model
        self.slippage_model = SlippageModel(slippage_bps=slippage_bps)
        
        # Data provider for subgraph-based impact calculation
        self.data_provider = data_provider
        self.use_subgraph_impact = use_subgraph_impact
        
        # Market impact tracker for feedback loop
        self.impact_tracker = MarketImpactTracker(
            decay_half_life_minutes=impact_decay_half_life_minutes,
        ) if enable_impact_feedback else None

    def simulate_fill(
        self,
        order: Order,
        orderbook_snapshot: Optional[OrderbookSnapshot],
        current_price: Optional[Decimal] = None,
        timestamp: Optional[datetime] = None,
    ) -> FillResult:
        """Simulate order fill with slippage, fees, and market impact feedback.

        Args:
            order: Order to fill.
            orderbook_snapshot: Current orderbook snapshot (for fill price).
            current_price: Current market price (fallback if no orderbook).
            timestamp: Current timestamp for impact tracking (defaults to now).

        Returns:
            FillResult with trade details.
        """
        if timestamp is None:
            timestamp = datetime.now(timezone.utc)
        
        if order.order_type == OrderType.MARKET:
            return self._simulate_market_fill(order, orderbook_snapshot, current_price, timestamp)
        elif order.order_type == OrderType.LIMIT:
            return self._simulate_limit_fill(order, orderbook_snapshot, current_price, timestamp)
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
        timestamp: datetime,
    ) -> FillResult:
        """Simulate market order fill.

        Market orders fill immediately at best available price + slippage.
        Includes market impact feedback from previous trades.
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

        # Apply cumulative impact from previous trades (feedback loop)
        if self.impact_tracker and self.enable_impact_feedback:
            fill_price = self.impact_tracker.apply_impact_to_price(
                order.market_id, order.outcome_id, fill_price, timestamp
            )

        # Calculate slippage (with dynamic model if enabled)
        slippage = Decimal("0")
        market_impact_bps = 0.0
        if self.enable_slippage and orderbook_snapshot:
            slippage = self.calculate_slippage(
                order, orderbook_snapshot, fill_price
            )
            
            # Add market impact if enabled
            if self.enable_market_impact:
                market_impact = self._calculate_market_impact(order, orderbook_snapshot, fill_price)
                market_impact_bps = float(market_impact / fill_price * 10000) if fill_price > 0 else 0
                slippage += market_impact

            fill_price = fill_price + slippage

        # Ensure fill price is within valid range [0, 1] for Polymarket
        if fill_price < Decimal("0"):
            logger.warning(
                "fill_price_clamped_below_zero",
                market_id=order.market_id,
                original_price=str(fill_price),
                slippage=str(slippage),
            )
            fill_price = Decimal("0")
        elif fill_price > Decimal("1"):
            logger.warning(
                "fill_price_clamped_above_one",
                market_id=order.market_id,
                original_price=str(fill_price),
                slippage=str(slippage),
            )
            fill_price = Decimal("1")

        # A fill price of exactly 0 is not a valid trade (Trade.price requires gt=0)
        if fill_price <= Decimal("0"):
            logger.warning(
                "fill_price_zero_after_clamp",
                market_id=order.market_id,
            )
            return FillResult()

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

        # Record impact for feedback loop
        if self.impact_tracker and self.enable_impact_feedback and market_impact_bps > 0:
            self.impact_tracker.record_impact(
                market_id=order.market_id,
                outcome_id=order.outcome_id,
                timestamp=timestamp,
                order_side=order.side,
                impact_bps=market_impact_bps,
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
        timestamp: Optional[datetime] = None,
    ) -> FillResult:
        """Simulate limit order fill.

        Limit orders only fill if limit price is better than market price.
        """
        if timestamp is None:
            timestamp = datetime.now(timezone.utc)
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

        # CRITICAL: Clamp fill price to respect limit price
        # A limit order must NEVER fill at a price worse than the limit.
        # Slippage from corrupted orderbook depth data can push the fill price
        # far beyond the limit — this clamp enforces the trading invariant.
        if order.side == OrderSide.BUY and order.price is not None:
            if fill_price > order.price:
                logger.warning(
                    "limit_fill_price_clamped_to_limit",
                    market_id=order.market_id,
                    order_price=str(order.price),
                    unclamped_price=str(fill_price),
                    slippage=str(slippage),
                )
                fill_price = order.price
        elif order.side == OrderSide.SELL and order.price is not None:
            if fill_price < order.price:
                logger.warning(
                    "limit_fill_price_clamped_to_limit",
                    market_id=order.market_id,
                    order_price=str(order.price),
                    unclamped_price=str(fill_price),
                    slippage=str(slippage),
                )
                fill_price = order.price

        # Ensure fill price is within valid range [0, 1] for Polymarket
        if fill_price < Decimal("0"):
            logger.warning(
                "limit_fill_price_clamped_below_zero",
                market_id=order.market_id,
                original_price=str(fill_price),
                slippage=str(slippage),
            )
            fill_price = Decimal("0")
        elif fill_price > Decimal("1"):
            logger.warning(
                "limit_fill_price_clamped_above_one",
                market_id=order.market_id,
                original_price=str(fill_price),
                slippage=str(slippage),
            )
            fill_price = Decimal("1")

        # A fill price of exactly 0 is not a valid trade (Trade.price requires gt=0)
        if fill_price <= Decimal("0"):
            logger.warning(
                "limit_fill_price_zero_after_clamp",
                market_id=order.market_id,
            )
            return FillResult()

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

        Includes a sanity check: if the first level of the depth array
        is inconsistent with the top-of-book price (best_ask/best_bid),
        falls back to simple percentage-based slippage. This guards
        against corrupted depth data (e.g. depth from the complementary
        outcome being stored in the wrong orderbook snapshot).
        """
        fallback_slippage = base_price * Decimal(str(self.slippage_bps)) / Decimal("10000")

        if order.side == OrderSide.BUY:
            # Buying: price goes up as we consume asks
            if orderbook_snapshot.asks:
                # Sanity check: first ask level should be near best_ask_price
                first_ask_price = Decimal(str(orderbook_snapshot.asks[0].get("price", 0)))
                if base_price > 0 and first_ask_price > 0:
                    depth_deviation = abs(first_ask_price - base_price) / base_price
                    if depth_deviation > Decimal("0.5"):
                        logger.warning(
                            "orderbook_depth_inconsistent_with_top_of_book",
                            market_id=order.market_id,
                            side="BUY",
                            base_price=str(base_price),
                            first_depth_price=str(first_ask_price),
                            deviation_pct=str(depth_deviation * 100),
                        )
                        return fallback_slippage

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
                # Sanity check: first bid level should be near best_bid_price
                first_bid_price = Decimal(str(orderbook_snapshot.bids[0].get("price", 0)))
                if base_price > 0 and first_bid_price > 0:
                    depth_deviation = abs(first_bid_price - base_price) / base_price
                    if depth_deviation > Decimal("0.5"):
                        logger.warning(
                            "orderbook_depth_inconsistent_with_top_of_book",
                            market_id=order.market_id,
                            side="SELL",
                            base_price=str(base_price),
                            first_depth_price=str(first_bid_price),
                            deviation_pct=str(depth_deviation * 100),
                        )
                        return fallback_slippage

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
        return fallback_slippage

    def calculate_fee(self, trade_value: Decimal) -> Decimal:
        """Calculate trading fee at fill time.

        For "notional" fee model: charges fee on trade notional value.
        For "profit_based" fee model: defers trading fee to position close,
        only charges gas at fill time. This matches Polymarket's fee structure
        where fees are charged on profits only.

        Args:
            trade_value: Trade value (quantity * price).

        Returns:
            Fee amount at fill time (trading fee + gas, or gas only if profit_based).
        """
        total_fee = Decimal("0")

        if self.enable_fees and self.fee_model != "profit_based":
            total_fee += trade_value * self.fee_rate

        # Gas fee always applies at fill time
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
        timestamp: Optional[datetime] = None,
    ) -> Decimal:
        """Calculate market impact for large orders.

        Uses subgraph trade distribution data if available for more accurate
        impact estimation based on historical trade patterns.

        Args:
            order: Order to calculate impact for.
            orderbook_snapshot: Current orderbook snapshot.
            base_price: Base price before impact.
            timestamp: Current timestamp for historical data lookup.

        Returns:
            Market impact (price movement).
        """
        if not self.enable_market_impact:
            return Decimal("0")
        
        # Try to use subgraph-based impact estimation if enabled
        if self.use_subgraph_impact and self.data_provider and order.outcome_id:
            try:
                order_size_usd = float(order.quantity * base_price)
                impact_pct = self.data_provider.get_market_impact_estimate(
                    token_id=order.outcome_id,
                    order_size_usd=order_size_usd,
                    at_timestamp=timestamp,
                )
                impact = base_price * Decimal(str(impact_pct))
                
                # Apply direction: buys push price up, sells push down
                if order.side == OrderSide.SELL:
                    impact = -impact
                
                logger.debug(
                    "subgraph_impact_calculated",
                    order_size=order_size_usd,
                    impact_pct=impact_pct,
                    impact=float(impact),
                )
                return abs(impact)  # Return absolute impact, direction handled elsewhere
            except Exception as e:
                logger.debug(
                    "subgraph_impact_fallback",
                    error=str(e),
                    outcome_id=order.outcome_id[:10] if order.outcome_id else None,
                )
                # Fall through to standard calculation
        
        # Standard orderbook-based calculation
        if not orderbook_snapshot:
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
                return [self.simulate_fill(order, orderbook_snapshots[0], timestamp=datetime.now(timezone.utc))]
            return []

        slice_size = order.quantity / Decimal(str(slices))
        fill_results = []
        base_time = datetime.now(timezone.utc)

        for i in range(slices):
            # Create slice order with incremental timestamp
            slice_time = base_time + timedelta(minutes=duration_minutes * i / slices)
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
            fill_result = self.simulate_fill(slice_order, snapshot, timestamp=slice_time)
            fill_results.append(fill_result)

        return fill_results

    def get_impact_statistics(self) -> Dict[str, float]:
        """Get market impact tracking statistics.
        
        Returns:
            Dictionary with impact tracking statistics.
        """
        if self.impact_tracker:
            return self.impact_tracker.get_statistics()
        return {
            "trades_tracked": 0,
            "total_impact_created_bps": 0,
            "avg_impact_per_trade_bps": 0,
            "markets_with_active_impact": 0,
        }
    
    def reset_impact_tracker(self) -> None:
        """Reset the market impact tracker for a new backtest run."""
        if self.impact_tracker:
            self.impact_tracker.reset()
