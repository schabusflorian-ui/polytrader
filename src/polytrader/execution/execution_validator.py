"""
Execution validator for realistic order pricing.

Validates signals against actual orderbook prices before order creation.
Ensures edge remains positive after accounting for spread and execution costs.
Includes slippage estimation and market quality scoring.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, List, Dict

from cachetools import TTLCache

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.types import SignalDirection
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.repositories import OrderbookSnapshotRepository
from polytrader.observability import record_execution_validator_rejection

logger = get_logger(__name__)


@dataclass
class SlippageEstimate:
    """Estimate of execution slippage for a given order size."""

    order_size: Decimal
    """Order size in shares."""

    average_fill_price: Decimal
    """Volume-weighted average fill price after walking the book."""

    best_price: Decimal
    """Best available price (before slippage)."""

    slippage_pct: float
    """Slippage as percentage of best price."""

    levels_consumed: int
    """Number of price levels consumed to fill the order."""

    partial_fill: bool
    """Whether the order would only partially fill."""

    fillable_quantity: Decimal
    """Quantity that can actually be filled from available liquidity."""


@dataclass
class MarketQuality:
    """Market quality score for execution assessment."""

    liquidity_score: float
    """Liquidity quality (0-1). Higher = more liquid."""

    spread_score: float
    """Spread quality (0-1). Higher = tighter spread."""

    depth_score: float
    """Depth quality (0-1). Higher = more depth at each level."""

    freshness_score: float
    """Data freshness (0-1). Higher = more recent data."""

    overall_score: float
    """Combined quality score (0-1)."""

    tier: str
    """Quality tier: 'excellent', 'good', 'acceptable', 'poor'."""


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

    total_depth: Decimal
    """Total depth on relevant side of book."""

    orderbook_age_seconds: float
    """Age of orderbook snapshot in seconds."""

    is_stale: bool
    """Whether orderbook data is too old to trust."""

    slippage: Optional[SlippageEstimate] = None
    """Slippage estimate for the order size."""

    quality: Optional[MarketQuality] = None
    """Market quality assessment."""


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

    slippage_cost_pct: Optional[float] = None
    """Estimated slippage cost as percentage."""

    market_quality: Optional[MarketQuality] = None
    """Market quality assessment."""

    rejection_detail: Optional[dict] = None
    """Extra detail for rejected signals (actual value, threshold, etc.)."""

    orderbook: Optional[OrderbookSnapshot] = None
    """The orderbook used for validation (for downstream reuse)."""

    @classmethod
    def reject(cls, reason: str, detail: Optional[dict] = None, orderbook: Optional[OrderbookSnapshot] = None) -> "ValidationResult":
        """Create a rejection result."""
        return cls(
            is_valid=False,
            rejection_reason=reason,
            execution_price=None,
            gross_edge_pct=None,
            net_edge_pct=None,
            spread_cost_pct=None,
            fee_cost_pct=None,
            slippage_cost_pct=None,
            market_quality=None,
            rejection_detail=detail,
            orderbook=orderbook,
        )

    @classmethod
    def accept(
        cls,
        execution_price: Decimal,
        gross_edge_pct: float,
        net_edge_pct: float,
        spread_cost_pct: float,
        fee_cost_pct: float,
        slippage_cost_pct: float = 0.0,
        market_quality: Optional[MarketQuality] = None,
        orderbook: Optional[OrderbookSnapshot] = None,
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
            slippage_cost_pct=slippage_cost_pct,
            market_quality=market_quality,
            orderbook=orderbook,
        )


@dataclass
class ExecutionRecord:
    """Record of an execution for analytics tracking."""

    market_id: str
    outcome_id: str
    direction: str
    timestamp: datetime
    expected_price: Decimal
    actual_price: Optional[Decimal] = None
    expected_slippage_pct: float = 0.0
    actual_slippage_pct: Optional[float] = None
    order_size: Decimal = Decimal("0")
    fill_size: Optional[Decimal] = None
    market_quality_score: float = 0.0


class ExecutionAnalytics:
    """Track and analyze execution quality over time."""

    def __init__(self, max_records: int = 1000):
        """Initialize analytics tracker.

        Args:
            max_records: Maximum records to keep in memory.
        """
        self.max_records = max_records
        self.records: List[ExecutionRecord] = []
        self._stats_cache: Dict[str, float] = {}

    def record_expected(
        self,
        market_id: str,
        outcome_id: str,
        direction: str,
        expected_price: Decimal,
        expected_slippage_pct: float,
        order_size: Decimal,
        market_quality_score: float,
    ) -> ExecutionRecord:
        """Record expected execution parameters before order.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            direction: Trade direction.
            expected_price: Expected execution price.
            expected_slippage_pct: Expected slippage percentage.
            order_size: Order size.
            market_quality_score: Market quality score.

        Returns:
            ExecutionRecord for later update with actual values.
        """
        record = ExecutionRecord(
            market_id=market_id,
            outcome_id=outcome_id,
            direction=direction,
            timestamp=datetime.now(timezone.utc),
            expected_price=expected_price,
            expected_slippage_pct=expected_slippage_pct,
            order_size=order_size,
            market_quality_score=market_quality_score,
        )

        self.records.append(record)

        # Trim old records
        if len(self.records) > self.max_records:
            self.records = self.records[-self.max_records:]

        # Invalidate stats cache
        self._stats_cache = {}

        return record

    def update_actual(
        self,
        record: ExecutionRecord,
        actual_price: Decimal,
        fill_size: Decimal,
    ) -> None:
        """Update record with actual execution results.

        Args:
            record: Record to update.
            actual_price: Actual fill price.
            fill_size: Actual fill size.
        """
        record.actual_price = actual_price
        record.fill_size = fill_size

        if record.expected_price > 0:
            price_diff = float(actual_price - record.expected_price)
            record.actual_slippage_pct = (price_diff / float(record.expected_price)) * 100

        # Invalidate stats cache
        self._stats_cache = {}

    def get_slippage_stats(self) -> Dict[str, float]:
        """Get slippage statistics.

        Returns:
            Dictionary with slippage stats.
        """
        if "slippage_mean" in self._stats_cache:
            return self._stats_cache

        completed = [r for r in self.records if r.actual_slippage_pct is not None]

        if not completed:
            return {
                "slippage_mean": 0.0,
                "slippage_std": 0.0,
                "slippage_max": 0.0,
                "prediction_error_mean": 0.0,
                "fill_rate": 0.0,
                "sample_count": 0,
            }

        slippages = [r.actual_slippage_pct for r in completed]
        prediction_errors = [
            abs(r.actual_slippage_pct - r.expected_slippage_pct)
            for r in completed
        ]
        fill_rates = [
            float(r.fill_size / r.order_size) if r.order_size > 0 else 1.0
            for r in completed
            if r.fill_size is not None
        ]

        import statistics

        stats = {
            "slippage_mean": statistics.mean(slippages) if slippages else 0.0,
            "slippage_std": statistics.stdev(slippages) if len(slippages) > 1 else 0.0,
            "slippage_max": max(slippages) if slippages else 0.0,
            "prediction_error_mean": statistics.mean(prediction_errors) if prediction_errors else 0.0,
            "fill_rate": statistics.mean(fill_rates) if fill_rates else 1.0,
            "sample_count": len(completed),
        }

        self._stats_cache = stats
        return stats


class ExecutionValidator:
    """Validates signals against real orderbook prices.

    Ensures that after accounting for:
    - Spread (half-spread cost to cross)
    - Trading fees (2.5% default)
    - Slippage (estimated by walking the book)

    The net edge is still positive and above threshold.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        min_net_edge_pct: float = 0.25,  # Lowered from 0.5: Polymarket spreads consume most gross edge
        max_spread_pct: float = 10.0,
        max_orderbook_age_seconds: float = 90.0,  # Increased from 30s to 90s (orderbook collected every 60s)
        fee_rate: float = 0.02,  # 2% on profits (Polymarket fee structure)
        min_execution_price: float = 0.03,
        max_execution_price: float = 0.97,
        min_liquidity_ratio: float = 1.0,
        max_slippage_pct: float = 5.0,
        min_market_quality: float = 0.3,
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
            min_liquidity_ratio: Min ratio of available liquidity to order size (default 1.0).
            max_slippage_pct: Maximum acceptable slippage (default 5%).
            min_market_quality: Minimum market quality score (default 0.3).
        """
        self.database = database or get_database()
        self.min_net_edge_pct = min_net_edge_pct
        self.max_spread_pct = max_spread_pct
        self.max_orderbook_age_seconds = max_orderbook_age_seconds
        self.fee_rate = fee_rate
        self.min_execution_price = min_execution_price
        self.max_execution_price = max_execution_price
        self.min_liquidity_ratio = min_liquidity_ratio
        self.max_slippage_pct = max_slippage_pct
        self.min_market_quality = min_market_quality

        # Analytics tracking
        self.analytics = ExecutionAnalytics()

        # Lazy CLOB client for live orderbook fetches
        self._clob_client = None

        # Orderbook TTLCache: avoids redundant CLOB calls within a planning cycle
        # Key: (market_id, outcome_id), TTL=10s covers full 5-10s planning cycle
        self._orderbook_cache: TTLCache = TTLCache(maxsize=50, ttl=10)
        self._cache_hits = 0
        self._cache_misses = 0

    def _get_clob_client(self):
        """Get or create a reusable CLOB client for live orderbook fetches."""
        if self._clob_client is None:
            from polytrader.data.polymarket.clob_client import CLOBClient

            self._clob_client = CLOBClient()
        return self._clob_client

    def get_orderbook(
        self,
        market_id: str,
        outcome_id: str,
    ) -> Optional[OrderbookSnapshot]:
        """Get latest orderbook snapshot for a market/outcome.

        Fetches LIVE data from CLOB API first (sub-second freshness).
        Falls back to DB snapshot if CLOB call fails.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            Latest orderbook snapshot or None if not available.
        """
        # Check TTLCache first (eliminates redundant CLOB calls within a cycle)
        cache_key = (market_id, outcome_id)
        cached = self._orderbook_cache.get(cache_key)
        if cached is not None:
            self._cache_hits += 1
            return cached

        self._cache_misses += 1

        # Try CLOB API first for fresh data (eliminates staleness rejections)
        try:
            clob = self._get_clob_client()
            snapshot = clob.get_orderbook(market_id=market_id, outcome_id=outcome_id)
            if snapshot:
                logger.debug(
                    "orderbook_from_clob",
                    market_id=market_id,
                    outcome_id=outcome_id,
                )
                self._orderbook_cache[cache_key] = snapshot
                return snapshot
        except Exception as e:
            logger.debug(
                "clob_orderbook_failed_falling_back_to_db",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
            )

        # Fall back to DB snapshot
        try:
            with self.database.session() as session:
                repo = OrderbookSnapshotRepository(session)
                snapshot = repo.get_latest(market_id=market_id, outcome_id=outcome_id)
                if snapshot:
                    session.refresh(snapshot)
                    session.expunge(snapshot)
                if snapshot:
                    self._orderbook_cache[cache_key] = snapshot
                return snapshot
        except Exception as e:
            logger.warning(
                "orderbook_fetch_failed",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
            )
            return None

    def get_cache_stats(self) -> dict:
        """Get orderbook cache hit/miss stats for observability."""
        total = self._cache_hits + self._cache_misses
        return {
            "hits": self._cache_hits,
            "misses": self._cache_misses,
            "hit_rate": round(self._cache_hits / total, 2) if total > 0 else 0.0,
        }

    def reset_cache_stats(self) -> None:
        """Reset cache counters (call after logging per-cycle stats)."""
        self._cache_hits = 0
        self._cache_misses = 0

    def estimate_slippage(
        self,
        orderbook: OrderbookSnapshot,
        direction: SignalDirection,
        order_size: Decimal,
    ) -> SlippageEstimate:
        """Estimate slippage by walking the orderbook.

        Args:
            orderbook: Orderbook snapshot.
            direction: Trade direction.
            order_size: Order size in shares.

        Returns:
            SlippageEstimate with average fill price and slippage.
        """
        # Get the relevant side of the book
        if direction == SignalDirection.LONG:
            levels = orderbook.asks or []
            best_price = orderbook.best_ask_price
        else:
            levels = orderbook.bids or []
            best_price = orderbook.best_bid_price

        if not levels or best_price is None:
            # No orderbook depth - return worst case
            return SlippageEstimate(
                order_size=order_size,
                average_fill_price=best_price or Decimal("0.5"),
                best_price=best_price or Decimal("0.5"),
                slippage_pct=0.0,
                levels_consumed=0,
                partial_fill=True,
                fillable_quantity=Decimal("0"),
            )

        # Check depth/best_price coherence — CLOB depth spans full 0-1 range
        # while Gamma best_price reflects actual market. If mismatched, depth
        # is unreliable for slippage estimation.
        first_level_price = Decimal(str(levels[0].get("price", 0)))
        if best_price > 0 and first_level_price > 0:
            mismatch = abs(first_level_price - best_price) / best_price
            if mismatch > Decimal("0.20"):
                return SlippageEstimate(
                    order_size=order_size,
                    average_fill_price=best_price,
                    best_price=best_price,
                    slippage_pct=0.0,
                    levels_consumed=0,
                    partial_fill=True,
                    fillable_quantity=Decimal("0"),
                )

        # Walk the book
        remaining = order_size
        total_cost = Decimal("0")
        levels_consumed = 0
        fillable_quantity = Decimal("0")

        for level in levels:
            level_price = Decimal(str(level.get("price", 0)))
            level_size = Decimal(str(level.get("size", 0)))

            if level_size <= 0:
                continue

            fill_at_level = min(remaining, level_size)
            total_cost += fill_at_level * level_price
            fillable_quantity += fill_at_level
            remaining -= fill_at_level
            levels_consumed += 1

            if remaining <= 0:
                break

        partial_fill = remaining > 0

        # Calculate average fill price
        if fillable_quantity > 0:
            average_fill_price = total_cost / fillable_quantity
        else:
            average_fill_price = best_price

        # Calculate slippage percentage
        if best_price > 0:
            if direction == SignalDirection.LONG:
                # Buying: slippage is how much more we pay
                slippage_pct = float((average_fill_price - best_price) / best_price * 100)
            else:
                # Selling: slippage is how much less we receive
                slippage_pct = float((best_price - average_fill_price) / best_price * 100)
        else:
            slippage_pct = 0.0

        return SlippageEstimate(
            order_size=order_size,
            average_fill_price=average_fill_price,
            best_price=best_price,
            slippage_pct=max(0.0, slippage_pct),  # Slippage is always positive (cost)
            levels_consumed=levels_consumed,
            partial_fill=partial_fill,
            fillable_quantity=fillable_quantity,
        )

    def calculate_market_quality(
        self,
        orderbook: OrderbookSnapshot,
        age_seconds: float,
    ) -> MarketQuality:
        """Calculate market quality score.

        Args:
            orderbook: Orderbook snapshot.
            age_seconds: Age of orderbook data in seconds.

        Returns:
            MarketQuality assessment.
        """
        # Liquidity score (based on total depth)
        total_depth = 0.0
        if orderbook.bid_depth:
            total_depth += float(orderbook.bid_depth)
        if orderbook.ask_depth:
            total_depth += float(orderbook.ask_depth)

        # Fallback: when depth arrays are None (e.g. complemented No outcomes),
        # use best-level sizes as liquidity proxy
        if total_depth == 0.0:
            if orderbook.best_bid_size:
                total_depth += float(orderbook.best_bid_size)
            if orderbook.best_ask_size:
                total_depth += float(orderbook.best_ask_size)

        # Scale: $0 = 0, $1000+ = 1.0
        liquidity_score = min(1.0, total_depth / 1000.0)

        # Spread score (tighter = better)
        spread_pct = 0.0
        if orderbook.best_bid_price and orderbook.best_ask_price:
            midpoint = (orderbook.best_bid_price + orderbook.best_ask_price) / 2
            if midpoint > 0:
                spread = orderbook.best_ask_price - orderbook.best_bid_price
                spread_pct = float(spread / midpoint * 100)

        # Scale: 0% = 1.0, 10%+ = 0.0
        spread_score = max(0.0, 1.0 - spread_pct / 10.0)

        # Depth score (number of levels)
        num_bid_levels = len(orderbook.bids or [])
        num_ask_levels = len(orderbook.asks or [])
        total_levels = num_bid_levels + num_ask_levels

        # Fallback: when depth arrays are None but best prices exist,
        # count each side as 1 level (we know at least top-of-book)
        if total_levels == 0:
            if orderbook.best_bid_price:
                total_levels += 1
            if orderbook.best_ask_price:
                total_levels += 1

        # Scale: 0 levels = 0, 20+ levels = 1.0
        depth_score = min(1.0, total_levels / 20.0)

        # Freshness score (newer = better)
        # Scale: 0s = 1.0, 30s+ = 0.0
        freshness_score = max(0.0, 1.0 - age_seconds / 30.0)

        # Combined score (weighted average)
        overall_score = (
            0.35 * liquidity_score +
            0.30 * spread_score +
            0.20 * depth_score +
            0.15 * freshness_score
        )

        # Determine tier
        if overall_score >= 0.8:
            tier = "excellent"
        elif overall_score >= 0.6:
            tier = "good"
        elif overall_score >= 0.4:
            tier = "acceptable"
        else:
            tier = "poor"

        return MarketQuality(
            liquidity_score=liquidity_score,
            spread_score=spread_score,
            depth_score=depth_score,
            freshness_score=freshness_score,
            overall_score=overall_score,
            tier=tier,
        )

    def get_execution_estimate(
        self,
        orderbook: OrderbookSnapshot,
        direction: SignalDirection,
        order_size: Optional[Decimal] = None,
    ) -> Optional[ExecutionEstimate]:
        """Get execution price estimate from orderbook.

        Args:
            orderbook: Orderbook snapshot.
            direction: Trade direction (LONG=buy, SHORT=sell).
            order_size: Optional order size for slippage estimation.

        Returns:
            ExecutionEstimate or None if no liquidity.
        """
        # Get execution price based on direction
        if direction == SignalDirection.LONG:
            execution_price = orderbook.best_ask_price
            available_liquidity = orderbook.best_ask_size or Decimal("0")
            total_depth = orderbook.ask_depth or available_liquidity
        else:
            execution_price = orderbook.best_bid_price
            available_liquidity = orderbook.best_bid_size or Decimal("0")
            total_depth = orderbook.bid_depth or available_liquidity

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
        age_seconds = (datetime.now(timezone.utc) - orderbook.timestamp).total_seconds()
        is_stale = age_seconds > self.max_orderbook_age_seconds

        # Estimate slippage if order size provided
        slippage = None
        if order_size is not None and order_size > 0:
            slippage = self.estimate_slippage(orderbook, direction, order_size)

        # Calculate market quality
        quality = self.calculate_market_quality(orderbook, age_seconds)

        return ExecutionEstimate(
            execution_price=execution_price,
            spread=spread,
            spread_cost_pct=spread_cost_pct,
            available_liquidity=available_liquidity,
            total_depth=total_depth,
            orderbook_age_seconds=age_seconds,
            is_stale=is_stale,
            slippage=slippage,
            quality=quality,
        )

    def validate(
        self,
        signal: Signal,
        fair_value: Optional[float] = None,
        orderbook: Optional[OrderbookSnapshot] = None,
        order_size: Optional[Decimal] = None,
        skip_spread_check: bool = False,
        skip_edge_check: bool = False,
        skip_price_check: bool = False,
    ) -> ValidationResult:
        """Validate a signal against real execution conditions.

        Args:
            signal: Trading signal to validate.
            fair_value: Strategy's fair value estimate (from signal metadata if not provided).
            orderbook: Optional orderbook (fetched if not provided).
            order_size: Optional order size for liquidity/slippage checks.
            skip_spread_check: Skip spread validation (for market-making strategies
                that manage their own spread risk).
            skip_edge_check: Skip net edge validation (for strategies where
                spread IS the alpha, not a cost).
            skip_price_check: Skip price boundary validation (for tail-risk
                and arbitrage strategies that intentionally trade at extreme prices).

        Returns:
            ValidationResult indicating if trade should proceed.
        """
        # Get fair value from signal metadata if not provided explicitly
        if fair_value is None:
            signal_metadata = getattr(signal, "metadata", None)
            if signal_metadata and "fair_value" in signal_metadata:
                try:
                    fair_value = float(signal_metadata["fair_value"])
                except (ValueError, TypeError):
                    pass
        # NOTE: if fair_value is still None after metadata check, we compute
        # the fallback AFTER obtaining exec_price_float (see below).

        # Fetch orderbook if not provided
        if orderbook is None:
            orderbook = self.get_orderbook(signal.market_id, signal.outcome_id)

        if orderbook is None:
            logger.debug(
                "no_orderbook_available",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
            )
            record_execution_validator_rejection("no_orderbook", signal.market_id)
            return ValidationResult.reject("no_orderbook")

        # Get execution estimate
        direction = SignalDirection(signal.direction) if isinstance(signal.direction, int) else signal.direction
        estimate = self.get_execution_estimate(orderbook, direction, order_size)

        if estimate is None:
            logger.debug(
                "no_liquidity",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                direction=direction.name,
            )
            record_execution_validator_rejection("no_liquidity", signal.market_id)
            return ValidationResult.reject("no_liquidity", orderbook=orderbook)

        # Check orderbook staleness
        if estimate.is_stale:
            logger.debug(
                "orderbook_stale",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                age_seconds=estimate.orderbook_age_seconds,
                max_age=self.max_orderbook_age_seconds,
            )
            record_execution_validator_rejection("orderbook_stale", signal.market_id)
            return ValidationResult.reject("orderbook_stale", orderbook=orderbook)

        # Check spread (skipped for market-making strategies that manage their own spread risk)
        if not skip_spread_check and estimate.spread_cost_pct > self.max_spread_pct:
            logger.info(
                "execution_validation_rejected",
                rejection_reason="spread_too_wide",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                spread_cost_pct=estimate.spread_cost_pct,
                execution_price=float(estimate.execution_price),
                max_spread_pct=self.max_spread_pct,
            )
            record_execution_validator_rejection("spread_too_wide", signal.market_id)
            return ValidationResult.reject("spread_too_wide", detail={
                "spread_cost_pct": round(estimate.spread_cost_pct, 2),
                "max_spread_pct": self.max_spread_pct,
                "execution_price": float(estimate.execution_price),
            }, orderbook=orderbook)

        # Check extreme prices (skipped for tail-risk and arbitrage strategies
        # that intentionally trade at extreme prices for asymmetric payoffs)
        exec_price_float = float(estimate.execution_price)
        if not skip_price_check and exec_price_float < self.min_execution_price:
            logger.info(
                "execution_validation_rejected",
                rejection_reason="price_too_low",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                execution_price=exec_price_float,
                min_execution_price=self.min_execution_price,
            )
            record_execution_validator_rejection("price_too_low", signal.market_id)
            return ValidationResult.reject("price_too_low", detail={
                "execution_price": exec_price_float,
                "min_execution_price": self.min_execution_price,
            }, orderbook=orderbook)

        if not skip_price_check and exec_price_float > self.max_execution_price:
            logger.info(
                "execution_validation_rejected",
                rejection_reason="price_too_high",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                execution_price=exec_price_float,
                max_execution_price=self.max_execution_price,
            )
            record_execution_validator_rejection("price_too_high", signal.market_id)
            return ValidationResult.reject("price_too_high", detail={
                "execution_price": exec_price_float,
                "max_execution_price": self.max_execution_price,
            }, orderbook=orderbook)

        # Check market quality
        if estimate.quality and estimate.quality.overall_score < self.min_market_quality:
            logger.debug(
                "market_quality_too_low",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                quality_score=estimate.quality.overall_score,
                min_quality=self.min_market_quality,
                tier=estimate.quality.tier,
            )
            record_execution_validator_rejection("market_quality_too_low", signal.market_id)
            return ValidationResult.reject("market_quality_too_low", orderbook=orderbook)

        # Check liquidity depth vs order size (Priority 2)
        if order_size is not None and order_size > 0:
            liquidity_ratio = float(estimate.total_depth) / float(order_size) if order_size > 0 else float('inf')
            if liquidity_ratio < self.min_liquidity_ratio:
                logger.debug(
                    "insufficient_liquidity_depth",
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    order_size=float(order_size),
                    total_depth=float(estimate.total_depth),
                    liquidity_ratio=liquidity_ratio,
                    min_ratio=self.min_liquidity_ratio,
                )
                record_execution_validator_rejection("insufficient_liquidity_depth", signal.market_id)
                return ValidationResult.reject("insufficient_liquidity_depth", orderbook=orderbook)

        # Check slippage (Priority 3)
        slippage_cost_pct = 0.0
        if estimate.slippage:
            slippage_cost_pct = estimate.slippage.slippage_pct

            if slippage_cost_pct > self.max_slippage_pct:
                logger.warning(
                    "slippage_too_high",
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    slippage_pct=slippage_cost_pct,
                    max_slippage=self.max_slippage_pct,
                    levels_consumed=estimate.slippage.levels_consumed,
                )
                record_execution_validator_rejection("slippage_too_high", signal.market_id)
                return ValidationResult.reject("slippage_too_high", orderbook=orderbook)

            if estimate.slippage.partial_fill:
                logger.debug(
                    "partial_fill_expected",
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    order_size=float(estimate.slippage.order_size),
                    fillable=float(estimate.slippage.fillable_quantity),
                )
                # Don't reject, but log the warning

        # Fallback: estimate fair_value from execution price + signal strength
        # if no strategy or aggregator provided one. Uses actual market price
        # (not a hardcoded 0.5) so it works at any price level.
        if fair_value is None:
            signal_strength = getattr(signal, "strength", 0.5)
            if direction == SignalDirection.LONG:
                headroom = 1.0 - exec_price_float
                displacement = signal_strength * min(0.15, headroom * 0.3)
                fair_value = exec_price_float + displacement
            else:
                headroom = exec_price_float
                displacement = signal_strength * min(0.15, headroom * 0.3)
                fair_value = exec_price_float - displacement
            fair_value = max(0.01, min(0.99, fair_value))
            logger.warning(
                "fair_value_fallback_used",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                exec_price=exec_price_float,
                computed_fair_value=round(fair_value, 4),
                signal_strength=signal_strength,
            )

        # Calculate gross edge (fair_value vs execution_price)
        if direction == SignalDirection.LONG:
            gross_edge = fair_value - exec_price_float
        else:
            gross_edge = exec_price_float - fair_value

        gross_edge_pct = (gross_edge / exec_price_float * 100) if exec_price_float > 0 else 0

        # Diagnostic: log when gross_edge is negative (direction/fair_value mismatch)
        if gross_edge_pct < 0:
            logger.warning(
                "negative_gross_edge",
                market_id=getattr(signal, "market_id", None),
                direction=direction.name,
                fair_value=round(fair_value, 4),
                exec_price=round(exec_price_float, 4),
                gross_edge_pct=round(gross_edge_pct, 2),
            )
            record_execution_validator_rejection("negative_gross_edge", signal.market_id)

        # Calculate costs
        spread_cost_pct = estimate.spread_cost_pct / 2  # Half-spread to cross
        # Polymarket charges fee on profits (1-price for LONG, price for SHORT),
        # not on notional. Express as % of notional for apples-to-apples comparison.
        if direction == SignalDirection.LONG:
            profit_per_share = 1.0 - exec_price_float
        else:
            profit_per_share = exec_price_float
        fee_cost_pct = (self.fee_rate * profit_per_share / exec_price_float * 100) if exec_price_float > 0 else 0

        # Net edge after ALL costs (including slippage)
        total_cost_pct = spread_cost_pct + fee_cost_pct + slippage_cost_pct
        net_edge_pct = gross_edge_pct - total_cost_pct

        # Check minimum net edge (skipped for strategies where spread is the alpha)
        if not skip_edge_check and net_edge_pct < self.min_net_edge_pct:
            logger.debug(
                "insufficient_net_edge",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                gross_edge_pct=gross_edge_pct,
                spread_cost_pct=spread_cost_pct,
                fee_cost_pct=fee_cost_pct,
                slippage_cost_pct=slippage_cost_pct,
                net_edge_pct=net_edge_pct,
                min_net_edge=self.min_net_edge_pct,
            )
            record_execution_validator_rejection("insufficient_net_edge", signal.market_id)
            return ValidationResult.reject("insufficient_net_edge", detail={
                "gross_edge_pct": round(gross_edge_pct, 3),
                "net_edge_pct": round(net_edge_pct, 3),
                "min_net_edge_pct": self.min_net_edge_pct,
                "spread_cost_pct": round(spread_cost_pct, 3),
                "fee_cost_pct": round(fee_cost_pct, 3),
                "slippage_cost_pct": round(slippage_cost_pct, 3),
                "execution_price": exec_price_float,
            }, orderbook=orderbook)

        # Log successful validation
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
            slippage_cost_pct=round(slippage_cost_pct, 2),
            net_edge_pct=round(net_edge_pct, 2),
            market_quality=estimate.quality.tier if estimate.quality else "unknown",
        )

        # Record for analytics
        self.analytics.record_expected(
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            direction=direction.name,
            expected_price=estimate.execution_price,
            expected_slippage_pct=slippage_cost_pct,
            order_size=order_size or Decimal("0"),
            market_quality_score=estimate.quality.overall_score if estimate.quality else 0.0,
        )

        return ValidationResult.accept(
            execution_price=estimate.execution_price,
            gross_edge_pct=gross_edge_pct,
            net_edge_pct=net_edge_pct,
            spread_cost_pct=spread_cost_pct,
            fee_cost_pct=fee_cost_pct,
            slippage_cost_pct=slippage_cost_pct,
            market_quality=estimate.quality,
            orderbook=orderbook,
        )
