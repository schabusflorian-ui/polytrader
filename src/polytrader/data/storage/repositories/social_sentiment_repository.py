"""
Social Sentiment Repository for Alternative Data.

CRUD operations for social sentiment (Reddit, Twitter, etc.).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class SocialSentimentRepository:
    """Repository for social sentiment CRUD operations."""
    
    def __init__(self, session: Session):
        """
        Initialize repository.
        
        Args:
            session: Database session
        """
        self.session = session
    
    def create(
        self,
        source: str,
        post_id: str,
        timestamp: datetime,
        market_id: Optional[str] = None,
        subreddit: Optional[str] = None,
        content: Optional[str] = None,
        title: Optional[str] = None,
        url: Optional[str] = None,
        sentiment_score: Optional[float] = None,
        sentiment_label: Optional[str] = None,
        confidence: Optional[float] = None,
        engagement_score: Optional[float] = None,
        comment_count: int = 0,
        share_count: int = 0,
        author: Optional[str] = None,
        author_karma: Optional[int] = None,
        is_influential: bool = False,
        has_rockets: int = 0,
        mentions_buy: bool = False,
        mentions_sell: bool = False,
        is_dd: bool = False,
        is_yolo: bool = False,
        metadata: Optional[dict] = None,
    ):
        """
        Create a social sentiment record.
        
        Args:
            source: Source platform ('reddit', 'twitter', etc.)
            post_id: Unique post ID
            timestamp: Original post timestamp
            market_id: Associated market ID
            subreddit: Subreddit name (for Reddit)
            content: Post content
            title: Post title (for Reddit)
            url: Post URL
            sentiment_score: Sentiment score (-1 to 1)
            sentiment_label: Sentiment label
            confidence: Sentiment confidence
            engagement_score: Engagement score
            comment_count: Number of comments
            share_count: Number of shares
            author: Post author (anonymized)
            author_karma: Author karma (for Reddit)
            is_influential: Is influential post
            has_rockets: Rocket emoji count
            mentions_buy: Mentions buy
            mentions_sell: Mentions sell
            is_dd: Is due diligence post
            is_yolo: Is YOLO trade
            metadata: Additional metadata
        
        Returns:
            Created SocialSentimentModel
        """
        from polytrader.data.storage.models import SocialSentimentModel
        
        # Check for duplicate
        existing = self.session.query(SocialSentimentModel).filter_by(
            source=source,
            post_id=post_id
        ).first()
        
        if existing:
            logger.debug("social_sentiment_duplicate",
                        source=source,
                        post_id=post_id)
            return existing
        
        sentiment = SocialSentimentModel(
            source=source,
            post_id=post_id,
            timestamp=timestamp,
            market_id=market_id,
            subreddit=subreddit,
            content=content,
            title=title,
            url=url,
            sentiment_score=sentiment_score,
            sentiment_label=sentiment_label,
            confidence=confidence,
            engagement_score=engagement_score,
            comment_count=comment_count,
            share_count=share_count,
            author=author,
            author_karma=author_karma,
            is_influential=is_influential,
            has_rockets=has_rockets,
            mentions_buy=mentions_buy,
            mentions_sell=mentions_sell,
            is_dd=is_dd,
            is_yolo=is_yolo,
            metadata=metadata,
        )
        
        self.session.add(sentiment)
        self.session.flush()
        
        logger.info("social_sentiment_created",
                   id=str(sentiment.id),
                   source=source)
        
        return sentiment
    
    def get_by_id(self, sentiment_id: UUID):
        """Get social sentiment by ID."""
        from polytrader.data.storage.models import SocialSentimentModel
        
        return self.session.query(SocialSentimentModel).filter_by(id=sentiment_id).first()
    
    def get_recent_for_market(
        self,
        market_id: str,
        hours: int = 24,
        source: Optional[str] = None,
        limit: int = 100,
    ) -> list:
        """
        Get recent sentiment for a market.
        
        Args:
            market_id: Market ID
            hours: Hours to look back
            source: Optional source filter
            limit: Maximum results
        
        Returns:
            List of SocialSentimentModel objects
        """
        from polytrader.data.storage.models import SocialSentimentModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        query = self.session.query(SocialSentimentModel).filter(
            SocialSentimentModel.market_id == market_id,
            SocialSentimentModel.timestamp >= cutoff,
        )
        
        if source:
            query = query.filter(SocialSentimentModel.source == source)
        
        return query.order_by(desc(SocialSentimentModel.timestamp)).limit(limit).all()
    
    def get_sentiment_summary(
        self,
        market_id: str,
        hours: int = 24,
        source: Optional[str] = None,
    ) -> dict:
        """
        Get aggregated sentiment summary for a market.
        
        Args:
            market_id: Market ID
            hours: Hours to look back
            source: Optional source filter
        
        Returns:
            Dictionary with sentiment summary
        """
        from polytrader.data.storage.models import SocialSentimentModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        query = self.session.query(SocialSentimentModel).filter(
            SocialSentimentModel.market_id == market_id,
            SocialSentimentModel.timestamp >= cutoff,
        )
        
        if source:
            query = query.filter(SocialSentimentModel.source == source)
        
        posts = query.all()
        
        if not posts:
            return {
                'mention_count': 0,
                'avg_sentiment': 0.0,
                'sentiment_volatility': 0.0,
                'total_engagement': 0.0,
                'positive_count': 0,
                'negative_count': 0,
                'neutral_count': 0,
            }
        
        # Calculate metrics
        sentiment_scores = [p.sentiment_score for p in posts if p.sentiment_score is not None]
        
        avg_sentiment = sum(sentiment_scores) / len(sentiment_scores) if sentiment_scores else 0.0
        
        # Calculate standard deviation
        if len(sentiment_scores) > 1:
            mean = avg_sentiment
            variance = sum((x - mean) ** 2 for x in sentiment_scores) / len(sentiment_scores)
            sentiment_volatility = variance ** 0.5
        else:
            sentiment_volatility = 0.0
        
        return {
            'mention_count': len(posts),
            'avg_sentiment': avg_sentiment,
            'sentiment_volatility': sentiment_volatility,
            'total_engagement': sum(p.engagement_score or 0.0 for p in posts),
            'positive_count': sum(1 for p in posts if p.sentiment_label == 'positive'),
            'negative_count': sum(1 for p in posts if p.sentiment_label == 'negative'),
            'neutral_count': sum(1 for p in posts if p.sentiment_label == 'neutral'),
        }
    
    def get_trending_markets(
        self,
        hours: int = 6,
        min_mentions: int = 10,
        limit: int = 20,
    ) -> list[tuple[str, int, float]]:
        """
        Identify markets with sudden mention spikes.
        
        Args:
            hours: Hours to look back
            min_mentions: Minimum mentions
            limit: Maximum results
        
        Returns:
            List of (market_id, mention_count, avg_sentiment)
        """
        from polytrader.data.storage.models import SocialSentimentModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        # Group by market and count mentions
        results = (
            self.session.query(
                SocialSentimentModel.market_id,
                func.count(SocialSentimentModel.id).label('mention_count'),
                func.avg(SocialSentimentModel.sentiment_score).label('avg_sentiment'),
            )
            .filter(
                SocialSentimentModel.timestamp >= cutoff,
                SocialSentimentModel.market_id.isnot(None),
            )
            .group_by(SocialSentimentModel.market_id)
            .having(func.count(SocialSentimentModel.id) >= min_mentions)
            .order_by(desc('mention_count'))
            .limit(limit)
            .all()
        )
        
        return [(market_id, count, float(avg_sent) if avg_sent else 0.0) 
                for market_id, count, avg_sent in results]
    
    def get_influential_posts(
        self,
        hours: int = 24,
        limit: int = 20,
    ) -> list:
        """
        Get influential posts.
        
        Args:
            hours: Hours to look back
            limit: Maximum results
        
        Returns:
            List of SocialSentimentModel objects
        """
        from polytrader.data.storage.models import SocialSentimentModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        return (
            self.session.query(SocialSentimentModel)
            .filter(
                SocialSentimentModel.is_influential == True,
                SocialSentimentModel.timestamp >= cutoff,
            )
            .order_by(desc(SocialSentimentModel.engagement_score))
            .limit(limit)
            .all()
        )
    
    def count_recent(
        self,
        hours: int = 24,
        source: Optional[str] = None,
    ) -> int:
        """
        Count recent sentiment records.
        
        Args:
            hours: Hours to look back
            source: Optional source filter
        
        Returns:
            Count of sentiment records
        """
        from polytrader.data.storage.models import SocialSentimentModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        query = self.session.query(func.count(SocialSentimentModel.id)).filter(
            SocialSentimentModel.timestamp >= cutoff
        )
        
        if source:
            query = query.filter(SocialSentimentModel.source == source)
        
        return query.scalar()
    
    def delete_old(self, days: int = 30) -> int:
        """
        Delete old sentiment records.
        
        Args:
            days: Delete records older than this many days
        
        Returns:
            Number of deleted records
        """
        from polytrader.data.storage.models import SocialSentimentModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        
        count = (
            self.session.query(SocialSentimentModel)
            .filter(SocialSentimentModel.timestamp < cutoff)
            .delete()
        )
        
        logger.info("old_social_sentiment_deleted", count=count, days=days)
        
        return count
