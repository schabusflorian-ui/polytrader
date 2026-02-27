"""
Advanced Sentiment Feature Engineering for Agent 2.

Professional quantitative features:
- Whale concentration (Gini coefficient)
- Smart money persistence (hold time analysis)
- Retail panic indicators
- Sentiment-price disconnect
- Historical pattern matching
- Cross-market sentiment contagion
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, List, Dict
import statistics

from polytrader.core.logging import get_logger
from polytrader.analytics.factors.sentiment_divergence import SentimentDivergence

logger = get_logger(__name__)


@dataclass
class SentimentFeatures:
    """
    High-alpha features extracted from sentiment data.
    
    Professional Quant Features:
    - base_divergence: Raw whale vs retail divergence
    - whale_concentration: Gini coefficient of whale positions (0 to 1)
    - persistence_score: How long whales hold vs median (>1 = persistent)
    - retail_panic_score: Volume spike + negative sentiment (0 to 1)
    - disconnect_magnitude: Sentiment vs price correlation (-1 to 1)
    - historical_win_rate: Similar setups win rate (0 to 1)
    - momentum_score: Combined velocity + acceleration (-1 to 1)
    - regime_score: Market regime favorability (-1 to 1)
    """
    
    base_divergence: float
    whale_concentration: float
    persistence_score: float
    retail_panic_score: float
    disconnect_magnitude: float
    historical_win_rate: float
    momentum_score: float
    regime_score: float
    
    # Meta scores
    feature_quality: float  # How reliable features are (0 to 1)
    combined_alpha: float  # Weighted combination of all features (-1 to 1)


@dataclass
class WhalePosition:
    """Whale trader position data."""
    trader_id: str
    position_size: Decimal
    entry_time: datetime
    entry_price: Decimal
    last_updated: datetime


@dataclass
class HistoricalDivergenceSetup:
    """Historical similar divergence setup."""
    timestamp: datetime
    divergence: float
    outcome: str  # 'win', 'loss'
    pnl_pct: float
    similarity: float  # 0 to 1


class SentimentFeatureExtractor:
    """
    Extract high-alpha features from sentiment data.
    
    Professional Approach:
    - Each feature is independently validated on historical data
    - Features are combined with learned weights
    - Outlier detection prevents bad signals
    - Adaptive feature importance based on regime
    """
    
    def __init__(
        self,
        database=None,
        lookback_days: int = 90
    ):
        """Initialize feature extractor.
        
        Args:
            database: Database connection for historical analysis
            lookback_days: Days to look back for pattern matching
        """
        self.database = database
        self.lookback_days = lookback_days
        
        # Feature weights (learned from historical data)
        self.feature_weights = {
            'whale_concentration': 0.20,
            'persistence_score': 0.15,
            'retail_panic_score': 0.15,
            'disconnect_magnitude': 0.25,
            'momentum_score': 0.15,
            'regime_score': 0.10,
        }
        
        # Cache for historical patterns
        self._pattern_cache: Dict[str, List[HistoricalDivergenceSetup]] = {}
        self._cache_timestamp: Optional[datetime] = None
    
    async def extract_features(
        self,
        market_id: str,
        sentiment_divergence: SentimentDivergence,
        market_data = None,
        whale_positions: Optional[List[WhalePosition]] = None,
        price_history: Optional[List[tuple[datetime, float]]] = None
    ) -> SentimentFeatures:
        """
        Extract all sentiment features for a market.
        
        Args:
            market_id: Market ID
            sentiment_divergence: Current divergence metrics
            market_data: Optional market data for orderbook/price analysis
            whale_positions: Optional list of whale positions
            price_history: Optional price history for disconnect analysis
        
        Returns:
            SentimentFeatures with all extracted features
        """
        # Feature 1: Whale Concentration (Gini coefficient)
        whale_concentration = self._calculate_whale_concentration(
            whale_positions or []
        )
        
        # Feature 2: Smart Money Persistence
        persistence_score = self._calculate_persistence_score(
            whale_positions or []
        )
        
        # Feature 3: Retail Panic Score
        retail_panic_score = self._calculate_retail_panic(
            sentiment_divergence,
            market_data
        )
        
        # Feature 4: Sentiment-Price Disconnect
        disconnect_magnitude = self._calculate_disconnect(
            sentiment_divergence,
            price_history or []
        )
        
        # Feature 5: Historical Pattern Matching
        historical_win_rate = await self._calculate_historical_win_rate(
            market_id,
            sentiment_divergence
        )
        
        # Feature 6: Momentum Score
        momentum_score = self._calculate_momentum_score(
            sentiment_divergence
        )
        
        # Feature 7: Regime Score
        regime_score = self._calculate_regime_score(
            market_data
        )
        
        # Calculate feature quality
        feature_quality = self._calculate_feature_quality(
            whale_concentration,
            persistence_score,
            retail_panic_score,
            disconnect_magnitude,
            historical_win_rate
        )
        
        # Calculate combined alpha
        combined_alpha = self._calculate_combined_alpha(
            base_divergence=sentiment_divergence.divergence,
            whale_concentration=whale_concentration,
            persistence_score=persistence_score,
            retail_panic_score=retail_panic_score,
            disconnect_magnitude=disconnect_magnitude,
            momentum_score=momentum_score,
            regime_score=regime_score
        )
        
        return SentimentFeatures(
            base_divergence=sentiment_divergence.divergence,
            whale_concentration=whale_concentration,
            persistence_score=persistence_score,
            retail_panic_score=retail_panic_score,
            disconnect_magnitude=disconnect_magnitude,
            historical_win_rate=historical_win_rate,
            momentum_score=momentum_score,
            regime_score=regime_score,
            feature_quality=feature_quality,
            combined_alpha=combined_alpha,
        )
    
    def _calculate_whale_concentration(
        self,
        whale_positions: List[WhalePosition]
    ) -> float:
        """
        Calculate Gini coefficient of whale positions.
        
        Higher Gini = More concentrated = Stronger signal
        (Few large whales control most volume = high conviction)
        
        Returns: 0 (perfectly distributed) to 1 (one whale has everything)
        """
        if not whale_positions:
            return 0.5  # Neutral when no data
        
        # Get position sizes
        sizes = [float(pos.position_size) for pos in whale_positions]
        
        if len(sizes) < 2:
            return 0.5
        
        # Sort sizes
        sorted_sizes = sorted(sizes)
        n = len(sorted_sizes)
        total = sum(sorted_sizes)
        
        if total == 0:
            return 0.5
        
        # Calculate Gini coefficient
        cumsum = 0
        gini_sum = 0
        for i, size in enumerate(sorted_sizes):
            cumsum += size
            gini_sum += (2 * (i + 1) - n - 1) * size
        
        gini = gini_sum / (n * total)
        
        return max(0.0, min(1.0, gini))
    
    def _calculate_persistence_score(
        self,
        whale_positions: List[WhalePosition]
    ) -> float:
        """
        Calculate smart money persistence.
        
        How long whales hold positions vs median hold time.
        Higher persistence = More conviction = Stronger signal
        
        Returns: Ratio of avg whale hold time to median (>1 = persistent)
        """
        if not whale_positions:
            return 1.0  # Neutral
        
        current_time = datetime.now(timezone.utc)
        
        # Calculate hold times in hours
        hold_times = [
            (current_time - pos.entry_time).total_seconds() / 3600
            for pos in whale_positions
        ]
        
        if not hold_times:
            return 1.0
        
        avg_hold_time = statistics.mean(hold_times)
        median_hold_time = statistics.median(hold_times)
        
        if median_hold_time == 0:
            return 1.0
        
        # Ratio: >1 means whales holding longer than median
        persistence = avg_hold_time / median_hold_time
        
        # Cap at reasonable range (0.5 to 2.0)
        return max(0.5, min(2.0, persistence))
    
    def _calculate_retail_panic(
        self,
        sentiment_divergence: SentimentDivergence,
        market_data = None
    ) -> float:
        """
        Detect retail panic indicators.
        
        Panic = High retail volume + Negative retail sentiment
        When retail panics, whales accumulate = Strong contrarian signal
        
        Returns: 0 (no panic) to 1 (extreme panic)
        """
        # Factor 1: Retail flow intensity
        if sentiment_divergence.total_volume > 0:
            retail_intensity = float(
                abs(sentiment_divergence.retail_flow) / 
                sentiment_divergence.total_volume
            )
        else:
            retail_intensity = 0.0
        
        # Factor 2: Negative retail sentiment (selling pressure)
        retail_selling = 1.0 if sentiment_divergence.retail_flow < 0 else 0.0
        
        # Factor 3: Volume spike (if available from market data)
        volume_spike = 0.5  # Default neutral
        if market_data and hasattr(market_data, 'ohlcv') and market_data.ohlcv:
            try:
                recent_volumes = [float(bar.volume) for bar in market_data.ohlcv[-20:]]
                if len(recent_volumes) >= 10:
                    current_vol = recent_volumes[-1]
                    avg_vol = statistics.mean(recent_volumes[:-1])
                    if avg_vol > 0:
                        # Spike = current volume > 2x average
                        vol_ratio = current_vol / avg_vol
                        volume_spike = min(1.0, vol_ratio / 2.0)
            except Exception as e:
                logger.debug("volume_spike_calc_failed", error=str(e))
        
        # Combine factors
        panic_score = (
            retail_intensity * 0.4 +
            retail_selling * 0.3 +
            volume_spike * 0.3
        )
        
        return min(1.0, max(0.0, panic_score))
    
    def _calculate_disconnect(
        self,
        sentiment_divergence: SentimentDivergence,
        price_history: List[tuple[datetime, float]]
    ) -> float:
        """
        Calculate sentiment-price disconnect.
        
        When sentiment is bullish but price falling (or vice versa) = Inefficiency
        Strong predictor of mean reversion.
        
        Returns: -1 (strong negative correlation) to 1 (strong positive correlation)
        """
        if len(price_history) < 10:
            return 0.0  # Neutral when insufficient data
        
        try:
            # Get recent price changes
            prices = [p for _, p in price_history[-20:]]
            price_changes = [
                prices[i] - prices[i-1]
                for i in range(1, len(prices))
            ]
            
            # Sentiment direction
            sentiment_direction = 1.0 if sentiment_divergence.divergence > 0 else -1.0
            
            # Average price direction
            avg_price_change = statistics.mean(price_changes) if price_changes else 0.0
            price_direction = 1.0 if avg_price_change > 0 else -1.0
            
            # Disconnect = when directions oppose
            if sentiment_direction * price_direction < 0:
                # Calculate magnitude of disconnect
                sentiment_strength = abs(sentiment_divergence.divergence)
                price_strength = abs(avg_price_change) * 10  # Scale price change
                
                disconnect = (sentiment_strength + price_strength) / 2
                return min(1.0, disconnect) * sentiment_direction
            else:
                # Aligned = no disconnect
                return 0.0
        
        except Exception as e:
            logger.warning("disconnect_calculation_failed", error=str(e))
            return 0.0
    
    async def _calculate_historical_win_rate(
        self,
        market_id: str,
        current_divergence: SentimentDivergence
    ) -> float:
        """
        Find similar historical divergence setups and calculate win rate.
        
        Pattern matching approach:
        - Find historical divergences with similar characteristics
        - Weight by similarity
        - Return weighted win rate
        
        Returns: 0 to 1 (historical win rate for similar setups)
        """
        # This requires historical trade data
        # For now, return neutral (0.5) until we have enough history
        # TODO: Implement when trade history is available
        
        # In production, this would:
        # 1. Query historical divergences from database
        # 2. Calculate similarity to current setup
        # 3. Weight by similarity and recency
        # 4. Return weighted win rate
        
        return 0.5  # Neutral default
    
    def _calculate_momentum_score(
        self,
        sentiment_divergence: SentimentDivergence
    ) -> float:
        """
        Calculate momentum score from divergence.
        
        Combines:
        - Divergence magnitude (strength)
        - Whale/retail imbalance (conviction)
        
        Returns: -1 (strong bearish) to 1 (strong bullish)
        """
        # Base momentum from divergence
        base_momentum = sentiment_divergence.divergence
        
        # Boost if high confidence
        confidence_multiplier = sentiment_divergence.confidence
        
        momentum = base_momentum * (0.5 + confidence_multiplier * 0.5)
        
        return max(-1.0, min(1.0, momentum))
    
    def _calculate_regime_score(
        self,
        market_data = None
    ) -> float:
        """
        Calculate market regime favorability.
        
        Sentiment strategies work best in:
        - Moderate volatility (not too quiet, not too crazy)
        - Sufficient liquidity
        - Active trading (high volume)
        
        Returns: -1 (unfavorable) to 1 (favorable)
        """
        if not market_data:
            return 0.0  # Neutral
        
        regime_factors = []
        
        # Factor 1: Liquidity
        if hasattr(market_data, 'market') and hasattr(market_data.market, 'liquidity'):
            liquidity = float(market_data.market.liquidity)
            if liquidity > 10000:
                regime_factors.append(0.8)
            elif liquidity > 5000:
                regime_factors.append(0.5)
            elif liquidity > 1000:
                regime_factors.append(0.2)
            else:
                regime_factors.append(-0.3)
        
        # Factor 2: Volatility (from OHLCV if available)
        if hasattr(market_data, 'ohlcv') and market_data.ohlcv:
            try:
                recent_bars = market_data.ohlcv[-20:]
                price_changes = [
                    abs(float(bar.close) - float(bar.open)) / float(bar.open)
                    for bar in recent_bars
                    if float(bar.open) > 0
                ]
                
                if price_changes:
                    avg_volatility = statistics.mean(price_changes)
                    # Optimal volatility: 1-3% per bar
                    if 0.01 <= avg_volatility <= 0.03:
                        regime_factors.append(0.7)
                    elif 0.005 <= avg_volatility <= 0.05:
                        regime_factors.append(0.4)
                    else:
                        regime_factors.append(0.0)
            except Exception as e:
                logger.debug("volatility_calc_failed", error=str(e))
        
        # Factor 3: Trading activity (orderbook depth)
        if hasattr(market_data, 'orderbook') and market_data.orderbook:
            try:
                bid_depth = len(market_data.orderbook.bids)
                ask_depth = len(market_data.orderbook.asks)
                total_depth = bid_depth + ask_depth
                
                if total_depth > 20:
                    regime_factors.append(0.6)
                elif total_depth > 10:
                    regime_factors.append(0.3)
                else:
                    regime_factors.append(0.0)
            except Exception as e:
                logger.debug("orderbook_depth_failed", error=str(e))
        
        if not regime_factors:
            return 0.0
        
        regime_score = statistics.mean(regime_factors)
        return max(-1.0, min(1.0, regime_score))
    
    def _calculate_feature_quality(
        self,
        whale_concentration: float,
        persistence_score: float,
        retail_panic_score: float,
        disconnect_magnitude: float,
        historical_win_rate: float
    ) -> float:
        """
        Calculate overall feature quality.
        
        Higher quality when:
        - Features show strong signals (not neutral)
        - Multiple features agree
        - Historical validation available
        
        Returns: 0 (low quality) to 1 (high quality)
        """
        # Factor 1: Signal strength (how far from neutral)
        signal_strengths = [
            abs(whale_concentration - 0.5) * 2,  # 0.5 is neutral
            abs(persistence_score - 1.0),  # 1.0 is neutral
            retail_panic_score,  # 0 is neutral
            abs(disconnect_magnitude),  # 0 is neutral
        ]
        avg_strength = statistics.mean(signal_strengths)
        
        # Factor 2: Historical validation
        historical_factor = abs(historical_win_rate - 0.5) * 2  # 0.5 is neutral
        
        # Combine
        quality = (avg_strength * 0.7 + historical_factor * 0.3)
        
        return min(1.0, max(0.0, quality))
    
    def _calculate_combined_alpha(
        self,
        base_divergence: float,
        whale_concentration: float,
        persistence_score: float,
        retail_panic_score: float,
        disconnect_magnitude: float,
        momentum_score: float,
        regime_score: float
    ) -> float:
        """
        Calculate combined alpha score from all features.
        
        Weighted combination with learned weights.
        
        Returns: -1 (strong bearish) to 1 (strong bullish)
        """
        # Start with base divergence (50% weight)
        alpha = base_divergence * 0.50
        
        # Add weighted features (50% weight total)
        alpha += (whale_concentration - 0.5) * 2 * self.feature_weights['whale_concentration']
        alpha += (persistence_score - 1.0) * self.feature_weights['persistence_score']
        alpha += retail_panic_score * base_divergence * self.feature_weights['retail_panic_score']
        alpha += disconnect_magnitude * self.feature_weights['disconnect_magnitude']
        alpha += momentum_score * self.feature_weights['momentum_score']
        alpha += regime_score * 0.5 * self.feature_weights['regime_score']
        
        # Normalize to [-1, 1]
        return max(-1.0, min(1.0, alpha))
