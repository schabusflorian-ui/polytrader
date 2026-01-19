#!/usr/bin/env python3
"""
Analyze collected data without pandas (avoid segfault).
"""

import json
from statistics import mean, stdev

def load_data(filename):
    """Load JSON data."""
    with open(filename, 'r') as f:
        return json.load(f)

def analyze_ohlcv(ohlcv_list):
    """Analyze OHLCV data quality."""
    if not ohlcv_list:
        return None
    
    volumes = [bar['volume'] for bar in ohlcv_list]
    closes = [bar['close'] for bar in ohlcv_list]
    timestamps = [bar['timestamp'] for bar in ohlcv_list]
    highs = [bar['high'] for bar in ohlcv_list]
    lows = [bar['low'] for bar in ohlcv_list]
    
    return {
        'bars': len(ohlcv_list),
        'timespan_hours': (max(timestamps) - min(timestamps)) / 3600 if len(timestamps) > 1 else 0,
        'avg_volume': mean(volumes) if volumes else 0,
        'total_volume': sum(volumes),
        'price_range': (max(highs) - min(lows)),
        'latest_price': closes[-1] if closes else None,
        'price_volatility': stdev(closes) if len(closes) > 1 else 0,
    }

def main():
    print("\n" + "=" * 80)
    print("VALUE HUNTER - DATA ANALYSIS")
    print("=" * 80)
    
    # Load data
    print("\n📊 Loading collected data...")
    data = load_data('agent01_historical_data.json')
    
    print(f"\nCollection Summary:")
    print(f"  Date: {data['collection_date']}")
    print(f"  Trades: {data['trades_fetched']:,}")
    print(f"  Markets: {data['markets']}")
    print(f"  Interval: {data['interval']}")
    print(f"  Markets with OHLCV: {len(data['ohlcv_by_market'])}")
    
    # Analyze markets
    print("\n📈 Analyzing market data quality...")
    
    market_stats = []
    for market_id, ohlcv_list in data['ohlcv_by_market'].items():
        stats = analyze_ohlcv(ohlcv_list)
        if stats:
            stats['market_id'] = market_id
            market_stats.append(stats)
    
    # Sort by bars (most data first)
    market_stats.sort(key=lambda x: x['bars'], reverse=True)
    
    # Statistics
    total_bars = sum(s['bars'] for s in market_stats)
    markets_with_10plus = sum(1 for s in market_stats if s['bars'] >= 10)
    markets_with_20plus = sum(1 for s in market_stats if s['bars'] >= 20)
    markets_with_50plus = sum(1 for s in market_stats if s['bars'] >= 50)
    
    print(f"\nData Quality:")
    print(f"  Total OHLCV Bars: {total_bars:,}")
    print(f"  Markets with 10+ bars: {markets_with_10plus}")
    print(f"  Markets with 20+ bars: {markets_with_20plus}")
    print(f"  Markets with 50+ bars: {markets_with_50plus}")
    
    # Top markets by data
    print(f"\n🏆 Top 10 Markets by Data Quantity:")
    for i, stats in enumerate(market_stats[:10], 1):
        print(f"\n  {i}. Market: {stats['market_id'][:16]}...")
        print(f"     Bars: {stats['bars']}")
        print(f"     Timespan: {stats['timespan_hours']:.1f} hours")
        print(f"     Latest Price: {stats['latest_price']:.4f}")
        print(f"     Volume: {stats['total_volume']:.2f}")
        print(f"     Volatility: {stats['price_volatility']:.4f}")
    
    # Value Hunter suitability
    print(f"\n💎 Markets Suitable for Value Hunter:")
    
    suitable_markets = []
    for stats in market_stats:
        if (stats['bars'] >= 20 and
            0.1 < stats['latest_price'] < 0.9 and
            stats['price_volatility'] > 0.01 and
            stats['total_volume'] > 100):
            suitable_markets.append(stats)
    
    print(f"\n  Found {len(suitable_markets)} markets meeting criteria:")
    print(f"    - 20+ historical bars")
    print(f"    - Price between 0.1 and 0.9 (not extreme)")
    print(f"    - Volatility > 0.01 (active price discovery)")
    print(f"    - Total volume > 100")
    
    if suitable_markets:
        print(f"\n  Top 5 Suitable Markets:")
        for i, stats in enumerate(suitable_markets[:5], 1):
            print(f"\n    {i}. {stats['market_id'][:20]}...")
            print(f"       Bars: {stats['bars']}, Price: {stats['latest_price']:.3f}")
            print(f"       Volatility: {stats['price_volatility']:.4f}")
    
    # Recommendations
    print("\n" + "=" * 80)
    print("RECOMMENDATIONS")
    print("=" * 80)
    
    if markets_with_20plus >= 10:
        print("\n✅ EXCELLENT! You have sufficient data to start strategy work!")
        print(f"\n   {markets_with_20plus} markets with 20+ bars")
        print(f"   {len(suitable_markets)} markets meet Value Hunter criteria")
        
        print("\n📋 Next Steps:")
        print("   1. ✅ Data collection: COMPLETE")
        print("   2. ⏳ Register strategies: python3 scripts/register_value_hunter.py")
        print("   3. ⏳ Register agent: python3 scripts/register_agent_01.py")
        print("   4. ⏳ Load data to DB (optional): python3 scripts/load_json_to_db.py")
        print("   5. ⏳ Run backtests: python3 scripts/run_agent_backtest.py")
        
    elif markets_with_10plus >= 5:
        print("\n⚠️  PARTIAL DATA - Can start basic testing")
        print(f"\n   {markets_with_10plus} markets with 10+ bars")
        print(f"   Recommend collecting more data for robust backtesting")
        
    else:
        print("\n❌ INSUFFICIENT DATA for strategy testing")
        print(f"\n   Only {markets_with_10plus} markets with 10+ bars")
        print(f"   Need at least 10 markets with 20+ bars")
    
    # Summary
    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    
    print(f"\n  ✅ Trades collected: {data['trades_fetched']:,}")
    print(f"  ✅ Markets discovered: {data['markets']}")
    print(f"  ✅ OHLCV bars generated: {total_bars:,}")
    print(f"  {'✅' if markets_with_20plus >= 10 else '⏳'} Markets ready for testing: {markets_with_20plus}")
    print(f"  {'✅' if len(suitable_markets) >= 5 else '⏳'} Suitable for Value Hunter: {len(suitable_markets)}")
    
    if markets_with_20plus >= 10:
        print("\n🎉 READY TO START STRATEGY WORK!")
    
    print("\n" + "=" * 80 + "\n")

if __name__ == "__main__":
    main()
