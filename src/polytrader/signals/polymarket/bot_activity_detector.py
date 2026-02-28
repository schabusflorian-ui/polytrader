"""
Bot activity detection from orderbook and trade patterns.

Detects automated trading activity using simple heuristics:
- Order size distribution (bots use consistent small sizes)
- Trade frequency (bots trade more frequently)
- Price clustering (bots use algorithmic pricing)
- Order cancellation patterns (bots cancel/replace rapidly)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import OrderbookSnapshot

logger = get_logger(__name__)


class BotActivityDetector:
    """Detect bot activity in markets."""
    
    def __init__(self):
        """Initialize bot activity detector."""
        self._activity_cache = {}  # market_id -> (timestamp, score)
        self._cache_ttl_seconds = 300  # Cache for 5 minutes
    
    def detect_bot_activity(
        self,
        market_id: str,
        orderbook: Optional[OrderbookSnapshot] = None,
        recent_trades: Optional[list] = None,
    ) -> float:
        """Detect bot activity score [0, 1].
        
        Uses multiple heuristics:
        - Order size distribution (small, consistent = bots)
        - Trade frequency (high frequency = bots)
        - Price clustering (algorithmic prices = bots)
        
        Args:
            market_id: Market ID.
            orderbook: Current orderbook snapshot.
            recent_trades: List of recent trades (last 10-20).
        
        Returns:
            Bot activity score: 0.0 = no bots, 1.0 = dominated by bots.
        """
        # Check cache
        if market_id in self._activity_cache:
            cached_time, cached_score = self._activity_cache[market_id]
            age_seconds = (datetime.now(timezone.utc) - cached_time).total_seconds()
            if age_seconds < self._cache_ttl_seconds:
                return cached_score
        
        # Calculate score from available data
        score = 0.0
        weights = []
        
        # Heuristic 1: Orderbook size distribution (40% weight)
        if orderbook is not None:
            orderbook_score = self._analyze_orderbook(orderbook)
            score += orderbook_score * 0.4
            weights.append(0.4)
        
        # Heuristic 2: Trade frequency (30% weight)
        if recent_trades is not None and len(recent_trades) > 0:
            trade_score = self._analyze_trade_frequency(recent_trades)
            score += trade_score * 0.3
            weights.append(0.3)
        
        # Heuristic 3: Price clustering (30% weight)
        if orderbook is not None:
            clustering_score = self._analyze_price_clustering(orderbook)
            score += clustering_score * 0.3
            weights.append(0.3)
        
        # Normalize by actual weights used
        if weights:
            final_score = score / sum(weights)
        else:
            # No data available - use conservative default
            final_score = 0.3  # Assume moderate bot activity
            logger.debug(
                "bot_activity_no_data",
                market_id=market_id,
                default_score=final_score,
            )
        
        # Clamp to [0, 1]
        final_score = max(0.0, min(1.0, final_score))
        
        # Cache result
        self._activity_cache[market_id] = (datetime.now(timezone.utc), final_score)
        
        logger.debug(
            "bot_activity_detected",
            market_id=market_id,
            bot_score=f"{final_score:.2f}",
            orderbook_available=orderbook is not None,
            trades_available=recent_trades is not None,
        )
        
        return final_score
    
    def _analyze_orderbook(self, orderbook: OrderbookSnapshot) -> float:
        """Analyze orderbook for bot patterns.

        Bots typically:
        - Use many small orders rather than few large ones
        - Have uniform order sizes

        Args:
            orderbook: Orderbook snapshot.

        Returns:
            Score [0, 1] indicating bot likelihood.
        """
        try:
            # Combine bids and asks
            all_orders = []
            if hasattr(orderbook, 'bids') and orderbook.bids:
                all_orders.extend([float(self._get_size(bid)) for bid in orderbook.bids])
            if hasattr(orderbook, 'asks') and orderbook.asks:
                all_orders.extend([float(self._get_size(ask)) for ask in orderbook.asks])
            
            if not all_orders or len(all_orders) < 3:
                return 0.3  # Default moderate
            
            sizes = np.array(all_orders)
            
            # Metric 1: Many small orders (bots)
            avg_size = np.mean(sizes)
            small_orders_pct = np.sum(sizes < avg_size * 0.5) / len(sizes)
            small_order_score = small_orders_pct  # Higher = more bots
            
            # Metric 2: Low variance in sizes (bots use consistent sizes)
            if avg_size > 0:
                size_cv = np.std(sizes) / avg_size  # Coefficient of variation
                # Low CV = uniform sizes = bots
                # Typical bot CV < 0.5, human CV > 1.0
                uniform_score = max(0.0, (1.0 - size_cv))
            else:
                uniform_score = 0.0
            
            # Combine metrics
            orderbook_score = (small_order_score * 0.6 + uniform_score * 0.4)
            
            return orderbook_score
            
        except Exception as e:
            logger.warning(
                "bot_activity_orderbook_analysis_failed",
                error=str(e),
            )
            return 0.3
    
    def _analyze_trade_frequency(self, recent_trades: list) -> float:
        """Analyze trade frequency for bot patterns.
        
        Bots trade more frequently than humans.
        
        Args:
            recent_trades: List of recent trades.
        
        Returns:
            Score [0, 1] indicating bot likelihood.
        """
        try:
            if not recent_trades or len(recent_trades) < 2:
                return 0.3
            
            # Get timestamps
            timestamps = []
            for trade in recent_trades:
                if hasattr(trade, 'timestamp'):
                    timestamps.append(trade.timestamp)
                elif isinstance(trade, dict) and 'timestamp' in trade:
                    timestamps.append(trade['timestamp'])
            
            if len(timestamps) < 2:
                return 0.3
            
            # Calculate time span
            if isinstance(timestamps[0], datetime):
                time_span = (timestamps[-1] - timestamps[0]).total_seconds()
            else:
                # Assume Unix timestamps
                time_span = float(timestamps[-1]) - float(timestamps[0])
            
            if time_span <= 0:
                return 0.3
            
            # Calculate trades per minute
            trades_per_minute = len(recent_trades) / (time_span / 60.0)
            
            # Scoring:
            # < 1 trade/min = mostly human (score 0.2)
            # 1-5 trades/min = mixed (score 0.3-0.6)
            # > 5 trades/min = mostly bots (score 0.7+)
            if trades_per_minute < 1:
                score = 0.2
            elif trades_per_minute < 5:
                score = 0.3 + (trades_per_minute - 1) * 0.075  # Linear 0.3 to 0.6
            else:
                score = min(0.9, 0.6 + (trades_per_minute - 5) * 0.05)
            
            return score
            
        except Exception as e:
            logger.warning(
                "bot_activity_trade_frequency_failed",
                error=str(e),
            )
            return 0.3
    
    def _analyze_price_clustering(self, orderbook: OrderbookSnapshot) -> float:
        """Analyze price clustering for bot patterns.

        Bots often use algorithmic pricing (e.g., 0.535 instead of 0.54).

        Args:
            orderbook: Orderbook snapshot.

        Returns:
            Score [0, 1] indicating bot likelihood.
        """
        try:
            # Get all prices
            prices = []
            if hasattr(orderbook, 'bids') and orderbook.bids:
                prices.extend([float(self._get_price(bid)) for bid in orderbook.bids])
            if hasattr(orderbook, 'asks') and orderbook.asks:
                prices.extend([float(self._get_price(ask)) for ask in orderbook.asks])
            
            if not prices or len(prices) < 5:
                return 0.3
            
            # Check for 3+ decimal places (algorithmic pricing)
            # Humans tend to use round numbers (0.5, 0.55, 0.6)
            # Bots use precise decimals (0.547, 0.623, 0.689)
            precise_prices = 0
            for price in prices:
                # Count decimal places
                price_str = f"{price:.8f}".rstrip('0')
                decimal_places = len(price_str.split('.')[-1]) if '.' in price_str else 0
                if decimal_places >= 3:
                    precise_prices += 1
            
            precise_pct = precise_prices / len(prices)
            
            # High precision = bots
            # > 50% precise = mostly bots (score 0.7)
            # < 20% precise = mostly human (score 0.2)
            if precise_pct > 0.5:
                score = 0.7 + (precise_pct - 0.5) * 0.6  # 0.7 to 1.0
            elif precise_pct < 0.2:
                score = 0.2
            else:
                score = 0.2 + (precise_pct - 0.2) * (0.5 / 0.3)  # 0.2 to 0.7
            
            return score
            
        except Exception as e:
            logger.warning(
                "bot_activity_price_clustering_failed",
                error=str(e),
            )
            return 0.3
    
    def _get_size(self, order) -> float:
        """Extract size from order entry (handles dict or object)."""
        if isinstance(order, dict):
            return order.get('size', 0)
        return getattr(order, 'size', 0)

    def _get_price(self, order) -> float:
        """Extract price from order entry (handles dict or object)."""
        if isinstance(order, dict):
            return order.get('price', 0)
        return getattr(order, 'price', 0)

    def clear_cache(self) -> None:
        """Clear activity cache (useful for testing)."""
        self._activity_cache.clear()
        logger.debug("bot_activity_cache_cleared")
    
    def get_default_activity_score(self, market_liquidity: Optional[float] = None) -> float:
        """Get a reasonable default bot activity score.
        
        Args:
            market_liquidity: Optional market liquidity (higher = more bots).
        
        Returns:
            Default bot activity score.
        """
        # Default assumption: moderate bot activity in prediction markets
        # High liquidity markets tend to have more bots
        if market_liquidity is not None:
            if market_liquidity > 100000:  # High liquidity
                return 0.5
            elif market_liquidity > 10000:  # Medium liquidity
                return 0.3
            else:  # Low liquidity
                return 0.2
        
        return 0.3  # Conservative default
