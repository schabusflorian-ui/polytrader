"""
Reddit Collector for Polymarket Alternative Data.

Collects posts from Reddit and analyzes sentiment.

Adapted from Investment Project's redditFetcher.js
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.data.alternative.market_matcher import MarketMatch, MarketMatcher
from polytrader.data.alternative.sentiment_engine import SentimentEngine, SentimentResult

logger = get_logger(__name__)


@dataclass
class RedditPost:
    """A Reddit post with sentiment and market matches."""
    
    post_id: str
    subreddit: str
    title: str
    selftext: Optional[str]
    url: str
    permalink: str
    
    # Author & engagement
    author: str
    author_karma: int
    score: int
    upvote_ratio: float
    num_comments: int
    
    # Timing
    posted_at: datetime
    
    # Sentiment analysis
    sentiment: Optional[SentimentResult] = None
    
    # Market matching
    matched_markets: list[MarketMatch] = None
    
    # WSB-style features (adapted for Polymarket)
    has_rockets: int = 0  # 🚀 count
    mentions_buy: bool = False
    mentions_sell: bool = False
    is_dd: bool = False  # Due diligence
    is_yolo: bool = False  # YOLO trade
    
    # Metadata
    is_influential: bool = False
    engagement_score: float = 0.0


class RedditCollector:
    """
    Collects posts from Reddit and analyzes sentiment.
    
    Adapted from Investment Project's redditFetcher.js
    """
    
    def __init__(
        self,
        client_id: Optional[str],
        client_secret: Optional[str],
        user_agent: str = "polytrader:v1.0",
        sentiment_engine: Optional[SentimentEngine] = None,
        market_matcher: Optional[MarketMatcher] = None,
    ):
        """
        Initialize Reddit collector.
        
        Args:
            client_id: Reddit API client ID
            client_secret: Reddit API client secret
            user_agent: User agent string
            sentiment_engine: Sentiment analysis engine
            market_matcher: Market matching engine
        """
        self.client_id = client_id
        self.client_secret = client_secret
        self.user_agent = user_agent
        self.sentiment_engine = sentiment_engine
        self.market_matcher = market_matcher
        
        # Lazy load PRAW
        self._reddit = None
        
        logger.info("reddit_collector_initialized", has_credentials=bool(client_id))
    
    def _load_reddit(self):
        """Lazy load Reddit API client."""
        if self._reddit is not None:
            return
        
        if not self.client_id or not self.client_secret:
            logger.warning("reddit_no_credentials")
            return
        
        try:
            import praw
            
            self._reddit = praw.Reddit(
                client_id=self.client_id,
                client_secret=self.client_secret,
                user_agent=self.user_agent,
            )
            
            logger.info("reddit_client_loaded")
        except ImportError:
            logger.error("praw_not_installed", 
                        message="Install with: pip install praw")
            self._reddit = None
    
    def collect_posts(
        self,
        subreddit: str,
        keywords: Optional[list[str]] = None,
        limit: int = 100,
        time_filter: str = "day",  # hour, day, week, month, year, all
    ) -> list[RedditPost]:
        """
        Collect posts from a subreddit.
        
        Args:
            subreddit: Subreddit name (e.g., "polymarket")
            keywords: Optional keywords to filter by
            limit: Maximum number of posts
            time_filter: Time filter (hour, day, week, etc.)
        
        Returns:
            List of RedditPost objects
        """
        self._load_reddit()
        if self._reddit is None:
            return []
        
        try:
            subreddit_obj = self._reddit.subreddit(subreddit)
            
            # Get hot and new posts
            posts = []
            
            # Get hot posts
            for submission in subreddit_obj.hot(limit=limit // 2):
                post = self._parse_submission(submission, subreddit)
                if post:
                    # Filter by keywords if provided
                    if keywords:
                        text = f"{post.title} {post.selftext or ''}".lower()
                        if any(keyword.lower() in text for keyword in keywords):
                            posts.append(post)
                    else:
                        posts.append(post)
            
            # Get new posts
            for submission in subreddit_obj.new(limit=limit // 2):
                post = self._parse_submission(submission, subreddit)
                if post and post.post_id not in {p.post_id for p in posts}:
                    if keywords:
                        text = f"{post.title} {post.selftext or ''}".lower()
                        if any(keyword.lower() in text for keyword in keywords):
                            posts.append(post)
                    else:
                        posts.append(post)
            
            # Process posts
            for post in posts:
                # Analyze sentiment
                if self.sentiment_engine:
                    text = f"{post.title} {post.selftext or ''}"
                    post.sentiment = self.sentiment_engine.analyze_text(text)
                
                # Extract features
                self._extract_features(post)
                
                # Calculate engagement score
                post.engagement_score = self._calculate_engagement(post)
                
                # Determine if influential
                post.is_influential = self._is_influential(post)
            
            logger.info("reddit_posts_collected",
                       subreddit=subreddit,
                       count=len(posts))
            
            return posts
            
        except Exception as e:
            logger.error("reddit_collection_failed",
                        subreddit=subreddit,
                        error=str(e))
            return []
    
    def search_posts(
        self,
        query: str,
        subreddits: Optional[list[str]] = None,
        limit: int = 50,
        time_filter: str = "week",
    ) -> list[RedditPost]:
        """
        Search for posts across subreddits.
        
        Args:
            query: Search query
            subreddits: List of subreddit names (or None for all)
            limit: Maximum number of posts
            time_filter: Time filter
        
        Returns:
            List of RedditPost objects
        """
        self._load_reddit()
        if self._reddit is None:
            return []
        
        try:
            # Search across specified subreddits or all
            if subreddits:
                subreddit_str = '+'.join(subreddits)
            else:
                subreddit_str = 'all'
            
            subreddit_obj = self._reddit.subreddit(subreddit_str)
            
            posts = []
            for submission in subreddit_obj.search(query, limit=limit, time_filter=time_filter):
                post = self._parse_submission(submission, submission.subreddit.display_name)
                if post:
                    # Analyze sentiment
                    if self.sentiment_engine:
                        text = f"{post.title} {post.selftext or ''}"
                        post.sentiment = self.sentiment_engine.analyze_text(text)
                    
                    # Extract features
                    self._extract_features(post)
                    
                    # Calculate engagement
                    post.engagement_score = self._calculate_engagement(post)
                    post.is_influential = self._is_influential(post)
                    
                    posts.append(post)
            
            logger.info("reddit_search_completed",
                       query=query,
                       count=len(posts))
            
            return posts
            
        except Exception as e:
            logger.error("reddit_search_failed",
                        query=query,
                        error=str(e))
            return []
    
    def match_posts_to_markets(
        self,
        posts: list[RedditPost],
        markets: list[Market],
    ) -> list[RedditPost]:
        """
        Match Reddit posts to Polymarket markets.
        
        Args:
            posts: List of RedditPost objects
            markets: List of Market objects
        
        Returns:
            List of posts with matched markets
        """
        if not self.market_matcher:
            logger.warning("no_market_matcher")
            return posts
        
        for post in posts:
            text = f"{post.title} {post.selftext or ''}"
            post.matched_markets = self.market_matcher.match(
                text=text,
                markets=markets,
                top_k=3,
            )
        
        return posts
    
    def _parse_submission(self, submission, subreddit: str) -> Optional[RedditPost]:
        """Parse PRAW submission to RedditPost."""
        try:
            # Get author info
            author = str(submission.author) if submission.author else '[deleted]'
            author_karma = 0
            
            if submission.author:
                try:
                    author_karma = submission.author.link_karma + submission.author.comment_karma
                except AttributeError as e:
                    logger.debug(
                        "reddit_author_karma_fetch_failed",
                        author=str(submission.author),
                        error=str(e)
                    )
                    author_karma = 0
            
            # Parse timestamp
            posted_at = datetime.fromtimestamp(submission.created_utc)
            
            return RedditPost(
                post_id=submission.id,
                subreddit=subreddit,
                title=submission.title,
                selftext=submission.selftext if submission.selftext else None,
                url=submission.url,
                permalink=f"https://reddit.com{submission.permalink}",
                author=author,
                author_karma=author_karma,
                score=submission.score,
                upvote_ratio=submission.upvote_ratio,
                num_comments=submission.num_comments,
                posted_at=posted_at,
            )
        except Exception as e:
            logger.warning("submission_parse_failed", error=str(e))
            return None
    
    def _extract_features(self, post: RedditPost):
        """
        Extract WSB-style features adapted for Polymarket.
        
        Features:
        - Rocket emojis 🚀
        - Buy/sell mentions
        - DD (Due Diligence) posts
        - YOLO trades
        """
        text = f"{post.title} {post.selftext or ''}".lower()
        
        # Count rockets
        post.has_rockets = len(re.findall(r'🚀', text))
        
        # Buy/sell mentions
        buy_patterns = ['buy', 'buying', 'bought', 'long', 'calls', 'bullish']
        sell_patterns = ['sell', 'selling', 'sold', 'short', 'puts', 'bearish']
        
        post.mentions_buy = any(pattern in text for pattern in buy_patterns)
        post.mentions_sell = any(pattern in text for pattern in sell_patterns)
        
        # DD (Due Diligence)
        dd_patterns = ['dd', 'due diligence', 'analysis', 'research']
        post.is_dd = any(pattern in text for pattern in dd_patterns)
        
        # YOLO
        yolo_patterns = ['yolo', 'all in', 'bet big', 'max bet']
        post.is_yolo = any(pattern in text for pattern in yolo_patterns)
    
    def _calculate_engagement(self, post: RedditPost) -> float:
        """
        Calculate engagement score (0-1).
        
        Based on:
        - Upvotes (score)
        - Comments
        - Upvote ratio
        """
        # Normalize score (assume max ~10000)
        score_norm = min(1.0, post.score / 10000)
        
        # Normalize comments (assume max ~1000)
        comments_norm = min(1.0, post.num_comments / 1000)
        
        # Upvote ratio is already 0-1
        
        # Weighted average
        engagement = (
            score_norm * 0.5 +
            comments_norm * 0.3 +
            post.upvote_ratio * 0.2
        )
        
        return engagement
    
    def _is_influential(self, post: RedditPost) -> bool:
        """
        Determine if post is influential.
        
        Criteria:
        - High engagement
        - High author karma
        - Many upvotes
        """
        # High engagement
        if post.engagement_score > 0.7:
            return True
        
        # High karma author
        if post.author_karma > 100000:
            return True
        
        # Many upvotes
        if post.score > 1000:
            return True
        
        return False
