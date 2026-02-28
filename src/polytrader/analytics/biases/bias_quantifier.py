"""
Bias Quantifier - Measuring Systematic Biases in Prediction Markets.

Quantifies behavioral biases that create exploitable edge:

1. Favorite-Longshot Bias
   - Favorites (high probability outcomes) tend to be overpriced
   - Longshots (low probability outcomes) tend to be underpriced
   - Compare actual win rates to implied probabilities
   
2. Recency Bias
   - Recent events are overweighted in price formation
   - Fade overreactions to recent news

3. Anchoring Bias
   - Prices cluster around round numbers (0.25, 0.50, 0.75)
   - Trade away from these psychological barriers

4. Herding Behavior
   - Traders follow each other, creating momentum
   - Creates overreaction opportunities

Based on research from:
- Sports betting markets (Favorite-Longshot is well-documented)
- Behavioral finance (Kahneman & Tversky's Prospect Theory)
- Poker theory (exploit predictable opponent patterns)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional

from cachetools import TTLCache
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class BiasMetrics:
    """Quantified market biases for a specific market or category."""
    
    # Identification
    market_id: Optional[str] = None
    category: Optional[str] = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    
    # Core biases
    favorite_longshot_bias: float = 0.0  # >0 = favorites overpriced
    recency_bias: float = 0.0  # Overweighting of recent events
    anchoring_bias: float = 0.0  # Stickiness to round numbers
    herding_intensity: float = 0.0  # Correlation of trades
    overreaction_score: float = 0.0  # Magnitude of price overshoots
    
    # Sample sizes
    sample_size: int = 0
    resolutions_analyzed: int = 0
    
    # Statistical significance
    p_value_flb: Optional[float] = None  # P-value for FLB


@dataclass
class BiasOpportunity:
    """A detected bias-based trading opportunity."""
    market_id: str
    outcome_id: str
    
    # Bias identification
    bias_type: str  # "favorite_longshot", "recency", "anchoring", "herding"
    bias_magnitude: float  # How strong is the bias
    
    # Trading signal
    expected_edge: float  # Expected edge from exploiting bias
    direction: Literal["YES", "NO"]
    confidence: float  # 0-1
    
    # Context
    current_price: float
    fair_price: float  # Estimated fair price
    category: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class Resolution:
    """Market resolution data for bias analysis."""
    market_id: str
    outcome_id: str
    closing_price: float  # Price before resolution
    resolved_yes: bool  # Did YES win?
    category: str
    resolution_date: datetime


class BiasQuantifier:
    """
    Quantify systematic biases in prediction markets.

    Key Methods:
    - calculate_favorite_longshot_bias: Compare win rates to implied probs
    - calculate_recency_bias: Measure overweighting of recent events
    - calculate_anchoring_bias: Detect clustering around round numbers
    - find_bias_opportunities: Find markets with exploitable biases

    Usage:
    1. Initialize with database session
    2. Call calculate methods to measure biases
    3. Use find_bias_opportunities for trading signals

    Caching:
    - Class-level TTLCache shared across instances
    - 15 minute TTL balances freshness with performance
    - Cache key: "bias:{market_id}:{category}"
    """

    # Time-based lookback windows for bias calculations
    # These are statistically meaningful - old data may reflect different market regimes
    RECENCY_LOOKBACK_DAYS = 14  # Recent price behavior for recency bias
    ANCHORING_LOOKBACK_DAYS = 60  # Longer window - anchoring patterns are stable
    OVERREACTION_LOOKBACK_DAYS = 14  # Recent volatility for overreaction

    # Minimum sample sizes for statistical validity
    MIN_TRADES_RECENCY = 20
    MIN_TRADES_ANCHORING = 50
    MIN_TRADES_OVERREACTION = 20

    # Class-level cache for bias metrics (shared across instances)
    # 15 minute TTL balances freshness with performance:
    # - Tier1 (top 100) runs every 15 min with fresh calculation anyway
    # - Tier2 benefits from cache during batch processing
    # - Most markets don't have significant bias regime changes in 15 min
    _bias_cache: TTLCache = TTLCache(maxsize=2000, ttl=900)

    def __init__(
        self,
        session: AsyncSession,
        historical_window_days: int = 180,
        min_resolutions: int = 30,
        use_cache: bool = True,
    ):
        """
        Initialize the BiasQuantifier.

        Args:
            session: Database session
            historical_window_days: Days of history to analyze
            min_resolutions: Minimum resolutions for statistical validity
            use_cache: Whether to use the class-level TTL cache (default: True)
        """
        self.session = session
        self.historical_window_days = historical_window_days
        self.min_resolutions = min_resolutions
        self.use_cache = use_cache
        self.logger = logger

    @classmethod
    def _cache_key(cls, market_id: str, category: Optional[str]) -> str:
        """Generate cache key for bias metrics."""
        return f"bias:{market_id}:{category or 'none'}"

    @classmethod
    def clear_cache(cls) -> None:
        """Clear the bias metrics cache."""
        cls._bias_cache.clear()
        logger.info("bias_cache_cleared")

    @classmethod
    def get_cache_stats(cls) -> Dict[str, any]:
        """Get cache statistics for monitoring."""
        return {
            "size": len(cls._bias_cache),
            "maxsize": cls._bias_cache.maxsize,
            "ttl": cls._bias_cache.ttl,
        }
    
    async def calculate_favorite_longshot_bias(
        self,
        category: Optional[str] = None
    ) -> float:
        """
        Measure favorite-longshot bias from historical resolutions.
        
        The FLB is calculated by comparing actual win rates to implied
        probabilities across different price buckets:
        
        - Favorites (price > 0.70): Do they win less than implied?
        - Longshots (price < 0.30): Do they win more than implied?
        
        Args:
            category: Optional category filter
            
        Returns:
            FLB score: >0 = favorites overpriced, <0 = longshots overpriced
        """
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=self.historical_window_days)
        
        # Build query
        params = {"cutoff_date": cutoff_date}
        category_filter = ""
        if category:
            category_filter = "AND m.category = :category"
            params["category"] = category
        
        query = text(f"""
            WITH resolution_data AS (
                SELECT 
                    t.market_id,
                    t.outcome_id,
                    t.price as closing_price,
                    CASE WHEN m.resolved_outcome_id = t.outcome_id THEN 1 ELSE 0 END as won,
                    m.category
                FROM trades t
                JOIN markets m ON t.market_id = m.id
                WHERE m.resolved_outcome_id IS NOT NULL
                  AND m.resolution_date >= :cutoff_date
                  {category_filter}
                  -- Get the last trade before resolution
                  AND t.timestamp = (
                      SELECT MAX(t2.timestamp) 
                      FROM trades t2 
                      WHERE t2.market_id = t.market_id 
                        AND t2.outcome_id = t.outcome_id
                        AND t2.timestamp < m.resolution_date
                  )
            )
            SELECT 
                CASE 
                    WHEN closing_price >= 0.70 THEN 'favorite'
                    WHEN closing_price <= 0.30 THEN 'longshot'
                    ELSE 'middle'
                END as bucket,
                COUNT(*) as count,
                AVG(closing_price) as avg_implied_prob,
                AVG(won) as actual_win_rate
            FROM resolution_data
            GROUP BY bucket
            HAVING COUNT(*) >= 10
        """)
        
        result = await self.session.execute(query, params)
        rows = result.fetchall()
        
        if not rows:
            self.logger.warning("insufficient_resolution_data_for_flb")
            return 0.0
        
        # Calculate FLB from buckets
        favorite_bias = 0.0
        longshot_bias = 0.0
        
        for row in rows:
            bucket = row.bucket
            implied = row.avg_implied_prob
            actual = row.actual_win_rate
            
            # Bias = implied - actual
            # Positive = overpriced (wins less than implied)
            bias = implied - actual
            
            if bucket == "favorite":
                favorite_bias = bias
            elif bucket == "longshot":
                longshot_bias = bias
        
        # FLB = average of favorite overpricing and longshot underpricing
        # Positive FLB = favorites overpriced, longshots underpriced
        flb = (favorite_bias - longshot_bias) / 2
        
        self.logger.info(
            "favorite_longshot_bias_calculated",
            flb=flb,
            favorite_bias=favorite_bias,
            longshot_bias=longshot_bias,
            category=category
        )
        
        return flb
    
    async def calculate_recency_bias(
        self,
        market_id: str
    ) -> float:
        """
        Measure recency bias for a specific market.

        Recency bias = overweighting of recent events in price formation.

        Detection method:
        - Look at price changes following news/events
        - Compare response to recent vs. older information
        - Higher response to recent = recency bias

        Uses a time-based lookback window (default 14 days) to focus on
        recent behavioral patterns and avoid scanning entire trade history.

        Args:
            market_id: Market ID to analyze

        Returns:
            Recency bias score (0-1, higher = more bias)
        """
        # Time-based cutoff for performance - recency bias is about recent behavior
        cutoff_time = datetime.now(timezone.utc) - timedelta(days=self.RECENCY_LOOKBACK_DAYS)

        # Get price history within lookback window
        query = text("""
            SELECT
                timestamp,
                price,
                LAG(price) OVER (ORDER BY timestamp) as prev_price
            FROM trades
            WHERE market_id = :market_id
              AND timestamp >= :cutoff_time
            ORDER BY timestamp
        """)

        result = await self.session.execute(query, {
            "market_id": market_id,
            "cutoff_time": cutoff_time,
        })
        rows = result.fetchall()

        if len(rows) < self.MIN_TRADES_RECENCY:
            return 0.0
        
        # Calculate price changes
        recent_changes = []
        older_changes = []
        
        mid_point = len(rows) // 2
        
        for i, row in enumerate(rows):
            if row.prev_price and row.prev_price > 0:
                change = abs((row.price - row.prev_price) / row.prev_price)
                if i > mid_point:
                    recent_changes.append(change)
                else:
                    older_changes.append(change)
        
        if not recent_changes or not older_changes:
            return 0.0
        
        # Compare average magnitude of changes
        avg_recent = sum(recent_changes) / len(recent_changes)
        avg_older = sum(older_changes) / len(older_changes)
        
        # Recency bias: recent changes are larger (market overreacts to recent news)
        if avg_older == 0:
            return 0.0
        
        recency_ratio = avg_recent / avg_older
        
        # Normalize to 0-1 (ratio of 2 = 1.0 recency bias)
        recency_bias = min((recency_ratio - 1) / 1, 1.0)
        recency_bias = max(0.0, recency_bias)
        
        return recency_bias
    
    async def calculate_anchoring_bias(
        self,
        market_id: str
    ) -> float:
        """
        Measure anchoring bias - price clustering around round numbers.

        People anchor to psychologically significant prices like:
        - 0.25 (25%)
        - 0.50 (50%)
        - 0.75 (75%)

        Uses a 60-day lookback window - anchoring patterns are stable over time
        so a longer window provides a robust sample while filtering stale data.

        Args:
            market_id: Market ID to analyze

        Returns:
            Anchoring bias score (0-1, higher = more clustering)
        """
        # Time-based cutoff - 60 days provides robust sample for anchoring analysis
        cutoff_time = datetime.now(timezone.utc) - timedelta(days=self.ANCHORING_LOOKBACK_DAYS)

        query = text("""
            SELECT price
            FROM trades
            WHERE market_id = :market_id
              AND timestamp >= :cutoff_time
        """)

        result = await self.session.execute(query, {
            "market_id": market_id,
            "cutoff_time": cutoff_time,
        })
        rows = result.fetchall()

        if len(rows) < self.MIN_TRADES_ANCHORING:
            return 0.0
        
        prices = [float(row.price) for row in rows]
        
        # Define anchor points
        anchors = [0.25, 0.50, 0.75]
        anchor_tolerance = 0.02  # Within 2% of anchor
        
        # Count prices near anchors
        near_anchor_count = 0
        for price in prices:
            for anchor in anchors:
                if abs(price - anchor) < anchor_tolerance:
                    near_anchor_count += 1
                    break
        
        # Expected proportion near anchors (6% of range for 3 anchors)
        expected_proportion = 3 * anchor_tolerance * 2  # ~12%
        actual_proportion = near_anchor_count / len(prices)
        
        # Anchoring bias: actual proportion exceeds expected
        if expected_proportion == 0:
            return 0.0
        
        anchoring_ratio = actual_proportion / expected_proportion
        
        # Normalize: ratio of 2 = full anchoring
        anchoring_bias = min((anchoring_ratio - 1), 1.0)
        anchoring_bias = max(0.0, anchoring_bias)
        
        return anchoring_bias
    
    async def calculate_herding_intensity(
        self,
        market_id: str,
        window_minutes: int = 60
    ) -> float:
        """
        Measure herding behavior - correlation of trading activity.
        
        Herding occurs when traders follow each other, creating
        momentum and potential overreaction.
        
        Args:
            market_id: Market ID to analyze
            window_minutes: Time window for analysis
            
        Returns:
            Herding intensity score (0-1)
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
        
        query = text("""
            SELECT 
                side,
                COUNT(*) as trade_count
            FROM trades
            WHERE market_id = :market_id
              AND timestamp >= :cutoff_time
            GROUP BY side
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "cutoff_time": cutoff_time
        })
        rows = result.fetchall()
        
        if not rows:
            return 0.0
        
        # Calculate imbalance (herding indicator)
        buy_count = 0
        sell_count = 0
        
        for row in rows:
            if row.side == "BUY":
                buy_count = row.trade_count
            else:
                sell_count = row.trade_count
        
        total = buy_count + sell_count
        if total < 5:
            return 0.0
        
        # Herding = imbalance beyond random
        # Perfect balance = 50/50, high herding = 90/10 or 10/90
        majority = max(buy_count, sell_count)
        imbalance = majority / total
        
        # Normalize: 50% = 0, 100% = 1
        herding_intensity = (imbalance - 0.5) * 2
        herding_intensity = max(0.0, min(1.0, herding_intensity))
        
        return herding_intensity
    
    async def calculate_overreaction_score(
        self,
        market_id: str
    ) -> float:
        """
        Calculate overreaction score - magnitude of price overshoots.

        Overreaction occurs when prices move too far and then revert.

        Uses a 14-day lookback window - overreaction is about recent volatility
        patterns, historical data from months ago is less predictive.

        Args:
            market_id: Market ID to analyze

        Returns:
            Overreaction score (0-1)
        """
        # Time-based cutoff - overreaction is about recent price reversals
        cutoff_time = datetime.now(timezone.utc) - timedelta(days=self.OVERREACTION_LOOKBACK_DAYS)

        query = text("""
            SELECT
                timestamp,
                price
            FROM trades
            WHERE market_id = :market_id
              AND timestamp >= :cutoff_time
            ORDER BY timestamp
        """)

        result = await self.session.execute(query, {
            "market_id": market_id,
            "cutoff_time": cutoff_time,
        })
        rows = result.fetchall()

        if len(rows) < self.MIN_TRADES_OVERREACTION:
            return 0.0
        
        prices = [float(row.price) for row in rows]
        
        # Detect reversals (price moves that reverse)
        reversal_count = 0
        significant_move_count = 0
        
        for i in range(2, len(prices)):
            prev_change = prices[i-1] - prices[i-2]
            curr_change = prices[i] - prices[i-1]
            
            # Significant move = >2% change
            if abs(prev_change) > 0.02:
                significant_move_count += 1
                
                # Reversal = opposite direction
                if (prev_change > 0 and curr_change < 0) or (prev_change < 0 and curr_change > 0):
                    reversal_count += 1
        
        if significant_move_count < 5:
            return 0.0
        
        # Overreaction = high reversal rate
        reversal_rate = reversal_count / significant_move_count
        
        # Expected reversal rate in random walk ~50%
        # Higher = more overreaction
        overreaction = (reversal_rate - 0.5) * 2
        overreaction = max(0.0, min(1.0, overreaction))
        
        return overreaction
    
    async def get_bias_metrics(
        self,
        market_id: str,
        category: Optional[str] = None,
        skip_cache: bool = False,
    ) -> BiasMetrics:
        """
        Get comprehensive bias metrics for a market.

        Uses a class-level TTL cache (15 min) to avoid redundant calculations
        during batch processing. The cache is particularly effective during
        Tier2 calculations which process hundreds of markets.

        Args:
            market_id: Market ID
            category: Optional category for FLB calculation
            skip_cache: Force fresh calculation, bypassing cache

        Returns:
            BiasMetrics with all bias measurements
        """
        # Check cache first (unless disabled or skip requested)
        if self.use_cache and not skip_cache:
            cache_key = self._cache_key(market_id, category)
            cached = self._bias_cache.get(cache_key)
            if cached is not None:
                self.logger.debug(
                    "bias_metrics_cache_hit",
                    market_id=market_id,
                    category=category,
                )
                return cached

        # Calculate all biases
        flb = await self.calculate_favorite_longshot_bias(category)
        recency = await self.calculate_recency_bias(market_id)
        anchoring = await self.calculate_anchoring_bias(market_id)
        herding = await self.calculate_herding_intensity(market_id)
        overreaction = await self.calculate_overreaction_score(market_id)

        metrics = BiasMetrics(
            market_id=market_id,
            category=category,
            timestamp=datetime.now(timezone.utc),
            favorite_longshot_bias=flb,
            recency_bias=recency,
            anchoring_bias=anchoring,
            herding_intensity=herding,
            overreaction_score=overreaction,
        )

        # Store in cache
        if self.use_cache:
            cache_key = self._cache_key(market_id, category)
            self._bias_cache[cache_key] = metrics
            self.logger.debug(
                "bias_metrics_cached",
                market_id=market_id,
                category=category,
            )

        return metrics
    
    async def find_bias_opportunities(
        self,
        min_edge: float = 0.02,
        max_markets: int = 50
    ) -> List[BiasOpportunity]:
        """
        Find markets with exploitable bias opportunities.
        
        Args:
            min_edge: Minimum expected edge to report
            max_markets: Maximum markets to analyze
            
        Returns:
            List of BiasOpportunity objects
        """
        opportunities = []
        
        # Get active markets
        query = text("""
            SELECT DISTINCT
                m.id as market_id,
                m.category,
                o.id as outcome_id,
                (
                    SELECT t.price 
                    FROM trades t 
                    WHERE t.market_id = m.id AND t.outcome_id = o.id
                    ORDER BY t.timestamp DESC 
                    LIMIT 1
                ) as current_price
            FROM markets m
            JOIN outcomes o ON o.market_id = m.id
            WHERE m.status = 'open'
            ORDER BY m.volume_24h DESC
            LIMIT :max_markets
        """)
        
        result = await self.session.execute(query, {"max_markets": max_markets})
        rows = result.fetchall()
        
        for row in rows:
            if not row.current_price:
                continue
            
            current_price = float(row.current_price)
            
            # Check for FLB opportunity
            if current_price >= 0.75:  # Favorite
                # FLB suggests favorites are overpriced
                flb = await self.calculate_favorite_longshot_bias(row.category)
                
                if flb > min_edge:
                    # Fade the favorite (bet NO)
                    fair_price = current_price - flb * 0.5  # Adjust toward fair value
                    opportunities.append(BiasOpportunity(
                        market_id=row.market_id,
                        outcome_id=row.outcome_id,
                        bias_type="favorite_longshot",
                        bias_magnitude=flb,
                        expected_edge=flb * 0.5,  # Conservative estimate
                        direction="NO",
                        confidence=min(flb * 5, 0.9),
                        current_price=current_price,
                        fair_price=fair_price,
                        category=row.category or ""
                    ))
            
            elif current_price <= 0.25:  # Longshot
                # FLB suggests longshots are underpriced
                flb = await self.calculate_favorite_longshot_bias(row.category)
                
                if flb > min_edge:
                    # Back the longshot (bet YES)
                    fair_price = current_price + flb * 0.5
                    opportunities.append(BiasOpportunity(
                        market_id=row.market_id,
                        outcome_id=row.outcome_id,
                        bias_type="favorite_longshot",
                        bias_magnitude=flb,
                        expected_edge=flb * 0.5,
                        direction="YES",
                        confidence=min(flb * 5, 0.9),
                        current_price=current_price,
                        fair_price=fair_price,
                        category=row.category or ""
                    ))
            
            # Check for overreaction opportunity
            overreaction = await self.calculate_overreaction_score(row.market_id)
            if overreaction > 0.3:
                # Recent price move likely to revert
                opportunities.append(BiasOpportunity(
                    market_id=row.market_id,
                    outcome_id=row.outcome_id,
                    bias_type="overreaction",
                    bias_magnitude=overreaction,
                    expected_edge=overreaction * 0.03,  # ~3% edge at max overreaction
                    direction="YES" if current_price < 0.5 else "NO",  # Fade the move
                    confidence=overreaction * 0.8,
                    current_price=current_price,
                    fair_price=0.5,  # Assume reversion toward mean
                    category=row.category or ""
                ))
        
        # Sort by expected edge
        opportunities.sort(key=lambda x: x.expected_edge, reverse=True)
        
        self.logger.info(
            "bias_opportunities_found",
            count=len(opportunities),
            max_edge=opportunities[0].expected_edge if opportunities else 0
        )
        
        return opportunities
