"""
Source Credibility Scorer for Alternative Data.

Assigns credibility scores to news sources and social media authors
to weight signals appropriately.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class SourceCredibilityScorer:
    """
    Assign credibility scores to news and social sources.
    
    Tier 1 (0.90-0.95): Highly credible (Reuters, Bloomberg, AP)
    Tier 2 (0.70-0.80): Credible (NYTimes, WSJ, BBC)
    Tier 3 (0.50-0.60): Moderate (MarketWatch, Yahoo Finance)
    Tier 4 (0.30-0.40): Low credibility (blogs, unknown)
    """
    
    # Tier 1: Highly credible news sources (0.90-0.95)
    TIER_1_NEWS = {
        'reuters', 'associated press', 'ap news', 'bloomberg', 
        'financial times', 'ft.com', 'wall street journal', 'wsj',
        'the economist', 'economist.com',
    }
    
    # Tier 2: Credible news sources (0.70-0.80)
    TIER_2_NEWS = {
        'new york times', 'nytimes', 'washington post', 'washingtonpost',
        'bbc', 'bbc news', 'the guardian', 'guardian', 'cnbc',
        'cnn', 'politico', 'the hill', 'axios',
    }
    
    # Tier 3: Moderate credibility (0.50-0.60)
    TIER_3_NEWS = {
        'marketwatch', 'yahoo finance', 'yahoo', 'seeking alpha',
        'benzinga', 'investing.com', 'forbes', 'fortune',
        'business insider', 'huffpost', 'huffington post',
    }
    
    # Tier 4: Low credibility (0.30-0.40)
    TIER_4_NEWS = {
        'blog', 'medium', 'substack', 'unknown', 'user-generated',
    }
    
    # Verified/influential social media accounts
    VERIFIED_ACCOUNTS = {
        # Add known influential accounts here
        'elonmusk', 'vitalikbuterin', 'naval', 'balajis',
    }
    
    def __init__(self):
        """Initialize credibility scorer."""
        logger.info("source_credibility_scorer_initialized")
    
    def score_news_source(self, source: str) -> float:
        """
        Score news source credibility.
        
        Args:
            source: News source name (e.g., "Reuters", "Unknown Blog")
        
        Returns:
            Credibility score from 0.30 (low) to 0.95 (high)
        """
        if not source:
            return 0.35  # Unknown source
        
        source_lower = source.lower().strip()
        
        # Check Tier 1
        for tier1_source in self.TIER_1_NEWS:
            if tier1_source in source_lower:
                logger.debug("news_source_scored", source=source, tier=1, score=0.95)
                return 0.95
        
        # Check Tier 2
        for tier2_source in self.TIER_2_NEWS:
            if tier2_source in source_lower:
                logger.debug("news_source_scored", source=source, tier=2, score=0.75)
                return 0.75
        
        # Check Tier 3
        for tier3_source in self.TIER_3_NEWS:
            if tier3_source in source_lower:
                logger.debug("news_source_scored", source=source, tier=3, score=0.55)
                return 0.55
        
        # Check Tier 4
        for tier4_source in self.TIER_4_NEWS:
            if tier4_source in source_lower:
                logger.debug("news_source_scored", source=source, tier=4, score=0.35)
                return 0.35
        
        # Unknown source - default to low credibility
        logger.debug("news_source_scored", source=source, tier="unknown", score=0.35)
        return 0.35
    
    def score_reddit_author(
        self,
        author: str,
        karma: int,
        account_age_days: Optional[int] = None,
    ) -> float:
        """
        Score Reddit author credibility.
        
        Factors:
        - Karma (60%): High karma = more credible
        - Account age (40%): Older accounts = more credible
        
        Args:
            author: Reddit username
            karma: Total karma (post + comment)
            account_age_days: Account age in days (optional)
        
        Returns:
            Credibility score from 0.0 to 1.0
        """
        if not author or author.lower() in ['[deleted]', '[removed]', 'automoderator']:
            return 0.0
        
        # Karma score (0-1)
        # 50k karma = 1.0, scales logarithmically
        if karma <= 0:
            karma_score = 0.0
        elif karma >= 50000:
            karma_score = 1.0
        else:
            # Log scale: 100 karma = 0.13, 1k = 0.26, 10k = 0.39, 50k = 1.0
            import math
            karma_score = min(1.0, math.log10(karma) / math.log10(50000))
        
        # Account age score (0-1)
        if account_age_days is None:
            # No age data, use neutral score
            age_score = 0.5
        elif account_age_days <= 0:
            age_score = 0.0
        elif account_age_days >= 365:
            age_score = 1.0
        else:
            # Linear scale: 1 year = 1.0
            age_score = account_age_days / 365.0
        
        # Weighted combination
        credibility = (karma_score * 0.60) + (age_score * 0.40)
        
        logger.debug(
            "reddit_author_scored",
            author=author,
            karma=karma,
            account_age_days=account_age_days,
            credibility=credibility,
        )
        
        return credibility
    
    def score_twitter_author(
        self,
        username: str,
        followers: int,
        is_verified: bool = False,
    ) -> float:
        """
        Score Twitter/X author credibility.
        
        Factors:
        - Verified status (30%): Blue check = more credible
        - Followers (70%): More followers = more credible
        
        Args:
            username: Twitter username
            followers: Follower count
            is_verified: Whether account is verified
        
        Returns:
            Credibility score from 0.0 to 1.0
        """
        if not username or username.lower() in ['[deleted]', '[suspended]']:
            return 0.0
        
        # Check if known influential account
        if username.lower() in self.VERIFIED_ACCOUNTS:
            return 0.95
        
        # Verified status score
        verified_score = 1.0 if is_verified else 0.3
        
        # Followers score (log scale)
        # 100k followers = 1.0
        if followers <= 0:
            followers_score = 0.0
        elif followers >= 100000:
            followers_score = 1.0
        else:
            import math
            # Log scale: 100 = 0.20, 1k = 0.40, 10k = 0.60, 100k = 1.0
            followers_score = min(1.0, math.log10(followers) / 5.0)
        
        # Weighted combination
        credibility = (verified_score * 0.30) + (followers_score * 0.70)
        
        logger.debug(
            "twitter_author_scored",
            username=username,
            followers=followers,
            is_verified=is_verified,
            credibility=credibility,
        )
        
        return credibility
    
    def adjust_for_track_record(
        self,
        base_credibility: float,
        correct_predictions: int,
        total_predictions: int,
    ) -> float:
        """
        Adjust credibility based on historical track record.
        
        If we have data on how accurate this source has been,
        adjust their credibility score accordingly.
        
        Args:
            base_credibility: Base credibility score (0-1)
            correct_predictions: Number of correct predictions
            total_predictions: Total predictions made
        
        Returns:
            Adjusted credibility score
        """
        if total_predictions < 10:
            # Not enough data, use base score
            return base_credibility
        
        # Calculate accuracy
        accuracy = correct_predictions / total_predictions
        
        # Adjust credibility
        # High accuracy → increase credibility
        # Low accuracy → decrease credibility
        if accuracy > 0.60:
            # Good track record
            adjustment = (accuracy - 0.60) * 0.5  # Max +0.20
            adjusted = min(1.0, base_credibility + adjustment)
        elif accuracy < 0.40:
            # Poor track record
            adjustment = (0.40 - accuracy) * 0.5  # Max -0.20
            adjusted = max(0.0, base_credibility - adjustment)
        else:
            # Neutral track record
            adjusted = base_credibility
        
        logger.debug(
            "credibility_adjusted_for_track_record",
            base=base_credibility,
            accuracy=accuracy,
            adjusted=adjusted,
        )
        
        return adjusted
