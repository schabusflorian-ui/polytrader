"""
News Repository for Alternative Data.

CRUD operations for news events.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class NewsEventModel:
    """SQLAlchemy model will be added to models.py"""
    pass


class NewsRepository:
    """Repository for news events CRUD operations."""
    
    def __init__(self, session: Session):
        """
        Initialize repository.
        
        Args:
            session: Database session
        """
        self.session = session
    
    def create(
        self,
        market_id: Optional[str],
        title: str,
        url: str,
        source: str,
        published_at: datetime,
        description: Optional[str] = None,
        sentiment_score: Optional[float] = None,
        sentiment_label: Optional[str] = None,
        confidence: Optional[float] = None,
        entity_tags: Optional[list[str]] = None,
        keywords: Optional[list[str]] = None,
        is_breaking: bool = False,
        impact_score: Optional[float] = None,
        author: Optional[str] = None,
        raw_content: Optional[dict] = None,
    ):
        """
        Create a news event.
        
        Args:
            market_id: Associated market ID
            title: Article title
            url: Article URL
            source: News source
            published_at: Publication timestamp
            description: Article description
            sentiment_score: Sentiment score (-1 to 1)
            sentiment_label: Sentiment label ('positive', 'negative', 'neutral')
            confidence: Sentiment confidence (0 to 1)
            entity_tags: Extracted entities
            keywords: Extracted keywords
            is_breaking: Is breaking news
            impact_score: Impact score (0 to 1)
            author: Article author
            raw_content: Raw article data
        
        Returns:
            Created NewsEventModel
        """
        from polytrader.data.storage.models import NewsEventModel
        
        # Check for duplicate URL
        existing = self.session.query(NewsEventModel).filter_by(url=url).first()
        if existing:
            logger.debug("news_event_duplicate", url=url)
            return existing
        
        news_event = NewsEventModel(
            market_id=market_id,
            title=title,
            url=url,
            source=source,
            published_at=published_at,
            description=description,
            sentiment_score=sentiment_score,
            sentiment_label=sentiment_label,
            confidence=confidence,
            entity_tags=entity_tags or [],
            keywords=keywords or [],
            is_breaking=is_breaking,
            impact_score=impact_score,
            author=author,
            raw_content=raw_content,
        )
        
        self.session.add(news_event)
        self.session.flush()
        
        logger.info("news_event_created", id=str(news_event.id), source=source)
        
        return news_event
    
    def get_by_id(self, news_id: UUID):
        """Get news event by ID."""
        from polytrader.data.storage.models import NewsEventModel
        
        return self.session.query(NewsEventModel).filter_by(id=news_id).first()
    
    def get_by_url(self, url: str):
        """Get news event by URL."""
        from polytrader.data.storage.models import NewsEventModel
        
        return self.session.query(NewsEventModel).filter_by(url=url).first()
    
    def get_recent_for_market(
        self,
        market_id: str,
        hours: int = 24,
        limit: int = 50,
    ) -> list:
        """
        Get recent news events for a market.
        
        Args:
            market_id: Market ID
            hours: Hours to look back
            limit: Maximum number of results
        
        Returns:
            List of NewsEventModel objects
        """
        from polytrader.data.storage.models import NewsEventModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        return (
            self.session.query(NewsEventModel)
            .filter(
                NewsEventModel.market_id == market_id,
                NewsEventModel.published_at >= cutoff,
            )
            .order_by(desc(NewsEventModel.published_at))
            .limit(limit)
            .all()
        )
    
    def get_breaking_news(
        self,
        hours: int = 6,
        limit: int = 20,
    ) -> list:
        """
        Get recent breaking news.
        
        Args:
            hours: Hours to look back
            limit: Maximum number of results
        
        Returns:
            List of NewsEventModel objects
        """
        from polytrader.data.storage.models import NewsEventModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        return (
            self.session.query(NewsEventModel)
            .filter(
                NewsEventModel.is_breaking == True,
                NewsEventModel.published_at >= cutoff,
            )
            .order_by(desc(NewsEventModel.published_at))
            .limit(limit)
            .all()
        )
    
    def get_high_impact(
        self,
        min_impact: float = 0.7,
        hours: int = 24,
        limit: int = 20,
    ) -> list:
        """
        Get high-impact news events.
        
        Args:
            min_impact: Minimum impact score
            hours: Hours to look back
            limit: Maximum number of results
        
        Returns:
            List of NewsEventModel objects
        """
        from polytrader.data.storage.models import NewsEventModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        return (
            self.session.query(NewsEventModel)
            .filter(
                NewsEventModel.impact_score >= min_impact,
                NewsEventModel.published_at >= cutoff,
            )
            .order_by(desc(NewsEventModel.impact_score))
            .limit(limit)
            .all()
        )
    
    def get_by_source(
        self,
        source: str,
        hours: int = 24,
        limit: int = 50,
    ) -> list:
        """
        Get news events by source.
        
        Args:
            source: News source
            hours: Hours to look back
            limit: Maximum number of results
        
        Returns:
            List of NewsEventModel objects
        """
        from polytrader.data.storage.models import NewsEventModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        return (
            self.session.query(NewsEventModel)
            .filter(
                NewsEventModel.source == source,
                NewsEventModel.published_at >= cutoff,
            )
            .order_by(desc(NewsEventModel.published_at))
            .limit(limit)
            .all()
        )
    
    def count_recent(self, hours: int = 24) -> int:
        """
        Count recent news events.
        
        Args:
            hours: Hours to look back
        
        Returns:
            Count of news events
        """
        from polytrader.data.storage.models import NewsEventModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        return (
            self.session.query(func.count(NewsEventModel.id))
            .filter(NewsEventModel.published_at >= cutoff)
            .scalar()
        )
    
    def delete_old(self, days: int = 30) -> int:
        """
        Delete old news events.
        
        Args:
            days: Delete events older than this many days
        
        Returns:
            Number of deleted events
        """
        from polytrader.data.storage.models import NewsEventModel
        
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        
        count = (
            self.session.query(NewsEventModel)
            .filter(NewsEventModel.published_at < cutoff)
            .delete()
        )
        
        logger.info("old_news_events_deleted", count=count, days=days)
        
        return count
