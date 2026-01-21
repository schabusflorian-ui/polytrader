#!/usr/bin/env python3
"""
Test Phase 1: Whale Quality Scorer

Validates that the whale quality scoring system works correctly
with your 17 configured whales.
"""

import sys
from pathlib import Path
from decimal import Decimal
from tabulate import tabulate

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.analytics.factors.curated_whales import get_all_whale_addresses, KNOWN_WHALES
from polytrader.analytics.factors.whale_quality_scorer import get_whale_quality_scorer

def test_whale_quality_scorer():
    """Test whale quality scoring on all 17 whales."""
    print("=" * 80)
    print("🧪 TESTING PHASE 1: WHALE QUALITY SCORER")
    print("=" * 80)
    print()
    
    scorer = get_whale_quality_scorer()
    whale_addresses = get_all_whale_addresses()
    
    print(f"✅ Found {len(whale_addresses)} whales to score")
    print()
    
    results = []
    tier_counts = {}
    
    for i, address in enumerate(whale_addresses, 1):
        print(f"[{i}/{len(whale_addresses)}] Scoring {address[:10]}...", end=" ")
        
        try:
            # Get whale info
            whale_info = KNOWN_WHALES.get(address)
            name = whale_info.name if whale_info else "Unknown"
            
            # Calculate quality score
            quality = scorer.get_quality_score(address)
            
            # Track tier counts
            tier_counts[quality.tier] = tier_counts.get(quality.tier, 0) + 1
            
            print(f"✓ {quality.tier} ({quality.overall_quality_score:.3f})")
            
            results.append({
                "Whale": name[:30] if len(name) > 30 else name,
                "Address": address[:12] + "...",
                "Quality": f"{quality.overall_quality_score:.3f}",
                "Tier": quality.tier,
                "Win Rate 30d": f"{quality.win_rate_30d:.1%}",
                "Win Rate 90d": f"{quality.win_rate_90d:.1%}",
                "Sharpe": f"{quality.sharpe_ratio:.2f}",
                "Total Trades": quality.total_trades
            })
            
        except Exception as e:
            print(f"❌ Error: {e}")
            results.append({
                "Whale": name[:30] if len(name) > 30 else name,
                "Address": address[:12] + "...",
                "Quality": "ERROR",
                "Tier": "error",
                "Win Rate 30d": "N/A",
                "Win Rate 90d": "N/A",
                "Sharpe": "N/A",
                "Total Trades": 0
            })
    
    print()
    print("=" * 80)
    print("📊 WHALE QUALITY RESULTS")
    print("=" * 80)
    print()
    
    # Sort by quality score (descending)
    results_sorted = sorted(
        results,
        key=lambda x: float(x["Quality"]) if x["Quality"] != "ERROR" else 0,
        reverse=True
    )
    
    print(tabulate(results_sorted, headers="keys", tablefmt="grid"))
    
    print()
    print("=" * 80)
    print("📈 TIER DISTRIBUTION")
    print("=" * 80)
    print()
    
    for tier in ["god", "elite", "strong", "average", "cold", "noise", "error"]:
        count = tier_counts.get(tier, 0)
        if count > 0:
            pct = (count / len(whale_addresses)) * 100
            print(f"  {tier.upper():12} {count:2} whales ({pct:5.1f}%)")
    
    print()
    print("=" * 80)
    print("✅ KEY FINDINGS")
    print("=" * 80)
    print()
    
    # Calculate stats
    valid_results = [r for r in results if r["Quality"] != "ERROR"]
    if valid_results:
        avg_quality = sum(float(r["Quality"]) for r in valid_results) / len(valid_results)
        high_quality = len([r for r in valid_results if float(r["Quality"]) >= 0.70])
        low_quality = len([r for r in valid_results if float(r["Quality"]) < 0.40])
        
        print(f"  Average Quality Score: {avg_quality:.3f}")
        print(f"  High Quality (≥0.70):  {high_quality} whales ({high_quality/len(valid_results)*100:.1f}%)")
        print(f"  Low Quality (<0.40):   {low_quality} whales ({low_quality/len(valid_results)*100:.1f}%)")
        print()
        
        if high_quality >= 5:
            print("  ✅ EXCELLENT: You have 5+ high-quality whales!")
        elif high_quality >= 3:
            print("  ✅ GOOD: You have 3+ high-quality whales")
        else:
            print("  ⚠️  WARNING: Limited high-quality whales, may need more data")
        
        if low_quality > 5:
            print(f"  ⚠️  NOTE: {low_quality} low-quality whales will be filtered out")
    
    print()
    print("=" * 80)
    print("🎯 QUALITY SCORER: WORKING!" if valid_results else "❌ QUALITY SCORER: NEEDS DATA")
    print("=" * 80)
    print()
    
    return len(valid_results) > 0


if __name__ == "__main__":
    try:
        success = test_whale_quality_scorer()
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"\n❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
