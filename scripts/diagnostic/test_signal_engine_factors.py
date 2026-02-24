#!/usr/bin/env python3
"""Test signal engine factor enrichment.

This script verifies that the signal engine properly enriches StrategyContext
with pre-computed factors from the Factor Calculation Service.
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

from decimal import Decimal
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import MarketRepository
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits


def main():
    """Test signal engine factor enrichment."""
    db = get_database()

    print("=" * 80)
    print("TESTING SIGNAL ENGINE FACTOR ENRICHMENT")
    print("=" * 80)

    # Create signal engine (no factor_service - should use pre-computed)
    signal_engine = SignalEngine(
        database=db,
        persist_results=False,  # Don't persist during test
    )

    print("\n[1] Loading test markets...")
    from polytrader.signals.polymarket.market_filter import MarketFilter
    market_filter = MarketFilter(database=db)

    with db.session() as session:
        market_repo = MarketRepository(session)
        db_markets = market_repo.list_open(limit=5)
        print(f"Found {len(db_markets)} open markets")

        # Skip markets with hex/condition_id as id (domain Market rejects them)
        def _id_ok(m):
            sid = str(getattr(m, "id", "") or "").strip().lower()
            return bool(sid) and not sid.startswith("0x")

        domain_markets = []
        for m in db_markets:
            if not _id_ok(m):
                print(f"  Skipping market with condition_id-style id: {getattr(m, 'id', '?')[:20]}...")
                continue
            try:
                domain_markets.append(market_filter._db_to_domain(m))
            except Exception as e:
                print(f"  Skipping market (convert failed): {e}")
        if not domain_markets:
            print("No markets with numeric ids; DB may need canonicalization. Exiting.")
            return

    print("\n[2] Testing _enrich_context with pre-computed factors...")

    # Create a minimal context
    context = StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_category_exposure=Decimal("5000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.20"),
        ),
    )

    for market in domain_markets[:5]:  # Test up to 5 markets
        print(f"\n  Testing market: {market.id[:16]}...")

        # Load market data
        market_data = signal_engine._get_market_data(market)

        # Enrich context (should use pre-computed factors)
        enriched_context = signal_engine._enrich_context(market, market_data, context)

        # Check if factors were loaded
        if enriched_context.factor_scores is not None:
            factors = enriched_context.factor_scores
            print(f"    ✓ Factors loaded successfully")
            print(f"      - Liquidity factor: {factors.liquidity_factor}")
            print(f"      - Momentum factor: {factors.momentum_factor}")
            print(f"      - Composite score: {factors.composite_score}")

            # Check if these are pre-computed (they won't have Phase 2 factors)
            if factors.smart_money_factor is None and factors.whale_activity_factor is None:
                print(f"      ✓ Using pre-computed factors (no Phase 2 factors)")
            else:
                print(f"      ⚠️  Using fallback calculation (has Phase 2 factors)")
        else:
            print(f"    ✗ No factors loaded")

    print("\n" + "=" * 80)
    print("TEST COMPLETE")
    print("=" * 80)
    print("\nExpected behavior:")
    print("- Factors should be loaded from pre-computed data")
    print("- Phase 2 factors (smart_money, whale_activity) should be None")
    print("- Basic factors (liquidity, momentum, composite_score) should have values")


if __name__ == "__main__":
    main()
