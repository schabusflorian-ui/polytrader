"""
Alternative Data Signal Generator.

Generates trading signals from news sentiment, social media sentiment,
and cross-platform arbitrage opportunities.

Integrates with existing signal generation infrastructure.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.data.alternative.alternative_data_service import get_alternative_data_service
from polytrader.data.storage import Database

# Note: Signal will be created as a dataclass when needed
from dataclasses import dataclass

logger = get_logger(__name__)


class AlternativeDataSignalGenerator:
    """
    Generate trading signals from alternative data.
    
    Produces signals based on:
    - News sentiment (breaking news, impact scores)
    - Social sentiment (trending markets, buy/sell mentions)
    - Cross-platform arbitrage opportunities
    
    Can be used standalone or combined with other signal generators.
    """
    
    def __init__(
        self,
        database: Optional[Database] = None,
        min_signal_confidence: float = 0.6,
        min_quality_score: float = 0.5,
        require_cross_validation: bool = True,
    ):
        """
        Initialize signal generator with quality gates.
        
        Args:
            database: Database instance
            min_signal_confidence: Minimum confidence threshold (default: 0.6)
            min_quality_score: Minimum quality score threshold (default: 0.5)
            require_cross_validation: Require 2+ sources (default: True)
        """
        self.alt_data = get_alternative_data_service(database)
        self.min_signal_confidence = min_signal_confidence
        self.min_quality_score = min_quality_score
        self.require_cross_validation = require_cross_validation
        
        logger.info("alternative_data_signal_generator_initialized",
                   min_confidence=min_signal_confidence,
                   min_quality=min_quality_score,
                   require_cross_validation=require_cross_validation)
    
    def generate_sentiment_signal(
        self,
        market: Market,
        min_confidence: Optional[float] = None,
    ) -> Optional[dict]:
        """
        Generate signal from combined sentiment (news + social) with quality gates.
        
        Quality gates:
        1. Must be cross-validated (2+ sources)
        2. Minimum confidence threshold
        3. Minimum quality score
        
        Args:
            market: Market to analyze
            min_confidence: Minimum confidence threshold (overrides default)
        
        Returns:
            Signal or None if quality gates not met
        """
        # Get combined sentiment
        combined = self.alt_data.get_combined_sentiment(market.id, hours=24)
        
        # Quality Gate 1: Must be cross-validated
        if self.require_cross_validation and not combined["is_validated"]:
            logger.debug("signal_rejected_no_cross_validation",
                        market_id=market.id[:16],
                        sources=combined["sources_count"])
            return None
        
        # Quality Gate 2: Minimum confidence threshold
        min_conf = min_confidence or self.min_signal_confidence
        if combined["confidence"] < min_conf:
            logger.debug("signal_rejected_low_confidence",
                        market_id=market.id[:16],
                        confidence=combined["confidence"],
                        threshold=min_conf)
            return None
        
        # Quality Gate 3: Minimum quality score
        if combined["avg_quality_score"] < self.min_quality_score:
            logger.debug("signal_rejected_low_quality",
                        market_id=market.id[:16],
                        quality=combined["avg_quality_score"],
                        threshold=self.min_quality_score)
            return None
        
        # Calculate signal strength
        signal_strength = self.alt_data.generate_sentiment_signal_strength(market.id, hours=24)
        
        # Skip if weak signal
        if abs(signal_strength) < 0.3:
            logger.debug("signal_rejected_weak_strength",
                        market_id=market.id[:16],
                        strength=abs(signal_strength))
            return None
        
        # Determine direction
        if signal_strength > 0:
            direction = "BUY"
            outcome_idx = 0  # Assuming YES is first outcome
        else:
            direction = "SELL"
            outcome_idx = 1  # Assuming NO is second outcome
        
        # Create signal dict with quality metadata
        signal = {
            "id": f"sentiment_{market.id}_{datetime.now(timezone.utc).timestamp()}",
            "market_id": market.id,
            "outcome_id": market.outcomes[outcome_idx].id if market.outcomes else None,
            "direction": direction,
            "strength": abs(signal_strength),
            "confidence": combined["confidence"],
            "source": "alternative_data_sentiment",
            "reasoning": self._build_sentiment_reasoning(combined),
            "metadata": {
                "news_sentiment": combined["news_sentiment"],
                "social_sentiment": combined["social_sentiment"],
                "news_count": combined["news_count"],
                "social_count": combined["social_count"],
                "has_breaking_news": combined["has_breaking_news"],
                "is_trending": combined["is_trending"],
                # Quality metadata
                "is_cross_validated": combined["is_validated"],
                "sources_count": combined["sources_count"],
                "agreement_score": combined["agreement_score"],
                "avg_quality": combined["avg_quality_score"],
                "avg_credibility": combined["avg_credibility"],
            },
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        
        logger.info("sentiment_signal_generated",
                   market_id=market.id[:16],
                   direction=direction,
                   strength=signal["strength"],
                   confidence=signal["confidence"])
        
        return signal
    
    def generate_breaking_news_signal(
        self,
        market: Market,
    ) -> Optional[dict]:
        """
        Generate high-priority signal from breaking news.
        
        Breaking news signals have higher confidence and urgency.
        
        Args:
            market: Market to analyze
        
        Returns:
            Signal or None if no breaking news
        """
        # Check for breaking news
        if not self.alt_data.has_breaking_news(market.id, hours=6):
            return None
        
        # Get news sentiment
        news = self.alt_data.get_market_news_sentiment(market.id, hours=6)
        
        # Strong breaking news signal
        sentiment = news["avg_sentiment"]
        
        if sentiment > 0.3:
            direction = "BUY"
            outcome_idx = 0
        elif sentiment < -0.3:
            direction = "SELL"
            outcome_idx = 1
        else:
            # Neutral breaking news - wait for direction
            return None
        
        signal = {
            "id": f"breaking_news_{market.id}_{datetime.now(timezone.utc).timestamp()}",
            "market_id": market.id,
            "outcome_id": market.outcomes[outcome_idx].id if market.outcomes else None,
            "direction": direction,
            "strength": min(1.0, abs(sentiment) * 1.5),  # Amplified strength
            "confidence": 0.8,  # High confidence for breaking news
            "source": "alternative_data_breaking_news",
            "reasoning": f"Breaking news detected with {news['breaking_count']} articles. "
                        f"Sentiment: {sentiment:+.2f}. Impact score: {news['avg_impact']:.2f}.",
            "metadata": {
                "breaking_count": news["breaking_count"],
                "avg_sentiment": sentiment,
                "avg_impact": news["avg_impact"],
                "hours_since_news": news["hours_since_news"],
            },
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        
        logger.info("breaking_news_signal_generated",
                   market_id=market.id[:16],
                   direction=direction,
                   breaking_count=news["breaking_count"])
        
        return signal
    
    def generate_trending_signal(
        self,
        market: Market,
    ) -> Optional[dict]:
        """
        Generate signal from trending social media activity.
        
        Trending markets often experience momentum.
        
        Args:
            market: Market to analyze
        
        Returns:
            Signal or None if not trending
        """
        # Check if trending
        is_trending, trend_score = self.alt_data.is_trending(market.id)
        
        if not is_trending:
            return None
        
        # Get social sentiment
        social = self.alt_data.get_market_social_sentiment(market.id, hours=24)
        
        # Use sentiment and buy/sell mentions
        sentiment = social["avg_sentiment"]
        buy_sell_ratio = social["buy_sell_ratio"] or 1.0
        
        # Combine signals
        if sentiment > 0.2 and buy_sell_ratio > 1.5:
            direction = "BUY"
            outcome_idx = 0
            strength = min(1.0, sentiment * buy_sell_ratio / 2)
        elif sentiment < -0.2 and buy_sell_ratio < 0.67:
            direction = "SELL"
            outcome_idx = 1
            strength = min(1.0, abs(sentiment) * (1 / buy_sell_ratio) / 2)
        else:
            return None
        
        signal = {
            "id": f"trending_{market.id}_{datetime.now(timezone.utc).timestamp()}",
            "market_id": market.id,
            "outcome_id": market.outcomes[outcome_idx].id if market.outcomes else None,
            "direction": direction,
            "strength": strength,
            "confidence": 0.6,  # Medium confidence for trending
            "source": "alternative_data_trending",
            "reasoning": f"Market trending with {social['mention_count']} mentions "
                        f"and {social['rocket_count']}🚀. "
                        f"Sentiment: {sentiment:+.2f}, Buy/Sell: {buy_sell_ratio:.1f}x.",
            "metadata": {
                "trend_score": trend_score,
                "mention_count": social["mention_count"],
                "rocket_count": social["rocket_count"],
                "buy_mentions": social["buy_mentions"],
                "sell_mentions": social["sell_mentions"],
            },
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        
        logger.info("trending_signal_generated",
                   market_id=market.id[:16],
                   direction=direction,
                   mentions=social["mention_count"])
        
        return signal
    
    def generate_arbitrage_signal(
        self,
        market: Market,
        min_differential: float = 0.05,
    ) -> Optional[dict]:
        """
        Generate signal from cross-platform arbitrage.
        
        Args:
            market: Market to analyze
            min_differential: Minimum price differential
        
        Returns:
            Signal or None if no arbitrage
        """
        # Get arbitrage opportunities for this market
        opportunities = self.alt_data.get_arbitrage_opportunities(
            min_differential=min_differential,
            limit=100
        )
        
        # Find this market
        market_opp = None
        for opp in opportunities:
            if opp["polymarket_market_id"] == market.id:
                market_opp = opp
                break
        
        if not market_opp:
            return None
        
        # Determine direction based on differential
        differential = market_opp["price_differential"]
        
        if differential > 0:
            # Kalshi price higher -> Polymarket undervalued -> BUY
            direction = "BUY"
            outcome_idx = 0
        else:
            # Kalshi price lower -> Polymarket overvalued -> SELL
            direction = "SELL"
            outcome_idx = 1
        
        signal = {
            "id": f"arbitrage_{market.id}_{datetime.now(timezone.utc).timestamp()}",
            "market_id": market.id,
            "outcome_id": market.outcomes[outcome_idx].id if market.outcomes else None,
            "direction": direction,
            "strength": min(1.0, abs(differential) * 10),  # Scale by differential
            "confidence": 0.9,  # Very high confidence for arbitrage
            "source": "alternative_data_arbitrage",
            "reasoning": f"Arbitrage opportunity on {market_opp['platform']}: "
                        f"{abs(differential):.1%} differential. "
                        f"Polymarket appears {'undervalued' if differential > 0 else 'overvalued'}.",
            "metadata": {
                "platform": market_opp["platform"],
                "platform_ticker": market_opp["platform_ticker"],
                "platform_price": market_opp["platform_price"],
                "price_differential": differential,
                "arbitrage_size": market_opp["arbitrage_size"],
            },
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        
        logger.info("arbitrage_signal_generated",
                   market_id=market.id[:16],
                   direction=direction,
                   differential=f"{differential:.1%}")
        
        return signal
    
    def generate_all_signals(
        self,
        market: Market,
        include_sentiment: bool = True,
        include_breaking_news: bool = True,
        include_trending: bool = True,
        include_arbitrage: bool = True,
    ) -> list[dict]:
        """
        Generate all applicable signals for a market.
        
        Args:
            market: Market to analyze
            include_sentiment: Generate sentiment signals
            include_breaking_news: Generate breaking news signals
            include_trending: Generate trending signals
            include_arbitrage: Generate arbitrage signals
        
        Returns:
            List of signals
        """
        signals = []
        
        try:
            if include_breaking_news:
                signal = self.generate_breaking_news_signal(market)
                if signal:
                    signals.append(signal)
            
            if include_sentiment:
                signal = self.generate_sentiment_signal(market)
                if signal:
                    signals.append(signal)
            
            if include_trending:
                signal = self.generate_trending_signal(market)
                if signal:
                    signals.append(signal)
            
            if include_arbitrage:
                signal = self.generate_arbitrage_signal(market)
                if signal:
                    signals.append(signal)
        
        except Exception as e:
            logger.error("generate_all_signals_failed",
                        market_id=market.id[:16],
                        error=str(e))
        
        return signals
    
    def _build_sentiment_reasoning(self, combined: dict) -> str:
        """Build human-readable reasoning for sentiment signal."""
        parts = []
        
        if combined["news_count"] > 0:
            parts.append(f"{combined['news_count']} news articles")
        
        if combined["social_count"] > 0:
            parts.append(f"{combined['social_count']} social mentions")
        
        if combined["has_breaking_news"]:
            parts.append("breaking news")
        
        if combined["is_trending"]:
            parts.append("trending")
        
        sentiment_desc = "positive" if combined["combined_sentiment"] > 0 else "negative"
        
        return f"Combined {sentiment_desc} sentiment ({combined['combined_sentiment']:+.2f}) from {', '.join(parts)}."
