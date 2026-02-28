"""
News Collector for Polymarket Alternative Data.

Collects news from multiple sources (NewsAPI, RSS feeds)
and matches them to Polymarket markets.

Adapted from Investment Project's newsFetcher.js
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote

import feedparser

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.data.alternative.market_matcher import MarketMatch, MarketMatcher
from polytrader.data.alternative.sentiment_engine import SentimentEngine, SentimentResult

logger = get_logger(__name__)


@dataclass
class NewsArticle:
    """A news article with sentiment and market matches."""
    
    url: str
    title: str
    description: Optional[str]
    published_at: datetime
    source: str
    author: Optional[str]
    
    # Sentiment analysis
    sentiment: Optional[SentimentResult] = None
    
    # Market matching
    matched_markets: list[MarketMatch] = None
    
    # Metadata
    is_breaking: bool = False
    impact_score: float = 0.0
    entity_tags: list[str] = None
    keywords: list[str] = None
    raw_content: dict = None


class NewsAPIClient:
    """
    Client for NewsAPI.org
    
    Free tier: 100 requests/day
    """
    
    BASE_URL = "https://newsapi.org/v2"
    
    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize NewsAPI client.
        
        Args:
            api_key: NewsAPI.org API key
        """
        self.api_key = api_key
        self._session = None
        
        logger.info("newsapi_client_initialized", has_key=bool(api_key))
    
    async def search_news(
        self,
        query: str,
        from_date: Optional[datetime] = None,
        language: str = "en",
        page_size: int = 20,
    ) -> list[dict]:
        """
        Search for news articles.
        
        Args:
            query: Search query
            from_date: Start date for articles
            language: Language code
            page_size: Number of results
        
        Returns:
            List of article dictionaries
        """
        if not self.api_key:
            logger.warning("newsapi_no_key")
            return []
        
        try:
            import aiohttp
            
            if self._session is None:
                self._session = aiohttp.ClientSession()
            
            params = {
                'q': query,
                'language': language,
                'pageSize': page_size,
                'apiKey': self.api_key,
            }
            
            if from_date:
                params['from'] = from_date.isoformat()
            
            url = f"{self.BASE_URL}/everything"
            
            async with self._session.get(url, params=params) as response:
                if response.status == 200:
                    data = await response.json()
                    return data.get('articles', [])
                elif response.status == 429:
                    logger.warning("newsapi_rate_limit")
                    return []
                else:
                    logger.error("newsapi_error", status=response.status)
                    return []
                    
        except ImportError:
            logger.error("aiohttp_not_installed")
            return []
        except Exception as e:
            logger.error("newsapi_request_failed", error=str(e))
            return []
    
    async def close(self):
        """Close HTTP session."""
        if self._session:
            await self._session.close()
            self._session = None


class RSSFeedParser:
    """
    Parser for RSS news feeds.
    
    Sources:
    - Google News RSS
    - Yahoo Finance RSS
    - Custom RSS feeds
    """
    
    GOOGLE_NEWS_RSS = "https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
    
    def __init__(self):
        """Initialize RSS parser."""
        logger.info("rss_parser_initialized")
    
    def fetch_google_news(self, query: str) -> list[dict]:
        """
        Fetch news from Google News RSS.
        
        Args:
            query: Search query
        
        Returns:
            List of article dictionaries
        """
        try:
            url = self.GOOGLE_NEWS_RSS.format(query=quote(query))
            feed = feedparser.parse(url)
            
            articles = []
            for entry in feed.entries:
                # Parse Google News entry
                article = {
                    'title': entry.get('title', ''),
                    'url': entry.get('link', ''),
                    'published_at': self._parse_date(entry.get('published')),
                    'source': self._extract_source(entry.get('source', {})),
                    'description': entry.get('summary', ''),
                }
                articles.append(article)
            
            logger.info("google_news_fetched", query=query, count=len(articles))
            return articles
            
        except Exception as e:
            logger.error("google_news_fetch_failed", query=query, error=str(e))
            return []
    
    def fetch_custom_rss(self, url: str) -> list[dict]:
        """
        Fetch news from custom RSS feed.
        
        Args:
            url: RSS feed URL
        
        Returns:
            List of article dictionaries
        """
        try:
            feed = feedparser.parse(url)
            
            articles = []
            for entry in feed.entries:
                article = {
                    'title': entry.get('title', ''),
                    'url': entry.get('link', ''),
                    'published_at': self._parse_date(entry.get('published')),
                    'source': feed.feed.get('title', 'RSS Feed'),
                    'description': entry.get('summary', ''),
                    'author': entry.get('author'),
                }
                articles.append(article)
            
            logger.info("rss_feed_fetched", url=url, count=len(articles))
            return articles
            
        except Exception as e:
            logger.error("rss_fetch_failed", url=url, error=str(e))
            return []
    
    def _parse_date(self, date_str: Optional[str]) -> Optional[datetime]:
        """Parse date string to datetime."""
        if not date_str:
            return None
        
        try:
            from email.utils import parsedate_to_datetime
            return parsedate_to_datetime(date_str)
        except (ValueError, TypeError) as e:
            logger.debug("date_parse_failed", date_str=date_str, error=str(e))
            return None
    
    def _extract_source(self, source_dict: dict) -> str:
        """Extract source name from Google News source dict."""
        if isinstance(source_dict, dict):
            return source_dict.get('title', 'Unknown')
        return str(source_dict) if source_dict else 'Unknown'


