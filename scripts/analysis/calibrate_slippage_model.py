#!/usr/bin/env python3
"""
Calibrate slippage model from empirical paper trade data.

Joins paper trade fill prices with the nearest orderbook snapshot to compute
actual slippage distribution. Compares to current 20bps default and outputs
a recommendation.

Usage:
    python scripts/analysis/calibrate_slippage_model.py
    python scripts/analysis/calibrate_slippage_model.py --lookback-days 30
    python scripts/analysis/calibrate_slippage_model.py --max-snapshot-age 120
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

_project_root = Path(__file__).resolve().parent.parent.parent
_src = _project_root / "src"
sys.path.insert(0, str(_project_root))
sys.path.insert(0, str(_src))

from sqlalchemy import create_engine, text

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# Current defaults for comparison
CURRENT_BACKTEST_SLIPPAGE_BPS = 20
CURRENT_PAPER_SLIPPAGE_BPS = 10
MIN_TRADES_FOR_CALIBRATION = 50


def _get_engine():
    """Use DATABASE_URL from env if set; else SQLite at project root."""
    url = os.environ.get("DATABASE_URL")
    if url:
        return create_engine(url)
    db_path = _project_root / "polytrader.db"
    return create_engine(f"sqlite:///{db_path}")


def _is_postgres(engine) -> bool:
    return "postgresql" in (engine.url.drivername or "")


def compute_slippage_bps(
    fill_price: Decimal,
    expected_price: Decimal,
    side: str,
) -> Optional[float]:
    """Compute slippage in basis points.

    Convention: positive = worse than expected (consistent with SlippageTracker).
    BUY: paid more than expected is bad.
    SELL: received less than expected is bad.
    """
    if expected_price <= 0:
        return None

    if side.upper() == "BUY":
        return float((fill_price - expected_price) / expected_price * 10000)
    else:
        return float(-(fill_price - expected_price) / expected_price * 10000)


def get_size_bucket(quantity: Decimal) -> str:
    """Categorize trade size into buckets."""
    q = float(quantity)
    if q < 100:
        return "small (<100)"
    elif q < 1000:
        return "medium (100-1K)"
    elif q < 10000:
        return "large (1K-10K)"
    else:
        return "xlarge (10K+)"


def fetch_trade_orderbook_pairs(engine, lookback_days: int, max_snapshot_age_seconds: int):
    """Fetch trades joined with their nearest orderbook snapshot."""
    is_pg = _is_postgres(engine)
    since = datetime.now(timezone.utc) - timedelta(days=lookback_days)

    if is_pg:
        # PostgreSQL: use LATERAL join for efficient nearest-snapshot lookup
        query = text("""
            SELECT
                t.id AS trade_id,
                t.market_id,
                t.outcome_id,
                t.side,
                t.quantity,
                t.price AS fill_price,
                t.timestamp AS trade_time,
                t.strategy_id,
                ob.best_bid_price,
                ob.best_ask_price,
                ob.midpoint,
                ob.spread,
                ob.timestamp AS snapshot_time,
                EXTRACT(EPOCH FROM (t.timestamp - ob.timestamp)) AS time_delta_seconds
            FROM trades t
            JOIN LATERAL (
                SELECT *
                FROM orderbook_snapshots obs
                WHERE obs.market_id = t.market_id
                  AND obs.outcome_id = t.outcome_id
                  AND obs.timestamp BETWEEN t.timestamp - make_interval(secs => :max_age)
                                        AND t.timestamp + make_interval(secs => :max_age)
                ORDER BY ABS(EXTRACT(EPOCH FROM (obs.timestamp - t.timestamp)))
                LIMIT 1
            ) ob ON true
            WHERE t.market_id IS NOT NULL
              AND t.price > 0
              AND t.timestamp >= :since
            ORDER BY t.timestamp DESC
        """)
    else:
        # SQLite fallback: subquery approach
        query = text("""
            SELECT
                t.id AS trade_id,
                t.market_id,
                t.outcome_id,
                t.side,
                t.quantity,
                t.price AS fill_price,
                t.timestamp AS trade_time,
                t.strategy_id,
                ob.best_bid_price,
                ob.best_ask_price,
                ob.midpoint,
                ob.spread,
                ob.timestamp AS snapshot_time,
                ABS(julianday(t.timestamp) - julianday(ob.timestamp)) * 86400 AS time_delta_seconds
            FROM trades t
            INNER JOIN orderbook_snapshots ob ON (
                ob.market_id = t.market_id
                AND ob.outcome_id = t.outcome_id
                AND ob.id = (
                    SELECT obs.id
                    FROM orderbook_snapshots obs
                    WHERE obs.market_id = t.market_id
                      AND obs.outcome_id = t.outcome_id
                      AND ABS(julianday(obs.timestamp) - julianday(t.timestamp)) * 86400 <= :max_age
                    ORDER BY ABS(julianday(obs.timestamp) - julianday(t.timestamp))
                    LIMIT 1
                )
            )
            WHERE t.market_id IS NOT NULL
              AND t.price > 0
              AND t.timestamp >= :since
            ORDER BY t.timestamp DESC
        """)

    with engine.connect() as conn:
        result = conn.execute(
            query,
            {"max_age": max_snapshot_age_seconds, "since": since},
        )
        return result.fetchall()


def count_total_trades(engine, lookback_days: int) -> int:
    """Count total trades in the lookback window."""
    since = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    query = text("""
        SELECT COUNT(*) FROM trades
        WHERE market_id IS NOT NULL AND price > 0 AND timestamp >= :since
    """)
    with engine.connect() as conn:
        result = conn.execute(query, {"since": since})
        return result.scalar() or 0


def compute_percentile(values: list[float], percentile: float) -> float:
    """Compute percentile from sorted values."""
    if not values:
        return 0.0
    sorted_vals = sorted(values)
    idx = int(len(sorted_vals) * percentile / 100.0)
    idx = min(idx, len(sorted_vals) - 1)
    return sorted_vals[idx]


def run_calibration(
    lookback_days: int = 90,
    max_snapshot_age_seconds: int = 60,
) -> dict:
    """Run slippage calibration analysis.

    Returns a dict with calibration results.
    """
    engine = _get_engine()
    logger.info(
        "calibration_started",
        lookback_days=lookback_days,
        max_snapshot_age_seconds=max_snapshot_age_seconds,
    )

    # Count total trades
    total_trades = count_total_trades(engine, lookback_days)
    logger.info("total_trades_in_window", count=total_trades)

    # Fetch matched pairs
    rows = fetch_trade_orderbook_pairs(engine, lookback_days, max_snapshot_age_seconds)
    matched_count = len(rows)
    unmatched_count = total_trades - matched_count

    logger.info(
        "trade_orderbook_matching",
        matched=matched_count,
        unmatched=unmatched_count,
        match_rate=f"{matched_count / total_trades * 100:.1f}%" if total_trades > 0 else "N/A",
    )

    if matched_count < MIN_TRADES_FOR_CALIBRATION:
        logger.warning(
            "insufficient_data_for_calibration",
            matched=matched_count,
            minimum_required=MIN_TRADES_FOR_CALIBRATION,
            message="Not enough matched trades for reliable calibration. "
            "Ensure orderbook snapshots are being stored at trade time.",
        )
        return {
            "status": "insufficient_data",
            "matched_trades": matched_count,
            "total_trades": total_trades,
            "minimum_required": MIN_TRADES_FOR_CALIBRATION,
        }

    # Compute slippage for each trade
    all_slippage: list[float] = []
    by_side: dict[str, list[float]] = {"BUY": [], "SELL": []}
    by_size: dict[str, list[float]] = {}
    by_strategy: dict[str, list[float]] = {}
    stale_snapshots = 0

    for row in rows:
        side = row.side.upper()
        fill_price = Decimal(str(row.fill_price))
        quantity = Decimal(str(row.quantity))

        # Determine expected price from orderbook
        if side == "BUY" and row.best_ask_price is not None:
            expected_price = Decimal(str(row.best_ask_price))
        elif side == "SELL" and row.best_bid_price is not None:
            expected_price = Decimal(str(row.best_bid_price))
        elif row.midpoint is not None:
            expected_price = Decimal(str(row.midpoint))
        else:
            continue  # No usable reference price

        slippage = compute_slippage_bps(fill_price, expected_price, side)
        if slippage is None:
            continue

        # Track stale snapshots
        time_delta = abs(float(row.time_delta_seconds)) if row.time_delta_seconds else 0
        if time_delta > 300:  # > 5 minutes
            stale_snapshots += 1

        all_slippage.append(slippage)
        by_side[side].append(slippage)

        bucket = get_size_bucket(quantity)
        by_size.setdefault(bucket, []).append(slippage)

        strategy = row.strategy_id or "unknown"
        by_strategy.setdefault(strategy, []).append(slippage)

    if not all_slippage:
        logger.warning("no_valid_slippage_computed", message="Could not compute slippage for any trade.")
        return {"status": "no_valid_data", "matched_trades": matched_count}

    # Compute statistics
    mean_slippage = sum(all_slippage) / len(all_slippage)
    p50 = compute_percentile(all_slippage, 50)
    p75 = compute_percentile(all_slippage, 75)
    p90 = compute_percentile(all_slippage, 90)
    p95 = compute_percentile(all_slippage, 95)
    p99 = compute_percentile(all_slippage, 99)
    max_slip = max(all_slippage)
    min_slip = min(all_slippage)

    # Recommendation logic
    if abs(mean_slippage - CURRENT_BACKTEST_SLIPPAGE_BPS) <= 5:
        recommendation = "KEEP"
        recommended_bps = CURRENT_BACKTEST_SLIPPAGE_BPS
    elif mean_slippage > CURRENT_BACKTEST_SLIPPAGE_BPS:
        recommended_bps = int(round(p75))  # Conservative: use p75
        recommendation = "INCREASE"
    else:
        recommended_bps = int(round(max(p75, 5)))  # Floor at 5bps
        recommendation = "DECREASE"

    result = {
        "status": "calibrated",
        "total_trades": total_trades,
        "matched_trades": matched_count,
        "unmatched_trades": unmatched_count,
        "stale_snapshots": stale_snapshots,
        "valid_slippage_measurements": len(all_slippage),
        "overall": {
            "mean_bps": round(mean_slippage, 2),
            "median_bps": round(p50, 2),
            "p75_bps": round(p75, 2),
            "p90_bps": round(p90, 2),
            "p95_bps": round(p95, 2),
            "p99_bps": round(p99, 2),
            "max_bps": round(max_slip, 2),
            "min_bps": round(min_slip, 2),
        },
        "by_side": {
            side: {
                "count": len(values),
                "mean_bps": round(sum(values) / len(values), 2) if values else 0,
                "p95_bps": round(compute_percentile(values, 95), 2) if values else 0,
            }
            for side, values in by_side.items()
        },
        "by_size_bucket": {
            bucket: {
                "count": len(values),
                "mean_bps": round(sum(values) / len(values), 2),
                "p95_bps": round(compute_percentile(values, 95), 2),
            }
            for bucket, values in sorted(by_size.items())
        },
        "by_strategy": {
            strategy: {
                "count": len(values),
                "mean_bps": round(sum(values) / len(values), 2),
            }
            for strategy, values in sorted(by_strategy.items(), key=lambda x: -len(x[1]))
        },
        "current_defaults": {
            "backtest_bps": CURRENT_BACKTEST_SLIPPAGE_BPS,
            "paper_bps": CURRENT_PAPER_SLIPPAGE_BPS,
        },
        "recommendation": recommendation,
        "recommended_backtest_bps": recommended_bps,
    }

    return result


def print_report(result: dict) -> None:
    """Print human-readable calibration report."""
    print("\n" + "=" * 60)
    print("  SLIPPAGE CALIBRATION REPORT")
    print("=" * 60)

    if result["status"] == "insufficient_data":
        print(f"\n  INSUFFICIENT DATA")
        print(f"  Matched trades: {result['matched_trades']}")
        print(f"  Minimum required: {result['minimum_required']}")
        print(f"  Total trades in window: {result['total_trades']}")
        print(f"\n  Action: Ensure orderbook snapshots are stored at trade time.")
        print(f"  The SlippageTracker records runtime measurements, but")
        print(f"  calibration requires orderbook_snapshots in the database.")
        return

    if result["status"] == "no_valid_data":
        print(f"\n  NO VALID DATA")
        print(f"  Matched trades: {result['matched_trades']}")
        print(f"  Could not compute slippage for any trade.")
        return

    overall = result["overall"]
    print(f"\n  Trades analyzed: {result['valid_slippage_measurements']}")
    print(f"  Matched with orderbook: {result['matched_trades']}")
    print(f"  Unmatched (no snapshot): {result['unmatched_trades']}")
    print(f"  Stale snapshots (>5min): {result['stale_snapshots']}")

    print(f"\n  Overall Slippage Distribution (bps):")
    print(f"    Mean:   {overall['mean_bps']:>8.2f}")
    print(f"    Median: {overall['median_bps']:>8.2f}")
    print(f"    P75:    {overall['p75_bps']:>8.2f}")
    print(f"    P90:    {overall['p90_bps']:>8.2f}")
    print(f"    P95:    {overall['p95_bps']:>8.2f}")
    print(f"    P99:    {overall['p99_bps']:>8.2f}")
    print(f"    Max:    {overall['max_bps']:>8.2f}")
    print(f"    Min:    {overall['min_bps']:>8.2f}")

    print(f"\n  By Side:")
    for side, stats in result["by_side"].items():
        if stats["count"] > 0:
            print(f"    {side:>4s}: n={stats['count']:>5d}  mean={stats['mean_bps']:>6.2f}bps  p95={stats['p95_bps']:>6.2f}bps")

    print(f"\n  By Size Bucket:")
    for bucket, stats in result["by_size_bucket"].items():
        print(f"    {bucket:>18s}: n={stats['count']:>5d}  mean={stats['mean_bps']:>6.2f}bps  p95={stats['p95_bps']:>6.2f}bps")

    if result.get("by_strategy"):
        print(f"\n  By Strategy (top 5):")
        for i, (strategy, stats) in enumerate(result["by_strategy"].items()):
            if i >= 5:
                break
            print(f"    {strategy:>30s}: n={stats['count']:>5d}  mean={stats['mean_bps']:>6.2f}bps")

    print(f"\n  Current Defaults:")
    defaults = result["current_defaults"]
    print(f"    Backtest:       {defaults['backtest_bps']} bps")
    print(f"    Paper trading:  {defaults['paper_bps']} bps")

    rec = result["recommendation"]
    rec_bps = result["recommended_backtest_bps"]
    if rec == "KEEP":
        print(f"\n  Recommendation: KEEP current {defaults['backtest_bps']}bps default")
        print(f"    Empirical mean ({overall['mean_bps']:.1f}bps) is within 5bps of default.")
    elif rec == "INCREASE":
        print(f"\n  Recommendation: INCREASE backtest default to {rec_bps}bps")
        print(f"    Empirical p75 ({overall['p75_bps']:.1f}bps) exceeds current {defaults['backtest_bps']}bps.")
        print(f"    Current default underestimates real slippage.")
    else:
        print(f"\n  Recommendation: DECREASE backtest default to {rec_bps}bps")
        print(f"    Current {defaults['backtest_bps']}bps is overly conservative.")

    print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Calibrate slippage model from trade data")
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=90,
        help="Number of days to look back for trades (default: 90)",
    )
    parser.add_argument(
        "--max-snapshot-age",
        type=int,
        default=60,
        help="Maximum seconds between trade and orderbook snapshot (default: 60)",
    )
    args = parser.parse_args()

    result = run_calibration(
        lookback_days=args.lookback_days,
        max_snapshot_age_seconds=args.max_snapshot_age,
    )
    print_report(result)


if __name__ == "__main__":
    main()
