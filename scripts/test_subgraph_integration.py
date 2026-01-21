#!/usr/bin/env python3
"""
Quick test of complete Subgraph integration.

Tests:
1. Subgraph connection
2. Whale discovery
3. Signal provider
4. Strategy integration

Run this to verify everything is working.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging
from polytrader.data.storage import get_database
from polytrader.data.polymarket.subgraph_client import PolymarketSubgraphClient
from polytrader.analytics.whale_integration import WhaleIntegrationManager
from polytrader.signals.polymarket.strategies.whale_signal_provider import WhaleSignalProvider

setup_logging()


async def test_subgraph_connection():
    """Test 1: Subgraph connection."""
    print("\n" + "="*70)
    print("TEST 1: SUBGRAPH CONNECTION")
    print("="*70)
    
    client = PolymarketSubgraphClient()
    
    try:
        # Test whale positions query
        positions = await client.query_whale_positions(min_size_usd=10000, limit=5)
        print(f"✅ Subgraph connected - Found {len(positions)} whale positions")
        
        if positions:
            pos = positions[0]
            size_usd = float(pos.size) / 1_000_000
            print(f"   Example: {pos.user[:12]}... with ${size_usd:,.0f} position")
        
        await client.close()
        return True
        
    except Exception as e:
        print(f"❌ Subgraph connection failed: {e}")
        await client.close()
        return False


async def test_whale_discovery():
    """Test 2: Whale discovery."""
    print("\n" + "="*70)
    print("TEST 2: WHALE DISCOVERY")
    print("="*70)
    
    database = get_database()
    manager = WhaleIntegrationManager(database)
    
    try:
        # Discover small sample
        count = await manager.discover_and_save_whales(limit=10, min_pnl=5000)
        print(f"✅ Whale discovery working - Saved {count} whales")
        
        # Get top whales
        whales = await manager.get_top_whales(limit=3)
        if whales:
            print(f"   Top 3 whales:")
            for i, w in enumerate(whales, 1):
                print(f"   {i}. {w['address'][:12]}... Score: {w['quality_score']:.2f}")
        
        await manager.close()
        return True
        
    except Exception as e:
        print(f"❌ Whale discovery failed: {e}")
        await manager.close()
        return False


async def test_signal_provider():
    """Test 3: Signal provider."""
    print("\n" + "="*70)
    print("TEST 3: WHALE SIGNAL PROVIDER")
    print("="*70)
    
    try:
        provider = WhaleSignalProvider.get_instance()
        
        # Test with a dummy market ID
        test_market = "test_market_123"
        
        signal = await provider.get_whale_signal(test_market)
        activity = await provider.get_whale_activity_score(test_market)
        quality = await provider.get_whale_quality_average(test_market)
        consensus = await provider.get_whale_consensus_strength(test_market)
        
        print(f"✅ Signal provider working")
        print(f"   Signal: {signal or 'HOLD'}")
        print(f"   Activity: {activity:.2f}")
        print(f"   Quality: {quality:.2f}")
        print(f"   Consensus: {consensus:.2f}")
        
        return True
        
    except Exception as e:
        print(f"❌ Signal provider failed: {e}")
        return False


async def test_strategy_integration():
    """Test 4: Strategy can use whale signals."""
    print("\n" + "="*70)
    print("TEST 4: STRATEGY INTEGRATION")
    print("="*70)
    
    try:
        from polytrader.signals.polymarket.strategies.whale_following_strategy import WhaleFollowingStrategy
        
        strategy = WhaleFollowingStrategy()
        
        # Check that whale_provider exists
        if hasattr(strategy, 'whale_provider'):
            print(f"✅ Strategy integrated with WhaleSignalProvider")
            print(f"   Strategy: {strategy.name}")
            print(f"   Provider: {strategy.whale_provider.__class__.__name__}")
            
            # Check helper method exists
            if hasattr(strategy, '_get_subgraph_whale_signals'):
                print(f"   Helper method: ✅ _get_subgraph_whale_signals()")
            
            return True
        else:
            print(f"❌ Strategy not integrated")
            return False
            
    except Exception as e:
        print(f"❌ Strategy integration test failed: {e}")
        return False


async def main():
    """Run all tests."""
    print("\n" + "="*70)
    print("SUBGRAPH INTEGRATION TEST SUITE")
    print("="*70)
    
    results = []
    
    # Run tests
    results.append(("Subgraph Connection", await test_subgraph_connection()))
    results.append(("Whale Discovery", await test_whale_discovery()))
    results.append(("Signal Provider", await test_signal_provider()))
    results.append(("Strategy Integration", await test_strategy_integration()))
    
    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)
    
    passed = sum(1 for _, r in results if r)
    total = len(results)
    
    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{name:<30} {status}")
    
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 ALL TESTS PASSED - Integration complete!")
        print("\nNext steps:")
        print("1. Run: python scripts/run_whale_integration.py discover --limit 500")
        print("2. Run: python scripts/run_whale_integration.py get-signals")
        print("3. Use whale signals in your strategies")
    else:
        print("\n⚠️  Some tests failed - check errors above")
    
    print("\n" + "="*70 + "\n")
    
    return passed == total


if __name__ == "__main__":
    success = asyncio.run(main())
    sys.exit(0 if success else 1)
