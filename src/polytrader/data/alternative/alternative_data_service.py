"""
Alternative Data Service - Unified access for strategy agents and signal fusion.

Provides easy access to news sentiment, social sentiment, and cross-platform data
for trading strategies, signal generation, and market analysis.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import text

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


class AlternativeDataService:
    """
    Unified service for accessing alternative data.
    
    Used by:
    - Strategy agents (signal generation)
    - Signal fusion (combining signals)
    - Market analysis (research)
    - Risk management (sentiment-based risk)
    """
    
    # Quality Thresholds (can be overridden by config)
    MIN_NEWS_CREDIBILITY = 0.5  # Tier 3+ only
    MIN_SOCIAL_CREDIBILITY = 0.3  # Reasonable Reddit users
    MIN_SOCIAL_ENGAGEMENT = 10.0  # At least 10 upvotes+comments
    MIN_INFLUENTIAL_THRESHOLD = 100.0  # 100+ engagement = influential
    
    def __init__(self, database: Optional[Database] = None):
        """
        Initialize service.
        
        Args:
            database: Database instance (uses global if None)
        """
        self.database = database or get_database()
        self.settings = get_settings()
        
        # Override thresholds from config if available
        self.MIN_NEWS_CREDIBILITY = getattr(self.settings, 'alt_data_min_news_credibility', 0.5)
        self.MIN_SOCIAL_CREDIBILITY = getattr(self.settings, 'alt_data_min_social_credibility', 0.3)
        self.MIN_SOCIAL_ENGAGEMENT = getattr(self.settings, 'alt_data_min_engagement', 10.0)
        
        logger.info("alternative_data_service_initialized", 
                   min_news_credibility=self.MIN_NEWS_CREDIBILITY,
                   min_social_credibility=self.MIN_SOCIAL_CREDIBILITY,
                   min_engagement=self.MIN_SOCIAL_ENGAGEMENT)
    
    # ============================================
    # NEWS SENTIMENT METHODS
    # ============================================
    
    def get_market_news_sentiment(
        self,
        market_id: str,
        hours: int = 24,
    ) -> dict:
        """
        Get aggregated news sentiment for a market.
        
        Returns sentiment score, article count, and breaking news indicators.
        Used by strategy agents to gauge market sentiment from news.
        
        Args:
            market_id: Market ID
            hours: Hours to look back
        
        Returns:
            Dict with: avg_sentiment, article_count, breaking_count, latest_article
        """
        try:
            with self.database.session() as session:
                cutoff = datetime.utcnow() - timedelta(hours=hours)
                
                query = text("""
                    SELECT 
                        AVG(sentiment_score) as avg_sentiment,
                        COUNT(*) as article_count,
                        SUM(CASE WHEN is_breaking = 1 THEN 1 ELSE 0 END) as breaking_count,
                        AVG(impact_score) as avg_impact,
                        AVG(credibility_score) as avg_credibility,
                        AVG(quality_score) as avg_quality,
                        MAX(published_at) as latest_article
                    FROM news_events
                    WHERE market_id = :market_id
                      AND published_at > :cutoff
                      AND credibility_score >= :min_credibility
                """)
                
                result = session.execute(query, {
                    "market_id": market_id,
                    "cutoff": cutoff,
                    "min_credibility": self.MIN_NEWS_CREDIBILITY
                }).fetchone()
                
                return {
                    "avg_sentiment": float(result.avg_sentiment or 0),
                    "article_count": int(result.article_count or 0),
                    "breaking_count": int(result.breaking_count or 0),
                    "avg_impact": float(result.avg_impact or 0),
                    "avg_credibility": float(result.avg_credibility or 0),
                    "avg_quality": float(result.avg_quality or 0),
                    "latest_article": result.latest_article,
                    "hours_since_news": (datetime.utcnow() - result.latest_article).total_seconds() / 3600 if result.latest_article else None,
                }
        except Exception as e:
            logger.error("get_market_news_sentiment_failed", market_id=market_id, error=str(e))
            return {
                "avg_sentiment": 0,
                "article_count": 0,
                "breaking_count": 0,
                "avg_impact": 0,
                "latest_article": None,
                "hours_since_news": None,
            }
    
    def has_breaking_news(self, market_id: str, hours: int = 6) -> bool:
        """
        Check if market has recent breaking news.
        
        Used by strategy agents to react quickly to breaking news.
        
        Args:
            market_id: Market ID
            hours: Hours to look back
        
        Returns:
            True if breaking news exists
        """
        try:
            with self.database.session() as session:
                cutoff = datetime.utcnow() - timedelta(hours=hours)
                
                query = text("""
                    SELECT COUNT(*) as count
                    FROM news_events
                    WHERE market_id = :market_id
                      AND is_breaking = 1
                      AND published_at > :cutoff
                """)
                
                result = session.execute(query, {"market_id": market_id, "cutoff": cutoff}).fetchone()
                return result.count > 0
        except Exception as e:
            logger.error("has_breaking_news_failed", market_id=market_id, error=str(e))
            return False
    
    # ============================================
    # SOCIAL SENTIMENT METHODS
    # ============================================
    
    def get_market_social_sentiment(
        self,
        market_id: str,
        hours: int = 24,
    ) -> dict:
        """
        Get aggregated social sentiment for a market.
        
        Returns sentiment score, mention count, and engagement metrics.
        Used by strategy agents to gauge community sentiment.
        
        Args:
            market_id: Market ID
            hours: Hours to look back
        
        Returns:
            Dict with: avg_sentiment, mention_count, total_engagement, influential_count
        """
        try:
            with self.database.session() as session:
                cutoff = datetime.utcnow() - timedelta(hours=hours)
                
                query = text("""
                    SELECT 
                        AVG(sentiment_score) as avg_sentiment,
                        COUNT(*) as mention_count,
                        SUM(engagement_score) as total_engagement,
                        SUM(CASE WHEN is_influential = 1 THEN 1 ELSE 0 END) as influential_count,
                        SUM(has_rockets) as rocket_count,
                        SUM(CASE WHEN mentions_buy = 1 THEN 1 ELSE 0 END) as buy_mentions,
                        SUM(CASE WHEN mentions_sell = 1 THEN 1 ELSE 0 END) as sell_mentions
                    FROM social_sentiment
                    WHERE market_id = :market_id
                      AND timestamp > :cutoff
                """)
                
                result = session.execute(query, {"market_id": market_id, "cutoff": cutoff}).fetchone()
                
                return {
                    "avg_sentiment": float(result.avg_sentiment or 0),
                    "mention_count": int(result.mention_count or 0),
                    "total_engagement": float(result.total_engagement or 0),
                    "influential_count": int(result.influential_count or 0),
                    "rocket_count": int(result.rocket_count or 0),
                    "buy_mentions": int(result.buy_mentions or 0),
                    "sell_mentions": int(result.sell_mentions or 0),
                    "buy_sell_ratio": result.buy_mentions / result.sell_mentions if result.sell_mentions else None,
                }
        except Exception as e:
            logger.error("get_market_social_sentiment_failed", market_id=market_id, error=str(e))
            return {
                "avg_sentiment": 0,
                "mention_count": 0,
                "total_engagement": 0,
                "influential_count": 0,
                "rocket_count": 0,
                "buy_mentions": 0,
                "sell_mentions": 0,
                "buy_sell_ratio": None,
            }
    
    def is_trending(self, market_id: str) -> tuple[bool, float]:
        """
        Check if market is trending on social media.
        
        Used by strategy agents to identify momentum opportunities.
        
        Args:
            market_id: Market ID
        
        Returns:
            Tuple of (is_trending, trend_score)
        """
        try:
            with self.database.session() as session:
                query = text("""
                    SELECT trend_score
                    FROM trending_markets
                    WHERE market_id = :market_id
                """)
                
                result = session.execute(query, {"market_id": market_id}).fetchone()
                if result:
                    return True, float(result.trend_score)
                return False, 0.0
        except Exception as e:
            logger.error("is_trending_failed", market_id=market_id, error=str(e))
            return False, 0.0
    
    # ============================================
    # COMBINED SENTIMENT METHODS
    # ============================================
    
    def get_combined_sentiment(
        self,
        market_id: str,
        hours: int = 24,
    ) -> dict:
        """
        Get combined sentiment from news + social media.
        
        Provides weighted average based on source reliability and recency.
        Used by signal fusion to create composite sentiment signals.
        
        Args:
            market_id: Market ID
            hours: Hours to look back
        
        Returns:
            Dict with: combined_sentiment, confidence, source_breakdown
        """
        news = self.get_market_news_sentiment(market_id, hours)
        social = self.get_market_social_sentiment(market_id, hours)
        
        # Weight news more heavily (70%) than social (30%)
        # News is typically more reliable and fact-based
        news_weight = 0.7
        social_weight = 0.3
        
        # Calculate weighted sentiment
        if news["article_count"] > 0 and social["mention_count"] > 0:
            combined = (news["avg_sentiment"] * news_weight + 
                       social["avg_sentiment"] * social_weight)
            confidence = 0.8  # High confidence with both sources
        elif news["article_count"] > 0:
            combined = news["avg_sentiment"]
            confidence = 0.6  # Medium confidence with only news
        elif social["mention_count"] > 0:
            combined = social["avg_sentiment"]
            confidence = 0.4  # Lower confidence with only social
        else:
            combined = 0.0
            confidence = 0.0  # No data
        
        return {
            "combined_sentiment": combined,
            "confidence": confidence,
            "news_sentiment": news["avg_sentiment"],
            "social_sentiment": social["avg_sentiment"],
            "news_count": news["article_count"],
            "social_count": social["mention_count"],
            "has_breaking_news": news["breaking_count"] > 0,
            "is_trending": social["mention_count"] >= 10,
        }
    
    # ============================================
    # CROSS-PLATFORM METHODS
    # ============================================
    
    def get_arbitrage_opportunities(
        self,
        min_differential: float = 0.05,
        limit: int = 10,
    ) -> list[dict]:
        """
        Get current arbitrage opportunities across platforms.
        
        Used by strategy agents to identify cross-platform arbitrage.
        
        Args:
            min_differential: Minimum price differential (default 5%)
            limit: Maximum results
        
        Returns:
            List of arbitrage opportunities
        """
        try:
            with self.database.session() as session:
                query = text("""
                    SELECT 
                        polymarket_market_id,
                        platform,
                        platform_ticker,
                        platform_price,
                        price_differential,
                        arbitrage_size
                    FROM arbitrage_opportunities
                    WHERE arbitrage_size >= :min_diff
                    ORDER BY arbitrage_size DESC
                    LIMIT :limit
                """)
                
                results = session.execute(query, {
                    "min_diff": min_differential,
                    "limit": limit
                }).fetchall()
                
                return [
                    {
                        "polymarket_market_id": row.polymarket_market_id,
                        "platform": row.platform,
                        "platform_ticker": row.platform_ticker,
                        "platform_price": float(row.platform_price),
                        "price_differential": float(row.price_differential),
                        "arbitrage_size": float(row.arbitrage_size),
                    }
                    for row in results
                ]
        except Exception as e:
            logger.error("get_arbitrage_opportunities_failed", error=str(e))
            return []
    
    def has_cross_platform_match(self, market_id: str) -> bool:
        """
        Check if market has cross-platform matches.
        
        Used to identify markets with price comparison data.
        
        Args:
            market_id: Market ID
        
        Returns:
            True if cross-platform match exists
        """
        try:
            with self.database.session() as session:
                query = text("""
                    SELECT COUNT(*) as count
                    FROM cross_platform_markets
                    WHERE polymarket_market_id = :market_id
                """)
                
                result = session.execute(query, {"market_id": market_id}).fetchone()
                return result.count > 0
        except Exception as e:
            logger.error("has_cross_platform_match_failed", market_id=market_id, error=str(e))
            return False
    
    # ============================================
    # SIGNAL GENERATION HELPERS
    # ============================================
    
    def generate_sentiment_signal_strength(
        self,
        market_id: str,
        hours: int = 24,
    ) -> float:
        """
        Generate signal strength from alternative data.
        
        Returns a value from -1 (strong bearish) to +1 (strong bullish).
        Used by strategy agents to incorporate sentiment into signal generation.
        
        Args:
            market_id: Market ID
            hours: Hours to look back
        
        Returns:
            Signal strength (-1 to +1)
        """
        combined = self.get_combined_sentiment(market_id, hours)
        
        # Base signal from sentiment
        signal = combined["combined_sentiment"]
        
        # Amplify if high confidence
        signal *= combined["confidence"]
        
        # Boost if breaking news (sentiment-directional)
        if combined["has_breaking_news"]:
            signal *= 1.2
        
        # Boost if trending (sentiment-directional)
        if combined["is_trending"]:
            signal *= 1.1
        
        # Clamp to -1 to +1
        return max(-1.0, min(1.0, signal))
    
    def should_avoid_market(self, market_id: str) -> tuple[bool, str]:
        """
        Check if market should be avoided based on alternative data.
        
        Used by risk management to filter out problematic markets.
        
        Args:
            market_id: Market ID
        
        Returns:
            Tuple of (should_avoid, reason)
        """
        # Check for conflicting signals
        combined = self.get_combined_sentiment(market_id, hours=6)
        
        # Avoid if news and social sentiment strongly conflict
        if abs(combined["news_sentiment"] - combined["social_sentiment"]) > 1.5:
            return True, "conflicting_sentiment_signals"
        
        # Avoid if breaking news but no social confirmation
        if combined["has_breaking_news"] and combined["social_count"] == 0:
            return True, "unconfirmed_breaking_news"
        
        return False, ""


# Global instance for easy import
_alternative_data_service: Optional[AlternativeDataService] = None


def get_alternative_data_service(database: Optional[Database] = None) -> AlternativeDataService:
    """Get or create global alternative data service instance."""
    global _alternative_data_service
    if _alternative_data_service is None:
        _alternative_data_service = AlternativeDataService(database)
    return _alternative_data_service
