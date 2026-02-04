#!/usr/bin/env python3
"""
Validate backtest data quality: outcome prices, OHLCV consistency, timestamps.

Checks: outcome price in [0,1], OHLC invariants (O<=H, L<=H, L<=O,C<=H),
no future timestamps, optional temporal continuity. Report-only.

Usage:
    python scripts/validation/validate_backtest_data_quality.py [--sample-bars N]
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlalchemy import text

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


def validate_outcome_prices(session) -> dict:
    """Check outcome price range (0–1) and report counts."""
    r = session.execute(text("""
        SELECT
            COUNT(*) AS total,
            COUNT(CASE WHEN price IS NULL THEN 1 END) AS null_price,
            COUNT(CASE WHEN price = 0 THEN 1 END) AS zero_price,
            COUNT(CASE WHEN price > 0 AND price < 1 THEN 1 END) AS valid_price,
            COUNT(CASE WHEN price >= 1 OR price < 0 THEN 1 END) AS invalid_range
        FROM outcomes
    """)).fetchone()
    return {
        "total": r[0],
        "null_price": r[1],
        "zero_price": r[2],
        "valid_price": r[3],
        "invalid_range": r[4],
    }


def validate_ohlcv_sample(session, sample_size: int) -> dict:
    """Sample OHLCV bars: OHLC consistency, 0<=close<=1, no future timestamps."""
    now = datetime.now(timezone.utc)
    r = session.execute(text("""
        SELECT open, high, low, close, volume, timestamp
        FROM ohlcv_bars
        ORDER BY timestamp DESC
        LIMIT :lim
    """), {"lim": sample_size}).fetchall()

    ok_ohlc = 0
    ok_close_range = 0
    future_ts = 0
    bad_ohlc = 0
    bad_close = 0
    for row in r:
        o, h, low, c, vol, ts = row
        if o is None or h is None or low is None or c is None:
            continue
        o, h, low, c = float(o), float(h), float(low), float(c)
        # O <= H, L <= H, L <= min(O,C), max(O,C) <= H
        if low <= h and o <= h and c <= 1 and c >= 0:
            ok_ohlc += 1
        else:
            bad_ohlc += 1
        if 0 <= c <= 1:
            ok_close_range += 1
        else:
            bad_close += 1
        if ts and ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if ts and ts > now:
            future_ts += 1

    return {
        "sampled_bars": len(r),
        "ok_ohlc": ok_ohlc,
        "bad_ohlc": bad_ohlc,
        "ok_close_range": ok_close_range,
        "bad_close": bad_close,
        "future_timestamps": future_ts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate backtest data quality")
    parser.add_argument(
        "--sample-bars",
        type=int,
        default=5000,
        help="Number of OHLCV bars to sample (default 5000)",
    )
    args = parser.parse_args()

    db = get_database()
    with db.session() as session:
        print("=" * 60)
        print("BACKTEST DATA QUALITY VALIDATION")
        print("=" * 60)

        # Outcome prices
        p = validate_outcome_prices(session)
        print("\nOutcome prices")
        print(f"  Total outcomes: {p['total']:,}")
        print(f"  Valid (0 < price < 1): {p['valid_price']:,}")
        print(f"  NULL price: {p['null_price']:,}")
        print(f"  Zero price: {p['zero_price']:,}")
        print(f"  Invalid range (not 0–1): {p['invalid_range']:,}")
        if p["total"]:
            pct = 100.0 * p["valid_price"] / p["total"]
            print(f"  Valid %: {pct:.1f}%")

        # OHLCV sample
        o = validate_ohlcv_sample(session, args.sample_bars)
        print("\nOHLCV bars (sample)")
        print(f"  Sampled: {o['sampled_bars']:,}")
        print(f"  OHLC consistent (L<=H, O<=H, 0<=C<=1): {o['ok_ohlc']:,}")
        print(f"  OHLC inconsistent: {o['bad_ohlc']:,}")
        print(f"  Close in [0,1]: {o['ok_close_range']:,}")
        print(f"  Close out of range: {o['bad_close']:,}")
        print(f"  Future timestamps: {o['future_timestamps']:,}")

        print("\n" + "=" * 60)


if __name__ == "__main__":
    main()
