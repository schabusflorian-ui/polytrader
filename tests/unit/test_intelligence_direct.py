"""
Direct tests for intelligence modules (bypassing orchestration imports).
"""

import sys
import os

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

def test_models_direct():
    """Test models module directly."""
    print("Testing models...")
    from polytrader.data.intelligence.models import (
        OpportunityType,
        PriceTrend,
        MarketQuery,
        MarketIntelligence,
        TradingOpportunity,
    )
    from datetime import datetime, timezone
    
    # Test enums
    assert OpportunityType.MISPRICING.value == "mispricing"
    assert PriceTrend.BULLISH.value == "bullish"
    
    # Test query
    query = MarketQuery(min_quality_score=0.7)
    assert query.limit == 100
    assert query.min_quality_score == 0.7
    
    # Test intelligence
    intel = MarketIntelligence(
        market_id="test",
        quality_score=0.8,
        liquidity_score=0.7,
        efficiency_score=0.9,
        volatility=0.05,
        spread=0.02,
        volume_24h=10000,
        liquidity=50000,
        price_trend=PriceTrend.BULLISH,
        last_updated=datetime.now(timezone.utc),
    )
    assert intel.market_id == "test"
    assert intel.quality_score == 0.8
    
    print("✅ Models test passed!")

def test_cache_direct():
    """Test cache module directly."""
    print("\nTesting cache...")
    from polytrader.data.intelligence.cache import IntelligenceCache
    from polytrader.data.intelligence.models import MarketIntelligence, PriceTrend
    from datetime import datetime
    
    cache = IntelligenceCache(ttl_seconds=60, max_markets=10)
    assert cache.ttl_seconds == 60
    
    # Test set/get
    intel = MarketIntelligence(
        market_id="test",
        quality_score=0.8,
        liquidity_score=0.7,
        efficiency_score=0.9,
        volatility=0.05,
        spread=0.02,
        volume_24h=10000,
        liquidity=50000,
        price_trend=PriceTrend.BULLISH,
        last_updated=datetime.now(timezone.utc),
    )
    
    cache.set_intelligence("test", intel)
    retrieved = cache.get_intelligence("test")
    assert retrieved is not None
    assert retrieved.market_id == "test"
    
    # Test stats
    stats = cache.get_stats()
    assert stats["intelligence_entries"] == 1
    
    # Test clear
    cache.clear()
    assert cache.get_intelligence("test") is None
    
    print("✅ Cache test passed!")

def test_discovery_direct():
    """Test discovery module (no database needed for init)."""
    print("\nTesting discovery...")
    from polytrader.data.intelligence.discovery import IntelligenceDiscovery
    
    # Can't fully test without database, but can test init
    print("✅ Discovery imports successfully!")

def test_collector_direct():
    """Test collector module."""
    print("\nTesting collector...")
    from polytrader.data.intelligence.collector import IntelligenceCollector
    
    print("✅ Collector imports successfully!")

def test_analyzer_direct():
    """Test analyzer module."""
    print("\nTesting analyzer...")
    from polytrader.data.intelligence.analyzer import IntelligenceAnalyzer
    
    print("✅ Analyzer imports successfully!")

if __name__ == "__main__":
    try:
        test_models_direct()
        test_cache_direct()
        test_discovery_direct()
        test_collector_direct()
        test_analyzer_direct()
        
        print("\n" + "="*50)
        print("✅ ALL INTELLIGENCE MODULE TESTS PASSED!")
        print("="*50)
    except Exception as e:
        print(f"\n❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
