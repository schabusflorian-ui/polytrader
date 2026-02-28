"""
Anti-Arbitrage Filter - Detect and filter out arbitrage-dominated markets.

This module provides quick checks to skip markets that are dominated by arbitrage bots,
saving compute resources and avoiding unprofitable trading opportunities.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from typing import TYPE_CHECKING, List, Optional, Union

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, OrderbookSnapshot

if TYPE_CHECKING:
    from polytrader.data.storage import Database

logger = get_logger(__name__)


class AntiArbitrageFilter:
    """Detect and filter out arbitrage-dominated markets."""

    def __init__(self):
        """Initialize the anti-arbitrage filter."""
        self.logger = logger

        # Thresholds (configurable)
        self.max_spread_bps = 30  # Markets with spread < 30 bps are likely arbitraged
        self.max_volume = Decimal("500000")  # High volume attracts HFT bots
        self.min_trades_per_minute = 10  # More than 10 trades/min = high frequency
        self.arbitrage_deviation_threshold = 0.02  # YES + NO within 2 cents of $1.00

    def _get_arbitrage_skip_reasons(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        recent_trades: Optional[list] = None,
        orderbook_history: Optional[
            List[Union[OrderbookSnapshot, SimpleNamespace]]
        ] = None,
        min_opportunity_seconds: Optional[float] = None,
    ) -> list[str]:
        """
        Collect red-flag reasons for skipping this market (arbitrage-dominated).

        RED FLAGS:
        - Spread < 0.3% consistently
        - YES + NO = $0.99-$1.01 for last 10 minutes
        - Volume > $500k (attracts HFT)
        - Category = "crypto" AND time_to_close < 1 hour
        - > 50 trades in last 5 minutes
        - When orderbook_history + min_opportunity_seconds provided: arbitrage
          opportunity window < min_opportunity_seconds (HFT-dominated).

        Returns:
            List of reason strings (empty if no red flags).
        """
        skip_reasons = []

        # Check 1: Spread analysis
        if orderbook:
            best_bid = orderbook.best_bid()
            best_ask = orderbook.best_ask()
            if best_bid and best_ask:
                # best_bid and best_ask return (price, size) tuples
                bid_price, _ = best_bid
                ask_price, _ = best_ask
                spread = float(ask_price - bid_price)
                mid_price = float((ask_price + bid_price) / 2)

                if mid_price > 0:
                    spread_bps = (spread / mid_price) * 10000

                    if spread_bps < self.max_spread_bps:
                        skip_reasons.append(f"Tight spread ({spread_bps:.1f} bps)")

        # Check 2: Volume threshold
        if market.volume_24h > self.max_volume:
            skip_reasons.append(f"High volume (${market.volume_24h:,})")

        # Check 3: Crypto markets near close (bot-dominated)
        if market.category and "crypto" in market.category.lower():
            time_to_close = market.time_until_close()
            if time_to_close and time_to_close < 3600:  # Less than 1 hour
                skip_reasons.append("Crypto market near close")

        # Check 4: Trade frequency (if available)
        if recent_trades and len(recent_trades) > 50:
            skip_reasons.append(
                f"High trade frequency ({len(recent_trades)} recent trades)"
            )

        # Check 5: Persistence of arbitrage (only skip when opportunity window is short = HFT-dominated)
        if (
            orderbook_history is not None
            and len(orderbook_history) >= 2
            and min_opportunity_seconds is not None
        ):
            avg_persistence = self.calculate_arbitrage_persistence(
                orderbook_history  # type: ignore[arg-type]
            )
            if avg_persistence < min_opportunity_seconds:
                skip_reasons.append(
                    f"Persistent arbitrage (HFT-dominated, avg {avg_persistence:.1f}s < {min_opportunity_seconds}s)"
                )

        return skip_reasons

    def should_skip_market(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        recent_trades: Optional[list] = None,
        orderbook_history: Optional[
            List[Union[OrderbookSnapshot, SimpleNamespace]]
        ] = None,
        min_opportunity_seconds: Optional[float] = None,
    ) -> tuple[bool, str]:
        """
        Quick check for strategies/mixin: should we skip this market?

        When orderbook_history is provided, arbitrage persistence is considered:
        only skip when opportunity window < min_opportunity_seconds (HFT-dominated).

        Returns:
            (should_skip, reason_string). reason_string is empty when should_skip is False.
        """
        reasons = self._get_arbitrage_skip_reasons(
            market,
            orderbook=orderbook,
            recent_trades=recent_trades,
            orderbook_history=orderbook_history,
            min_opportunity_seconds=min_opportunity_seconds,
        )
        should_skip = len(reasons) >= 2  # Skip if 2+ red flags
        reason_str = "; ".join(reasons) if reasons else ""
        if should_skip:
            self.logger.debug(
                "market_skipped_arbitrage",
                market_id=market.id[:16],
                reasons=reasons,
            )
        return (should_skip, reason_str)

    def is_arbitrage_dominated(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        recent_trades: Optional[list] = None,
    ) -> bool:
        """
        Quick check: Should we completely skip this market?

        RED FLAGS:
        - Spread < 0.3% consistently
        - YES + NO = $0.99-$1.01 for last 10 minutes
        - Volume > $500k (attracts HFT)
        - Category = "crypto" AND time_to_close < 1 hour
        - > 50 trades in last 5 minutes

        Args:
            market: Market to check.
            orderbook: Current orderbook snapshot.
            recent_trades: Recent trade history.

        Returns:
            True if market should be skipped immediately.
        """
        reasons = self._get_arbitrage_skip_reasons(
            market, orderbook=orderbook, recent_trades=recent_trades
        )
        return len(reasons) >= 2

    def calculate_arbitrage_persistence(
        self,
        orderbook_history: list[OrderbookSnapshot],
    ) -> float:
        """
        How long do arbitrage opportunities last?

        Args:
            orderbook_history: Historical orderbook snapshots.

        Returns:
            Average duration in seconds that deviations persist.
            - < 1 second = HFT dominated
            - 1-10 seconds = Fast bots present
            - 10-60 seconds = Moderate competition
            - > 60 seconds = Opportunity for us
        """
        if len(orderbook_history) < 2:
            return 60.0  # Assume opportunity if no history

        deviations = []
        deviation_start = None

        for i, ob in enumerate(orderbook_history):
            # Handle both OrderbookSnapshot (with best_bid_price) and SimpleNamespace (with best_bid)
            bid = getattr(ob, "best_bid_price", None) or getattr(ob, "best_bid", None)
            ask = getattr(ob, "best_ask_price", None) or getattr(ob, "best_ask", None)
            if not bid or not ask:
                continue

            # Calculate arbitrage deviation
            sum_prices = float(bid + ask)
            deviation = abs(sum_prices - 1.0)

            if deviation > self.arbitrage_deviation_threshold:
                # Deviation detected
                if deviation_start is None:
                    deviation_start = ob.timestamp
            else:
                # Deviation closed
                if deviation_start is not None:
                    duration = (ob.timestamp - deviation_start).total_seconds()
                    deviations.append(duration)
                    deviation_start = None

        if not deviations:
            return 0.1  # No arbitrage opportunities = perfect efficiency

        # Return average persistence time
        avg_persistence = sum(deviations) / len(deviations)

        self.logger.debug(
            "arbitrage_persistence_calculated",
            avg_persistence_seconds=avg_persistence,
            num_deviations=len(deviations),
        )

        return avg_persistence

    def calculate_arbitrage_persistence_for_market(
        self,
        market: Market,
        database: Optional["Database"] = None,
        orderbook_history: Optional[list[OrderbookSnapshot]] = None,
        limit: int = 100,
    ) -> float:
        """
        How long do arbitrage opportunities last for this market?

        Loads orderbook history from the database when database is provided and
        orderbook_history is not. If no history is available, returns 60.0 seconds
        (assume opportunity). Call with orderbook_history when you already have
        snapshots (e.g. from market_data).

        Args:
            market: Market to analyze.
            database: Optional database to load orderbook history (uses get_database() if None).
            orderbook_history: Optional pre-loaded snapshots; if provided, database is not used.
            limit: Max number of snapshots to load when using database.

        Returns:
            Average persistence in seconds; 60.0 if no data (opportunity assumed).
        """
        if orderbook_history is not None:
            return self.calculate_arbitrage_persistence(orderbook_history)

        if database is None:
            try:
                from polytrader.data.storage import get_database

                database = get_database()
            except (ImportError, RuntimeError, AttributeError):
                return 60.0  # No DB - assume opportunity

        try:
            with database.session() as session:
                from polytrader.data.storage import (
                    OrderbookSnapshotRepository,
                    OutcomeRepository,
                )

                outcome_repo = OutcomeRepository(session)
                ob_repo = OrderbookSnapshotRepository(session)
                outcomes = outcome_repo.get_by_market(market.id)
                if not outcomes:
                    return 60.0
                outcome_id = outcomes[0].id
                snapshots = ob_repo.get_recent(
                    market_id=market.id,
                    outcome_id=outcome_id,
                    limit=limit,
                )
                if not snapshots or len(snapshots) < 2:
                    return 60.0
                # Normalize to objects with .best_bid, .best_ask (numeric), .timestamp
                history = []
                for s in snapshots:
                    bid = getattr(s, "best_bid", None) or getattr(s, "best_bid_price", None)
                    ask = getattr(s, "best_ask", None) or getattr(s, "best_ask_price", None)
                    ts = getattr(s, "timestamp", None) or datetime.now(timezone.utc)
                    if bid is not None and ask is not None:
                        history.append(
                            SimpleNamespace(
                                best_bid=Decimal(str(bid)) if not isinstance(bid, Decimal) else bid,
                                best_ask=Decimal(str(ask)) if not isinstance(ask, Decimal) else ask,
                                timestamp=ts,
                            )
                        )
                if len(history) < 2:
                    return 60.0
                return self.calculate_arbitrage_persistence(history)
        except Exception as e:
            self.logger.debug(
                "arbitrage_persistence_load_failed",
                market_id=market.id,
                error=str(e),
            )
            return 60.0  # Assume opportunity on error

    def detect_cross_market_arbitrage(
        self,
        market: Market,
        external_price: Optional[float] = None,
        our_price: Optional[float] = None,
        within_pct_threshold: float = 0.02,
    ) -> bool:
        """
        Is this market being arbitraged against Kalshi/PredictIt?

        Rule: skip when similar market on another venue and price within 2% (capital
        flows between platforms; we avoid over-allocating to arbitraged markets).

        When external_price and our_price are both provided: returns True if
        abs(our_price - external_price) <= within_pct_threshold (cross-venue
        arbitrage detected → skip). When Kalshi/PredictIt APIs are available,
        callers should resolve similar markets and pass our_price (e.g. from
        orderbook mid) and external_price; otherwise document and keep as stub.

        Args:
            market: Market to check.
            external_price: Price on another platform (if available).
            our_price: Our market price (e.g. orderbook mid or outcome price).
            within_pct_threshold: Treat as arbitrage when within this fraction (default 2%).

        Returns:
            True if cross-market arbitrage is detected; False otherwise.
        """
        if external_price is None:
            return False  # Can't detect without external data
        if our_price is None:
            # Try to get from market outcomes if available
            outcomes = getattr(market, "outcomes", None) or getattr(
                market, "all_outcomes", None
            )
            if outcomes and len(outcomes) > 0:
                p = getattr(outcomes[0], "price", None)
                if p is not None:
                    our_price = float(p)
            if our_price is None:
                return False
        diff = abs(float(our_price) - float(external_price))
        return diff <= within_pct_threshold

    def get_filter_stats(self) -> dict:
        """
        Get statistics about filtering activity.

        Returns:
            Dictionary with filter statistics.
        """
        # Placeholder - in production, track:
        # - Markets filtered
        # - Reasons for filtering
        # - False positive rate

        return {
            "markets_filtered": 0,  # Placeholder
            "top_reasons": [],  # Placeholder
        }
