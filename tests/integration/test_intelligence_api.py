"""
Integration tests for intelligence API.
"""

import pytest
from unittest.mock import Mock, MagicMock, patch
from polytrader.data.intelligence.api import IntelligenceAPI
from polytrader.data.intelligence.cache import IntelligenceCache
from polytrader.data.intelligence.models import (
    MarketIntelligence,
    MarketQualityScore,
    TradingOpportunity,
    OpportunityType,
    PriceTrend,
    MarketQuery,
)
from datetime import datetime, timezone

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



class TestIntelligenceAPI:
    """Tests for IntelligenceAPI."""

    @pytest.fixture
    def mock_database(self):
        """Create mock database."""
        db = Mock()
        session = MagicMock()
        db.session.return_value.__enter__.return_value = session
        db.session.return_value.__exit__.return_value = None
        return db, session

    @pytest.fixture
    def cache(self):
        """Create cache instance."""
        return IntelligenceCache(ttl_seconds=60, max_markets=100)

    @pytest.fixture
    def api(self, mock_database, cache):
        """Create API instance."""
        db, _ = mock_database
        return IntelligenceAPI(database=db, cache=cache)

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

    def test_api_initialization(self, api):
        """Test API initialization."""
        assert api.database is not None
        assert api.cache is not None

    def test_get_market_intelligence_from_cache(self, api, cache, sample_intelligence):
        """Test getting intelligence from cache."""
        # Pre-populate cache
        cache.set_intelligence("test_market", sample_intelligence)
        
        # Get from API
        intel = api.get_market_intelligence("test_market")
        
        assert intel is not None
        assert intel.market_id == "test_market"
        assert intel.quality_score == 0.8

    def test_get_market_intelligence_not_cached(self, api):
        """Test getting intelligence when not cached."""
        intel = api.get_market_intelligence("nonexistent")
        assert intel is None

    def test_get_market_quality_score(self, api, cache):
        """Test getting quality score."""
        score = MarketQualityScore(
            market_id="test_market",
            quality_score=0.8,
            liquidity_score=0.75,
            efficiency_score=0.85,
            volatility_score=0.70,
            spread_score=0.90,
            volume_score=0.80,
            timestamp=datetime.now(timezone.utc),
        )
        
        cache.set_quality_score("test_market", score)
        
        retrieved = api.get_market_quality_score("test_market")
        assert retrieved is not None
        assert retrieved.quality_score == 0.8

    def test_get_market_opportunities(self, api, cache):
        """Test getting opportunities."""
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
        
        retrieved = api.get_market_opportunities("test_market")
        assert len(retrieved) == 1
        assert retrieved[0].opportunity_id == "opp_1"

    def test_get_market_opportunities_empty(self, api):
        """Test getting opportunities when none exist."""
        opportunities = api.get_market_opportunities("nonexistent")
        assert opportunities == []

    def test_get_all_opportunities(self, api, cache):
        """Test getting all opportunities."""
        # Create opportunities for multiple markets
        for i in range(3):
            opportunities = [
                TradingOpportunity(
                    opportunity_id=f"opp_{i}",
                    type=OpportunityType.MISPRICING,
                    market_id=f"market_{i}",
                    outcome_id="outcome_1",
                    confidence=0.7 + (i * 0.1),
                    expected_edge=0.05,
                    recommended_side="buy",
                    current_price=0.45,
                )
            ]
            cache.set_opportunities(f"market_{i}", opportunities)
        
        # Mock database to return markets
        db, session = api.database, None
        with patch.object(api, 'database') as mock_db:
            mock_session = MagicMock()
            mock_db.session.return_value.__enter__.return_value = mock_session
            
            # Mock market repository
            mock_market = Mock()
            mock_market.id = "market_0"
            mock_markets = [Mock(id=f"market_{i}") for i in range(3)]
            
            mock_repo = Mock()
            mock_repo.list_open.return_value = mock_markets
            
            with patch('polytrader.data.intelligence.api.MarketRepository', return_value=mock_repo):
                opportunities = api.get_all_opportunities(min_confidence=0.75)
        
        # Should return opportunities with confidence >= 0.75
        assert len(opportunities) == 2  # market_1 (0.8) and market_2 (0.9)
        assert opportunities[0].confidence >= opportunities[1].confidence  # Sorted

    def test_get_top_markets_from_cache(self, api, cache):
        """Test getting top markets from cache."""
        ranking = ["market_1", "market_2", "market_3"]
        cache.set_market_ranking("quality", ranking)
        
        top_markets = api.get_top_markets("quality", limit=2)
        assert top_markets == ["market_1", "market_2"]

    def test_search_markets_with_filters(self, api, cache, sample_intelligence):
        """Test searching markets with filters."""
        # Set up cache with intelligence
        cache.set_intelligence("market_1", sample_intelligence)
        
        quality_score = MarketQualityScore(
            market_id="market_1",
            quality_score=0.8,
            liquidity_score=0.75,
            efficiency_score=0.85,
            volatility_score=0.70,
            spread_score=0.90,
            volume_score=0.80,
            timestamp=datetime.now(timezone.utc),
        )
        cache.set_quality_score("market_1", quality_score)
        
        # Mock database
        with patch.object(api, 'database') as mock_db:
            mock_session = MagicMock()
            mock_db.session.return_value.__enter__.return_value = mock_session
            
            # Mock market
            mock_market = Mock()
            mock_market.id = "market_1"
            mock_market.category = "Politics"
            mock_market.liquidity = 100000.0
            mock_market.volume_24h = 50000.0
            
            mock_repo = Mock()
            mock_repo.list_open.return_value = [mock_market]
            
            with patch('polytrader.data.intelligence.api.MarketRepository', return_value=mock_repo):
                query = MarketQuery(
                    categories=["Politics"],
                    min_quality_score=0.7,
                    min_liquidity=50000.0,
                )
                
                results = api.search_markets(query)
        
        assert len(results) == 1
        assert results[0] == "market_1"


