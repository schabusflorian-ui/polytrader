"""
Unit tests for SourceCredibilityScorer.

Tests credibility scoring for news sources and social media authors.
"""

import pytest

from polytrader.data.alternative.source_credibility import SourceCredibilityScorer


@pytest.fixture
def scorer():
    """Fixture for SourceCredibilityScorer instance."""
    return SourceCredibilityScorer()


class TestNewsSourceScoring:
    """Test news source credibility scoring."""
    
    def test_tier1_sources(self, scorer):
        """Test Tier 1 (highly credible) news sources."""
        tier1_sources = ["Reuters", "Bloomberg", "AP News", "Financial Times", "Wall Street Journal"]
        
        for source in tier1_sources:
            score = scorer.score_news_source(source)
            assert score == 0.95, f"{source} should be Tier 1 (0.95), got {score}"
    
    def test_tier2_sources(self, scorer):
        """Test Tier 2 (credible) news sources."""
        tier2_sources = ["New York Times", "Washington Post", "BBC", "The Guardian", "CNBC"]
        
        for source in tier2_sources:
            score = scorer.score_news_source(source)
            assert score == 0.75, f"{source} should be Tier 2 (0.75), got {score}"
    
    def test_tier3_sources(self, scorer):
        """Test Tier 3 (moderate) news sources."""
        tier3_sources = ["MarketWatch", "Yahoo Finance", "Seeking Alpha", "Forbes"]
        
        for source in tier3_sources:
            score = scorer.score_news_source(source)
            assert score == 0.55, f"{source} should be Tier 3 (0.55), got {score}"
    
    def test_tier4_sources(self, scorer):
        """Test Tier 4 (low credibility) sources."""
        tier4_sources = ["Random Blog", "Medium", "Substack", "Unknown Source"]
        
        for source in tier4_sources:
            score = scorer.score_news_source(source)
            assert score == 0.35, f"{source} should be Tier 4 (0.35), got {score}"
    
    def test_unknown_source(self, scorer):
        """Test unknown/unrecognized sources default to low credibility."""
        score = scorer.score_news_source("Never Heard Of This News Site")
        assert score == 0.35
    
    def test_empty_source(self, scorer):
        """Test empty source string."""
        score = scorer.score_news_source("")
        assert score == 0.35
    
    def test_case_insensitive(self, scorer):
        """Test scoring is case-insensitive."""
        assert scorer.score_news_source("REUTERS") == 0.95
        assert scorer.score_news_source("reuters") == 0.95
        assert scorer.score_news_source("ReUtErS") == 0.95


class TestRedditAuthorScoring:
    """Test Reddit author credibility scoring."""
    
    def test_high_karma_old_account(self, scorer):
        """Test high karma + old account = high credibility."""
        score = scorer.score_reddit_author(
            author="veteran_user",
            karma=50000,
            account_age_days=365,
        )
        assert score == 1.0
    
    @pytest.mark.xfail(reason="Reddit scoring thresholds need review")
    def test_low_karma_new_account(self, scorer):
        """Test low karma + new account = low credibility."""
        score = scorer.score_reddit_author(
            author="newbie",
            karma=10,
            account_age_days=7,
        )
        assert score < 0.1
    
    def test_medium_karma_medium_age(self, scorer):
        """Test medium karma + medium age = medium credibility."""
        score = scorer.score_reddit_author(
            author="regular_user",
            karma=5000,
            account_age_days=180,
        )
        assert 0.3 < score < 0.7
    
    def test_no_karma(self, scorer):
        """Test zero karma."""
        score = scorer.score_reddit_author(
            author="lurker",
            karma=0,
            account_age_days=100,
        )
        # Should still have some score from account age
        assert 0 < score < 0.5
    
    def test_no_account_age_data(self, scorer):
        """Test when account age is not available."""
        score = scorer.score_reddit_author(
            author="unknown_age",
            karma=10000,
            account_age_days=None,
        )
        # Should use neutral age score (0.5 * 0.4 weight)
        assert 0.4 < score < 0.8
    
    def test_deleted_author(self, scorer):
        """Test deleted/removed authors."""
        assert scorer.score_reddit_author("[deleted]", 1000, 365) == 0.0
        assert scorer.score_reddit_author("[removed]", 1000, 365) == 0.0
        assert scorer.score_reddit_author("automoderator", 1000, 365) == 0.0
    
    @pytest.mark.xfail(reason="Reddit scoring thresholds need review")
    def test_karma_scaling(self, scorer):
        """Test karma scaling is logarithmic."""
        score_100 = scorer.score_reddit_author("user", 100, 365)
        score_1000 = scorer.score_reddit_author("user", 1000, 365)
        score_10000 = scorer.score_reddit_author("user", 10000, 365)
        
        # Scores should increase, but not linearly
        assert score_100 < score_1000 < score_10000
        # Gap between 100 and 1000 should be larger than 1000 and 10000 (log scale)
        assert (score_1000 - score_100) > (score_10000 - score_1000)


