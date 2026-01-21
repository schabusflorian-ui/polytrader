#!/usr/bin/env python3
"""
Test Efficiency Scorer Integration

Quick test to verify the efficiency scorer works with real markets.
"""

from __future__ import annotations

import sys
from pathlib import Path
from decimal import Decimal

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.signals.polymarket.market_efficiency_scorer import (
    MarketEfficiencyScorer,
    MarketRegime,
)
from polytrader.signals.polymarket.anti_arbitrage_filter import AntiArbitrageFilter

setup_logging()
logger = get_logger(__name__)


def create_test_market(
    market_id: str,
    liquidity: Decimal,
    volume_24h: Decimal,
    category: str = "sports",
) -> Market:
    """Create a test market for scoring."""
    return Market(
        id=market_id,
        slug=f"test-market-{market_id}",
        question=f"Test Market {market_id}",
        description="Test market for efficiency scoring",
        category=category,
        status=MarketStatus.OPEN,
        liquidity=liquidity,
        volume_24h=volume_24h,
        volume_total=volume_24h * Decimal("5"),
    )


def test_efficiency_scorer():
    """Test the efficiency scorer with sample markets."""
    print("=" * 80)
    print("TESTING EFFICIENCY SCORER INTEGRATION")
    print("=" * 80)
    print()

    # Initialize components
    scorer = MarketEfficiencyScorer()
    arbitrage_filter = AntiArbitrageFilter()

    # Test markets with different characteristics
    test_markets = [
        ("high_liquidity", create_test_market("market1", Decimal("100000"), Decimal("50000"))),
        ("medium_liquidity", create_test_market("market2", Decimal("10000"), Decimal("5000"))),
        ("low_liquidity", create_test_market("market3", Decimal("1000"), Decimal("500"))),
        ("crypto_high_vol", create_test_market("market4", Decimal("500000"), Decimal("200000"), "crypto")),
    ]

    results = []

    print("📊 Testing Market Efficiency Scoring")
    print("-" * 80)
    print()

    for name, market in test_markets:
        print(f"Testing: {name}")
        print(f"  Market: {market.question}")
        print(f"  Liquidity: ${market.liquidity:,}")
        print(f"  Volume 24h: ${market.volume_24h:,}")
        print(f"  Category: {market.category}")
        print()

        # Test arbitrage filter
        is_arbitraged = arbitrage_filter.is_arbitrage_dominated(market)
        print(f"  🔍 Arbitrage Filter: {'SKIP' if is_arbitraged else 'PASS'}")

        # Test efficiency scoring
        try:
            score = scorer.calculate_efficiency_score(market)
            
            print(f"  📈 Efficiency Score: {score.efficiency_score:.2f}")
            print(f"  🤖 Bot Activity: {score.bot_activity_score:.2f}")
            print(f"  🏷️  Regime: {score.regime.value}")
            print(f"  ⭐ Priority: {score.priority:.2f}")
            print()
            print(f"  💡 Recommendations:")
            for rec in score.recommendations[:3]:
                print(f"     {rec}")
            print()

            results.append({
                "name": name,
                "market": market,
                "arbitraged": is_arbitraged,
                "score": score,
            })

        except Exception as e:
            print(f"  ❌ Error: {e}")
            print()
            continue

        print("-" * 80)
        print()

    # Summary
    print("=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print()
    print(f"Markets Tested: {len(test_markets)}")
    print(f"Markets Scored: {len(results)}")
    print()

    # Regime distribution
    if results:
        regime_counts = {}
        for r in results:
            regime = r["score"].regime.value
            regime_counts[regime] = regime_counts.get(regime, 0) + 1

        print("Regime Distribution:")
        for regime, count in regime_counts.items():
            print(f"  {regime}: {count}")
        print()

        # Average scores
        avg_efficiency = sum(r["score"].efficiency_score for r in results) / len(results)
        avg_priority = sum(r["score"].priority for r in results) / len(results)

        print(f"Average Efficiency Score: {avg_efficiency:.2f}")
        print(f"Average Priority Score: {avg_priority:.2f}")
        print()

    # Recommendations for Agent 6
    print("=" * 80)
    print("RECOMMENDATIONS FOR AGENT 6 (MARKET MAKER)")
    print("=" * 80)
    print()
    
    if results:
        # Find best markets for market making
        best_markets = [
            r for r in results
            if r["score"].regime in [MarketRegime.INEFFICIENT, MarketRegime.SEMI_EFFICIENT]
            and r["score"].priority > 0.3
            and not r["arbitraged"]
        ]

        if best_markets:
            print(f"✅ {len(best_markets)} markets suitable for market making:")
            for r in best_markets:
                print(f"   • {r['name']}")
                print(f"     Priority: {r['score'].priority:.2f}")
                print(f"     Regime: {r['score'].regime.value}")
                print()
        else:
            print("⚠️  No markets passed all filters")
            print("   Consider adjusting filter thresholds")
            print()

    print("=" * 80)
    print("✅ EFFICIENCY SCORER INTEGRATION TEST COMPLETE")
    print("=" * 80)


if __name__ == "__main__":
    try:
        test_efficiency_scorer()
    except Exception as e:
        logger.error("test_failed", error=str(e), exc_info=True)
        print(f"\n❌ Test failed: {e}")
        sys.exit(1)
