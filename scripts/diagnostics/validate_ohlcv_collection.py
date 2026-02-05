#!/usr/bin/env python3
"""
Validate OHLCV collection pipeline for Railway.

Goal: Testing to ensure we collect OHLCV data on Railway. Run against the Railway DB
(e.g. railway run or DATABASE_URL from Railway) to verify each step: markets, subscription
list, outcome resolution; optionally run WebSocket for ~90s to confirm price updates.

Usage:
    # Against Railway DB (subscription list + batch resolution, no WebSocket)
    railway run python scripts/diagnostics/validate_ohlcv_collection.py
    # or: DATABASE_URL="postgres://..." python scripts/diagnostics/validate_ohlcv_collection.py

    # With 90s live WebSocket (confirm price updates reach the pipeline)
    railway run python scripts/diagnostics/validate_ohlcv_collection.py --live 90

Exit: 0 if Phase 1 passes (markets found, subscription list non-empty, sample keys resolve); non-zero otherwise.
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from polytrader.data.storage import get_database, OutcomeModel
from polytrader.data.ingestion import RealtimeIngestionService
from sqlalchemy import or_


def diagnose_active_markets() -> None:
    """
    Print raw DB counts to diagnose why _get_active_markets returns 0.
    Run: railway run python scripts/diagnostics/validate_ohlcv_collection.py --diagnose
    """
    from sqlalchemy import text

    db = get_database()
    with db.session() as session:
        total_markets = session.execute(text("SELECT COUNT(*) FROM markets")).scalar() or 0
        open_markets = session.execute(text("SELECT COUNT(*) FROM markets WHERE status = 'open'")).scalar() or 0
        outcomes_with_clob = session.execute(
            text("SELECT COUNT(*) FROM outcomes WHERE clob_token_id IS NOT NULL")
        ).scalar() or 0
        # Row count (open market + outcome with clob_token_id) before liquidity filter
        open_with_clob = session.execute(text("""
            SELECT COUNT(*) FROM (
                SELECT 1 FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                WHERE m.status = 'open' AND o.clob_token_id IS NOT NULL
            ) x
        """)).scalar() or 0
        liquidity_ge_500 = session.execute(text("""
            SELECT COUNT(*) FROM markets
            WHERE status = 'open' AND COALESCE(liquidity, 0) >= 500
        """)).scalar() or 0
        volume_gt_0 = session.execute(text("""
            SELECT COUNT(*) FROM markets
            WHERE status = 'open' AND COALESCE(volume_24h, 0) > 0
        """)).scalar() or 0
        # Sample liquidity/volume for open markets
        sample = session.execute(text("""
            SELECT id, COALESCE(liquidity, 0) AS liq, COALESCE(volume_24h, 0) AS vol
            FROM markets WHERE status = 'open' LIMIT 5
        """)).fetchall()

    print("Diagnostic: why OHLCV/orderbook active list might be 0")
    print("  total markets: %s" % total_markets)
    print("  open markets: %s" % open_markets)
    print("  outcomes with clob_token_id: %s" % outcomes_with_clob)
    print("  open markets with at least one outcome having clob_token_id: %s" % open_with_clob)
    print("  open markets with liquidity >= 500: %s" % liquidity_ge_500)
    print("  open markets with volume_24h > 0: %s" % volume_gt_0)
    print("  _get_active_markets requires (liquidity >= 500 OR volume_24h > 0); without that, list is 0.")
    if sample:
        print("  sample open markets (liquidity, volume_24h):")
        for row in sample:
            print("    %s liquidity=%s volume_24h=%s" % (row[0], row[1], row[2]))
    if open_with_clob > 0 and liquidity_ge_500 == 0 and volume_gt_0 == 0:
        print("\n  -> Likely cause: discovery has not populated liquidity/volume_24h yet.")
        print("  -> Fix: unified collection uses a fallback (no liquidity filter) when strict filter returns 0.")


def phase1_db_and_subscription(limit: int = 5) -> tuple[bool, list, list]:
    """
    Phase 1: Check DB, _get_active_markets query, subscription list, batch resolution.
    Returns (ok, market_outcomes, subscription_list). Uses same query as start_unified_collection.
    """
    from sqlalchemy import text

    db = get_database()
    market_outcomes: list[tuple[str, str, str]] = []
    with db.session() as session:
        query = text("""
            SELECT DISTINCT m.id, m.slug, m.liquidity, m.volume_24h, o.id as outcome_id, o.clob_token_id
            FROM markets m
            JOIN outcomes o ON o.market_id = m.id
            WHERE m.status = 'open'
            AND o.clob_token_id IS NOT NULL
            AND (
                COALESCE(m.liquidity, 0) >= :min_liquidity
                OR COALESCE(m.volume_24h, 0) > :min_volume
            )
            ORDER BY m.volume_24h DESC NULLS LAST, m.liquidity DESC NULLS LAST
        """)
        if limit > 0:
            query = text(str(query) + " LIMIT %d" % limit)
        result = session.execute(query, {"min_liquidity": 500, "min_volume": 0})
        for row in result:
            market_outcomes.append((row.id, row.outcome_id, str(row.clob_token_id)))

    if not market_outcomes:
        print("Phase 1 FAIL: No markets/outcomes from _get_active_markets(limit=%s)." % limit)
        print("  -> Run market discovery; check volume_24h and liquidity in DB.")
        print("  -> Run with --diagnose to see raw counts.")
        return False, [], []

    subscription_list = [(m, ct) for m, _o, ct in market_outcomes]
    print("Phase 1: DB and subscription")
    print("  market_outcomes (3-tuples): %s" % len(market_outcomes))
    print("  subscription_list (market_id, clob_token_id): %s" % len(subscription_list))
    for i, (m, o, ct) in enumerate(market_outcomes[:3]):
        print("    [%s] market_id=%s outcome_id=%s clob_token_id=%s..." % (i, m, o, (str(ct)[:20] + "..." if len(str(ct)) > 20 else ct)))

    # Batch resolution: keys = clob_token_ids and outcome ids from first N
    keys = []
    for m, o, ct in market_outcomes[:limit]:
        keys.append(str(ct))
        keys.append(str(o))
    keys = list(dict.fromkeys(keys))  # unique, preserve order

    with db.session() as session:
        outcomes_list = (
            session.query(OutcomeModel)
            .filter(or_(OutcomeModel.id.in_(keys), OutcomeModel.clob_token_id.in_(keys)))
            .all()
        )
        outcomes_by_key = {}
        for o in outcomes_list:
            outcomes_by_key[o.id] = o
            if o.clob_token_id:
                outcomes_by_key[str(o.clob_token_id)] = o

        resolved = sum(1 for k in keys if outcomes_by_key.get(str(k)))
        missing = [k for k in keys if not outcomes_by_key.get(str(k))]
        print("  batch resolution: %s keys -> %s resolved" % (len(keys), resolved))
        if missing:
            print("  WARN: unresolved keys (first 5): %s" % missing[:5])
            print("  -> Check outcomes.id vs outcomes.clob_token_id on Railway.")
        else:
            print("  OK: all sample keys resolve to outcomes.")
    ok = len(market_outcomes) > 0 and len(subscription_list) > 0 and (not missing or resolved > 0)
    return ok, market_outcomes, subscription_list


async def phase2_live(subscription_list: list, duration_seconds: int = 90) -> int:
    """
    Phase 2: Run WebSocket for duration_seconds, count price updates.
    Returns count of price updates received.
    """
    db = get_database()
    ingestion = RealtimeIngestionService(db)
    count = 0
    last_payloads = []

    async def on_price(data: dict):
        nonlocal count, last_payloads
        outcome_id = data.get("asset") or data.get("asset_id") or data.get("outcome_id") or data.get("token_id")
        price = data.get("price")
        if price is None and data.get("price_changes"):
            pc = data["price_changes"][0]
            price = pc.get("price")
            if not outcome_id:
                outcome_id = pc.get("asset_id")
        if outcome_id is not None and price is not None:
            count += 1
            if len(last_payloads) < 3:
                last_payloads.append({"outcome_id": outcome_id, "price": price})

    await ingestion.start(market_outcomes=subscription_list, on_price_update=on_price)
    await asyncio.sleep(duration_seconds)
    # Stop: ingestion has a running task; we don't have a public stop, so we just return after sleep
    return count


def main():
    ap = argparse.ArgumentParser(description="Validate OHLCV collection (Railway).")
    ap.add_argument("--live", type=int, default=0, metavar="SECS", help="Run WebSocket for SECS seconds (e.g. 90).")
    ap.add_argument("--limit", type=int, default=5, help="Number of market outcomes to use (default 5).")
    ap.add_argument("--diagnose", action="store_true", help="Print raw DB counts and exit (no Phase 1/2).")
    args = ap.parse_args()

    if args.diagnose:
        diagnose_active_markets()
        return 0

    print("Validate OHLCV collection (Railway)")
    print("=" * 50)

    ok, market_outcomes, subscription_list = phase1_db_and_subscription(limit=args.limit)
    if not ok:
        print("\nResult: FAIL (Phase 1)")
        return 1

    if args.live > 0 and subscription_list:
        print("\nPhase 2: Live WebSocket (%s s)" % args.live)
        try:
            n = asyncio.run(phase2_live(subscription_list, duration_seconds=args.live))
            print("  Received %s price updates." % n)
            if n == 0:
                print("  -> Check subscription format (CLOB token IDs) and Polymarket WebSocket.")
            else:
                print("  OK: price updates are reaching the pipeline.")
        except Exception as e:
            print("  ERROR: %s" % e)
            return 1

    print("\nResult: PASS (Phase 1)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
