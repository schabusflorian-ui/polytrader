"""
Multi-Timeframe Sentiment Analysis for Agent 2.

Professional quant approach:
- Analyze sentiment across multiple timeframes (micro/short/medium/macro)
- Use macro as regime filter, micro for timing
- Higher confidence when all timeframes align
- Detect divergences between timeframes for contrarian opportunities
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List
from enum import Enum

from polytrader.core.logging import get_logger
from polytrader.data.sentiment.real_time_aggregator import (
    RealtimeSentimentAggregator,
    AggregatedSentiment,
)

logger = get_logger(__name__)


class TimeframeType(Enum):
    """Sentiment analysis timeframes."""
    MICRO = "micro"  # 1-4 hours
    SHORT = "short"  # 4-24 hours
    MEDIUM = "medium"  # 1-7 days
    MACRO = "macro"  # 7-30 days


@dataclass
class TimeframeSentiment:
    """Sentiment analysis for a specific timeframe."""
    
    timeframe: TimeframeType
    lookback_hours: int
    sentiment: AggregatedSentiment
    trend_direction: str  # 'bullish', 'bearish', 'neutral'
    trend_strength: float  # 0 to 1


@dataclass
class MultiTimeframeSentiment:
    """Complete multi-timeframe sentiment analysis."""
    
    micro: TimeframeSentiment  # 1-4 hours
    short: TimeframeSentiment  # 4-24 hours
    medium: TimeframeSentiment  # 1-7 days
    macro: TimeframeSentiment  # 7-30 days
    
    # Alignment metrics
    alignment_score: float  # 0 to 1, how much timeframes agree
    confidence_boost: float  # Multiplier when aligned (1.0 to 1.5)
    
    # Trading signals
    macro_blocks_long: bool  # Macro regime prevents long trades
    macro_blocks_short: bool  # Macro regime prevents short trades
    micro_accelerating: bool  # Micro sentiment showing acceleration
    medium_trend_aligned: bool  # Medium trend supports signal
    
    # Recommended action
    recommended_direction: Optional[str]  # 'long', 'short', None
    recommended_confidence: float  # 0 to 1


class MultiTimeframeSentimentAnalyzer:
    """
    Analyze sentiment across multiple timeframes.
    
    Professional Trading Logic:
    1. Macro (30d) - Regime filter: Don't trade against macro trend
    2. Medium (7d) - Trend identification: Requires trend alignment
    3. Short (24h) - Signal generation: Primary divergence detection
    4. Micro (4h) - Timing: Enter when micro shows acceleration
    
    Signal Quality:
    - All aligned = 1.5x confidence boost
    - Macro neutral, short/medium aligned = 1.2x boost
    - Macro opposed = reject signal
    - Micro acceleration = improve timing, tighter stops
    """
    
    def __init__(self, sentiment_aggregator: RealtimeSentimentAggregator):
        """Initialize multi-timeframe analyzer.
        
        Args:
            sentiment_aggregator: Real-time sentiment aggregator
        """
        self.aggregator = sentiment_aggregator
    
    async def analyze(
        self,
        market_id: str,
        market_data = None
    ) -> MultiTimeframeSentiment:
        """
        Analyze sentiment across all timeframes.
        
        Args:
            market_id: Market ID to analyze
            market_data: Optional market data for orderbook analysis
        
        Returns:
            MultiTimeframeSentiment with complete analysis
        """
        # Fetch sentiment for each timeframe
        micro_sentiment = await self.aggregator.aggregate_sentiment(
            market_id=market_id,
            market_data=market_data,
            lookback_hours=4
        )
        
        short_sentiment = await self.aggregator.aggregate_sentiment(
            market_id=market_id,
            market_data=market_data,
            lookback_hours=24
        )
        
        medium_sentiment = await self.aggregator.aggregate_sentiment(
            market_id=market_id,
            market_data=market_data,
            lookback_hours=168  # 7 days
        )
        
        macro_sentiment = await self.aggregator.aggregate_sentiment(
            market_id=market_id,
            market_data=market_data,
            lookback_hours=720  # 30 days
        )
        
        # Create timeframe sentiment objects
        micro = self._create_timeframe_sentiment(
            TimeframeType.MICRO, 4, micro_sentiment
        )
        short = self._create_timeframe_sentiment(
            TimeframeType.SHORT, 24, short_sentiment
        )
        medium = self._create_timeframe_sentiment(
            TimeframeType.MEDIUM, 168, medium_sentiment
        )
        macro = self._create_timeframe_sentiment(
            TimeframeType.MACRO, 720, macro_sentiment
        )
        
        # Calculate alignment metrics
        alignment_score = self._calculate_alignment([micro, short, medium, macro])
        confidence_boost = self._calculate_confidence_boost(alignment_score)
        
        # Determine regime filters
        macro_blocks_long = macro.trend_direction == 'bearish' and macro.trend_strength > 0.6
        macro_blocks_short = macro.trend_direction == 'bullish' and macro.trend_strength > 0.6
        
        # Check micro acceleration
        micro_accelerating = micro_sentiment.velocity.acceleration > 0.01
        
        # Check medium trend alignment
        medium_trend_aligned = medium.trend_strength > 0.5
        
        # Determine recommended action
        recommended_direction, recommended_confidence = self._calculate_recommendation(
            micro, short, medium, macro,
            alignment_score, confidence_boost,
            macro_blocks_long, macro_blocks_short,
            micro_accelerating, medium_trend_aligned
        )
        
        return MultiTimeframeSentiment(
            micro=micro,
            short=short,
            medium=medium,
            macro=macro,
            alignment_score=alignment_score,
            confidence_boost=confidence_boost,
            macro_blocks_long=macro_blocks_long,
            macro_blocks_short=macro_blocks_short,
            micro_accelerating=micro_accelerating,
            medium_trend_aligned=medium_trend_aligned,
            recommended_direction=recommended_direction,
            recommended_confidence=recommended_confidence,
        )
    
    def _create_timeframe_sentiment(
        self,
        timeframe: TimeframeType,
        lookback_hours: int,
        sentiment: AggregatedSentiment
    ) -> TimeframeSentiment:
        """Create timeframe sentiment with trend analysis."""
        # Determine trend direction
        if sentiment.score > 0.2:
            trend_direction = 'bullish'
        elif sentiment.score < -0.2:
            trend_direction = 'bearish'
        else:
            trend_direction = 'neutral'
        
        # Calculate trend strength (combination of score magnitude and velocity)
        score_strength = abs(sentiment.score)
        velocity_strength = abs(sentiment.velocity.velocity_24h) * 10  # Scale velocity
        trend_strength = min(1.0, (score_strength + velocity_strength) / 2)
        
        return TimeframeSentiment(
            timeframe=timeframe,
            lookback_hours=lookback_hours,
            sentiment=sentiment,
            trend_direction=trend_direction,
            trend_strength=trend_strength,
        )
    
    def _calculate_alignment(
        self,
        timeframes: List[TimeframeSentiment]
    ) -> float:
        """
        Calculate how aligned timeframes are.
        
        Perfect alignment = all bullish or all bearish
        No alignment = mixed signals
        """
        scores = [tf.sentiment.score for tf in timeframes]
        
        # Check if all positive or all negative
        all_positive = all(s > 0 for s in scores)
        all_negative = all(s < 0 for s in scores)
        
        if all_positive or all_negative:
            # Calculate how strongly aligned (based on score variance)
            avg_score = sum(scores) / len(scores)
            variance = sum((s - avg_score) ** 2 for s in scores) / len(scores)
            # Lower variance = better alignment
            alignment = max(0.0, 1.0 - variance * 2)
            return min(1.0, alignment)
        
        # Mixed signals - calculate partial alignment
        positive_count = sum(1 for s in scores if s > 0)
        negative_count = sum(1 for s in scores if s < 0)
        
        # 3:1 ratio = 0.5 alignment, 2:2 ratio = 0 alignment
        majority = max(positive_count, negative_count)
        alignment = (majority / len(scores) - 0.5) * 2  # Scale to 0-1
        
        return max(0.0, min(1.0, alignment))
    
    def _calculate_confidence_boost(self, alignment_score: float) -> float:
        """
        Calculate confidence boost multiplier based on alignment.
        
        Returns: 1.0 (no boost) to 1.5 (maximum boost)
        """
        # Linear scaling: 0 alignment = 1.0x, 1.0 alignment = 1.5x
        boost = 1.0 + (alignment_score * 0.5)
        return boost
    
    def _calculate_recommendation(
        self,
        micro: TimeframeSentiment,
        short: TimeframeSentiment,
        medium: TimeframeSentiment,
        macro: TimeframeSentiment,
        alignment_score: float,
        confidence_boost: float,
        macro_blocks_long: bool,
        macro_blocks_short: bool,
        micro_accelerating: bool,
        medium_trend_aligned: bool
    ) -> tuple[Optional[str], float]:
        """
        Calculate recommended trading direction and confidence.
        
        Professional Logic:
        1. Check macro filter first - reject if opposed
        2. Require medium trend alignment for quality
        3. Use short timeframe for direction
        4. Boost confidence if micro accelerating
        5. Apply alignment boost
        """
        # Determine base direction from short timeframe
        if short.sentiment.score > 0.2:
            base_direction = 'long'
        elif short.sentiment.score < -0.2:
            base_direction = 'short'
        else:
            # No clear signal
            return None, 0.0
        
        # Apply macro filter
        if base_direction == 'long' and macro_blocks_long:
            logger.debug(
                "signal_blocked_by_macro",
                direction=base_direction,
                macro_trend=macro.trend_direction
            )
            return None, 0.0
        
        if base_direction == 'short' and macro_blocks_short:
            logger.debug(
                "signal_blocked_by_macro",
                direction=base_direction,
                macro_trend=macro.trend_direction
            )
            return None, 0.0
        
        # Start with base confidence from short timeframe
        base_confidence = short.sentiment.confidence
        
        # Apply medium trend alignment boost
        if medium_trend_aligned:
            if (base_direction == 'long' and medium.trend_direction == 'bullish') or \
               (base_direction == 'short' and medium.trend_direction == 'bearish'):
                base_confidence *= 1.15
        else:
            # Reduce confidence if medium trend not established
            base_confidence *= 0.85
        
        # Apply micro acceleration boost
        if micro_accelerating:
            # Check if acceleration aligns with direction
            if (base_direction == 'long' and micro.sentiment.velocity.acceleration > 0) or \
               (base_direction == 'short' and micro.sentiment.velocity.acceleration < 0):
                base_confidence *= 1.10
        
        # Apply alignment boost
        final_confidence = base_confidence * confidence_boost
        
        # Cap at 1.0
        final_confidence = min(1.0, final_confidence)
        
        # Require minimum confidence threshold
        if final_confidence < 0.5:
            return None, 0.0
        
        return base_direction, final_confidence
    
    def should_trade(
        self,
        multi_tf: MultiTimeframeSentiment,
        signal_direction: str
    ) -> bool:
        """
        Determine if a trade should be taken based on multi-timeframe analysis.
        
        Args:
            multi_tf: Multi-timeframe sentiment analysis
            signal_direction: Proposed signal direction ('long' or 'short')
        
        Returns:
            True if trade should be taken, False otherwise
        """
        # Check macro filter
        if signal_direction == 'long' and multi_tf.macro_blocks_long:
            return False
        if signal_direction == 'short' and multi_tf.macro_blocks_short:
            return False
        
        # Require medium trend alignment for quality
        if not multi_tf.medium_trend_aligned:
            return False
        
        # Check if short timeframe supports direction
        short_supports = (
            (signal_direction == 'long' and multi_tf.short.sentiment.score > 0.1) or
            (signal_direction == 'short' and multi_tf.short.sentiment.score < -0.1)
        )
        
        if not short_supports:
            return False
        
        # Require minimum alignment
        if multi_tf.alignment_score < 0.3:
            return False
        
        return True
    
    def get_confidence_adjustment(
        self,
        multi_tf: MultiTimeframeSentiment,
        base_confidence: float
    ) -> float:
        """
        Adjust signal confidence based on multi-timeframe analysis.
        
        Args:
            multi_tf: Multi-timeframe sentiment analysis
            base_confidence: Base confidence from strategy
        
        Returns:
            Adjusted confidence (0 to 1)
        """
        adjusted = base_confidence
        
        # Apply timeframe alignment boost
        adjusted *= multi_tf.confidence_boost
        
        # Boost if micro accelerating
        if multi_tf.micro_accelerating:
            adjusted *= 1.10
        
        # Boost if recommended direction matches
        if multi_tf.recommended_direction:
            adjusted *= 1.05
        
        # Cap at 1.0
        return min(1.0, adjusted)