class TestIntelligenceAPIIntegration:
    """Integration tests with real cache and mock database."""

    @pytest.fixture
    def setup_api_with_data(self):
        """Setup API with sample data in cache."""
        cache = IntelligenceCache(ttl_seconds=60, max_markets=100)
        mock_db = Mock()
        api = IntelligenceAPI(database=mock_db, cache=cache)
        
        # Add sample data
        for i in range(5):
            intel = MarketIntelligence(
                market_id=f"market_{i}",
                quality_score=0.5 + (i * 0.1),
                liquidity_score=0.75,
                efficiency_score=0.85,
                volatility=0.05,
                spread=0.02,
                volume_24h=50000.0 + (i * 10000),
                liquidity=100000.0 + (i * 20000),
                price_trend=PriceTrend.BULLISH,
                last_updated=datetime.now(timezone.utc),
            )
            cache.set_intelligence(f"market_{i}", intel)
            
            score = MarketQualityScore(
                market_id=f"market_{i}",
                quality_score=0.5 + (i * 0.1),
                liquidity_score=0.75,
                efficiency_score=0.85,
                volatility_score=0.70,
                spread_score=0.90,
                volume_score=0.80,
                timestamp=datetime.now(timezone.utc),
            )
            cache.set_quality_score(f"market_{i}", score)
        
        return api, cache

    def test_end_to_end_market_intelligence_flow(self, setup_api_with_data):
        """Test complete flow of getting market intelligence."""
        api, cache = setup_api_with_data
        
        # Get intelligence for a market
        intel = api.get_market_intelligence("market_3")
        assert intel is not None
        assert intel.quality_score == 0.8
        
        # Get quality score
        score = api.get_market_quality_score("market_3")
        assert score is not None
        assert score.quality_score == 0.8
        
        # Verify data is consistent
        assert intel.quality_score == score.quality_score

    def test_caching_behavior(self, setup_api_with_data):
        """Test that API properly uses cache."""
        api, cache = setup_api_with_data
        
        # First call - from cache
        intel1 = api.get_market_intelligence("market_2")
        
        # Modify cache
        cache.invalidate_market("market_2")
        
        # Second call - should be None now
        intel2 = api.get_market_intelligence("market_2")
        
        assert intel1 is not None
        assert intel2 is None
