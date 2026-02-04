#!/usr/bin/env python3
"""
Sync missing outcome price and clob_token_id from Gamma API.

Finds markets whose outcomes have NULL price, price=0, or NULL clob_token_id,
fetches fresh data from Gamma, and updates the database. Essential for
ClearWinDetection and strategies that need outcome prices / CLOB token IDs.

Usage:
    python scripts/sync_missing_outcome_data.py [--max-markets N] [--dry-run]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from decimal import Decimal

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.data.storage import get_database
from polytrader.data.storage.models import OutcomeModel
from polytrader.data.storage.repositories import OutcomeRepository

setup_logging()
logger = get_logger(__name__)


def get_market_ids_with_missing_outcome_data(session, max_markets: int | None) -> list[str]:
    """Return market IDs that have at least one outcome with missing price or clob_token_id."""
    q = session.query(OutcomeModel.market_id).filter(
        (OutcomeModel.price.is_(None))
        | (OutcomeModel.price == 0)
        | (OutcomeModel.clob_token_id.is_(None))
    ).distinct()
    if max_markets is not None:
        q = q.limit(max_markets)
    return [r[0] for r in q.all()]


def sync_market(
    session,
    market_id: str,
    condition_id: str | None,
    gamma_client: GammaClient,
    outcome_repo: OutcomeRepository,
) -> tuple[int, int]:
    """
    Fetch market from Gamma, match outcomes by index, update price and clob_token_id.
    Returns (updated_count, error_flag).
    """
    # Gamma get_market often expects condition_id for legacy markets; try both
    market_data = None
    for mid in (condition_id, market_id):
        if not mid:
            continue
        try:
            market_data = gamma_client.get_market(mid)
            if market_data:
                break
        except Exception as e:
            logger.debug("get_market_failed", market_id=mid, error=str(e))
            continue

    if not market_data:
        return 0, 1

    try:
        market = gamma_client.parse_market(market_data)
    except Exception as e:
        logger.warning("parse_market_failed", market_id=market_id, error=str(e))
        return 0, 1

    db_outcomes = outcome_repo.get_by_market(market_id)
    if not db_outcomes:
        return 0, 0

    # Match by index (Gamma and DB usually same order)
    parsed = list(market.outcomes) if market.outcomes else []
    updated = 0
    for i, db_outcome in enumerate(db_outcomes):
        if i >= len(parsed):
            break
        p = parsed[i]
        changed = False
        if (db_outcome.price is None or db_outcome.price == 0) and p.price and 0 < float(p.price) < 1:
            outcome_repo.update_price(db_outcome.id, Decimal(str(p.price)))
            changed = True
        p_clob = getattr(p, "clob_token_id", None)
        if not db_outcome.clob_token_id and p_clob:
            # Update clob_token_id via model (repository may not expose it)
            db_model = session.query(OutcomeModel).filter(OutcomeModel.id == db_outcome.id).first()
            if db_model:
                db_model.clob_token_id = p_clob
                changed = True
        if changed:
            updated += 1

    session.commit()
    return updated, 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync missing outcome prices and clob_token_id from Gamma API"
    )
    parser.add_argument(
        "--max-markets",
        type=int,
        default=None,
        help="Max number of markets to process (default: all)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only report how many markets would be synced",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.2,
        help="Seconds between API calls (default: 0.2)",
    )
    args = parser.parse_args()

    db = get_database()
    gamma_client = GammaClient()

    with db.session() as session:
        market_ids = get_market_ids_with_missing_outcome_data(session, args.max_markets)
        total = len(market_ids)
        if total == 0:
            print("No markets with missing outcome data (price or clob_token_id).")
            return

        if args.dry_run:
            print(f"Would sync {total} markets with missing outcome data.")
            return

        # Load condition_id for each market
        from polytrader.data.storage.models import MarketModel
        markets_by_id = {
            m.id: m for m in session.query(MarketModel).filter(
                MarketModel.id.in_(market_ids)
            ).all()
        }

        outcome_repo = OutcomeRepository(session)
        updated_total = 0
        failed = 0

        print(f"Syncing up to {total} markets...")
        for i, market_id in enumerate(market_ids, 1):
            market = markets_by_id.get(market_id)
            condition_id = getattr(market, "condition_id", None) if market else None
            try:
                n, err = sync_market(
                    session, market_id, condition_id, gamma_client, outcome_repo
                )
                updated_total += n
                if err:
                    failed += 1
            except Exception as e:
                failed += 1
                logger.warning("sync_market_failed", market_id=market_id, error=str(e))

            if i % 50 == 0:
                print(f"  Progress: {i}/{total} — outcomes updated: {updated_total}, failed: {failed}")

            time.sleep(args.delay)

        print(f"Done. Outcomes updated: {updated_total}, markets failed: {failed}")


if __name__ == "__main__":
    main()
