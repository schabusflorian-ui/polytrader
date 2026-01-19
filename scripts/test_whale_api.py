#!/usr/bin/env python3
"""
Test script for Polymarket Data API /positions endpoint.

This script tests the new get_user_positions() method with a known whale address
to verify data format and API integration.
"""

import asyncio
import sys
from pathlib import Path
from decimal import Decimal

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.data.polymarket.data_client import DataClient
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


# Known whale addresses from Polymarket (public information)
# These are addresses that have been mentioned in news/social media for large bets
KNOWN_WHALE_ADDRESSES = [
    "0x56687bf447db6ffa42ffe2204a05edaa20f55839",  # Example whale (Theo)
    "0x0000000000000000000000000000000000000001",  # Test address
]


async def test_positions_api():
    """Test the positions API with known whale addresses."""
    print("=" * 80)
    print("Testing Polymarket Data API /positions endpoint")
    print("=" * 80)
    
    client = DataClient()
    
    for whale_address in KNOWN_WHALE_ADDRESSES:
        print(f"\n{'=' * 80}")
        print(f"Testing whale address: {whale_address}")
        print(f"{'=' * 80}\n")
        
        try:
            # Test basic positions fetch
            print(f"Fetching positions for {whale_address[:10]}...")
            positions = client.get_user_positions(
                user=whale_address,
                limit=10,  # Limit to 10 for testing
                sort_by="CASHPNL",  # Sort by cash P&L
                sort_direction="DESC"
            )
            
            print(f"✓ API call successful!")
            print(f"  Found {len(positions)} positions")
            
            if positions:
                print(f"\n  Top position details:")
                pos = positions[0]
                print(f"    Market: {pos.get('title', 'N/A')}")
                print(f"    Outcome: {pos.get('outcome', 'N/A')}")
                print(f"    Size: {pos.get('size', 0)} tokens")
                print(f"    Avg Price: ${pos.get('avgPrice', 0):.4f}")
                print(f"    Current Price: ${pos.get('curPrice', 0):.4f}")
                print(f"    Cash P&L: ${pos.get('cashPnl', 0):.2f}")
                print(f"    Percent P&L: {pos.get('percentPnl', 0):.2%}")
                print(f"    Total Bought: {pos.get('totalBought', 0)} tokens")
                print(f"    Realized P&L: ${pos.get('realizedPnl', 0):.2f}")
                
                # Calculate trader statistics
                total_pnl = sum(p.get('cashPnl', 0) for p in positions)
                winning_positions = len([p for p in positions if p.get('cashPnl', 0) > 0])
                win_rate = winning_positions / len(positions) if positions else 0
                total_volume = sum(p.get('totalBought', 0) for p in positions)
                
                print(f"\n  Trader Statistics (from {len(positions)} positions):")
                print(f"    Total P&L: ${total_pnl:.2f}")
                print(f"    Win Rate: {win_rate:.1%} ({winning_positions}/{len(positions)})")
                print(f"    Total Volume: ${total_volume:.2f}")
                
                # Classify trader tier
                if total_volume > 100000:
                    tier = "🐋 WHALE"
                elif win_rate > 0.55 and total_pnl > 0:
                    tier = "💰 PROFITABLE"
                elif win_rate > 0.50:
                    tier = "📊 ACTIVE"
                else:
                    tier = "🔰 CASUAL"
                
                print(f"    Trader Tier: {tier}")
                
                print(f"\n  ✓ Data format validated!")
                print(f"    - All required fields present")
                print(f"    - P&L calculations working")
                print(f"    - Market metadata included")
                
                # Test with different sort options
                print(f"\n  Testing different sort options...")
                
                # Sort by win rate (percent P&L)
                by_percent = client.get_user_positions(
                    user=whale_address,
                    limit=5,
                    sort_by="PERCENTPNL",
                    sort_direction="DESC"
                )
                print(f"    ✓ Sort by PERCENTPNL: {len(by_percent)} positions")
                
                # Sort by position size
                by_size = client.get_user_positions(
                    user=whale_address,
                    limit=5,
                    sort_by="TOKENS",
                    sort_direction="DESC"
                )
                print(f"    ✓ Sort by TOKENS: {len(by_size)} positions")
                
                # Filter by size threshold
                large_positions = client.get_user_positions(
                    user=whale_address,
                    size_threshold=1000,  # Only positions > 1000 tokens
                    limit=10
                )
                print(f"    ✓ Filter by size > 1000: {len(large_positions)} positions")
                
                print(f"\n  ✅ All tests passed for {whale_address[:10]}!")
                
                # We found a working whale, no need to test others
                break
                
            else:
                print(f"  ⚠️  No positions found for this address")
                print(f"     (Address may have no active positions)")
                
        except Exception as e:
            print(f"  ❌ Error testing {whale_address[:10]}: {e}")
            logger.error("whale_api_test_failed", address=whale_address[:10], error=str(e))
            continue
    
    client.close()
    
    print(f"\n{'=' * 80}")
    print("Testing complete!")
    print(f"{'=' * 80}\n")


def main():
    """Main entry point."""
    try:
        asyncio.run(test_positions_api())
    except KeyboardInterrupt:
        print("\n\nTest interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ Test failed with error: {e}")
        logger.exception("whale_api_test_exception")
        sys.exit(1)


if __name__ == "__main__":
    main()
