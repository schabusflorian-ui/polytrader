"""
False Negative Tracking for Strategy Research.

Tracks markets that were rejected by strategies but would have been profitable,
enabling analysis of overly conservative strategy thresholds.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional
from collections import defaultdict

from polytrader.core.logging import get_logger

if TYPE_CHECKING:
    from polytrader.data.storage import Database

logger = get_logger(__name__)


@dataclass
class RejectionRecord:
    """Record of a market rejection by a strategy."""

    market_id: str
    outcome_id: str
    strategy_name: str
    rejection_reason: str
    rejection_timestamp: datetime

    # Context at rejection time
    signal_confidence: float
    edge_estimate: float
    market_category: Optional[str] = None
    market_regime: Optional[str] = None

    # Price at rejection
    price_at_rejection: Optional[Decimal] = None

    # Filled in after market resolution
    resolution_price: Optional[Decimal] = None
    resolution_timestamp: Optional[datetime] = None
    hypothetical_pnl: Optional[Decimal] = None
    hypothetical_direction: Optional[str] = None  # "LONG" or "SHORT"
    was_false_negative: bool = False


@dataclass
class FalseNegativeAnalysis:
    """Analysis of false negatives for a strategy."""

    strategy_name: str
    total_rejections: int
    total_false_negatives: int
    false_negative_rate: float

    # Breakdown by rejection reason
    fn_by_reason: dict[str, int] = field(default_factory=dict)
    fn_rate_by_reason: dict[str, float] = field(default_factory=dict)

    # Breakdown by category
    fn_by_category: dict[str, int] = field(default_factory=dict)
    fn_rate_by_category: dict[str, float] = field(default_factory=dict)

    # Breakdown by regime
    fn_by_regime: dict[str, int] = field(default_factory=dict)
    fn_rate_by_regime: dict[str, float] = field(default_factory=dict)

    # Missed opportunity metrics
    total_missed_pnl: Decimal = Decimal("0")
    avg_missed_pnl: Decimal = Decimal("0")

    # Recommendations
    primary_cause: Optional[str] = None
    suggested_adjustments: list[str] = field(default_factory=list)


class FalseNegativeTracker:
    """Track and analyze false negatives in strategy evaluation."""

    # Rejection reason constants
    REASON_LOW_CONFIDENCE = "low_confidence"
    REASON_INSUFFICIENT_EDGE = "insufficient_edge"
    REASON_REGIME_MISMATCH = "regime_mismatch"
    REASON_CATEGORY_EXCLUDED = "category_excluded"
    REASON_LIQUIDITY_FILTER = "liquidity_filter"
    REASON_TIME_TO_CLOSE = "time_to_close_filter"
    REASON_POSITION_LIMIT = "position_limit"
    REASON_EXPOSURE_LIMIT = "exposure_limit"

    def __init__(
        self,
        database: Optional[Database] = None,
        min_profitable_pnl: Decimal = Decimal("0.01"),
        persist_to_db: bool = False,
    ):
        """Initialize tracker.

        Args:
            database: Database for persistence (optional)
            min_profitable_pnl: Minimum P&L to consider a trade profitable
            persist_to_db: Whether to persist rejections to database
        """
        self.database = database
        self.min_profitable_pnl = min_profitable_pnl
        self.persist_to_db = persist_to_db

        # In-memory storage for batch processing
        self._pending_rejections: dict[str, list[RejectionRecord]] = defaultdict(list)
        self._analyzed_rejections: list[RejectionRecord] = []

    def record_rejection(
        self,
        market_id: str,
        outcome_id: str,
        strategy_name: str,
        rejection_reason: str,
        rejection_timestamp: datetime,
        signal_confidence: float = 0.0,
        edge_estimate: float = 0.0,
        market_category: Optional[str] = None,
        market_regime: Optional[str] = None,
        price_at_rejection: Optional[Decimal] = None,
    ) -> None:
        """Record a market rejection for later analysis.

        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            strategy_name: Name of rejecting strategy
            rejection_reason: Why the market was rejected
            rejection_timestamp: When rejection occurred
            signal_confidence: Confidence level at rejection
            edge_estimate: Estimated edge at rejection
            market_category: Market category (politics, crypto, etc.)
            market_regime: Market regime at rejection time
            price_at_rejection: Price when rejection occurred
        """
        record = RejectionRecord(
            market_id=market_id,
            outcome_id=outcome_id,
            strategy_name=strategy_name,
            rejection_reason=rejection_reason,
            rejection_timestamp=rejection_timestamp,
            signal_confidence=signal_confidence,
            edge_estimate=edge_estimate,
            market_category=market_category,
            market_regime=market_regime,
            price_at_rejection=price_at_rejection,
        )

        # Store by market_id for efficient lookup during resolution
        self._pending_rejections[market_id].append(record)

        logger.debug(
            "rejection_recorded",
            market_id=market_id,
            strategy_name=strategy_name,
            rejection_reason=rejection_reason,
        )

    def analyze_resolution(
        self,
        market_id: str,
        resolution_price: Decimal,
        resolution_timestamp: datetime,
    ) -> list[RejectionRecord]:
        """Analyze a market resolution against pending rejections.

        Args:
            market_id: Market that resolved
            resolution_price: Final resolution price (0 or 1 for binary)
            resolution_timestamp: When market resolved

        Returns:
            List of rejection records that were false negatives
        """
        false_negatives = []

        if market_id not in self._pending_rejections:
            return false_negatives

        rejections = self._pending_rejections.pop(market_id)

        for record in rejections:
            # Calculate hypothetical P&L
            if record.price_at_rejection is not None:
                # Determine optimal direction
                if resolution_price > record.price_at_rejection:
                    # Should have gone LONG
                    record.hypothetical_direction = "LONG"
                    record.hypothetical_pnl = resolution_price - record.price_at_rejection
                else:
                    # Should have gone SHORT
                    record.hypothetical_direction = "SHORT"
                    record.hypothetical_pnl = record.price_at_rejection - resolution_price

                record.resolution_price = resolution_price
                record.resolution_timestamp = resolution_timestamp

                # Check if this was a false negative
                if record.hypothetical_pnl >= self.min_profitable_pnl:
                    record.was_false_negative = True
                    false_negatives.append(record)

            self._analyzed_rejections.append(record)

        if false_negatives:
            logger.info(
                "false_negatives_detected",
                market_id=market_id,
                count=len(false_negatives),
                strategies=[r.strategy_name for r in false_negatives],
            )

        return false_negatives

    def get_analysis(
        self,
        strategy_name: Optional[str] = None,
        category: Optional[str] = None,
        regime: Optional[str] = None,
    ) -> FalseNegativeAnalysis:
        """Get false negative analysis, optionally filtered.

        Args:
            strategy_name: Filter by strategy
            category: Filter by market category
            regime: Filter by market regime

        Returns:
            Analysis of false negatives
        """
        # Filter records
        records = self._analyzed_rejections

        if strategy_name:
            records = [r for r in records if r.strategy_name == strategy_name]
        if category:
            records = [r for r in records if r.market_category == category]
        if regime:
            records = [r for r in records if r.market_regime == regime]

        if not records:
            return FalseNegativeAnalysis(
                strategy_name=strategy_name or "all",
                total_rejections=0,
                total_false_negatives=0,
                false_negative_rate=0.0,
            )

        # Calculate metrics
        total_rejections = len(records)
        false_negatives = [r for r in records if r.was_false_negative]
        total_fn = len(false_negatives)
        fn_rate = total_fn / total_rejections if total_rejections > 0 else 0.0

        # Breakdown by rejection reason
        fn_by_reason: dict[str, int] = defaultdict(int)
        total_by_reason: dict[str, int] = defaultdict(int)
        for r in records:
            total_by_reason[r.rejection_reason] += 1
            if r.was_false_negative:
                fn_by_reason[r.rejection_reason] += 1

        fn_rate_by_reason = {
            reason: fn_by_reason[reason] / total
            for reason, total in total_by_reason.items()
            if total > 0
        }

        # Breakdown by category
        fn_by_category: dict[str, int] = defaultdict(int)
        total_by_category: dict[str, int] = defaultdict(int)
        for r in records:
            if r.market_category:
                total_by_category[r.market_category] += 1
                if r.was_false_negative:
                    fn_by_category[r.market_category] += 1

        fn_rate_by_category = {
            cat: fn_by_category[cat] / total
            for cat, total in total_by_category.items()
            if total > 0
        }

        # Breakdown by regime
        fn_by_regime: dict[str, int] = defaultdict(int)
        total_by_regime: dict[str, int] = defaultdict(int)
        for r in records:
            if r.market_regime:
                total_by_regime[r.market_regime] += 1
                if r.was_false_negative:
                    fn_by_regime[r.market_regime] += 1

        fn_rate_by_regime = {
            regime: fn_by_regime[regime] / total
            for regime, total in total_by_regime.items()
            if total > 0
        }

        # Calculate missed P&L
        total_missed_pnl = sum(
            r.hypothetical_pnl for r in false_negatives
            if r.hypothetical_pnl is not None
        ) or Decimal("0")
        avg_missed_pnl = (
            total_missed_pnl / total_fn if total_fn > 0 else Decimal("0")
        )

        # Determine primary cause
        primary_cause = None
        suggested_adjustments = []

        if fn_rate_by_reason:
            # Find highest FN rate reason
            primary_cause = max(fn_rate_by_reason, key=fn_rate_by_reason.get)
            primary_fn_rate = fn_rate_by_reason[primary_cause]

            # Generate suggestions
            if primary_cause == self.REASON_LOW_CONFIDENCE and primary_fn_rate > 0.10:
                suggested_adjustments.append(
                    f"Consider lowering min_confidence (FN rate: {primary_fn_rate:.1%})"
                )
            elif primary_cause == self.REASON_INSUFFICIENT_EDGE and primary_fn_rate > 0.10:
                suggested_adjustments.append(
                    f"Consider lowering min_edge_threshold (FN rate: {primary_fn_rate:.1%})"
                )
            elif primary_cause == self.REASON_REGIME_MISMATCH and primary_fn_rate > 0.15:
                suggested_adjustments.append(
                    f"Consider allowing more regimes (FN rate: {primary_fn_rate:.1%})"
                )
            elif primary_cause == self.REASON_CATEGORY_EXCLUDED and primary_fn_rate > 0.15:
                suggested_adjustments.append(
                    f"Reconsider category exclusions (FN rate: {primary_fn_rate:.1%})"
                )

        return FalseNegativeAnalysis(
            strategy_name=strategy_name or "all",
            total_rejections=total_rejections,
            total_false_negatives=total_fn,
            false_negative_rate=fn_rate,
            fn_by_reason=dict(fn_by_reason),
            fn_rate_by_reason=fn_rate_by_reason,
            fn_by_category=dict(fn_by_category),
            fn_rate_by_category=fn_rate_by_category,
            fn_by_regime=dict(fn_by_regime),
            fn_rate_by_regime=fn_rate_by_regime,
            total_missed_pnl=total_missed_pnl,
            avg_missed_pnl=avg_missed_pnl,
            primary_cause=primary_cause,
            suggested_adjustments=suggested_adjustments,
        )

    def get_strategy_analyses(self) -> dict[str, FalseNegativeAnalysis]:
        """Get analysis for all strategies.

        Returns:
            Dict mapping strategy name to analysis
        """
        strategies = set(r.strategy_name for r in self._analyzed_rejections)
        return {
            strategy: self.get_analysis(strategy_name=strategy)
            for strategy in strategies
        }

    def clear(self) -> None:
        """Clear all tracked rejections."""
        self._pending_rejections.clear()
        self._analyzed_rejections.clear()

    def get_stats(self) -> dict:
        """Get current tracker statistics.

        Returns:
            Dict with tracker statistics
        """
        return {
            "pending_markets": len(self._pending_rejections),
            "pending_rejections": sum(
                len(r) for r in self._pending_rejections.values()
            ),
            "analyzed_rejections": len(self._analyzed_rejections),
            "false_negatives": sum(
                1 for r in self._analyzed_rejections if r.was_false_negative
            ),
        }
