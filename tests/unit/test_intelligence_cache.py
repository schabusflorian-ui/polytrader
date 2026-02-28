"""
Unit tests for intelligence cache.
"""

import pytest
import time
from datetime import datetime, timezone
from polytrader.data.intelligence.cache import IntelligenceCache
from polytrader.data.intelligence.models import (
    MarketIntelligence,
    MarketQualityScore,
    TradingOpportunity,
    OpportunityType,
    PriceTrend,
)


class TestIntelligenceCache:
    """Tests for IntelligenceCache."""

    @pytest.fixture
    def cache(self):
        """Create cache instance."""
        return IntelligenceCache(ttl_seconds=2, max_markets=10)

    @pytest.fixture
    def sample_intelligence(self):
        """Create sample intelligence."""
        return MarketIntelligence(
            market_id="test_market",
            quality_score=0.8,
            liquidity_score=0.75,
            efficiency_score=0.85,
            volatility=0.05,
            spread=0.02,
            volume_24h=50000.0,
            liquidity=100000.0,
            price_trend=PriceTrend.BULLISH,
            last_updated=datetime.now(timezone.utc),
        )

    @pytest.fixture
    def sample_quality_score(self):
        """Create sample quality score."""
        return MarketQualityScore(
            market_id="test_market",
            quality_score=0.8,
            liquidity_score=0.75,
            efficiency_score=0.85,
            volatility_score=0.70,
            spread_score=0.90,
            volume_score=0.80,
            timestamp=datetime.now(timezone.utc),
        )

    def test_cache_initialization(self, cache):
        """Test cache initialization."""
        assert cache.ttl_seconds == 2
        assert cache.max_markets == 10
        stats = cache.get_stats()
        assert stats["intelligence_entries"] == 0
        assert stats["quality_score_entries"] == 0

    def test_set_and_get_intelligence(self, cache, sample_intelligence):
        """Test setting and getting intelligence."""
        cache.set_intelligence("test_market", sample_intelligence)
        
        retrieved = cache.get_intelligence("test_market")
        assert retrieved is not None
        assert retrieved.market_id == "test_market"
        assert retrieved.quality_score == 0.8

    def test_get_nonexistent_intelligence(self, cache):
        """Test getting non-existent intelligence."""
        retrieved = cache.get_intelligence("nonexistent")
        assert retrieved is None

    def test_intelligence_expiration(self, cache, sample_intelligence):
        """Test intelligence expiration."""
        cache.set_intelligence("test_market", sample_intelligence)
        
        # Should exist initially
        assert cache.get_intelligence("test_market") is not None
        
        # Wait for expiration
        time.sleep(2.5)
        
        # Should be expired
        assert cache.get_intelligence("test_market") is None

    def test_set_and_get_quality_score(self, cache, sample_quality_score):
        """Test setting and getting quality score."""
        cache.set_quality_score("test_market", sample_quality_score)
        
        retrieved = cache.get_quality_score("test_market")
        assert retrieved is not None
        assert retrieved.quality_score == 0.8

    def test_set_and_get_opportunities(self, cache):
        """Test setting and getting opportunities."""
        opportunities = [
            TradingOpportunity(
                opportunity_id="opp_1",
                type=OpportunityType.MISPRICING,
                market_id="test_market",
                outcome_id="outcome_1",
                confidence=0.85,
                expected_edge=0.05,
                recommended_side="buy",
                current_price=0.45,
            )
        ]
        
        cache.set_opportunities("test_market", opportunities)
        
        retrieved = cache.get_opportunities("test_market")
        assert retrieved is not None
        assert len(retrieved) == 1
        assert retrieved[0].opportunity_id == "opp_1"

    def test_market_ranking(self, cache):
        """Test market ranking cache."""
        ranking = ["market_1", "market_2", "market_3"]
        cache.set_market_ranking("quality", ranking)
        
        retrieved = cache.get_market_ranking("quality")
        assert retrieved == ranking

    def test_invalidate_market(self, cache, sample_intelligence, sample_quality_score):
        """Test invalidating a market."""
        # Set data
        cache.set_intelligence("test_market", sample_intelligence)
        cache.set_quality_score("test_market", sample_quality_score)
        
        # Verify it's there
        assert cache.get_intelligence("test_market") is not None
        assert cache.get_quality_score("test_market") is not None
        
        # Invalidate
        cache.invalidate_market("test_market")
        
        # Should be gone
        assert cache.get_intelligence("test_market") is None
        assert cache.get_quality_score("test_market") is None

    def test_clear_cache(self, cache, sample_intelligence):
        """Test clearing entire cache."""
        cache.set_intelligence("market_1", sample_intelligence)
        cache.set_intelligence("market_2", sample_intelligence)
        
        stats = cache.get_stats()
        assert stats["intelligence_entries"] == 2
        
        cache.clear()
        
        stats = cache.get_stats()
        assert stats["intelligence_entries"] == 0

    def test_cache_eviction(self, sample_intelligence):
        """Test cache eviction when max capacity reached."""
        cache = IntelligenceCache(ttl_seconds=60, max_markets=3)
        
        # Fill cache to capacity
        for i in range(3):
            intel = MarketIntelligence(
                market_id=f"market_{i}",
                quality_score=0.8,
                liquidity_score=0.75,
                efficiency_score=0.85,
                volatility=0.05,
                spread=0.02,
                volume_24h=50000.0,
                liquidity=100000.0,
                price_trend=PriceTrend.BULLISH,
                last_updated=datetime.now(timezone.utc),
            )
            cache.set_intelligence(f"market_{i}", intel)
            time.sleep(0.01)  # Ensure different timestamps
        
        stats = cache.get_stats()
        assert stats["intelligence_entries"] == 3
        
        # Add one more - should evict oldest
        cache.set_intelligence("market_3", sample_intelligence)
        
        stats = cache.get_stats()
        assert stats["intelligence_entries"] == 3
        
        # Oldest (market_0) should be evicted
        assert cache.get_intelligence("market_0") is None
        assert cache.get_intelligence("market_3") is not None

    def test_concurrent_access(self, cache, sample_intelligence):
        """Test thread-safe concurrent access."""
        import threading
        
        def set_data(market_id):
            cache.set_intelligence(market_id, sample_intelligence)
        
        def get_data(market_id):
            return cache.get_intelligence(market_id)
        
        # Create multiple threads
        threads = []
        for i in range(5):
            t = threading.Thread(target=set_data, args=(f"market_{i}",))
            threads.append(t)
            t.start()
        
        # Wait for completion
        for t in threads:
            t.join()
        
        # Verify all data was set
        for i in range(5):
            assert cache.get_intelligence(f"market_{i}") is not None

    def test_stats_accuracy(self, cache, sample_intelligence, sample_quality_score):
        """Test cache statistics accuracy."""
        # Empty cache
        stats = cache.get_stats()
        assert stats["intelligence_entries"] == 0
        assert stats["quality_score_entries"] == 0
        
        # Add intelligence
        cache.set_intelligence("market_1", sample_intelligence)
        stats = cache.get_stats()
        assert stats["intelligence_entries"] == 1
        
        # Add quality score
        cache.set_quality_score("market_1", sample_quality_score)
        stats = cache.get_stats()
        assert stats["quality_score_entries"] == 1
        
        # Add opportunities
        cache.set_opportunities("market_1", [])
        stats = cache.get_stats()
        assert stats["opportunity_entries"] == 1
        
        # Add ranking
        cache.set_market_ranking("quality", ["market_1"])
        stats = cache.get_stats()
        assert stats["ranking_entries"] == 1
