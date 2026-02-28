#!/usr/bin/env python3
"""Simulate resolution-monitor dataflow and count market_not_found rate.

Read-only: gets pending + open market IDs, then for each ID opens a new session,
resolves to DB id, and checks get(effective_id). Counts cases where effective_id
is not None but get(effective_id) is None (simulated market_not_found).
Uses DB only (no Gamma API). Run from repo root with DATABASE_URL or app config set.

Usage: python scripts/diagnostic/count_resolution_not_found.py
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure we can import from src
src_root = Path(__file__).resolve().parent.parent.parent / "src"
if str(src_root) not in sys.path:
    sys.path.insert(0, str(src_root))

from sqlalchemy import and_, or_

from polytrader.data.storage import MarketRepository, get_database
from polytrader.data.storage.models import MarketModel


def _get_pending_resolutions(db, lookback_days: int = 30) -> list[str]:
    """Replicate ResolutionMonitor.get_pending_resolutions using DB only (no Gamma)."""
    with db.session() as session:
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        markets = (
            session.query(MarketModel)
            .filter(
                and_(
                    MarketModel.status.in_(["closed", "resolved"]),
                    MarketModel.resolved_outcome_id.is_(None),
                    or_(
                        MarketModel.end_date >= cutoff_date,
                        MarketModel.updated_at >= cutoff_date,
                    ),
                )
            )
            .all()
        )
        return [m.id for m in markets if m.status != "resolved"]


def main() -> None:
    db = get_database()

    # Same inputs as resolution monitor flow (DB only)
    pending_market_ids = _get_pending_resolutions(db, lookback_days=30)

    with db.session() as session:
        market_repo = MarketRepository(session)
        open_markets = market_repo.list_open(limit=50)
        open_market_ids = [m.id for m in open_markets]

    market_ids = list(set(pending_market_ids + open_market_ids))
    total = len(market_ids)
    if total == 0:
        print("No market IDs to check (pending + open).")
        return

    not_found = 0
    for market_id in market_ids:
        # New session per ID to mirror replication/visibility effects
        with db.session() as session:
            market_repo = MarketRepository(session)
            effective_id = market_repo.resolve_to_db_market_id(market_id)
            if effective_id is None:
                continue
            db_market = market_repo.get(effective_id)
            if db_market is None:
                not_found += 1

    rate = (not_found / total * 100) if total else 0
    print("Resolution monitor simulated market_not_found rate")
    print("=" * 50)
    print(f"Total market IDs checked: {total:,}")
    print(f"Not found (effective_id set but get(effective_id) None): {not_found:,}")
    print(f"Rate: {rate:.2f}%")
    print("=" * 50)


if __name__ == "__main__":
    main()
