#!/usr/bin/env python3
"""
Check data collection status and statistics.
"""

import asyncio
import sys
sys.path.insert(0, '/Users/florianschabus/polytrader/src')

from polytrader.data.collectors.cross_platform_data_collector import (
    CrossPlatformDataCollector,
    HistoricalDataAnalyzer,
)


async def main():
    """Display data collection statistics."""
    print("\n" + "="*70)
    print(" "*15 + "DATA COLLECTION STATUS")
    print("="*70 + "\n")
    
    # Get stats from collector
    collector = CrossPlatformDataCollector()
    stats = await collector.get_collection_stats()
    
    print("📊 Collection Statistics:")
    print(f"  Total prices collected: {stats['total_prices_collected']:,}")
    print(f"  Prices (last 24h): {stats['prices_last_24h']:,}")
    print(f"  Opportunities (last 24h): {stats['opportunities_last_24h']:,}")
    print(f"  Average differential: {stats['avg_differential_24h']:.1%}")
    print(f"  Markets monitored: {stats['markets_monitored']}")
    
    # Analyze historical data
    print("\n📈 Historical Analysis:")
    analyzer = HistoricalDataAnalyzer()
    
    # Convergence probability
    convergence = await analyzer.calculate_convergence_probability(
        min_differential=0.15,
        lookback_days=7,
    )
    print(f"  Convergence probability (7 days): {convergence:.1%}")
    
    # Opportunity distribution
    distribution = await analyzer.get_opportunity_distribution(lookback_days=7)
    print("\n  Opportunity distribution (7 days):")
    for strategy, count in distribution.items():
        print(f"    {strategy}: {count:,}")
    
    # Best markets
    best_markets = await analyzer.get_best_markets(lookback_days=7, limit=5)
    if best_markets:
        print("\n  Top 5 markets by opportunity count:")
        for market in best_markets:
            print(f"    {market['ticker']}: {market['opportunity_count']} opportunities "
                  f"(avg: {market['avg_differential']:.1%})")
    
    print("\n" + "="*70)
    
    # Data sufficiency check
    if stats['total_prices_collected'] < 1000:
        print("\n⚠️  Need more data for ML training")
        print(f"   Current: {stats['total_prices_collected']:,} samples")
        print("   Recommended: 10,000+ samples")
        print("   Estimated time: ~7 days of continuous collection")
    elif stats['total_prices_collected'] < 10000:
        print("\n📝 Collecting data...")
        print(f"   Progress: {stats['total_prices_collected']:,} / 10,000 samples")
        print(f"   {(stats['total_prices_collected']/10000*100):.1f}% complete")
    else:
        print("\n✅ Sufficient data for ML training!")
        print(f"   Total samples: {stats['total_prices_collected']:,}")
    
    print()


if __name__ == "__main__":
    asyncio.run(main())
