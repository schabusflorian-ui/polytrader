#!/usr/bin/env python3
"""Diagnose orderbook collection failures by reason.

Runs one cycle with the same market list as the orderbook collector and records
each failure as outcome_not_in_db, orderbook_404, or error. Use this to find
the root cause of persistent failures (e.g. the same 85 every cycle).

Usage:
    # Same limit as production (200 markets)
    python scripts/diagnostic/diagnose_orderbook_failures.py

    # Quick run with fewer markets
    python scripts/diagnostic/diagnose_orderbook_failures.py --limit 50

    # Write full failure list to JSON
    python scripts/diagnostic/diagnose_orderbook_failures.py --output failures.json

Requires DATABASE_URL and CLOB API access (same as the collector).
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from datetime import datetime, timezone

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService
from polytrader.data.storage import MarketRepository, OutcomeRepository, get_database

logger = get_logger(__name__)


def get_markets_to_track(limit: int = 200):
    """Same logic as start_orderbook_collection._get_markets_to_track."""
    database = get_database()
    now = datetime.now(timezone.utc)
    current_markets = []

    with database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        markets = market_repo.list_open(limit=limit * 2)

        for market in markets:
            if market.end_date is not None and market.end_date <= now:
                continue
            outcomes = outcome_repo.get_by_market(market.id)
            if not outcomes:
                continue
            outcome_ids = [o.clob_token_id for o in outcomes if o.clob_token_id]
            if not outcome_ids:
                continue
            current_markets.append((market.id, market.question, outcome_ids))
            if len(current_markets) >= limit:
                break

    return current_markets


def main():
    setup_logging()
    parser = argparse.ArgumentParser(description="Diagnose orderbook failures by reason")
    parser.add_argument("--limit", type=int, default=200, help="Max markets (default 200)")
    parser.add_argument("--output", type=str, default="", help="Write failures to JSON file")
    parser.add_argument("--delay", type=float, default=0.07, help="Seconds between requests (default 0.07)")
    args = parser.parse_args()

    database = get_database()
    ingestion = OrderbookIngestionService(database)

    print("Loading market list (same as collector)...")
    markets = get_markets_to_track(limit=args.limit)
    total_pairs = sum(len(outcomes) for _, _, outcomes in markets)
    print(f"  Markets: {len(markets)}, Outcome pairs: {total_pairs}")

    counts = {"ok": 0, "outcome_not_in_db": 0, "orderbook_404": 0, "error": 0}
    failures = []  # list of {market_id, outcome_id, reason}

    print("Running one collection cycle (calling CLOB for each pair)...")
    start = time.perf_counter()
    for i, (market_id, _question, outcomes) in enumerate(markets):
        for outcome_id in outcomes:
            try:
                result = ingestion.ingest_snapshot(market_id, outcome_id)
                counts[result] = counts.get(result, 0) + 1
                if result != "ok":
                    failures.append({
                        "market_id": market_id,
                        "outcome_id": outcome_id[:32] + "..." if len(str(outcome_id)) > 32 else outcome_id,
                        "reason": result,
                    })
            except Exception as e:
                counts["error"] = counts.get("error", 0) + 1
                failures.append({
                    "market_id": market_id,
                    "outcome_id": outcome_id[:32] + "..." if len(str(outcome_id)) > 32 else outcome_id,
                    "reason": "error",
                    "error": str(e),
                })
            time.sleep(args.delay)
        if (i + 1) % 50 == 0:
            print(f"  ... {i + 1}/{len(markets)} markets")

    elapsed = time.perf_counter() - start
    print(f"\nDone in {elapsed:.1f}s\n")

    print("=" * 60)
    print("ROOT CAUSE BREAKDOWN")
    print("=" * 60)
    print(f"  ok:                  {counts['ok']}")
    print(f"  outcome_not_in_db:   {counts['outcome_not_in_db']}  (CLOB token not in outcomes table)")
    print(f"  orderbook_404:       {counts['orderbook_404']}  (CLOB API 404 — no orderbook for token)")
    print(f"  error:               {counts['error']}  (rate limit, 500, timeout, etc.)")
    print("=" * 60)

    if failures:
        dominant = max(
            ("outcome_not_in_db", counts["outcome_not_in_db"]),
            ("orderbook_404", counts["orderbook_404"]),
            ("error", counts["error"]),
            key=lambda x: x[1],
        )
        print(f"\nDominant root cause: {dominant[0]} ({dominant[1]} failures)")
        if args.output:
            out_path = Path(args.output)
            with open(out_path, "w") as f:
                json.dump({"summary": counts, "failures": failures}, f, indent=2)
            print(f"Full failure list written to {out_path}")
        else:
            print("\nFirst 10 failures:")
            for f in failures[:10]:
                print(f"  {f}")
    else:
        print("\nNo failures.")

    return 0 if counts["error"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
