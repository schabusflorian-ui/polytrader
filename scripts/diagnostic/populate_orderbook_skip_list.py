#!/usr/bin/env python3
"""Populate orderbook_skip_list from one collection cycle (orderbook_404 only).

Runs the same market list and ingestion as the collector; inserts every
(market_id, clob_token_id) that returns orderbook_404 into orderbook_skip_list
so the collector skips them on the next run (and after restarts).

Run migration 075 first: python scripts/core/run/run_migrations.py

Usage:
    python scripts/diagnostic/populate_orderbook_skip_list.py --limit 200
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from sqlalchemy import text

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService
from polytrader.data.storage import MarketRepository, OutcomeRepository, get_database

logger = get_logger(__name__)


def get_markets_to_track(limit: int = 200):
    """Same logic as start_orderbook_collection._get_markets_to_track."""
    from datetime import datetime, timezone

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
    parser = argparse.ArgumentParser(description="Populate orderbook_skip_list from 404s")
    parser.add_argument("--limit", type=int, default=200, help="Max markets (default 200)")
    parser.add_argument("--delay", type=float, default=0.07, help="Seconds between requests")
    parser.add_argument("--dry-run", action="store_true", help="Only report 404s, do not insert")
    args = parser.parse_args()

    database = get_database()
    ingestion = OrderbookIngestionService(database)

    print("Loading market list...")
    markets = get_markets_to_track(limit=args.limit)
    total = sum(len(o) for _, _, o in markets)
    print(f"  Markets: {len(markets)}, Pairs: {total}")

    cycle_404_pairs: list[tuple[str, str]] = []
    for i, (market_id, _q, outcomes) in enumerate(markets):
        for clob_token_id in outcomes:
            result = ingestion.ingest_snapshot(market_id, clob_token_id)
            if result == "orderbook_404":
                cycle_404_pairs.append((market_id, clob_token_id))
            time.sleep(args.delay)
        if (i + 1) % 50 == 0:
            print(f"  ... {i + 1}/{len(markets)} markets")

    print(f"\nFound {len(cycle_404_pairs)} orderbook_404 pairs.")
    if not cycle_404_pairs:
        print("Nothing to add to orderbook_skip_list.")
        return 0

    if args.dry_run:
        print("Dry run: not inserting. Run without --dry-run to populate.")
        return 0

    try:
        with database.session() as session:
            for market_id, clob_token_id in cycle_404_pairs:
                session.execute(
                    text(
                        """
                        INSERT INTO orderbook_skip_list (market_id, clob_token_id, reason)
                        VALUES (:market_id, :clob_token_id, 'orderbook_404')
                        ON CONFLICT (market_id, clob_token_id) DO NOTHING
                        """
                    ),
                    {"market_id": market_id, "clob_token_id": clob_token_id},
                )
            session.commit()
        print(f"Inserted {len(cycle_404_pairs)} rows into orderbook_skip_list (duplicates skipped).")
    except Exception as e:
        logger.error("populate_orderbook_skip_list_failed", error=str(e))
        print(f"Error: {e}. Run migration 075 first.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
