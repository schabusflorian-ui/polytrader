"""Test market filter with current config to verify markets pass through."""

import sys
from decimal import Decimal
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from polytrader.data.storage import get_database
from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.core.threshold_config import ThresholdConfig

def main():
    # Get database connection
    db = get_database()

    # Load config
    config = ThresholdConfig()

    # Create market filter
    market_filter = MarketFilter(
        database=db,
        use_config_thresholds=True
    )

    print("=" * 60)
    print("MARKET FILTER TEST")
    print("=" * 60)

    # Check config values being used
    print("\nConfig market_filter section:")
    print(f"  min_liquidity: {config.get_market_filter('min_liquidity')}")
    print(f"  min_volume_24h: {config.get_market_filter('min_volume_24h')}")
    print(f"  max_time_to_close_hours: {config.get_market_filter('max_time_to_close_hours')}")
    print(f"  min_time_to_close_hours: {config.get_market_filter('min_time_to_close_hours')}")

    # Test filter with current defaults (should use config)
    print("\n" + "=" * 60)
    print("TEST 1: Filter with config defaults (parameters=None)")
    print("=" * 60)

    markets = market_filter.filter_markets(
        min_volume_24h=None,  # Should use config (0)
        min_liquidity=None,   # Should use config (0)
        limit=10
    )

    print(f"\nFiltered markets count: {len(markets)}")
    if markets:
        print("\nFirst 5 markets:")
        for i, market in enumerate(markets[:5], 1):
            print(f"  {i}. [{market.id}] {market.question}")
            print(f"     Liquidity: ${float(market.liquidity or 0):,.2f}")
            print(f"     Volume 24h: ${float(market.volume_24h or 0):,.2f}")
            print(f"     Status: {market.status.value if market.status else 'unknown'}")

    # Test filter with explicit zeros
    print("\n" + "=" * 60)
    print("TEST 2: Filter with explicit min_liquidity=0, min_volume_24h=0")
    print("=" * 60)

    markets = market_filter.filter_markets(
        min_volume_24h=Decimal("0"),
        min_liquidity=Decimal("0"),
        filter_illiquid=False,
        max_time_to_close_hours=8760,  # 1 year
        min_time_to_close_hours=0.1,
        limit=10
    )

    print(f"\nFiltered markets count: {len(markets)}")
    if markets:
        print("\nFirst 5 markets:")
        for i, market in enumerate(markets[:5], 1):
            print(f"  {i}. [{market.id}] {market.question[:60]}...")
            print(f"     Liquidity: ${float(market.liquidity or 0):,.2f}")
            print(f"     Volume 24h: ${float(market.volume_24h or 0):,.2f}")

    print("\n" + "=" * 60)

if __name__ == "__main__":
    main()
