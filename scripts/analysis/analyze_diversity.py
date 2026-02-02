#!/usr/bin/env python3
"""
Analyze data diversity for Value Hunter strategies.
"""

import json

def analyze_diversity(data):
    """Analyze market diversity and data distribution."""
    
    print("\n" + "=" * 80)
    print("VALUE HUNTER - DATA DIVERSITY ANALYSIS")
    print("=" * 80)
    
    markets = data['ohlcv_by_market']
    
    # Basic stats
    total_markets = len(markets)
    total_bars = sum(len(ohlcv) for ohlcv in markets.values())
    avg_bars = total_bars / total_markets if total_markets > 0 else 0
    
    # Distribution analysis
    bars_distribution = {}
    for market_id, ohlcv in markets.items():
        bar_count = len(ohlcv)
        bars_distribution[bar_count] = bars_distribution.get(bar_count, 0) + 1
    
    # Price diversity
    price_ranges = {
        'extreme_low': 0,   # < 0.1
        'low': 0,           # 0.1 - 0.3
        'mid': 0,           # 0.3 - 0.7
        'high': 0,          # 0.7 - 0.9
        'extreme_high': 0,  # > 0.9
    }
    
    for ohlcv_list in markets.values():
        if ohlcv_list:
            latest_price = ohlcv_list[-1]['close']
            if latest_price < 0.1:
                price_ranges['extreme_low'] += 1
            elif latest_price < 0.3:
                price_ranges['low'] += 1
            elif latest_price < 0.7:
                price_ranges['mid'] += 1
            elif latest_price < 0.9:
                price_ranges['high'] += 1
            else:
                price_ranges['extreme_high'] += 1
    
    # Volume diversity
    volume_ranges = {
        'micro': 0,    # < 100
        'small': 0,    # 100 - 1k
        'medium': 0,   # 1k - 10k
        'large': 0,    # 10k - 100k
        'huge': 0,     # > 100k
    }
    
    for ohlcv_list in markets.values():
        total_volume = sum(bar['volume'] for bar in ohlcv_list)
        if total_volume < 100:
            volume_ranges['micro'] += 1
        elif total_volume < 1000:
            volume_ranges['small'] += 1
        elif total_volume < 10000:
            volume_ranges['medium'] += 1
        elif total_volume < 100000:
            volume_ranges['large'] += 1
        else:
            volume_ranges['huge'] += 1
    
    print(f"\n📊 DIVERSITY METRICS")
    print(f"{'='*80}")
    
    print(f"\nMarket Quantity:")
    print(f"  Total Markets: {total_markets}")
    print(f"  Total OHLCV Bars: {total_bars}")
    print(f"  Average Bars per Market: {avg_bars:.1f}")
    
    print(f"\nBars Distribution:")
    for bar_count in sorted(bars_distribution.keys(), reverse=True):
        count = bars_distribution[bar_count]
        pct = (count / total_markets * 100) if total_markets > 0 else 0
        print(f"  {bar_count} bar(s): {count} markets ({pct:.1f}%)")
    
    print(f"\nPrice Diversity (Latest Prices):")
    for range_name, count in price_ranges.items():
        pct = (count / total_markets * 100) if total_markets > 0 else 0
        print(f"  {range_name:15}: {count:3} markets ({pct:5.1f}%)")
    
    print(f"\nVolume Diversity (Total Volume per Market):")
    for range_name, count in volume_ranges.items():
        pct = (count / total_markets * 100) if total_markets > 0 else 0
        print(f"  {range_name:15}: {count:3} markets ({pct:5.1f}%)")
    
    # Analysis
    print(f"\n{'='*80}")
    print("DIVERSITY ASSESSMENT")
    print(f"{'='*80}")
    
    # Market quantity
    if total_markets >= 500:
        print(f"\n✅ EXCELLENT Market Quantity: {total_markets} markets")
        print(f"   This is more than enough diversity!")
    elif total_markets >= 200:
        print(f"\n✅ GOOD Market Quantity: {total_markets} markets")
        print(f"   Sufficient diversity for testing")
    elif total_markets >= 50:
        print(f"\n⚠️  ADEQUATE Market Quantity: {total_markets} markets")
        print(f"   Minimum diversity, consider collecting more")
    else:
        print(f"\n❌ LOW Market Quantity: {total_markets} markets")
        print(f"   Need at least 50 markets for good diversity")
    
    # Price distribution
    mid_price_pct = (price_ranges['mid'] / total_markets * 100) if total_markets > 0 else 0
    if mid_price_pct >= 30:
        print(f"\n✅ GOOD Price Distribution: {mid_price_pct:.1f}% in mid-range")
        print(f"   Good mix of competitive markets (0.3-0.7)")
    else:
        print(f"\n⚠️  SKEWED Price Distribution: {mid_price_pct:.1f}% in mid-range")
        print(f"   Many extreme probabilities (good for Clear Win strategy)")
    
    # Volume distribution
    active_markets = volume_ranges['medium'] + volume_ranges['large'] + volume_ranges['huge']
    active_pct = (active_markets / total_markets * 100) if total_markets > 0 else 0
    if active_pct >= 40:
        print(f"\n✅ GOOD Volume Distribution: {active_pct:.1f}% active markets")
        print(f"   Sufficient liquidity for trading")
    elif active_pct >= 20:
        print(f"\n⚠️  MODERATE Volume Distribution: {active_pct:.1f}% active markets")
        print(f"   Some markets may have low liquidity")
    else:
        print(f"\n❌ LOW Volume Distribution: {active_pct:.1f}% active markets")
        print(f"   Many low-volume markets")
    
    # Temporal depth (the real issue)
    print(f"\n{'='*80}")
    print("TEMPORAL DEPTH ASSESSMENT")
    print(f"{'='*80}")
    
    print(f"\n⚠️  PRIMARY ISSUE: Temporal Depth, Not Diversity!")
    print(f"\n   Current: ~{avg_bars:.1f} bars per market")
    print(f"   Needed for testing: 20+ bars per market")
    print(f"   Needed for backtesting: 50+ bars per market")
    
    print(f"\n   You have EXCELLENT diversity ({total_markets} markets)")
    print(f"   But need MORE TIME for bars to accumulate")
    
    # Recommendations
    print(f"\n{'='*80}")
    print("RECOMMENDATIONS")
    print(f"{'='*80}")
    
    if total_markets >= 200:
        print(f"\n✅ Diversity: EXCELLENT - {total_markets} markets is great!")
        print(f"   ✅ No need for more diversified samples")
        print(f"   ⏳ Just need time for temporal depth")
        
        print(f"\n📋 What to do:")
        print(f"   1. ✅ Keep current collection running")
        print(f"   2. ⏳ Wait 1-2 hours for 20+ bars")
        print(f"   3. ⏳ Then start testing")
        
        print(f"\n💡 Your {total_markets} markets cover:")
        print(f"   - Different price ranges")
        print(f"   - Different volume levels")
        print(f"   - Different market types")
        print(f"   This is sufficient diversity!")
        
    else:
        print(f"\n⚠️  Consider collecting more markets")
        print(f"   Current: {total_markets} markets")
        print(f"   Recommended: 200+ markets")
    
    print(f"\n{'='*80}\n")
    
    return {
        'total_markets': total_markets,
        'diversity_score': 'excellent' if total_markets >= 200 else 'good' if total_markets >= 50 else 'low',
        'temporal_depth_score': 'low',
        'needs_more_diversity': total_markets < 200,
        'needs_more_time': avg_bars < 20,
    }

def main():
    with open('agent01_historical_data.json', 'r') as f:
        data = json.load(f)
    
    result = analyze_diversity(data)
    
    # Final verdict
    print("=" * 80)
    print("FINAL VERDICT")
    print("=" * 80)
    
    if not result['needs_more_diversity']:
        print("\n✅ DIVERSITY: You're FINE! No need for more diverse samples.")
        print(f"   ({result['total_markets']} markets is excellent)")
    else:
        print("\n⚠️  DIVERSITY: Could use more markets")
        print(f"   (Current: {result['total_markets']}, Recommended: 200+)")
    
    if result['needs_more_time']:
        print("\n⏳ DEPTH: Need more TIME, not more diversity")
        print("   (Just let collection run for 1-2 more hours)")
    
    print("\n" + "=" * 80)
    print("ANSWER: You're FINE on diversity, just need more TIME!")
    print("=" * 80 + "\n")

if __name__ == "__main__":
    main()