class NewsCollector:
    """
    Collects news from multiple sources and matches to markets.
    
    Adapted from Investment Project's newsFetcher.js
    """
    
    def __init__(
        self,
        sentiment_engine: SentimentEngine,
        market_matcher: MarketMatcher,
        newsapi_key: Optional[str] = None,
    ):
        """
        Initialize news collector.
        
        Args:
            sentiment_engine: Sentiment analysis engine
            market_matcher: Market matching engine
            newsapi_key: NewsAPI.org API key (optional)
        """
        self.sentiment_engine = sentiment_engine
        self.market_matcher = market_matcher
        self.newsapi_client = NewsAPIClient(newsapi_key)
        self.rss_parser = RSSFeedParser()
        
        # Cache for deduplication
        self._seen_urls = set()
        
        logger.info("news_collector_initialized", has_newsapi=bool(newsapi_key))
    
    async def collect_news_for_market(
        self,
        market: Market,
        hours: int = 24,
    ) -> list[NewsArticle]:
        """
        Collect news for a specific market.
        
        Args:
            market: Market to collect news for
            hours: Hours to look back
        
        Returns:
            List of NewsArticle objects
        """
        # Generate search queries from market question
        queries = self._generate_queries(market)
        
        # Fetch articles from all sources
        all_articles = []
        from_date = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        for query in queries:
            # Try NewsAPI first
            newsapi_articles = await self.newsapi_client.search_news(
                query=query,
                from_date=from_date,
                page_size=10,
            )
            all_articles.extend(newsapi_articles)
            
            # Also try Google News RSS
            rss_articles = self.rss_parser.fetch_google_news(query)
            all_articles.extend(rss_articles)
        
        # Deduplicate by URL
        unique_articles = self._deduplicate_articles(all_articles)
        
        # Convert to NewsArticle objects
        news_articles = []
        for article in unique_articles:
            news_article = self._parse_article(article)
            if news_article:
                # Analyze sentiment
                news_article.sentiment = self.sentiment_engine.analyze_text(
                    f"{news_article.title} {news_article.description or ''}"
                )
                
                # Match to markets (this article should match the target market)
                news_article.matched_markets = [MarketMatch(
                    market_id=market.id,
                    market_question=market.question,
                    confidence=0.9,  # High confidence since we searched for this market
                    match_method='targeted_search',
                    matched_terms=queries,
                )]
                
                # Detect breaking news
                news_article.is_breaking = self._is_breaking_news(news_article)
                
                # Calculate impact score
                news_article.impact_score = self._calculate_impact(news_article)
                
                news_articles.append(news_article)
        
        logger.info("news_collected_for_market",
                   market_id=market.id[:16],
                   count=len(news_articles))
        
        return news_articles
    
    async def collect_general_news(
        self,
        markets: list[Market],
        hours: int = 24,
    ) -> list[NewsArticle]:
        """
        Collect general news and match to multiple markets.
        
        Args:
            markets: Markets to potentially match
            hours: Hours to look back
        
        Returns:
            List of NewsArticle objects
        """
        # Collect general news from top sources
        all_articles = []
        
        # General topics related to prediction markets
        general_queries = [
            "politics election",
            "cryptocurrency bitcoin",
            "technology AI",
            "sports betting",
            "finance market",
        ]
        
        from_date = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        for query in general_queries:
            # NewsAPI
            newsapi_articles = await self.newsapi_client.search_news(
                query=query,
                from_date=from_date,
                page_size=5,
            )
            all_articles.extend(newsapi_articles)
        
        # Deduplicate
        unique_articles = self._deduplicate_articles(all_articles)
        
        # Process articles
        news_articles = []
        for article in unique_articles:
            news_article = self._parse_article(article)
            if news_article:
                # Analyze sentiment
                text = f"{news_article.title} {news_article.description or ''}"
                news_article.sentiment = self.sentiment_engine.analyze_text(text)
                
                # Match to markets
                news_article.matched_markets = self.market_matcher.match(
                    text=text,
                    markets=markets,
                    top_k=3,
                )
                
                # Only keep if matched to at least one market
                if news_article.matched_markets:
                    news_article.is_breaking = self._is_breaking_news(news_article)
                    news_article.impact_score = self._calculate_impact(news_article)
                    news_articles.append(news_article)
        
        logger.info("general_news_collected", count=len(news_articles))
        return news_articles
    
    def _generate_queries(self, market: Market) -> list[str]:
        """Generate search queries from market question."""
        # Extract key terms from question
        question = market.question
        
        # Simple approach: use the question as-is and extract key nouns
        queries = [question]
        
        # Also try shorter version (remove question words)
        question_words = ['will', 'would', 'should', 'can', 'could', 'is', 'are', 'was', 'were']
        clean_question = question
        for word in question_words:
            clean_question = clean_question.replace(f"{word} ", "")
        
        if clean_question != question:
            queries.append(clean_question)
        
        # Limit to 2 queries
        return queries[:2]
    
    def _deduplicate_articles(self, articles: list[dict]) -> list[dict]:
        """Deduplicate articles by URL."""
        unique = []
        seen_urls = set()
        
        for article in articles:
            url = article.get('url', '')
            if url and url not in seen_urls:
                seen_urls.add(url)
                unique.append(article)
        
        return unique
    
    def _parse_article(self, article_dict: dict) -> Optional[NewsArticle]:
        """Parse article dictionary to NewsArticle object."""
        try:
            url = article_dict.get('url', '')
            if not url:
                return None
            
            title = article_dict.get('title', '')
            if not title:
                return None
            
            # Parse published date
            published_at = article_dict.get('published_at')
            if published_at and isinstance(published_at, str):
                try:
                    published_at = datetime.fromisoformat(published_at.replace('Z', '+00:00'))
                except ValueError as e:
                    logger.debug("article_date_parse_failed", date_str=published_at, error=str(e))
                    published_at = datetime.now(timezone.utc)
            elif not published_at:
                published_at = datetime.now(timezone.utc)
            
            return NewsArticle(
                url=url,
                title=title,
                description=article_dict.get('description'),
                published_at=published_at,
                source=article_dict.get('source', 'Unknown'),
                author=article_dict.get('author'),
                raw_content=article_dict,
            )
        except Exception as e:
            logger.warning("article_parse_failed", error=str(e))
            return None
    
    def _is_breaking_news(self, article: NewsArticle) -> bool:
        """Detect if article is breaking news."""
        # Check for breaking news keywords
        breaking_keywords = [
            'breaking', 'urgent', 'just in', 'developing',
            'alert', 'update', 'live', 'now',
        ]
        
        title_lower = article.title.lower()
        for keyword in breaking_keywords:
            if keyword in title_lower:
                return True
        
        # Check if very recent (< 1 hour old)
        age_hours = (datetime.now(timezone.utc) - article.published_at).total_seconds() / 3600
        if age_hours < 1:
            return True
        
        return False
    
    def _calculate_impact(self, article: NewsArticle) -> float:
        """
        Calculate article impact score (0-1).
        
        Based on:
        - Sentiment strength
        - Source reputation
        - Recency
        - Breaking news status
        """
        score = 0.0
        
        # Sentiment strength (0-0.4)
        if article.sentiment:
            score += abs(article.sentiment.score) * 0.4
        
        # Source reputation (0-0.3)
        reputable_sources = [
            'reuters', 'bloomberg', 'associated press', 'ap news',
            'wall street journal', 'wsj', 'financial times', 'cnbc',
            'bbc', 'cnn', 'new york times', 'nyt', 'washington post',
        ]
        source_lower = article.source.lower()
        if any(rep in source_lower for rep in reputable_sources):
            score += 0.3
        else:
            score += 0.1
        
        # Recency (0-0.2)
        age_hours = (datetime.now(timezone.utc) - article.published_at).total_seconds() / 3600
        if age_hours < 1:
            score += 0.2
        elif age_hours < 6:
            score += 0.15
        elif age_hours < 24:
            score += 0.1
        else:
            score += 0.05
        
        # Breaking news bonus (0-0.1)
        if article.is_breaking:
            score += 0.1
        
        return min(1.0, score)
    
    async def close(self):
        """Close HTTP clients."""
        await self.newsapi_client.close()
