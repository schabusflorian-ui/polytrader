"""
Integration tests for alternative data pipeline.
"""

import pytest

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db

from datetime import datetime, timezone

from polytrader.core.models_polymarket import Market
from polytrader.data.alternative.sentiment_engine import SentimentEngine
from polytrader.data.alternative.market_matcher import MarketMatcher
from polytrader.data.alternative.news_collector import NewsArticle


class TestAlternativeDataPipeline:
    """Test end-to-end alternative data pipeline."""
    
    def create_test_market(self, market_id: str, question: str) -> Market:
        """Create a test market."""
        from decimal import Decimal
        
        return Market(
            id=market_id,
            question=question,
            description="Test market",
            end_date=datetime.now(timezone.utc),
            liquidity=Decimal("1000"),
            volume=Decimal("5000"),
            outcomes=[],
            active=True,
            closed=False,
            archived=False,
        )
    
    def test_sentiment_to_market_matching_flow(self):
        """Test sentiment analysis + market matching flow."""
        # Create test components
        sentiment_engine = SentimentEngine()
        market_matcher = MarketMatcher(min_confidence=0.3)
        
        # Create test markets
        markets = [
            self.create_test_market("1", "Will Trump win the 2024 election?"),
            self.create_test_market("2", "Will Biden win the 2024 election?"),
        ]
        
        # Simulate news article
        text = "Trump leads in latest polls with strong support"
        
        # Analyze sentiment
        sentiment = sentiment_engine.analyze_text(text)
        assert sentiment.score != 0 or sentiment.label == 'neutral'
        
        # Match to markets
        matches = market_matcher.match(text, markets)
        assert len(matches) > 0
        assert matches[0].confidence > 0.3
    
    def test_news_article_processing(self):
        """Test news article processing."""
        article = NewsArticle(
            url="https://example.com/article",
            title="Trump Leads in Polls",
            description="Latest polling shows Trump ahead",
            published_at=datetime.now(timezone.utc),
            source="Test News",
            author="Test Author",
        )
        
        assert article.url is not None
        assert article.title is not None
        assert article.sentiment is None  # Not yet analyzed
    
    def test_cross_platform_price_comparison(self):
        """Test cross-platform price comparison."""
        from polytrader.data.alternative.cross_platform_matcher import CrossPlatformMatcher
        
        matcher = CrossPlatformMatcher(min_similarity=0.7)
        
        # Test arbitrage detection
        polymarket_price = 0.60
        kalshi_price = 0.70
        
        opportunity = matcher.detect_arbitrage(
            polymarket_price=polymarket_price,
            platform_price=kalshi_price,
            platform="kalshi",
        )
        
        # With 9% total fees (2% + 7%), 10% differential should show opportunity
        assert opportunity is not None
        assert opportunity.arbitrage_size == 0.10
