#!/usr/bin/env python3
"""
Validation script for Agent 07 (Market Efficiency) strategies and implementation.

Runs efficiency scorer, anti-arbitrage filter, and regime monitor on markets;
logs regime distribution and filtering stats for manual validation.

Usage:
  # With database (load open markets, score and filter):
  python scripts/validation/validate_agent07_efficiency.py

  # Dry run with sample size (no DB required if --sample 0):
  python scripts/validation/validate_agent07_efficiency.py --sample 0

  # Limit number of markets to score (default 50):
  python scripts/validation/validate_agent07_efficiency.py --max-markets 20

  # Run filter and show how many would be excluded:
  python scripts/validation/validate_agent07_efficiency.py --run-filter

Validation (from AGENT_07_MARKET_EFFICIENCY.md):
- Manually verify bot detection on known bot-dominated markets (e.g. high-volume
  crypto, tight spreads): expect high bot_activity_score / BOT_DOMINATED.
- Backtest: strategies should avoid unprofitable (efficient) markets when
  max_efficiency_score and filter_arbitrage_markets are enabled.
- Live: filtered markets should be more profitable; monitor regime distribution
  via log_market_regimes() in trading loop.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

# Add project root
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Optional: avoid loading DB if not needed
def _import_agent07_components():
    from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
    from polytrader.signals.polymarket.market_efficiency_scorer import (
        MarketEfficiencyScorer,
        MarketRegime,
)
    from polytrader.signals.polymarket.anti_arbitrage_filter import AntiArbitrageFilter
    from polytrader.observability.market_regime_monitor import MarketRegimeMonitor
    return Market, MarketStatus, MarketType, MarketEfficiencyScorer, MarketRegime, AntiArbitrageFilter, MarketRegimeMonitor


def _make_mock_markets(n: int):
    """Build a small list of mock markets for dry-run validation."""
    Market, MarketStatus, MarketType, *_ = _import_agent07_components()
    markets = []
    for i in range(n):
        vol = Decimal("10000") if i % 2 == 0 else Decimal("600000")
        markets.append(
            Market(
                id=f"mock_agent07_{i}",
                slug=f"mock-{i}",
                question=f"Mock market {i}?",
                status=MarketStatus.OPEN,
                market_type=MarketType.BINARY,
                volume_24h=vol,
                liquidity=Decimal("20000"),
                category="crypto" if i % 3 == 0 else "politics",
            )
        )
    return markets


def _load_markets_from_db(limit: int):
    """Load open markets from database (if available)."""
    try:
        from polytrader.data.storage import get_database, MarketRepository
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
        db = get_database()
        with db.session() as session:
            repo = MarketRepository(session)
            db_markets = repo.list_open(limit=limit)
            markets = []
            for m in db_markets:
                markets.append(
                    Market(
                        id=m.id,
                        slug=getattr(m, "slug", None),
                        question=m.question,
                        description=getattr(m, "description", None),
                        category=getattr(m, "category", None),
                        status=MarketStatus(getattr(m, "status", "open")),
                        market_type=MarketType(m.market_type) if getattr(m, "market_type", None) else MarketType.BINARY,
                        start_date=getattr(m, "start_date", None),
                        end_date=getattr(m, "end_date", None),
                        resolution_date=getattr(m, "resolution_date", None),
                        resolved_outcome_id=getattr(m, "resolved_outcome_id", None),
                        volume_total=getattr(m, "volume_total", Decimal("0")) or Decimal("0"),
                        volume_24h=getattr(m, "volume_24h", Decimal("0")) or Decimal("0"),
                        liquidity=getattr(m, "liquidity", Decimal("0")) or Decimal("0"),
                    )
                )
            return markets
    except Exception as e:
        print(f"Could not load DB markets: {e}")
        return None


def run_validation(
    max_markets: int = 50,
    sample_only: bool = False,
    run_filter: bool = False,
) -> None:
    """Run Agent 07 efficiency validation and print stats."""
    (
        Market,
        MarketStatus,
        MarketType,
        MarketEfficiencyScorer,
        MarketRegime,
        AntiArbitrageFilter,
        MarketRegimeMonitor,
    ) = _import_agent07_components()

    if sample_only or max_markets == 0:
        markets = _make_mock_markets(min(5, max_markets) if max_markets else 5)
        print("Using mock markets (no database).")
    else:
        markets = _load_markets_from_db(max_markets)
        if not markets:
            markets = _make_mock_markets(5)
            print("Database not available; using mock markets.")
        else:
            print(f"Loaded {len(markets)} markets from database.")

    if not markets:
        print("No markets to validate.")
        return

    scorer = MarketEfficiencyScorer()
    arb = AntiArbitrageFilter()
    monitor = MarketRegimeMonitor()

    efficiency_scores = {}
    regime_counts = defaultdict(int)
    skipped_arbitrage = 0
    skipped_efficiency = 0

    for m in markets:
        # Anti-arbitrage quick check
        if arb.is_arbitrage_dominated(m):
            skipped_arbitrage += 1
            continue
        score = scorer.calculate_efficiency_score(m)
        efficiency_scores[m.id] = score
        regime_counts[score.regime.value] += 1
        if score.efficiency_score > 0.7:
            skipped_efficiency += 1
        monitor.detect_regime_changes(m.id, score.regime)

    # Regime distribution
    monitor.log_market_regimes(markets, efficiency_scores=efficiency_scores)

    total = len(markets)
    scored = len(efficiency_scores)
    print("\n--- Agent 07 validation summary ---")
    print(f"Markets considered: {total}")
    print(f"Scored (not arbitrage-skipped): {scored}")
    print(f"Skipped by arbitrage filter: {skipped_arbitrage}")
    print(f"Would skip by efficiency (>0.7): {skipped_efficiency}")
    print("Regime distribution:")
    for regime_name, count in sorted(regime_counts.items()):
        pct = (count / scored * 100) if scored else 0
        print(f"  {regime_name}: {count} ({pct:.1f}%)")

    if run_filter:
        try:
            from polytrader.signals.polymarket.market_filter import MarketFilter
            from polytrader.data.storage import get_database
            db = get_database()
            mf = MarketFilter(database=db, use_efficiency_filter=True)
            filtered = mf.filter_markets(
                limit=max_markets * 2,
                max_efficiency_score=0.7,
                filter_arbitrage_markets=True,
            )
            print(f"\nFilter result: {len(filtered)} markets passed (max_efficiency_score=0.7, filter_arbitrage_markets=True).")
        except Exception as e:
            print(f"\nFilter run failed: {e}")

    print("\nDone. Use this script to validate bot detection on known bot-dominated markets and to check regime distribution.")


def main():
    parser = argparse.ArgumentParser(description="Validate Agent 07 (Market Efficiency) implementation.")
    parser.add_argument("--max-markets", type=int, default=50, help="Max markets to load and score (default 50).")
    parser.add_argument("--sample", type=int, default=None, metavar="N", help="Use N mock markets only (0 = 5 mocks, no DB).")
    parser.add_argument("--run-filter", action="store_true", help="Run MarketFilter.filter_markets and print count.")
    args = parser.parse_args()

    sample_only = args.sample is not None and args.sample == 0
    max_markets = args.max_markets if args.sample is None else args.sample

    run_validation(max_markets=max_markets, sample_only=sample_only, run_filter=args.run_filter)


if __name__ == "__main__":
    main()
