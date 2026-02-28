"""
Order book microstructure analyzer.

Extracts alpha signals from order book depth, spread, flow, and informed trading patterns.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from statistics import stdev
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService, TradeExecution
from polytrader.data.storage import Database, OrderbookSnapshotRepository, get_database

logger = get_logger(__name__)


@dataclass
class OrderbookSignals:
    """Comprehensive orderbook microstructure signals."""

    market_id: str
    outcome_id: str
    timestamp: datetime

    # Required fields (no defaults)
    # Spread metrics
    spread_pct: float  # Spread as % of mid price
    
    # Depth metrics
    imbalance_ratio: float  # bid_depth / ask_depth
    total_depth: Decimal  # Total liquidity
    
    # Flow metrics
    buy_pressure: float  # 0.0 to 1.0
    sell_pressure: float  # 0.0 to 1.0
    net_flow: float  # -1.0 to 1.0
    
    # Informed trading
    informed_score: float  # 0.0 to 1.0
    large_order_count: int
    
    # Combined signal
    signal_strength: float  # -1.0 (strong sell) to 1.0 (strong buy)
    confidence: float  # 0.0 to 1.0
    
    # Optional fields (with defaults - must come after required fields)
    spread_percentile: Optional[float] = None  # Spread vs historical (0-1)
    depth_concentration: Optional[float] = None  # Gini coefficient (0-1)
    flow_momentum: Optional[float] = None  # Flow acceleration
    whale_direction: Optional[str] = None  # "BUY", "SELL", None
    slippage_100: Optional[Decimal] = None  # Expected slippage for $100
    slippage_1000: Optional[Decimal] = None  # Expected slippage for $1000


@dataclass
class InformedTradingScore:
    """Informed trading activity score."""

    market_id: str
    outcome_id: str
    timestamp: datetime
    score: float  # 0.0 (retail noise) to 1.0 (informed trader)
    indicators: dict[str, float]  # Individual indicator scores


@dataclass
class LiquidityEvent:
    """Sudden liquidity change detection."""
    
    market_id: str
    outcome_id: str
    timestamp: datetime
    event_type: str  # "ADD", "REMOVE", "SPIKE"
    side: str  # "BID", "ASK", "BOTH"
    size_change: Decimal  # Absolute change in depth
    pct_change: float  # Percentage change
    price_level: Decimal  # Price where event occurred
    duration_seconds: int  # How long the change lasted
    is_sustained: bool  # Still present after 5 minutes


@dataclass
class HiddenOrderSignal:
    """Iceberg/hidden order detection."""
    
    market_id: str
    outcome_id: str
    timestamp: datetime
    side: str  # "BID" or "ASK"
    estimated_size: Decimal  # Estimated hidden size
    confidence: float  # 0-1, how confident we are
    indicators: dict[str, float]  # Individual detection signals
    price_level: Decimal  # Where the hidden order likely is


@dataclass
class FlowToxicity:
    """Order flow toxicity (adverse selection risk)."""
    
    market_id: str
    outcome_id: str
    timestamp: datetime
    toxicity_score: float  # 0-1, higher = more toxic
    vpin: float  # Volume-Synchronized Probability of Informed Trading
    trade_imbalance: float  # -1 to 1
    adverse_selection_prob: float  # 0-1
    components: dict[str, float]  # Individual metrics


class OrderbookAnalyzer:
    """Analyze order book microstructure for trading signals."""

    # Thresholds
    LARGE_ORDER_THRESHOLD = Decimal("1000")  # $1000+ is "whale"
    SPREAD_WIDE_THRESHOLD = 0.05  # 5%+ spread is wide
    IMBALANCE_STRONG_THRESHOLD = 2.0  # 2:1 ratio is strong imbalance

    def __init__(
        self,
        database: Optional[Database] = None,
        streaming_service: Optional[OrderbookStreamingService] = None,
    ) -> None:
        """Initialize analyzer.

        Args:
            database: Database instance (uses global if None).
            streaming_service: Streaming service for real-time data.
        """
        self.database = database or get_database()
        self.streaming_service = streaming_service

        # Track recent trades for flow analysis
        self.recent_trades: dict[tuple[str, str], list[TradeExecution]] = {}

        # Register for trade updates if streaming service available
        if self.streaming_service:
            self.streaming_service.register_trade_handler(self._on_trade_execution)

    def analyze_order_book(
        self,
        market_id: str,
        outcome_id: str,
        snapshot_override: Optional[OrderbookSnapshot] = None
    ) -> Optional[OrderbookSignals]:
        """Calculate comprehensive microstructure features.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            snapshot_override: Optional point-in-time snapshot for backtesting.
                When provided, this snapshot is used instead of loading latest from DB.
                CRITICAL for backtest correctness - prevents look-ahead bias.

        Returns:
            OrderbookSignals with all calculated metrics, or None if insufficient data.
        """
        # Use override (backtest) or get latest snapshot (live)
        if snapshot_override is not None:
            snapshot = snapshot_override
            logger.debug(
                "using_backtest_orderbook_snapshot_override",
                market_id=market_id,
                outcome_id=outcome_id,
                snapshot_timestamp=snapshot.timestamp.isoformat() if snapshot.timestamp else None,
            )
        else:
            # Get latest snapshot from DB
            snapshot = self._get_latest_snapshot(market_id, outcome_id)
            if not snapshot:
                logger.debug("no_orderbook_snapshot", market_id=market_id, outcome_id=outcome_id)
                return None

        # Calculate spread analysis
        spread_pct = self._calculate_spread_pct(snapshot)
        spread_percentile = self._calculate_spread_percentile(market_id, outcome_id, snapshot.spread)

        # Calculate depth metrics
        imbalance_ratio = snapshot.imbalance_ratio or 1.0
        total_depth = snapshot.total_depth or Decimal("0")
        depth_concentration = self._calculate_depth_concentration(snapshot)

        # Calculate order flow
        buy_pressure, sell_pressure, net_flow = self._calculate_order_flow(market_id, outcome_id)
        flow_momentum = self._calculate_flow_momentum(market_id, outcome_id)

        # Detect informed trading
        informed_result = self.detect_informed_trading(market_id, outcome_id)
        informed_score = informed_result.score if informed_result else 0.0

        # Detect large orders
        large_order_count = self._count_large_orders(snapshot)
        whale_direction = self._detect_whale_direction(market_id, outcome_id)

        # Estimate price impact
        slippage_100 = self._estimate_slippage(snapshot, Decimal("100"))
        slippage_1000 = self._estimate_slippage(snapshot, Decimal("1000"))

        # Calculate combined signal
        signal_strength, confidence = self._calculate_combined_signal(
            imbalance_ratio=imbalance_ratio,
            net_flow=net_flow,
            informed_score=informed_score,
            spread_pct=spread_pct,
        )

        return OrderbookSignals(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=datetime.now(timezone.utc),
            spread_pct=spread_pct,
            spread_percentile=spread_percentile,
            imbalance_ratio=imbalance_ratio,
            total_depth=total_depth,
            depth_concentration=depth_concentration,
            buy_pressure=buy_pressure,
            sell_pressure=sell_pressure,
            net_flow=net_flow,
            flow_momentum=flow_momentum,
            informed_score=informed_score,
            large_order_count=large_order_count,
            whale_direction=whale_direction,
            slippage_100=slippage_100,
            slippage_1000=slippage_1000,
            signal_strength=signal_strength,
            confidence=confidence,
        )

    def detect_informed_trading(self, market_id: str, outcome_id: str) -> Optional[InformedTradingScore]:
        """Identify smart money activity.

        Indicators:
        - Large orders that DON'T move price much (absorbing liquidity)
        - Consistent directional flow over 5-15 minutes
        - Orders placed ahead of price moves (predictive)
        - Low regret (orders not quickly reversed)

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            InformedTradingScore with score 0.0-1.0, or None if insufficient data.
        """
        indicators = {}

        # 1. Large order price stability (low impact despite size)
        large_order_stability = self._measure_large_order_stability(market_id, outcome_id)
        indicators["large_order_stability"] = large_order_stability

        # 2. Directional consistency
        flow_consistency = self._measure_flow_consistency(market_id, outcome_id)
        indicators["flow_consistency"] = flow_consistency

        # 3. Predictive power (orders ahead of moves)
        predictive_score = self._measure_predictive_power(market_id, outcome_id)
        indicators["predictive_power"] = predictive_score

        # 4. Low regret (no quick reversals)
        regret_score = self._measure_regret(market_id, outcome_id)
        indicators["low_regret"] = 1.0 - regret_score  # Invert: low regret is good

        # Combined score (weighted average)
        weights = {"large_order_stability": 0.3, "flow_consistency": 0.3, "predictive_power": 0.25, "low_regret": 0.15}

        total_score = sum(indicators[key] * weights[key] for key in weights if indicators.get(key) is not None)

        return InformedTradingScore(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=datetime.now(timezone.utc),
            score=total_score,
            indicators=indicators,
        )

    def calculate_orderbook_pressure(self, market_id: str, outcome_id: str) -> float:
        """Calculate net pressure score from -1.0 (extreme sell) to +1.0 (extreme buy).

        Combines:
        - Bid/ask depth imbalance (weighted by distance from mid)
        - Recent trade flow direction
        - Order arrival rate (bids vs asks)
        - Large order positioning

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            Pressure score from -1.0 to 1.0.
        """
        snapshot = self._get_latest_snapshot(market_id, outcome_id)
        if not snapshot:
            return 0.0

        # 1. Depth imbalance (40% weight)
        imbalance_ratio = snapshot.imbalance_ratio or 1.0
        # Normalize to -1 to 1 scale
        depth_pressure = (imbalance_ratio - 1.0) / (imbalance_ratio + 1.0)
        depth_pressure = max(-1.0, min(1.0, depth_pressure))

        # 2. Trade flow (40% weight)
        buy_pressure, sell_pressure, net_flow = self._calculate_order_flow(market_id, outcome_id)
        flow_pressure = net_flow

        # 3. Large order positioning (20% weight)
        whale_direction = self._detect_whale_direction(market_id, outcome_id)
        whale_pressure = 0.0
        if whale_direction == "BUY":
            whale_pressure = 0.5
        elif whale_direction == "SELL":
            whale_pressure = -0.5

        # Combined pressure
        total_pressure = 0.4 * depth_pressure + 0.4 * flow_pressure + 0.2 * whale_pressure

        return float(max(-1.0, min(1.0, total_pressure)))

    # Helper methods

    def _get_latest_snapshot(self, market_id: str, outcome_id: str) -> Optional[OrderbookSnapshot]:
        """Get latest orderbook snapshot.

        Returns domain OrderbookSnapshot, not ORM model, to avoid DetachedInstanceError.
        """
        # Try streaming service first (in-memory, faster)
        if self.streaming_service:
            snapshot = self.streaming_service.get_latest_snapshot(market_id, outcome_id)
            if snapshot:
                return snapshot

        # Fall back to database
        with self.database.session() as session:
            repo = OrderbookSnapshotRepository(session)
            orm_snapshot = repo.get_latest(market_id, outcome_id)
            if orm_snapshot:
                # Convert ORM model to domain object within session context
                # to prevent DetachedInstanceError when accessing attributes later
                return OrderbookSnapshot(
                    id=orm_snapshot.id,
                    market_id=orm_snapshot.market_id,
                    outcome_id=orm_snapshot.outcome_id,
                    timestamp=orm_snapshot.timestamp,
                    best_bid_price=orm_snapshot.best_bid_price,
                    best_bid_size=orm_snapshot.best_bid_size,
                    best_ask_price=orm_snapshot.best_ask_price,
                    best_ask_size=orm_snapshot.best_ask_size,
                    midpoint=orm_snapshot.midpoint,
                    spread=orm_snapshot.spread,
                    bids=orm_snapshot.bids,
                    asks=orm_snapshot.asks,
                )
            return None

    def get_snapshot(self, market_id: str, outcome_id: str) -> Optional[OrderbookSnapshot]:
        """Get latest orderbook snapshot (public API for ML/OrderbookFeatures)."""
        return self._get_latest_snapshot(market_id, outcome_id)

    def _calculate_spread_pct(self, snapshot: OrderbookSnapshot) -> float:
        """Calculate spread as percentage of mid price."""
        if not snapshot.spread or not snapshot.midpoint or snapshot.midpoint == 0:
            return 0.0
        return float((snapshot.spread / snapshot.midpoint) * 100)

    def _calculate_spread_percentile(
        self, market_id: str, outcome_id: str, current_spread: Optional[Decimal]
    ) -> Optional[float]:
        """Calculate spread percentile vs historical (with Redis caching).

        Uses CachedOrderbookRepository to avoid redundant DB queries for the same
        market/outcome within the 15-minute cache TTL window. This reduces DB load
        from 11,000 queries/hour (Tier 2) to ~1,100 queries/hour (90% reduction).

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            current_spread: Current spread to calculate percentile for.

        Returns:
            Percentile (0.0-1.0) or None if insufficient data.
            0.0 = current spread is lowest in recent history
            1.0 = current spread is widest in recent history
        """
        if not current_spread:
            return None

        # Use cached repository (follows CachedFactorRepository pattern)
        # Cache-aside: Redis lookup first, DB query on miss, backfill cache
        # TTL: 15 minutes (aligns with Tier 1 refresh cycle)
        # Fallback: If Redis unavailable, directly queries DB (same behavior as before)
        from polytrader.data.storage.repositories.cached_orderbook_repository import (
            CachedOrderbookRepository
        )

        with self.database.session() as session:
            cached_repo = CachedOrderbookRepository(session)
            return cached_repo.get_spread_percentile(
                market_id,
                outcome_id,
                current_spread,
                lookback_hours=1.0,  # 1 hour lookback (Phase 2 optimization)
            )

    def _calculate_depth_concentration(self, snapshot: OrderbookSnapshot) -> Optional[float]:
        """Calculate Gini coefficient for order size distribution (0=equal, 1=concentrated)."""
        if not snapshot.bids or not snapshot.asks:
            return None

        # Combine all order sizes
        sizes = [Decimal(str(b.get("size", 0))) for b in snapshot.bids]
        sizes += [Decimal(str(a.get("size", 0))) for a in snapshot.asks]

        if not sizes or len(sizes) < 2:
            return None

        # Sort sizes
        sizes_sorted = sorted(sizes)
        n = len(sizes_sorted)

        # Calculate Gini coefficient
        cumulative_sum = sum((i + 1) * size for i, size in enumerate(sizes_sorted))
        total_sum = sum(sizes_sorted)

        if total_sum == 0:
            return None

        gini = (2 * float(cumulative_sum)) / (n * float(total_sum)) - (n + 1) / n

        return float(max(0.0, min(1.0, gini)))

    def _calculate_order_flow(self, market_id: str, outcome_id: str) -> tuple[float, float, float]:
        """Calculate buy/sell pressure and net flow from recent trades.

        Returns:
            Tuple of (buy_pressure, sell_pressure, net_flow).
        """
        key = (market_id, outcome_id)
        recent_trades = self.recent_trades.get(key, [])

        if not recent_trades:
            return (0.5, 0.5, 0.0)  # Neutral

        # Filter to last 5 minutes
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
        recent = [t for t in recent_trades if t.timestamp >= cutoff]

        if not recent:
            return (0.5, 0.5, 0.0)

        # Calculate volume by side
        buy_volume = sum(t.size for t in recent if t.is_buy())
        sell_volume = sum(t.size for t in recent if t.is_sell())
        total_volume = buy_volume + sell_volume

        if total_volume == 0:
            return (0.5, 0.5, 0.0)

        buy_pressure = float(buy_volume / total_volume)
        sell_pressure = float(sell_volume / total_volume)
        net_flow = buy_pressure - sell_pressure

        return (buy_pressure, sell_pressure, net_flow)

    def _calculate_flow_momentum(self, market_id: str, outcome_id: str) -> Optional[float]:
        """Calculate flow acceleration/deceleration."""
        key = (market_id, outcome_id)
        recent_trades = self.recent_trades.get(key, [])

        if len(recent_trades) < 10:
            return None

        # Split into two periods
        cutoff_recent = datetime.now(timezone.utc) - timedelta(minutes=3)
        cutoff_older = datetime.now(timezone.utc) - timedelta(minutes=6)

        recent_period = [t for t in recent_trades if t.timestamp >= cutoff_recent]
        older_period = [t for t in recent_trades if cutoff_older <= t.timestamp < cutoff_recent]

        if not recent_period or not older_period:
            return None

        # Calculate net flow for each period
        recent_buy = sum(t.size for t in recent_period if t.is_buy())
        recent_sell = sum(t.size for t in recent_period if t.is_sell())
        recent_total = recent_buy + recent_sell

        older_buy = sum(t.size for t in older_period if t.is_buy())
        older_sell = sum(t.size for t in older_period if t.is_sell())
        older_total = older_buy + older_sell

        if recent_total == 0 or older_total == 0:
            return None

        recent_net_flow = (recent_buy - recent_sell) / recent_total
        older_net_flow = (older_buy - older_sell) / older_total

        # Momentum is change in net flow
        momentum = float(recent_net_flow - older_net_flow)

        return momentum

    def _count_large_orders(self, snapshot: OrderbookSnapshot) -> int:
        """Count orders above large order threshold."""
        if not snapshot.bids or not snapshot.asks:
            return 0

        large_orders = 0

        for bid in snapshot.bids:
            size = Decimal(str(bid.get("size", 0)))
            price = Decimal(str(bid.get("price", 0)))
            value = size * price
            if value >= self.LARGE_ORDER_THRESHOLD:
                large_orders += 1

        for ask in snapshot.asks:
            size = Decimal(str(ask.get("size", 0)))
            price = Decimal(str(ask.get("price", 0)))
            value = size * price
            if value >= self.LARGE_ORDER_THRESHOLD:
                large_orders += 1

        return large_orders

    def _detect_whale_direction(self, market_id: str, outcome_id: str) -> Optional[str]:
        """Detect if whales are predominantly buying or selling."""
        key = (market_id, outcome_id)
        recent_trades = self.recent_trades.get(key, [])

        if not recent_trades:
            return None

        # Filter to large trades in last 15 minutes
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)
        large_trades = [
            t
            for t in recent_trades
            if t.timestamp >= cutoff and (t.price * t.size) >= self.LARGE_ORDER_THRESHOLD
        ]

        if len(large_trades) < 3:
            return None

        # Calculate net large order flow
        large_buy = sum(t.size for t in large_trades if t.is_buy())
        large_sell = sum(t.size for t in large_trades if t.is_sell())

        if float(large_buy) > float(large_sell) * 1.5:
            return "BUY"
        elif float(large_sell) > float(large_buy) * 1.5:
            return "SELL"

        return None

    def _estimate_slippage(self, snapshot: OrderbookSnapshot, order_size_usd: Decimal) -> Optional[Decimal]:
        """Estimate slippage for given order size."""
        if not snapshot.midpoint or snapshot.midpoint == 0:
            return None

        # For buy order, walk up the ask side
        # For simplicity, assume buy order
        if not snapshot.asks or not snapshot.asks:
            return None

        mid_price = snapshot.midpoint
        remaining = order_size_usd
        weighted_price_sum = Decimal("0")
        total_filled = Decimal("0")

        for ask in snapshot.asks:
            price = Decimal(str(ask.get("price", 0)))
            size = Decimal(str(ask.get("size", 0)))
            level_value = price * size

            if remaining <= 0:
                break

            fill = min(remaining, level_value)
            weighted_price_sum += (fill / price) * price  # Quantity * price
            total_filled += fill / price  # Quantity
            remaining -= fill

        if total_filled == 0:
            return None

        avg_fill_price = weighted_price_sum / total_filled

        # Slippage as % from mid
        slippage = abs(avg_fill_price - mid_price) / mid_price

        return slippage

    def _calculate_combined_signal(
        self, imbalance_ratio: float, net_flow: float, informed_score: float, spread_pct: float
    ) -> tuple[float, float]:
        """Calculate combined signal strength and confidence.

        Returns:
            Tuple of (signal_strength, confidence).
        """
        # Signal strength (directional): -1 to 1
        # Positive = BUY signal, Negative = SELL signal

        # 1. Imbalance contribution (40%)
        imbalance_signal = (imbalance_ratio - 1.0) / (imbalance_ratio + 1.0)
        imbalance_signal = max(-1.0, min(1.0, imbalance_signal))

        # 2. Flow contribution (40%)
        flow_signal = net_flow

        # 3. Informed score boost (20%)
        # If informed traders are active, amplify the signal
        informed_boost = informed_score * (imbalance_signal + flow_signal) / 2

        # Combined
        signal_strength = 0.4 * imbalance_signal + 0.4 * flow_signal + 0.2 * informed_boost

        # Confidence: higher when multiple signals align
        # Lower confidence for wide spreads (poor liquidity)
        alignment = abs(imbalance_signal + flow_signal) / 2  # How much do they agree?
        spread_penalty = 1.0 - min(spread_pct / 10.0, 1.0)  # Penalty for wide spreads

        confidence = (0.5 * alignment + 0.3 * informed_score + 0.2 * spread_penalty)
        confidence = max(0.0, min(1.0, confidence))

        return (float(signal_strength), float(confidence))

    # Informed trading helper methods

    def _measure_large_order_stability(self, market_id: str, outcome_id: str) -> float:
        """Measure how stable price is despite large orders (0-1)."""
        # Get recent large trades and price changes
        key = (market_id, outcome_id)
        recent_trades = self.recent_trades.get(key, [])

        if len(recent_trades) < 5:
            return 0.5  # Neutral

        cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)
        large_trades = [
            t
            for t in recent_trades
            if t.timestamp >= cutoff and (t.price * t.size) >= self.LARGE_ORDER_THRESHOLD
        ]

        if len(large_trades) < 2:
            return 0.5

        # Calculate price volatility around large trades
        # Low volatility despite large trades = informed (absorbing liquidity)
        prices = [t.price for t in large_trades]
        if len(prices) < 2:
            return 0.5

        price_std = stdev([float(p) for p in prices])
        avg_price = sum(prices) / len(prices)

        # Coefficient of variation
        cv = price_std / float(avg_price) if avg_price > 0 else 1.0

        # Lower CV = more stable = higher score
        stability_score = max(0.0, 1.0 - cv * 10)  # Normalize

        return stability_score

    def _measure_flow_consistency(self, market_id: str, outcome_id: str) -> float:
        """Measure directional consistency over time (0-1)."""
        key = (market_id, outcome_id)
        recent_trades = self.recent_trades.get(key, [])

        if len(recent_trades) < 10:
            return 0.5

        # Split into 3 time buckets
        cutoff_1 = datetime.now(timezone.utc) - timedelta(minutes=5)
        cutoff_2 = datetime.now(timezone.utc) - timedelta(minutes=10)
        cutoff_3 = datetime.now(timezone.utc) - timedelta(minutes=15)

        period_1 = [t for t in recent_trades if t.timestamp >= cutoff_1]
        period_2 = [t for t in recent_trades if cutoff_1 > t.timestamp >= cutoff_2]
        period_3 = [t for t in recent_trades if cutoff_2 > t.timestamp >= cutoff_3]

        # Calculate net flow for each period
        flows = []
        for period in [period_1, period_2, period_3]:
            if not period:
                continue
            buy_vol = sum(t.size for t in period if t.is_buy())
            sell_vol = sum(t.size for t in period if t.is_sell())
            total_vol = buy_vol + sell_vol
            if total_vol > 0:
                net_flow = float((buy_vol - sell_vol) / total_vol)
                flows.append(net_flow)

        if len(flows) < 2:
            return 0.5

        # Consistency = low variance in flows
        flow_std = stdev(flows) if len(flows) > 1 else 0.0
        consistency = max(0.0, 1.0 - flow_std)

        return consistency

    def _measure_predictive_power(self, market_id: str, outcome_id: str) -> float:
        """Measure if orders are placed ahead of price moves (0-1)."""
        # This would require comparing order timing vs price changes
        # Simplified: check if large orders predict subsequent price direction

        key = (market_id, outcome_id)
        recent_trades = self.recent_trades.get(key, [])

        if len(recent_trades) < 10:
            return 0.5

        # Get large trades and subsequent price moves
        # For now, return neutral (would need more sophisticated analysis)
        return 0.5

    def _measure_regret(self, market_id: str, outcome_id: str) -> float:
        """Measure order regret - quick reversals indicate low conviction (0-1)."""
        key = (market_id, outcome_id)
        recent_trades = self.recent_trades.get(key, [])

        if len(recent_trades) < 10:
            return 0.5

        # Look for quick reversals (buy followed by sell within 5 minutes)
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
        recent = [t for t in recent_trades if t.timestamp >= cutoff]

        if len(recent) < 4:
            return 0.5

        # Count reversals
        reversals = 0
        for i in range(len(recent) - 1):
            if recent[i].side != recent[i + 1].side:
                reversals += 1

        # High reversals = high regret
        regret_ratio = reversals / max(len(recent) - 1, 1)

        return regret_ratio
    
    # ========================================
    # ENHANCED MICROSTRUCTURE METHODS (Phase 1)
    # ========================================
    
    def detect_liquidity_events(
        self,
        market_id: str,
        outcome_id: str,
        lookback_window: int = 10,
        threshold_pct: float = 0.10
    ) -> list[LiquidityEvent]:
        """Detect sudden liquidity changes (additions/removals >threshold%).

        Identifies:
        - Large liquidity additions (potential support/resistance)
        - Sudden liquidity removals (potential stop hunts or manipulation)
        - Liquidity spikes (temporary or sustained)

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            lookback_window: Number of recent snapshots to analyze.
            threshold_pct: Minimum percentage change to trigger event (default 10%).

        Returns:
            List of detected liquidity events, sorted by timestamp (most recent first).
        """
        events = []

        try:
            # Get recent snapshots from database and convert to domain objects
            # within session context to avoid DetachedInstanceError
            with self.database.session() as session:
                repo = OrderbookSnapshotRepository(session)
                orm_snapshots = repo.get_recent(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    limit=lookback_window
                )

                # Convert ORM models to domain objects within session context
                snapshots = [
                    OrderbookSnapshot(
                        id=s.id,
                        market_id=s.market_id,
                        outcome_id=s.outcome_id,
                        timestamp=s.timestamp,
                        best_bid_price=s.best_bid_price,
                        best_bid_size=s.best_bid_size,
                        best_ask_price=s.best_ask_price,
                        best_ask_size=s.best_ask_size,
                        midpoint=s.midpoint,
                        spread=s.spread,
                        bids=s.bids,
                        asks=s.asks,
                        bid_depth=s.bid_depth,
                        ask_depth=s.ask_depth,
                        total_depth=s.total_depth,
                        imbalance_ratio=s.imbalance_ratio,
                    )
                    for s in orm_snapshots
                ]

            if len(snapshots) < 2:
                return events

            # Analyze consecutive snapshot pairs for significant changes
            for i in range(len(snapshots) - 1):
                current = snapshots[i]
                previous = snapshots[i + 1]

                # Check bid side
                bid_change_pct = self._calculate_depth_change_pct(
                    previous.bid_depth, current.bid_depth
                )

                if abs(bid_change_pct) >= threshold_pct:
                    event = LiquidityEvent(
                        market_id=market_id,
                        outcome_id=outcome_id,
                        timestamp=current.timestamp,
                        event_type="ADD" if bid_change_pct > 0 else "REMOVE",
                        side="BID",
                        size_change=current.bid_depth - previous.bid_depth if current.bid_depth and previous.bid_depth else Decimal("0"),
                        pct_change=bid_change_pct,
                        price_level=current.best_bid_price or Decimal("0"),
                        duration_seconds=int((current.timestamp - previous.timestamp).total_seconds()),
                        is_sustained=self._is_event_sustained(snapshots, i, "BID")
                    )
                    events.append(event)

                # Check ask side
                ask_change_pct = self._calculate_depth_change_pct(
                    previous.ask_depth, current.ask_depth
                )

                if abs(ask_change_pct) >= threshold_pct:
                    event = LiquidityEvent(
                        market_id=market_id,
                        outcome_id=outcome_id,
                        timestamp=current.timestamp,
                        event_type="ADD" if ask_change_pct > 0 else "REMOVE",
                        side="ASK",
                        size_change=current.ask_depth - previous.ask_depth if current.ask_depth and previous.ask_depth else Decimal("0"),
                        pct_change=ask_change_pct,
                        price_level=current.best_ask_price or Decimal("0"),
                        duration_seconds=int((current.timestamp - previous.timestamp).total_seconds()),
                        is_sustained=self._is_event_sustained(snapshots, i, "ASK")
                    )
                    events.append(event)

                # Check for symmetric spikes (both sides)
                if abs(bid_change_pct) >= threshold_pct and abs(ask_change_pct) >= threshold_pct:
                    if (bid_change_pct > 0) == (ask_change_pct > 0):  # Same direction
                        events[-1].side = "BOTH"  # Update last event
                        events[-1].event_type = "SPIKE"

            logger.debug(
                "liquidity_events_detected",
                market_id=market_id,
                outcome_id=outcome_id,
                events_count=len(events)
            )
            
        except Exception as e:
            logger.error(
                "liquidity_event_detection_failed",
                market_id=market_id,
                error=str(e)
            )
        
        return events
    
    def estimate_market_impact(
        self,
        snapshot: OrderbookSnapshot,
        trade_size: Decimal,
        side: str,
        model: str = "sqrt"
    ) -> Decimal:
        """Enhanced market impact estimation with multiple models.
        
        Predicts slippage for various trade sizes using different impact models:
        - "linear": Simple linear impact (conservative)
        - "sqrt": Square root model (Kyle 1985) - more realistic
        - "powerlaw": Power law with exponent 0.6 (empirical fit)
        
        Args:
            snapshot: Current orderbook snapshot.
            trade_size: Trade size in USD.
            side: "BUY" or "SELL".
            model: Impact model to use ("linear", "sqrt", "powerlaw").
            
        Returns:
            Estimated slippage in USD.
        """
        if not snapshot or trade_size <= 0:
            return Decimal("0")
        
        # Get relevant order book side
        if side.upper() == "BUY":
            levels = snapshot.asks or []
            best_price = snapshot.best_ask_price
        else:
            levels = snapshot.bids or []
            best_price = snapshot.best_bid_price
        
        if not levels or not best_price:
            # No liquidity - assume high impact
            return trade_size * Decimal("0.05")  # 5% impact
        
        # Calculate volume-weighted average price (VWAP) for the trade
        remaining_size = float(trade_size)
        weighted_price = 0.0
        total_filled = 0.0
        
        for level in levels:
            price = float(level.get("price", 0))
            size = float(level.get("size", 0))
            
            if size == 0:
                continue
            
            fill_size = min(remaining_size, size)
            weighted_price += price * fill_size
            total_filled += fill_size
            remaining_size -= fill_size
            
            if remaining_size <= 0:
                break
        
        if total_filled == 0:
            return trade_size * Decimal("0.05")
        
        # Calculate basic slippage (difference from best price)
        vwap = weighted_price / total_filled
        basic_slippage = abs(vwap - float(best_price)) * total_filled
        
        # Apply model-specific adjustments
        if model == "sqrt":
            # Square root impact model (more realistic for liquid markets)
            # Impact scales as sqrt(trade_size / market_depth)
            market_depth = float(snapshot.total_depth or Decimal("1"))
            impact_ratio = (float(trade_size) / market_depth) ** 0.5
            adjusted_slippage = basic_slippage * (1.0 + impact_ratio)
        
        elif model == "powerlaw":
            # Power law model with exponent 0.6 (empirical)
            market_depth = float(snapshot.total_depth or Decimal("1"))
            impact_ratio = (float(trade_size) / market_depth) ** 0.6
            adjusted_slippage = basic_slippage * (1.0 + impact_ratio * 0.5)
        
        else:  # "linear" or default
            # Linear model (conservative estimate)
            adjusted_slippage = basic_slippage
        
        # Handle case where we couldn't fill entire order
        if remaining_size > 0:
            unfilled_penalty = remaining_size * 0.10  # 10% penalty for unfilled portion
            adjusted_slippage += unfilled_penalty
        
        return Decimal(str(adjusted_slippage))
    
    def calculate_flow_toxicity(
        self,
        market_id: str,
        outcome_id: str,
        window_trades: int = 50
    ) -> Optional[FlowToxicity]:
        """Calculate order flow toxicity (adverse selection risk).
        
        Implements VPIN (Volume-Synchronized Probability of Informed Trading)
        and other adverse selection metrics.
        
        High toxicity indicates:
        - Informed traders are active
        - Market makers face adverse selection
        - Spreads should widen
        - Liquidity provision is risky
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            window_trades: Number of recent trades to analyze.
            
        Returns:
            FlowToxicity with toxicity score 0-1, or None if insufficient data.
        """
        key = (market_id, outcome_id)
        recent_trades = self.recent_trades.get(key, [])[-window_trades:]
        
        if len(recent_trades) < 20:
            return None
        
        try:
            # 1. Calculate Volume-Synchronized PIN (VPIN)
            # Split trades into buckets by volume
            bucket_size = sum(t.size for t in recent_trades) / 5  # 5 buckets
            
            buckets = []
            current_bucket = []
            current_volume = 0.0
            
            for trade in recent_trades:
                current_bucket.append(trade)
                current_volume += trade.size
                
                if current_volume >= bucket_size:
                    buckets.append(current_bucket)
                    current_bucket = []
                    current_volume = 0.0
            
            if len(buckets) < 2:
                return None
            
            # Calculate order imbalance for each bucket
            imbalances = []
            for bucket in buckets:
                buy_volume = sum(t.size for t in bucket if t.is_buy())
                sell_volume = sum(t.size for t in bucket if t.is_sell())
                total_volume = buy_volume + sell_volume
                
                if total_volume > 0:
                    imbalance = abs(buy_volume - sell_volume) / total_volume
                    imbalances.append(imbalance)
            
            vpin = sum(imbalances) / len(imbalances) if imbalances else 0.5
            
            # 2. Calculate trade imbalance (directional pressure)
            buy_volume = sum(t.size for t in recent_trades if t.is_buy())
            sell_volume = sum(t.size for t in recent_trades if t.is_sell())
            total_volume = buy_volume + sell_volume
            
            trade_imbalance = 0.0
            if total_volume > 0:
                trade_imbalance = (buy_volume - sell_volume) / total_volume
            
            # 3. Price impact measure (adverse selection probability)
            # Higher price impact from trades = more informed flow
            adverse_selection_prob = self._calculate_adverse_selection_probability(
                market_id, outcome_id, recent_trades
            )
            
            # 4. Combine components into toxicity score
            toxicity_score = (
                vpin * 0.5 +  # VPIN is primary indicator
                adverse_selection_prob * 0.3 +  # Adverse selection risk
                abs(trade_imbalance) * 0.2  # Directional pressure
            )
            
            toxicity_score = min(1.0, max(0.0, toxicity_score))
            
            components = {
                "vpin": vpin,
                "trade_imbalance": trade_imbalance,
                "adverse_selection": adverse_selection_prob,
                "num_trades": len(recent_trades),
                "num_buckets": len(buckets)
            }
            
            return FlowToxicity(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=datetime.now(timezone.utc),
                toxicity_score=toxicity_score,
                vpin=vpin,
                trade_imbalance=trade_imbalance,
                adverse_selection_prob=adverse_selection_prob,
                components=components
            )
            
        except Exception as e:
            logger.error(
                "flow_toxicity_calculation_failed",
                market_id=market_id,
                error=str(e)
            )
            return None
    
    def detect_hidden_orders(
        self,
        market_id: str,
        outcome_id: str
    ) -> list[HiddenOrderSignal]:
        """Detect iceberg/hidden orders from fill patterns.
        
        Indicators of hidden orders:
        - Price level that keeps refilling after being traded through
        - Consistent size replenishment at same price
        - Low visible depth but high execution volume
        - Minimal price impact despite large trades
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            
        Returns:
            List of hidden order signals with confidence scores.
        """
        signals = []
        
        try:
            # Get recent trades and current snapshot
            key = (market_id, outcome_id)
            recent_trades = self.recent_trades.get(key, [])[-100:]
            snapshot = self._get_latest_snapshot(market_id, outcome_id)
            
            if len(recent_trades) < 20 or not snapshot:
                return signals
            
            # Analyze price levels for hidden order behavior
            price_levels = self._group_trades_by_price(recent_trades)
            
            for price, trades in price_levels.items():
                if len(trades) < 3:
                    continue
                
                # Calculate indicators
                indicators = {}
                
                # 1. Refill rate - how quickly does depth return at this level?
                refill_rate = self._calculate_refill_rate(trades, snapshot, price)
                indicators["refill_rate"] = refill_rate
                
                # 2. Size consistency - are refills of similar size?
                size_consistency = self._calculate_size_consistency(trades)
                indicators["size_consistency"] = size_consistency
                
                # 3. Price impact - low impact despite volume suggests hidden depth
                price_impact = self._calculate_price_level_impact(trades, price)
                indicators["low_price_impact"] = 1.0 - price_impact
                
                # 4. Volume vs visible depth ratio
                total_volume = sum(t.size for t in trades)
                visible_depth = self._get_visible_depth_at_price(snapshot, price)
                volume_ratio = total_volume / max(visible_depth, 1.0)
                indicators["volume_ratio"] = min(volume_ratio / 5.0, 1.0)  # Normalize
                
                # Calculate confidence (weighted average)
                confidence = (
                    refill_rate * 0.3 +
                    size_consistency * 0.2 +
                    indicators["low_price_impact"] * 0.3 +
                    indicators["volume_ratio"] * 0.2
                )
                
                # Only report if confidence is high enough
                if confidence >= 0.6:
                    # Determine side based on trade direction
                    buy_volume = sum(t.size for t in trades if t.is_buy())
                    sell_volume = sum(t.size for t in trades if t.is_sell())
                    side = "BID" if buy_volume > sell_volume else "ASK"
                    
                    # Estimate hidden size based on volume/depth ratio
                    estimated_size = Decimal(str(total_volume - visible_depth))
                    
                    signal = HiddenOrderSignal(
                        market_id=market_id,
                        outcome_id=outcome_id,
                        timestamp=datetime.now(timezone.utc),
                        side=side,
                        estimated_size=max(estimated_size, Decimal("0")),
                        confidence=confidence,
                        indicators=indicators,
                        price_level=Decimal(str(price))
                    )
                    signals.append(signal)
            
            logger.debug(
                "hidden_orders_detected",
                market_id=market_id,
                signals_count=len(signals)
            )
            
        except Exception as e:
            logger.error(
                "hidden_order_detection_failed",
                market_id=market_id,
                error=str(e)
            )
        
        return signals
    
    # Helper methods for new features
    
    def _calculate_depth_change_pct(
        self,
        previous: Optional[Decimal],
        current: Optional[Decimal]
    ) -> float:
        """Calculate percentage change in depth."""
        if not previous or previous == 0:
            return 100.0 if current and current > 0 else 0.0
        
        if not current:
            return -100.0
        
        return float((current - previous) / previous * 100)
    
    def _is_event_sustained(
        self,
        snapshots: list[OrderbookSnapshot],
        event_index: int,
        side: str
    ) -> bool:
        """Check if liquidity event is sustained (still present after 5 minutes)."""
        if event_index == 0 or event_index >= len(snapshots) - 1:
            return False
        
        current = snapshots[event_index]
        
        # Look forward in time (earlier snapshots in list are more recent)
        for i in range(max(0, event_index - 5), event_index):
            snapshot = snapshots[i]
            time_diff = (current.timestamp - snapshot.timestamp).total_seconds()
            
            if time_diff >= 300:  # 5 minutes
                # Check if depth is still elevated
                if side == "BID":
                    return snapshot.bid_depth and current.bid_depth and \
                           snapshot.bid_depth >= current.bid_depth * Decimal("0.8")
                else:
                    return snapshot.ask_depth and current.ask_depth and \
                           snapshot.ask_depth >= current.ask_depth * Decimal("0.8")
        
        return False
    
    def _calculate_adverse_selection_probability(
        self,
        market_id: str,
        outcome_id: str,
        trades: list[TradeExecution]
    ) -> float:
        """Calculate probability of adverse selection from trade patterns."""
        if len(trades) < 10:
            return 0.5
        
        # Measure: Do trades move price against liquidity providers?
        adverse_moves = 0
        total_trades = 0
        
        for i in range(len(trades) - 1):
            current = trades[i]
            next_trade = trades[i + 1]
            
            # If next trade is in same direction and at worse price = adverse
            if current.is_buy() and next_trade.is_buy():
                if next_trade.price > current.price:
                    adverse_moves += 1
            elif current.is_sell() and next_trade.is_sell():
                if next_trade.price < current.price:
                    adverse_moves += 1
            
            total_trades += 1
        
        return adverse_moves / max(total_trades, 1)
    
    def _group_trades_by_price(
        self,
        trades: list[TradeExecution]
    ) -> dict[float, list[TradeExecution]]:
        """Group trades by price level (rounded to 2 decimals)."""
        price_groups = {}
        
        for trade in trades:
            price = round(trade.price, 2)
            if price not in price_groups:
                price_groups[price] = []
            price_groups[price].append(trade)
        
        return price_groups
    
    def _calculate_refill_rate(
        self,
        trades: list[TradeExecution],
        snapshot: OrderbookSnapshot,
        price: float
    ) -> float:
        """Calculate how quickly liquidity refills at a price level."""
        if len(trades) < 2:
            return 0.0
        
        # Measure time between trades at this price
        time_diffs = []
        for i in range(len(trades) - 1):
            diff = (trades[i].timestamp - trades[i + 1].timestamp).total_seconds()
            time_diffs.append(diff)
        
        avg_time = sum(time_diffs) / len(time_diffs) if time_diffs else 60.0
        
        # Faster refills = higher score (normalize to 0-1)
        # 5 seconds = 1.0, 60 seconds = 0.0
        refill_rate = max(0.0, 1.0 - (avg_time / 60.0))
        
        return refill_rate
    
    def _calculate_size_consistency(
        self,
        trades: list[TradeExecution]
    ) -> float:
        """Calculate consistency of trade sizes (low variance = higher score)."""
        if len(trades) < 2:
            return 0.0
        
        sizes = [t.size for t in trades]
        avg_size = sum(sizes) / len(sizes)
        
        if avg_size == 0:
            return 0.0
        
        variance = sum((s - avg_size) ** 2 for s in sizes) / len(sizes)
        std_dev = variance ** 0.5
        
        # Coefficient of variation (inverted)
        cv = std_dev / avg_size
        consistency = max(0.0, 1.0 - cv)
        
        return consistency
    
    def _calculate_price_level_impact(
        self,
        trades: list[TradeExecution],
        price: float
    ) -> float:
        """Calculate price impact from trades at a specific level."""
        if len(trades) < 2:
            return 0.5
        
        # Measure how much price moved after trades at this level
        price_moves = []
        for i in range(len(trades) - 1):
            current = trades[i]
            next_trade = trades[i + 1]
            
            price_change = abs(next_trade.price - current.price) / max(current.price, 0.01)
            price_moves.append(price_change)
        
        avg_impact = sum(price_moves) / len(price_moves) if price_moves else 0.0
        
        # Normalize to 0-1 (5% impact = 1.0)
        normalized_impact = min(avg_impact / 0.05, 1.0)
        
        return normalized_impact
    
    def _get_visible_depth_at_price(
        self,
        snapshot: OrderbookSnapshot,
        price: float
    ) -> float:
        """Get visible depth at a specific price level."""
        if not snapshot:
            return 0.0
        
        # Check both bids and asks
        for level in (snapshot.bids or []) + (snapshot.asks or []):
            level_price = level.get("price", 0.0)
            if abs(level_price - price) < 0.01:  # Within 1 cent
                return float(level.get("size", 0.0))
        
        return 0.0

    def _on_trade_execution(self, trade: TradeExecution) -> None:
        """Handle trade execution event.

        Args:
            trade: Trade execution event.
        """
        key = (trade.market_id, trade.outcome_id)

        # Add to recent trades
        if key not in self.recent_trades:
            self.recent_trades[key] = []

        self.recent_trades[key].append(trade)

        # Keep only last 1000 trades per market
        self.recent_trades[key] = self.recent_trades[key][-1000:]

        # Clean up old trades (older than 1 hour)
        cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
        self.recent_trades[key] = [t for t in self.recent_trades[key] if t.timestamp >= cutoff]
