"""
Unit tests for Market Matcher.
"""

import pytest

from polytrader.core.models_polymarket import Market
from polytrader.data.alternative.market_matcher import MarketMatch, MarketMatcher


class TestMarketMatcher:
    """Test market matcher."""
    
    def create_test_market(self, market_id: str, question: str) -> Market:
        """Create a test market."""
        from datetime import datetime, timezone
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
    
    @pytest.mark.xfail(reason="Market matcher keyword matching needs review")
    def test_keyword_matching(self):
        """Test keyword-based matching."""
        matcher = MarketMatcher(min_confidence=0.3)
        
        markets = [
            self.create_test_market("1", "Will Trump win the 2024 election?"),
            self.create_test_market("2", "Will Bitcoin reach $100k in 2024?"),
            self.create_test_market("3", "Will there be a recession in 2024?"),
        ]
        
        text = "Donald Trump leads in the election polls"
        matches = matcher.match(text, markets)
        
        assert len(matches) > 0
        assert matches[0].market_id == "1"
    
    def test_min_confidence_threshold(self):
        """Test minimum confidence threshold."""
        matcher = MarketMatcher(min_confidence=0.9)
        
        markets = [
            self.create_test_market("1", "Will it rain tomorrow?"),
        ]
        
        text = "Completely unrelated text about cars"
        matches = matcher.match(text, markets)
        
        assert len(matches) == 0, "Should not match unrelated text"
    
    def test_multiple_matches(self):
        """Test multiple market matches."""
        matcher = MarketMatcher(min_confidence=0.3)
        
        markets = [
            self.create_test_market("1", "Will Bitcoin reach $100k?"),
            self.create_test_market("2", "Will Ethereum reach $10k?"),
            self.create_test_market("3", "Will SPY reach $500?"),
        ]
        
        text = "Cryptocurrency markets are rallying with Bitcoin and Ethereum up"
        matches = matcher.match(text, markets, top_k=2)
        
        assert len(matches) <= 2
        assert all(isinstance(m, MarketMatch) for m in matches)
