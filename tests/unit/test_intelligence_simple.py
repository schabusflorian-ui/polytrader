"""
Simple unit tests for intelligence models (no dependencies).
"""

import pytest
from datetime import datetime, timedelta


def test_intelligence_models_can_import():
    """Test that intelligence models can be imported."""
    from polytrader.data.intelligence.models import (
        OpportunityType,
        PriceTrend,
        MarketQuery,
    )
    
    assert OpportunityType.MISPRICING == "mispricing"
    assert PriceTrend.BULLISH == "bullish"
    
    query = MarketQuery()
    assert query.limit == 100


def test_cache_can_import_and_init():
    """Test that cache can be imported and initialized."""
    from polytrader.data.intelligence.cache import IntelligenceCache
    
    cache = IntelligenceCache(ttl_seconds=60, max_markets=10)
    assert cache.ttl_seconds == 60
    assert cache.max_markets == 10
    
    stats = cache.get_stats()
    assert stats["intelligence_entries"] == 0


def test_intelligence_api_can_import():
    """Test that intelligence API can be imported."""
    from polytrader.data.intelligence.api import IntelligenceAPI
    
    # Just test import works
    assert IntelligenceAPI is not None


if __name__ == "__main__":
    test_intelligence_models_can_import()
    test_cache_can_import_and_init()
    test_intelligence_api_can_import()
    print("✅ All simple tests passed!")
