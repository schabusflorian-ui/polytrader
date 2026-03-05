#!/usr/bin/env python3
"""
Re-sync market outcomes (price + clob_token_id) from Gamma API.

Use this to fix positions where outcome.price is NULL in the DB, causing
position_price_update.py to fall back to entry_price for exposure calculations.
Typical cause: CLOB token ID mismatch (API returns 400 "Invalid token id"),
which prevents live price fetches and leaves outcome.price unpopulated.

Usage:
    python scripts/data/sync_market_outcomes.py 1466014 561829
    railway run --service "data-collection" python scripts/data/sync_market_outcomes.py 1466014 561829
"""

import sys

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.polymarket import GammaClient
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import OutcomeRepository

setup_logging()
logger = get_logger(__name__)


def sync_market_outcomes(market_ids: list[str]) -> None:
    gamma = GammaClient()
    db = get_database()

    try:
        for market_id in market_ids:
            print(f"\nMarket {market_id}:")
            try:
                outcomes_data = gamma.get_market_outcomes(market_id)

                if not outcomes_data:
                    print(f"  WARNING: No outcomes returned from Gamma API")
                    continue

                with db.session() as session:
                    outcome_repo = OutcomeRepository(session)
                    synced = 0
                    for od in outcomes_data:
                        outcome = gamma.parse_outcome(od, market_id)
                        outcome_repo.upsert(outcome)
                        synced += 1
                        print(
                            f"  {od.get('name', '?'):10s}  price={od.get('price', 'None'):<8}  token={str(od.get('clobTokenId', 'None'))[:20]}..."
                        )
                    session.commit()

                print(f"  Synced {synced} outcomes OK")
                logger.info("market_outcomes_synced", market_id=market_id, count=synced)

            except Exception as e:
                print(f"  ERROR: {e}")
                logger.error("market_outcome_sync_failed", market_id=market_id, error=str(e), exc_info=True)

    finally:
        gamma.close()


def main() -> None:
    market_ids = sys.argv[1:]
    if not market_ids:
        print("Usage: python scripts/data/sync_market_outcomes.py <market_id> [market_id ...]")
        print("Example: python scripts/data/sync_market_outcomes.py 1466014 561829")
        sys.exit(1)

    print(f"Syncing outcomes for {len(market_ids)} market(s): {', '.join(market_ids)}")
    sync_market_outcomes(market_ids)
    print("\nDone. Position price updater will pick up new prices on the next cycle (~60s).")


if __name__ == "__main__":
    main()