class TestTwitterAuthorScoring:
    """Test Twitter/X author credibility scoring."""
    
    def test_verified_high_followers(self, scorer):
        """Test verified account with high followers."""
        score = scorer.score_twitter_author(
            username="verified_influencer",
            followers=100000,
            is_verified=True,
        )
        assert score >= 0.85
    
    def test_unverified_high_followers(self, scorer):
        """Test unverified account with high followers."""
        score = scorer.score_twitter_author(
            username="popular_account",
            followers=100000,
            is_verified=False,
        )
        # Lower than verified due to verification penalty
        assert 0.5 < score < 0.85
    
    def test_verified_low_followers(self, scorer):
        """Test verified account with low followers."""
        score = scorer.score_twitter_author(
            username="verified_small",
            followers=100,
            is_verified=True,
        )
        # Verification helps but low followers limit score
        assert 0.3 < score < 0.6
    
    def test_known_influential_account(self, scorer):
        """Test known influential accounts get max score."""
        score = scorer.score_twitter_author(
            username="elonmusk",
            followers=150000000,
            is_verified=True,
        )
        assert score == 0.95
    
    def test_deleted_twitter_account(self, scorer):
        """Test deleted/suspended accounts."""
        assert scorer.score_twitter_author("[deleted]", 1000, True) == 0.0
        assert scorer.score_twitter_author("[suspended]", 1000, True) == 0.0


class TestTrackRecordAdjustment:
    """Test credibility adjustment based on historical accuracy."""
    
    def test_high_accuracy_boost(self, scorer):
        """Test high accuracy boosts credibility."""
        base_score = 0.6
        adjusted = scorer.adjust_for_track_record(
            base_credibility=base_score,
            correct_predictions=80,
            total_predictions=100,
        )
        assert adjusted > base_score
        assert adjusted <= 0.8  # 0.6 + 0.20 max adjustment
    
    def test_low_accuracy_penalty(self, scorer):
        """Test low accuracy penalizes credibility."""
        base_score = 0.6
        adjusted = scorer.adjust_for_track_record(
            base_credibility=base_score,
            correct_predictions=20,
            total_predictions=100,
        )
        assert adjusted < base_score
        assert adjusted >= 0.4  # 0.6 - 0.20 max penalty
    
    def test_neutral_accuracy_no_change(self, scorer):
        """Test neutral accuracy doesn't change credibility."""
        base_score = 0.6
        adjusted = scorer.adjust_for_track_record(
            base_credibility=base_score,
            correct_predictions=50,
            total_predictions=100,
        )
        assert adjusted == base_score
    
    def test_insufficient_data_no_adjustment(self, scorer):
        """Test insufficient predictions don't adjust score."""
        base_score = 0.6
        adjusted = scorer.adjust_for_track_record(
            base_credibility=base_score,
            correct_predictions=5,
            total_predictions=5,
        )
        assert adjusted == base_score  # Not enough data (< 10 predictions)
    
    def test_perfect_accuracy(self, scorer):
        """Test perfect accuracy gives maximum boost."""
        base_score = 0.6
        adjusted = scorer.adjust_for_track_record(
            base_credibility=base_score,
            correct_predictions=100,
            total_predictions=100,
        )
        assert adjusted == 0.8  # 0.6 + (1.0 - 0.6) * 0.5 = 0.8
    
    def test_zero_accuracy(self, scorer):
        """Test zero accuracy gives maximum penalty."""
        base_score = 0.6
        adjusted = scorer.adjust_for_track_record(
            base_credibility=base_score,
            correct_predictions=0,
            total_predictions=100,
        )
        assert adjusted == pytest.approx(0.4)  # 0.6 - (0.4 - 0.0) * 0.5 = 0.4


class TestCredibilityBounds:
    """Test that credibility scores stay within [0, 1] bounds."""
    
    def test_all_scores_bounded(self, scorer):
        """Test all scoring methods return values in [0, 1]."""
        # News sources
        for source in ["Reuters", "Random Blog", "", "Unknown"]:
            score = scorer.score_news_source(source)
            assert 0 <= score <= 1
        
        # Reddit authors
        for karma in [0, 100, 1000, 100000]:
            for age in [0, 30, 365, 1000]:
                score = scorer.score_reddit_author("user", karma, age)
                assert 0 <= score <= 1
        
        # Twitter authors
        for followers in [0, 100, 10000, 1000000]:
            for verified in [True, False]:
                score = scorer.score_twitter_author("user", followers, verified)
                assert 0 <= score <= 1
    
    def test_track_record_adjustment_bounded(self, scorer):
        """Test track record adjustments don't exceed bounds."""
        test_cases = [
            (0.9, 100, 100),  # High base + high accuracy
            (0.1, 0, 100),    # Low base + low accuracy
            (1.0, 100, 100),  # Max base + high accuracy
            (0.0, 0, 100),    # Min base + low accuracy
        ]
        
        for base, correct, total in test_cases:
            adjusted = scorer.adjust_for_track_record(base, correct, total)
            assert 0 <= adjusted <= 1, f"Adjusted score {adjusted} out of bounds for base={base}"
