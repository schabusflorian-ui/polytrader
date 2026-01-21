"""
Anti-Arbitrage Filter - Detect and filter out arbitrage-dominated markets.

This module provides quick checks to skip markets that are dominated by arbitrage bots,
saving compute resources and avoiding unprofitable trading opportunities.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, OrderbookSnapshot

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
        skip_reasons = []

        # Check 1: Spread analysis
        if orderbook and orderbook.best_bid and orderbook.best_ask:
            spread = float(orderbook.best_ask - orderbook.best_bid)
            mid_price = float((orderbook.best_ask + orderbook.best_bid) / 2)
            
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
            # More than 50 trades in recent history = high frequency
            skip_reasons.append(f"High trade frequency ({len(recent_trades)} recent trades)")

        # Decision
        should_skip = len(skip_reasons) >= 2  # Skip if 2+ red flags

        if should_skip:
            self.logger.debug(
                "market_skipped_arbitrage",
                market_id=market.id[:16],
                reasons=skip_reasons,
            )

        return should_skip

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
            if not ob.best_bid or not ob.best_ask:
                continue

            # Calculate arbitrage deviation
            sum_prices = float(ob.best_bid + ob.best_ask)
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

    def detect_cross_market_arbitrage(
        self,
        market: Market,
        external_price: Optional[float] = None,
    ) -> bool:
        """
        Is this market being arbitraged against Kalshi/Predictit?

        Args:
            market: Market to check.
            external_price: Price on another platform (if available).

        Returns:
            True if cross-market arbitrage is detected.
        """
        # Placeholder - in production, this would:
        # 1. Query Kalshi/Predictit APIs for similar markets
        # 2. Compare prices
        # 3. Check if prices track within 2%
        # 4. Detect instant corrections when they diverge

        if external_price is None:
            return False  # Can't detect without external data

        # For now, simple placeholder logic
        # In production: implement cross-platform price tracking
        
        return False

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
