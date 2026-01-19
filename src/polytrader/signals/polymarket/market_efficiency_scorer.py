"""
Market efficiency scoring system.

Identifies inefficient markets and avoids bot-dominated markets.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, OrderbookSnapshot

logger = get_logger(__name__)


class MarketRegime(str, Enum):
    """Market regime classifications."""
    
    BOT_DOMINATED = "bot_dominated"      # Avoid completely
    EFFICIENT = "efficient"               # Avoid unless exceptional
    SEMI_EFFICIENT = "semi_efficient"     # Selective
    INEFFICIENT = "inefficient"           # Target (our edge works)
    MANIPULATED = "manipulated"           # Avoid (whale control)


@dataclass
class EfficiencyScore:
    """Market efficiency score and analysis."""
    
    market_id: str
    timestamp: datetime
    
    # Overall scores (0.0 = inefficient, 1.0 = efficient)
    efficiency_score: float
    bot_activity_score: float  # 0.0 = no bots, 1.0 = dominated
    
    # Component scores
    spread_efficiency: float
    arbitrage_tightness: float
    trading_pattern_score: float
    price_efficiency: float
    
    # Regime classification
    regime: MarketRegime
    priority: float  # 0.0 = avoid, 1.0 = target
    
    # Reasoning
    efficiency_reasons: list[str] = field(default_factory=list)
    bot_indicators: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)


@dataclass
class BotActivityScore:
    """Bot activity detection and analysis."""
    
    score: float  # 0.0 to 1.0
    confidence: float
    
    # Evidence scores
    timing_score: float
    size_score: float
    execution_score: float
    wallet_score: float
    
    # Bot types detected
    arbitrage_bots: bool = False
    hft_bots: bool = False
    copy_bots: bool = False
    market_making_bots: bool = False
    
    indicators: list[str] = field(default_factory=list)


class MarketEfficiencyScorer:
    """Score markets by efficiency to find real edges."""
    
    def __init__(
        self,
        efficiency_threshold: float = 0.7,
        bot_threshold: float = 0.6,
    ):
        """Initialize efficiency scorer.
        
        Args:
            efficiency_threshold: Score above which market is "too efficient"
            bot_threshold: Score above which market is "bot-dominated"
        """
        self.efficiency_threshold = efficiency_threshold
        self.bot_threshold = bot_threshold
    
    def calculate_efficiency_score(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        recent_trades: Optional[list] = None,
    ) -> EfficiencyScore:
        """Calculate overall efficiency score for a market.
        
        Args:
            market: Market to analyze
            orderbook: Current orderbook snapshot
            recent_trades: Recent trade history
        
        Returns:
            EfficiencyScore with full analysis
        """
        timestamp = datetime.utcnow()
        
        # Calculate component scores
        spread_efficiency = self._calculate_spread_efficiency(market, orderbook)
        arbitrage_tightness = self._calculate_arbitrage_tightness(market, orderbook)
        trading_pattern_score = self._calculate_trading_pattern_score(market, recent_trades)
        price_efficiency = self._calculate_price_efficiency(market)
        
        # Overall efficiency (weighted average)
        efficiency_score = (
            spread_efficiency * 0.3 +
            arbitrage_tightness * 0.3 +
            trading_pattern_score * 0.2 +
            price_efficiency * 0.2
        )
        
        # Calculate bot activity
        bot_activity = self.detect_bot_activity(market, orderbook, recent_trades)
        
        # Determine regime
        regime = self._classify_regime(efficiency_score, bot_activity.score)
        
        # Calculate priority (inverse of efficiency for targeting)
        priority = self._calculate_priority(efficiency_score, bot_activity.score, market)
        
        # Generate reasoning
        efficiency_reasons = self._generate_efficiency_reasons(
            spread_efficiency, arbitrage_tightness, trading_pattern_score, price_efficiency
        )
        
        recommendations = self._generate_recommendations(regime, priority)
        
        return EfficiencyScore(
            market_id=market.id,
            timestamp=timestamp,
            efficiency_score=efficiency_score,
            bot_activity_score=bot_activity.score,
            spread_efficiency=spread_efficiency,
            arbitrage_tightness=arbitrage_tightness,
            trading_pattern_score=trading_pattern_score,
            price_efficiency=price_efficiency,
            regime=regime,
            priority=priority,
            efficiency_reasons=efficiency_reasons,
            bot_indicators=bot_activity.indicators,
            recommendations=recommendations,
        )
    
    def _calculate_spread_efficiency(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot],
    ) -> float:
        """Calculate efficiency based on spread analysis.
        
        Returns:
            Score from 0.0 (inefficient, wide spread) to 1.0 (efficient, tight spread)
        """
        if not orderbook or not orderbook.bids or not orderbook.asks:
            # No orderbook data - assume inefficient
            return 0.3
        
        # Calculate bid-ask spread
        best_bid = Decimal(str(orderbook.bids[0]["price"]))
        best_ask = Decimal(str(orderbook.asks[0]["price"]))
        spread_pct = float((best_ask - best_bid) / best_bid * 100)
        
        # Score: narrow spread = efficient (high score)
        if spread_pct < 0.5:
            return 1.0  # Very efficient
        elif spread_pct < 1.0:
            return 0.8  # Efficient
        elif spread_pct < 2.0:
            return 0.5  # Moderate
        elif spread_pct < 5.0:
            return 0.3  # Inefficient
        else:
            return 0.1  # Very inefficient
    
    def _calculate_arbitrage_tightness(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot],
    ) -> float:
        """Calculate efficiency based on arbitrage opportunities.
        
        In prediction markets, YES + NO should = $1.00. Deviations indicate inefficiency.
        
        Returns:
            Score from 0.0 (arbitrage available) to 1.0 (no arbitrage)
        """
        # This requires checking both YES and NO prices
        # For now, use simplified check based on market structure
        # TODO: Enhance with actual YES/NO price checking when available
        
        # If market has high volume, likely well-arbitraged
        if market.volume_24h and market.volume_24h > Decimal("100000"):
            return 0.9  # High volume = likely efficient
        elif market.volume_24h and market.volume_24h > Decimal("10000"):
            return 0.6  # Medium volume
        else:
            return 0.3  # Low volume = potential arbitrage gaps
    
    def _calculate_trading_pattern_score(
        self,
        market: Market,
        recent_trades: Optional[list],
    ) -> float:
        """Calculate efficiency based on trading patterns.
        
        Returns:
            Score from 0.0 (irregular, human-like) to 1.0 (regular, bot-like)
        """
        if not recent_trades or len(recent_trades) < 10:
            # Insufficient data - assume moderate
            return 0.5
        
        # Check trade frequency
        # TODO: Implement actual trade timing analysis
        # For now, use volume as proxy
        if market.volume_24h and market.volume_24h > Decimal("50000"):
            return 0.8  # High frequency likely = bots
        elif market.volume_24h and market.volume_24h > Decimal("5000"):
            return 0.5  # Moderate
        else:
            return 0.2  # Low frequency = human traders
    
    def _calculate_price_efficiency(self, market: Market) -> float:
        """Calculate efficiency based on price behavior.
        
        Returns:
            Score from 0.0 (inefficient) to 1.0 (efficient)
        """
        # Efficient markets have stable prices
        # Use liquidity as proxy for stability
        if market.liquidity and market.liquidity > Decimal("50000"):
            return 0.8  # High liquidity = efficient
        elif market.liquidity and market.liquidity > Decimal("10000"):
            return 0.5  # Medium liquidity
        else:
            return 0.3  # Low liquidity = inefficient
    
    def detect_bot_activity(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot],
        recent_trades: Optional[list],
    ) -> BotActivityScore:
        """Detect bot activity in a market.
        
        Args:
            market: Market to analyze
            orderbook: Current orderbook
            recent_trades: Recent trade history
        
        Returns:
            BotActivityScore with detection results
        """
        # Component scores
        timing_score = self._analyze_timing_patterns(recent_trades)
        size_score = self._analyze_trade_sizes(recent_trades)
        execution_score = self._analyze_execution_patterns(orderbook)
        wallet_score = 0.5  # TODO: Implement wallet analysis
        
        # Overall bot score
        bot_score = (
            timing_score * 0.3 +
            size_score * 0.2 +
            execution_score * 0.3 +
            wallet_score * 0.2
        )
        
        # Detect bot types
        arbitrage_bots = bot_score > 0.7 and execution_score > 0.8
        hft_bots = timing_score > 0.9
        copy_bots = size_score > 0.8
        market_making_bots = execution_score > 0.7 and bot_score > 0.6
        
        # Generate indicators
        indicators = []
        if timing_score > 0.7:
            indicators.append("Regular timing patterns detected")
        if size_score > 0.7:
            indicators.append("Clustering in trade sizes")
        if execution_score > 0.7:
            indicators.append("Sophisticated execution patterns")
        if arbitrage_bots:
            indicators.append("Arbitrage bot activity detected")
        if hft_bots:
            indicators.append("High-frequency trading detected")
        
        confidence = min(1.0, (timing_score + size_score + execution_score) / 2.0)
        
        return BotActivityScore(
            score=bot_score,
            confidence=confidence,
            timing_score=timing_score,
            size_score=size_score,
            execution_score=execution_score,
            wallet_score=wallet_score,
            arbitrage_bots=arbitrage_bots,
            hft_bots=hft_bots,
            copy_bots=copy_bots,
            market_making_bots=market_making_bots,
            indicators=indicators,
        )
    
    def _analyze_timing_patterns(self, recent_trades: Optional[list]) -> float:
        """Analyze trade timing for bot patterns.
        
        Returns:
            Score from 0.0 (irregular) to 1.0 (regular intervals = bots)
        """
        if not recent_trades or len(recent_trades) < 5:
            return 0.5  # Insufficient data
        
        # TODO: Implement actual timing analysis
        # For now, return moderate score
        return 0.5
    
    def _analyze_trade_sizes(self, recent_trades: Optional[list]) -> float:
        """Analyze trade sizes for clustering (bot signature).
        
        Returns:
            Score from 0.0 (variable) to 1.0 (clustered = bots)
        """
        if not recent_trades or len(recent_trades) < 5:
            return 0.5  # Insufficient data
        
        # TODO: Implement size clustering analysis
        return 0.5
    
    def _analyze_execution_patterns(self, orderbook: Optional[OrderbookSnapshot]) -> float:
        """Analyze execution patterns for sophistication.
        
        Returns:
            Score from 0.0 (unsophisticated) to 1.0 (sophisticated = bots)
        """
        if not orderbook:
            return 0.5  # Insufficient data
        
        # Sophisticated bots place orders at multiple levels
        num_bid_levels = len(orderbook.bids) if orderbook.bids else 0
        num_ask_levels = len(orderbook.asks) if orderbook.asks else 0
        total_levels = num_bid_levels + num_ask_levels
        
        if total_levels > 20:
            return 0.9  # Many levels = sophisticated
        elif total_levels > 10:
            return 0.7  # Multiple levels
        else:
            return 0.3  # Few levels
    
    def _classify_regime(self, efficiency_score: float, bot_score: float) -> MarketRegime:
        """Classify market into regime based on scores.
        
        Args:
            efficiency_score: Overall efficiency (0-1)
            bot_score: Bot activity score (0-1)
        
        Returns:
            MarketRegime classification
        """
        # Bot-dominated trumps all
        if bot_score > self.bot_threshold:
            return MarketRegime.BOT_DOMINATED
        
        # Highly efficient
        if efficiency_score > self.efficiency_threshold:
            return MarketRegime.EFFICIENT
        
        # Moderately efficient
        if efficiency_score > 0.5:
            return MarketRegime.SEMI_EFFICIENT
        
        # Inefficient (target!)
        if efficiency_score > 0.2:
            return MarketRegime.INEFFICIENT
        
        # Very inefficient (might be manipulated)
        return MarketRegime.MANIPULATED
    
    def _calculate_priority(
        self,
        efficiency_score: float,
        bot_score: float,
        market: Market,
    ) -> float:
        """Calculate priority score for capital allocation.
        
        Args:
            efficiency_score: Overall efficiency
            bot_score: Bot activity score
            market: Market details
        
        Returns:
            Priority from 0.0 (avoid) to 1.0 (target heavily)
        """
        # Start with inverse of efficiency (want inefficient)
        base_priority = 1.0 - efficiency_score
        
        # Penalize bot activity heavily
        bot_penalty = bot_score * 0.8
        base_priority = base_priority * (1.0 - bot_penalty)
        
        # Adjust for liquidity (need some, but not too much)
        if market.liquidity:
            liquidity_float = float(market.liquidity)
            if 5000 <= liquidity_float <= 50000:
                liquidity_boost = 1.2  # Sweet spot
            elif 1000 <= liquidity_float < 5000:
                liquidity_boost = 1.0
            elif liquidity_float < 1000:
                liquidity_boost = 0.5  # Too illiquid
            else:
                liquidity_boost = 0.8  # Too liquid (attracts bots)
            base_priority *= liquidity_boost
        
        # Ensure bounds
        return max(0.0, min(1.0, base_priority))
    
    def _generate_efficiency_reasons(
        self,
        spread: float,
        arbitrage: float,
        trading: float,
        price: float,
    ) -> list[str]:
        """Generate human-readable efficiency reasoning."""
        reasons = []
        
        if spread > 0.8:
            reasons.append("Tight spreads indicate efficient market")
        elif spread < 0.3:
            reasons.append("Wide spreads suggest inefficiency")
        
        if arbitrage > 0.8:
            reasons.append("Well-arbitraged (YES+NO close to $1)")
        elif arbitrage < 0.4:
            reasons.append("Arbitrage opportunities available")
        
        if trading > 0.7:
            reasons.append("Regular trading patterns (bot activity)")
        elif trading < 0.3:
            reasons.append("Irregular trading (human-dominated)")
        
        if price > 0.7:
            reasons.append("Stable prices (efficient)")
        elif price < 0.4:
            reasons.append("Volatile prices (potential opportunity)")
        
        return reasons
    
    def _generate_recommendations(
        self,
        regime: MarketRegime,
        priority: float,
    ) -> list[str]:
        """Generate actionable recommendations."""
        recommendations = []
        
        if regime == MarketRegime.BOT_DOMINATED:
            recommendations.append("⛔ AVOID - Bot-dominated market")
            recommendations.append("Cannot compete with HFT/arbitrage bots")
        elif regime == MarketRegime.EFFICIENT:
            recommendations.append("⚠️ AVOID - Highly efficient market")
            recommendations.append("Require exceptional edge to profit")
        elif regime == MarketRegime.SEMI_EFFICIENT:
            recommendations.append("⚡ SELECTIVE - Moderate efficiency")
            recommendations.append("Only trade with strong signals")
        elif regime == MarketRegime.INEFFICIENT:
            recommendations.append("✅ TARGET - Inefficient market")
            recommendations.append("Good opportunity for alpha generation")
        else:  # MANIPULATED
            recommendations.append("⛔ AVOID - Potential manipulation")
            recommendations.append("Unusual patterns detected")
        
        if priority > 0.7:
            recommendations.append(f"🎯 HIGH PRIORITY ({priority:.2f}) - Allocate capital here")
        elif priority > 0.4:
            recommendations.append(f"📊 MEDIUM PRIORITY ({priority:.2f}) - Consider allocation")
        else:
            recommendations.append(f"📉 LOW PRIORITY ({priority:.2f}) - Skip or minimal allocation")
        
        return recommendations
    
    def identify_market_regime(self, market: Market) -> MarketRegime:
        """Quick regime classification without full analysis.
        
        Args:
            market: Market to classify
        
        Returns:
            MarketRegime classification
        """
        # Simplified classification based on available data
        full_score = self.calculate_efficiency_score(market)
        return full_score.regime
    
    def recommend_market_priority(self, market: Market) -> float:
        """Quick priority score without full analysis.
        
        Args:
            market: Market to score
        
        Returns:
            Priority from 0.0 to 1.0
        """
        full_score = self.calculate_efficiency_score(market)
        return full_score.priority
