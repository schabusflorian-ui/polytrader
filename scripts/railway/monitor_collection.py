#!/usr/bin/env python3
"""
Monitor OHLCV and orderbook collection after Railway redeploy.

Run this and paste the output so we can verify:
- API is up and DB has volume_24h (markets endpoint works)
- Markets and outcomes are populated (discovery ran)
- Optionally: orderbook_snapshots and ohlcv_bars counts (if DATABASE_URL is set)

Usage:
    # API only (no DB access needed)
    python scripts/railway/monitor_collection.py --api-url https://YOUR-API.railway.app

    # With DB (to see orderbook/OHLCV row counts)
    DATABASE_URL="postgres://..." python scripts/railway/monitor_collection.py --api-url https://YOUR-API.railway.app

    # Poll every 90s for 5 iterations
    python scripts/railway/monitor_collection.py --api-url https://YOUR-API.railway.app --poll 90 --iterations 5
"""

import argparse
import os
import sys
from datetime import datetime, timezone
from typing import Optional

try:
    import httpx
except ImportError:
    print("Install httpx: pip install httpx")
    sys.exit(1)


def check_api(api_url: str, timeout: float = 15.0) -> dict:
    """Hit health and data endpoints. Returns a dict of results."""
    base = api_url.rstrip("/")
    # Ensure we have /api if the app mounts at /api
    if "/api" not in base:
        base_health = base
        base_data = base
    else:
        base_health = base
        base_data = base

    out = {
        "live": None,
        "health": None,
        "markets_count": None,
        "markets_error": None,
        "health_error": None,
    }

    # Live
    try:
        r = httpx.get(f"{base_health}/health/live", timeout=timeout)
        out["live"] = r.status_code == 200
    except Exception as e:
        out["health_error"] = str(e)
        return out

    # Full health
    try:
        r = httpx.get(f"{base_health}/health", timeout=timeout)
        out["health"] = r.json() if r.status_code == 200 else None
        if r.status_code != 200:
            out["health_error"] = f"status {r.status_code}"
    except Exception as e:
        out["health_error"] = out["health_error"] or str(e)

    # Markets (proves DB has markets and volume_24h column)
    try:
        r = httpx.get(f"{base_data}/data/markets?limit=1000", timeout=timeout)
        if r.status_code == 200:
            data = r.json()
            out["markets_count"] = len(data) if isinstance(data, list) else 0
        else:
            out["markets_error"] = f"status {r.status_code} body={r.text[:200]}"
    except Exception as e:
        out["markets_error"] = str(e)

    return out


def check_db(database_url: Optional[str]) -> Optional[dict]:
    """If DATABASE_URL set, run schema + count queries."""
    if not database_url:
        return None
    try:
        import sqlalchemy
        from sqlalchemy import text
    except ImportError:
        return {"error": "sqlalchemy not installed"}

    url = database_url
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)

    schema_error = None
    try:
        engine = sqlalchemy.create_engine(url)
        with engine.connect() as conn:
            # Schema: volume_24h exists?
            try:
                r = conn.execute(text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'markets' AND column_name = 'volume_24h'"
                ))
                has_volume_24h = r.fetchone() is not None
            except Exception as e:
                has_volume_24h = False
                schema_error = str(e)

            # Counts
            counts = {}
            for name, sql in [
                ("markets", "SELECT COUNT(*) FROM markets"),
                ("outcomes_with_clob", "SELECT COUNT(*) FROM outcomes WHERE clob_token_id IS NOT NULL"),
                ("orderbook_snapshots", "SELECT COUNT(*) FROM orderbook_snapshots"),
                ("ohlcv_bars", "SELECT COUNT(*) FROM ohlcv_bars"),
            ]:
                try:
                    r = conn.execute(text(sql))
                    counts[name] = r.scalar()
                except Exception as e:
                    counts[name] = f"error: {e}"

        return {
            "volume_24h_column": has_volume_24h,
            "schema_error": schema_error,
            "counts": counts,
        }
    except Exception as e:
        return {"error": str(e)}


def main():
    parser = argparse.ArgumentParser(description="Monitor collection after Railway redeploy")
    parser.add_argument("--api-url", required=True, help="Base API URL (e.g. https://your-api.railway.app)")
    parser.add_argument("--poll", type=float, default=0, help="Poll interval seconds (0 = single run)")
    parser.add_argument("--iterations", type=int, default=1, help="Number of iterations when polling")
    parser.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout")
    args = parser.parse_args()

    api_url = args.api_url.rstrip("/")
    # Use as-is (e.g. https://your-app.railway.app or https://your-app.railway.app/api)
    api_url_data = api_url

    db_url = os.environ.get("DATABASE_URL")

    iteration = 0
    while iteration < args.iterations:
        iteration += 1
        if args.iterations > 1:
            print(f"\n{'='*60}")
            print(f"Check {iteration}/{args.iterations} at {datetime.now(timezone.utc).isoformat()}Z")
            print("="*60)

        api_result = check_api(api_url_data, timeout=args.timeout)

        print("\n--- API ---")
        print(f"  /health/live:  {'OK' if api_result['live'] else 'FAIL'}")
        if api_result["health_error"]:
            print(f"  health error: {api_result['health_error']}")
        if api_result["health"]:
            db_status = (api_result["health"].get("components") or {}).get("database", "?")
            print(f"  /health DB:    {db_status}")
        if api_result["markets_error"]:
            print(f"  /data/markets: FAIL - {api_result['markets_error']}")
        else:
            print(f"  /data/markets: {api_result['markets_count']} markets returned (max 1000)")

        db_result = check_db(db_url)
        print("\n--- Database (from DATABASE_URL) ---")
        if db_result is None:
            print("  (Set DATABASE_URL to see counts and schema)")
        elif "error" in db_result:
            print(f"  Error: {db_result['error']}")
        else:
            print(f"  markets.volume_24h column: {'yes' if db_result.get('volume_24h_column') else 'NO'}")
            for k, v in (db_result.get("counts") or {}).items():
                print(f"  {k}: {v}")

        print()
        if args.poll <= 0 or iteration >= args.iterations:
            break
        import time
        time.sleep(args.poll)

    return 0


if __name__ == "__main__":
    sys.exit(main())
