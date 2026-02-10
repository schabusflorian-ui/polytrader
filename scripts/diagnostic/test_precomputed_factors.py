#!/usr/bin/env python3
"""Test pre-computed factor lookup.

This script verifies that the market filter correctly uses pre-computed
factors from the Factor Calculation Service instead of calculating on-demand.
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

from sqlalchemy import text
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import FactorRepository, MarketRepository
from polytrader.signals.polymarket.market_filter import MarketFilter


def main():
    """Test pre-computed factor lookup."""
    db = get_database()

    print("=" * 80)
    print("TESTING PRE-COMPUTED FACTOR LOOKUP")
    print("=" * 80)

    # Test 1: Query factor scores directly
    print("\n[1] Querying market_factor_scores table...")
    with db.session() as session:
        recent_scores = session.execute(text("""
            SELECT market_id, composite_score, score_date,
                   EXTRACT(EPOCH FROM (NOW() - score_date))/60 as age_minutes
            FROM market_factor_scores
            WHERE score_date > NOW() - INTERVAL '2 hours'
            ORDER BY score_date DESC
            LIMIT 10
        """)).fetchall()

        print(f"Found {len(recent_scores)} recent factor scores (< 2 hours old)")
        if recent_scores:
            for row in recent_scores:
                print(f"  Market {row[0][:16]}...: score={row[1]:.2f}, age={row[3]:.1f}min")
        else:
            print("  ⚠️  WARNING: No recent factor scores found!")
            print("  ⚠️  Factor Calculation Service may not be running")

    # Test 2: Test FactorRepository methods
    print("\n[2] Testing FactorRepository.get_latest_market_factors()...")
    with db.session() as session:
        factor_repo = FactorRepository(session)
        market_repo = MarketRepository(session)

        # Get a test market
        test_markets = market_repo.list_open(limit=5)
        if not test_markets:
            print("  ⚠️  No open markets found in database")
            return

        for market in test_markets:
            factor_score = factor_repo.get_latest_market_factors(
                market_id=market.id,
                max_age_hours=2.0,
            )

            if factor_score:
                print(f"  ✓ Market {market.id[:16]}...: score={factor_score.composite_score:.2f}")
            else:
                print(f"  ✗ Market {market.id[:16]}...: No recent factors")

    # Test 3: Test market filter with pre-computed factors
    print("\n[3] Testing MarketFilter.filter_by_factor_score()...")
    market_filter = MarketFilter(database=db)

    with db.session() as session:
        market_repo = MarketRepository(session)
        db_markets = market_repo.list_open(limit=20)

        # Convert to domain models
        domain_markets = [market_filter._db_to_domain(m) for m in db_markets]

    print(f"Testing with {len(domain_markets)} markets...")

    # Filter using pre-computed factors
    filtered = market_filter.filter_by_factor_score(
        markets=domain_markets,
        min_score=50.0,
        top_n=10,
    )

    print(f"\n✓ Filtered {len(filtered)} markets from {len(domain_markets)}")
    print("\nTop 5 markets by factor score:")
    for i, (market, score) in enumerate(filtered[:5], 1):
        print(f"  {i}. {market.id[:16]}...: {score:.2f}")

    # Test 4: Check for fallback usage
    print("\n[4] Performance Check...")
    print("Check logs above for 'precomputed_count' vs 'fallback_count'")
    print("Expected: Most markets use pre-computed factors (precomputed_count > fallback_count)")

    print("\n" + "=" * 80)
    print("TEST COMPLETE")
    print("=" * 80)
    print("\nNext Steps:")
    print("1. If no recent factor scores: Check Factor Calculation Service on Railway")
    print("2. If fallback_count high: Factor service may need longer to populate")
    print("3. If filtered_count > 0: Market filter is working correctly!")


if __name__ == "__main__":
    main()
