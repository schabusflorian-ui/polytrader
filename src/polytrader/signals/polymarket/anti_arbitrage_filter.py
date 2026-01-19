"""
Anti-arbitrage filter to detect and avoid bot-dominated markets.

Quickly filters out markets where arbitrage bots and HFT dominate.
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
    
    def __init__(
        self,
        max_spread_pct: float = 0.3,
        max_arbitrage_deviation: Decimal = Decimal("0.02"),
        min_arbitrage_duration: timedelta = timedelta(seconds=60),
        high_volume_threshold: Decimal = Decimal("500000"),
    ):
        """Initialize anti-arbitrage filter.
        
        Args:
            max_spread_pct: Maximum spread for efficient market (%)
            max_arbitrage_deviation: Max YES+NO deviation from $1.00
            min_arbitrage_duration: Minimum time arbitrage should persist
            high_volume_threshold: Volume above which HFT is likely
        """
        self.max_spread_pct = max_spread_pct
        self.max_arbitrage_deviation = max_arbitrage_deviation
        self.min_arbitrage_duration = min_arbitrage_duration
        self.high_volume_threshold = high_volume_threshold
    
    def is_arbitrage_dominated(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        recent_trades: Optional[list] = None,
    ) -> bool:
        """Quick check: Should we completely skip this market?
        
        Args:
            market: Market to check
            orderbook: Current orderbook snapshot
            recent_trades: Recent trade history
        
        Returns:
            True if market is arbitrage-dominated (skip it)
        """
        red_flags = []
        
        # Check 1: Ultra-tight spread
        if orderbook and self._has_tight_spread(orderbook):
            red_flags.append("tight_spread")
            logger.debug(
                "arbitrage_red_flag",
                market_id=market.id,
                flag="tight_spread",
            )
        
        # Check 2: High volume (attracts HFT)
        if market.volume_total and market.volume_total > self.high_volume_threshold:
            red_flags.append("high_volume")
            logger.debug(
                "arbitrage_red_flag",
                market_id=market.id,
                flag="high_volume",
                volume=str(market.volume_total),
            )
        
        # Check 3: Crypto markets near expiry (bot heaven)
        if self._is_short_term_crypto(market):
            red_flags.append("short_term_crypto")
            logger.debug(
                "arbitrage_red_flag",
                market_id=market.id,
                flag="short_term_crypto",
            )
        
        # Check 4: High trade frequency
        if recent_trades and len(recent_trades) > 50:
            red_flags.append("high_frequency")
            logger.debug(
                "arbitrage_red_flag",
                market_id=market.id,
                flag="high_frequency",
                trade_count=len(recent_trades),
            )
        
        # Decision: 2+ red flags = arbitrage dominated
        is_dominated = len(red_flags) >= 2
        
        if is_dominated:
            logger.info(
                "market_arbitrage_dominated",
                market_id=market.id,
                question=market.question[:100],
                red_flags=red_flags,
                recommendation="SKIP",
            )
        
        return is_dominated
    
    def _has_tight_spread(self, orderbook: OrderbookSnapshot) -> bool:
        """Check if spread is too tight (arbitrage bot signature).
        
        Args:
            orderbook: Current orderbook
        
        Returns:
            True if spread is suspiciously tight
        """
        if not orderbook.bids or not orderbook.asks:
            return False
        
        best_bid = Decimal(str(orderbook.bids[0]["price"]))
        best_ask = Decimal(str(orderbook.asks[0]["price"]))
        spread_pct = float((best_ask - best_bid) / best_bid * 100)
        
        return spread_pct < self.max_spread_pct
    
    def _is_short_term_crypto(self, market: Market) -> bool:
        """Check if this is a short-term crypto market (bot magnet).
        
        Args:
            market: Market to check
        
        Returns:
            True if short-term crypto market
        """
        is_crypto = market.category and "crypto" in market.category.lower()
        
        if not is_crypto:
            return False
        
        # Check time to close
        if market.end_date:
            time_to_close = market.end_date - datetime.utcnow()
            return time_to_close < timedelta(hours=1)
        
        return False
    
    def calculate_arbitrage_persistence(
        self,
        market: Market,
        price_history: Optional[list] = None,
    ) -> Optional[timedelta]:
        """Calculate how long arbitrage opportunities persist.
        
        Args:
            market: Market to analyze
            price_history: Historical price data
        
        Returns:
            Average persistence duration, or None if insufficient data
        """
        if not price_history or len(price_history) < 10:
            return None
        
        # TODO: Implement actual arbitrage gap persistence calculation
        # For now, return moderate estimate
        return timedelta(seconds=30)
    
    def detect_cross_market_arbitrage(
        self,
        market: Market,
        external_markets: Optional[dict] = None,
    ) -> bool:
        """Check if market is being arbitraged against Kalshi/Predictit.
        
        Args:
            market: Market to check
            external_markets: Prices from other platforms
        
        Returns:
            True if cross-market arbitrage is active
        """
        # TODO: Implement cross-platform arbitrage detection
        # Requires integration with Kalshi/Predictit APIs
        # For now, return False
        return False
    
    def should_skip_market(self, market: Market) -> tuple[bool, str]:
        """Determine if market should be skipped with reason.
        
        Args:
            market: Market to evaluate
        
        Returns:
            (should_skip, reason) tuple
        """
        # Quick volume check
        if market.volume_total and market.volume_total > self.high_volume_threshold:
            return (True, f"High volume ({market.volume_total}) attracts HFT")
        
        # Crypto short-term check
        if self._is_short_term_crypto(market):
            return (True, "Short-term crypto market (bot-dominated)")
        
        # No immediate red flags
        return (False, "")
