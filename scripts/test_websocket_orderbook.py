#!/usr/bin/env python3
"""
Test WebSocket orderbook streaming.

Tests whether WebSocket orderbook access works where REST API failed.
"""

import asyncio
import sys
from datetime import datetime
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.core.config import get_settings
from polytrader.data.storage.database import Database
from polytrader.core.logging import get_logger
from polytrader.data.polymarket import GammaClient
from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService

logger = get_logger(__name__)


async def test_websocket_orderbook():
    """Test WebSocket orderbook streaming."""
    print("=" * 70)
    print("WebSocket Orderbook Streaming Test")
    print("=" * 70)
    print()
    
    # Initialize components
    print("1. Initializing components...")
    settings = get_settings()
    database = Database(database_url=settings.database_url)
    gamma_client = GammaClient()
    
    try:
        # Get an active market from Gamma
        print("\n2. Fetching active market from Gamma API...")
        markets = gamma_client.get_markets(status='open', limit=3)
        
        if not markets:
            print("❌ No active markets found!")
            return False
        
        # Find a market with token IDs
        test_market = None
        for market in markets:
            clob_token_ids = market.get('clobTokenIds', [])
            if isinstance(clob_token_ids, str):
                import json
                clob_token_ids = json.loads(clob_token_ids)
            
            if clob_token_ids and len(clob_token_ids) > 0:
                test_market = market
                break
        
        if not test_market:
            print("❌ No markets with token IDs found!")
            return False
        
        market_id = test_market.get('id')
        question = test_market.get('question', 'N/A')
        outcomes = test_market.get('outcomes', [])
        
        if isinstance(outcomes, str):
            import json
            outcomes = json.loads(outcomes)
        
        if isinstance(clob_token_ids, str):
            import json
            clob_token_ids = json.loads(clob_token_ids)
        
        print(f"\n✅ Testing with market:")
        print(f"   Question: {question[:70]}...")
        print(f"   Market ID: {market_id}")
        print(f"   Outcomes: {outcomes}")
        print(f"   Token IDs: {clob_token_ids[:2]}...")  # First 2
        
        # Initialize streaming service
        print("\n3. Initializing WebSocket streaming service...")
        streaming_service = OrderbookStreamingService(database=database)
        
        # Track received snapshots
        snapshots_received = []
        snapshot_count = 0
        
        # Override the snapshot storage to just track them
        original_store = streaming_service._store_snapshot
        
        async def track_snapshot(market_id, token_id, snapshot):
            nonlocal snapshot_count
            snapshot_count += 1
            snapshots_received.append({
                'market_id': market_id,
                'token_id': token_id,
                'timestamp': datetime.utcnow(),
                'snapshot': snapshot,
            })
            print(f"   📦 Snapshot #{snapshot_count}: market={market_id[:8]}..., token={token_id[:8]}...")
            
            # Also store it normally
            await original_store(market_id, token_id, snapshot)
        
        streaming_service._store_snapshot = track_snapshot
        
        # Start the service
        print("\n4. Starting WebSocket service...")
        await streaming_service.start()
        
        # Subscribe to the test market's token IDs
        print(f"\n5. Subscribing to {len(clob_token_ids)} token IDs...")
        for i, token_id in enumerate(clob_token_ids[:2], 1):  # Test with first 2
            print(f"   {i}. Subscribing to token {token_id[:20]}...")
            await streaming_service.subscribe_to_market(market_id, token_id)
        
        # Wait for data
        print("\n6. Waiting for orderbook updates (30 seconds)...")
        print("   (This will show if WebSocket streaming works)")
        print()
        
        for i in range(30):
            await asyncio.sleep(1)
            if snapshot_count > 0 and i >= 10:
                # Got data, can stop early
                print(f"\n   ✅ Received {snapshot_count} snapshots in {i+1} seconds!")
                break
            if i % 5 == 0 and i > 0:
                print(f"   ... {i} seconds elapsed, {snapshot_count} snapshots so far")
        
        # Stop the service
        print("\n7. Stopping WebSocket service...")
        await streaming_service.stop()
        
        # Results
        print("\n" + "=" * 70)
        print("RESULTS")
        print("=" * 70)
        
        if snapshot_count > 0:
            print(f"\n✅ SUCCESS! WebSocket streaming WORKS!")
            print(f"   - Received {snapshot_count} orderbook snapshots")
            print(f"   - Markets streamed: {len(set(s['market_id'] for s in snapshots_received))}")
            print(f"   - Token IDs streamed: {len(set(s['token_id'] for s in snapshots_received))}")
            
            # Show sample snapshot
            if snapshots_received:
                sample = snapshots_received[0]['snapshot']
                print(f"\n   Sample snapshot structure:")
                print(f"   - Keys: {list(sample.keys())}")
                if 'bids' in sample:
                    print(f"   - Bids: {len(sample.get('bids', []))} levels")
                if 'asks' in sample:
                    print(f"   - Asks: {len(sample.get('asks', []))} levels")
            
            print("\n   🎯 RECOMMENDATION: Use WebSocket for orderbook collection!")
            return True
        else:
            print(f"\n❌ FAILED: No snapshots received")
            print(f"   - WebSocket connected but no data")
            print(f"   - Possible reasons:")
            print(f"     • Markets not active enough")
            print(f"     • WebSocket requires authentication")
            print(f"     • Token IDs invalid (same issue as REST)")
            print(f"     • Connection/network issues")
            
            print("\n   🎯 RECOMMENDATION: Use OHLCV proxy approach")
            return False
    
    except Exception as e:
        logger.exception("test_failed", error=str(e))
        print(f"\n❌ ERROR: {e}")
        print("\n   🎯 RECOMMENDATION: Use OHLCV proxy approach")
        return False
    
    finally:
        gamma_client.close()


def main():
    """Main entry point."""
    try:
        success = asyncio.run(test_websocket_orderbook())
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n\n⚠️  Test interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.exception("main_failed", error=str(e))
        print(f"\n❌ Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
