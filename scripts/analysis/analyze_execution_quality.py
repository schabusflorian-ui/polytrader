#!/usr/bin/env python3
"""
Analyze execution quality: order type distribution, maker/taker ratio, fill rates.

Queries the database for historical order and trade data to assess execution quality
and identify optimization opportunities.

Usage:
    python scripts/analysis/analyze_execution_quality.py
    python scripts/analysis/analyze_execution_quality.py --lookback-days 30
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent.parent
_src = _project_root / "src"
sys.path.insert(0, str(_project_root))
sys.path.insert(0, str(_src))

from sqlalchemy import create_engine, text

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def _get_engine():
    """Use DATABASE_URL from env if set; else SQLite at project root."""
    url = os.environ.get("DATABASE_URL")
    if url:
        return create_engine(url)
    db_path = _project_root / "polytrader.db"
    return create_engine(f"sqlite:///{db_path}")


def analyze_order_type_distribution(engine, since: datetime) -> list[dict]:
    """Analyze MARKET vs LIMIT order distribution with fill rates."""
    query = text("""
        SELECT
            order_type,
            status,
            COUNT(*) AS count,
            AVG(CASE WHEN filled_quantity > 0 THEN 1.0 ELSE 0.0 END) AS fill_rate,
            AVG(CASE WHEN quantity > 0 THEN CAST(filled_quantity AS FLOAT) / CAST(quantity AS FLOAT) ELSE 0 END) AS avg_fill_pct
        FROM orders
        WHERE created_at >= :since
          AND market_id IS NOT NULL
        GROUP BY order_type, status
        ORDER BY order_type, status
    """)
    with engine.connect() as conn:
        result = conn.execute(query, {"since": since})
        return [dict(row._mapping) for row in result]


def analyze_maker_taker_summary(engine, since: datetime) -> dict:
    """Compute maker vs taker ratio from order types."""
    query = text("""
        SELECT
            order_type,
            COUNT(*) AS total_count,
            SUM(CASE WHEN status IN ('FILLED', 'PARTIALLY_FILLED') THEN 1 ELSE 0 END) AS filled_count,
            SUM(CAST(quantity AS FLOAT)) AS total_quantity,
            SUM(CAST(filled_quantity AS FLOAT)) AS total_filled_quantity
        FROM orders
        WHERE created_at >= :since
          AND market_id IS NOT NULL
        GROUP BY order_type
    """)
    with engine.connect() as conn:
        result = conn.execute(query, {"since": since})
        rows = [dict(row._mapping) for row in result]

    maker_count = 0
    taker_count = 0
    maker_qty = 0.0
    taker_qty = 0.0

    for row in rows:
        otype = (row["order_type"] or "").upper()
        count = row["filled_count"] or 0
        qty = float(row["total_filled_quantity"] or 0)

        # LIMIT orders are maker; MARKET orders are taker
        if otype == "LIMIT":
            maker_count += count
            maker_qty += qty
        elif otype == "MARKET":
            taker_count += count
            taker_qty += qty

    total = maker_count + taker_count
    return {
        "maker_orders": maker_count,
        "taker_orders": taker_count,
        "total_filled": total,
        "maker_pct": round(maker_count / total * 100, 1) if total > 0 else 0,
        "taker_pct": round(taker_count / total * 100, 1) if total > 0 else 0,
        "maker_quantity": round(maker_qty, 2),
        "taker_quantity": round(taker_qty, 2),
    }


def analyze_by_strategy(engine, since: datetime) -> list[dict]:
    """Breakdown of order types by strategy."""
    query = text("""
        SELECT
            COALESCE(strategy_id, 'unknown') AS strategy,
            order_type,
            COUNT(*) AS total_orders,
            SUM(CASE WHEN status IN ('FILLED', 'PARTIALLY_FILLED') THEN 1 ELSE 0 END) AS filled_orders,
            SUM(CASE WHEN status = 'PARTIALLY_FILLED' THEN 1 ELSE 0 END) AS partial_fills,
            SUM(CASE WHEN status IN ('CANCELLED', 'REJECTED') THEN 1 ELSE 0 END) AS rejected_cancelled,
            AVG(CAST(quantity AS FLOAT)) AS avg_order_size
        FROM orders
        WHERE created_at >= :since
          AND market_id IS NOT NULL
        GROUP BY strategy_id, order_type
        ORDER BY strategy_id, order_type
    """)
    with engine.connect() as conn:
        result = conn.execute(query, {"since": since})
        return [dict(row._mapping) for row in result]


def analyze_fill_quality(engine, since: datetime) -> dict:
    """Analyze overall fill quality metrics."""
    query = text("""
        SELECT
            COUNT(*) AS total_orders,
            SUM(CASE WHEN status = 'FILLED' THEN 1 ELSE 0 END) AS fully_filled,
            SUM(CASE WHEN status = 'PARTIALLY_FILLED' THEN 1 ELSE 0 END) AS partially_filled,
            SUM(CASE WHEN status = 'REJECTED' THEN 1 ELSE 0 END) AS rejected,
            SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled,
            SUM(CASE WHEN status = 'EXPIRED' THEN 1 ELSE 0 END) AS expired,
            SUM(CASE WHEN status = 'PENDING' THEN 1 ELSE 0 END) AS pending,
            SUM(CASE WHEN status = 'SUBMITTED' THEN 1 ELSE 0 END) AS submitted
        FROM orders
        WHERE created_at >= :since
          AND market_id IS NOT NULL
    """)
    with engine.connect() as conn:
        result = conn.execute(query, {"since": since})
        row = dict(result.fetchone()._mapping)

    total = row["total_orders"] or 0
    filled = (row["fully_filled"] or 0) + (row["partially_filled"] or 0)
    return {
        **row,
        "fill_rate_pct": round(filled / total * 100, 1) if total > 0 else 0,
        "rejection_rate_pct": round((row["rejected"] or 0) / total * 100, 1) if total > 0 else 0,
    }


def print_report(
    order_dist: list[dict],
    maker_taker: dict,
    by_strategy: list[dict],
    fill_quality: dict,
) -> None:
    """Print human-readable execution quality report."""
    print("\n" + "=" * 60)
    print("  EXECUTION QUALITY REPORT")
    print("=" * 60)

    # Fill Quality Overview
    print(f"\n  Fill Quality Overview:")
    print(f"    Total orders:      {fill_quality['total_orders']:>6d}")
    print(f"    Fully filled:      {fill_quality['fully_filled']:>6d}")
    print(f"    Partially filled:  {fill_quality['partially_filled']:>6d}")
    print(f"    Rejected:          {fill_quality['rejected']:>6d}")
    print(f"    Cancelled:         {fill_quality['cancelled']:>6d}")
    print(f"    Expired:           {fill_quality['expired']:>6d}")
    print(f"    Pending/Submitted: {(fill_quality['pending'] or 0) + (fill_quality['submitted'] or 0):>6d}")
    print(f"    Fill rate:         {fill_quality['fill_rate_pct']:>5.1f}%")
    print(f"    Rejection rate:    {fill_quality['rejection_rate_pct']:>5.1f}%")

    # Maker vs Taker
    print(f"\n  Maker vs Taker (filled orders only):")
    print(f"    Maker (LIMIT):  {maker_taker['maker_orders']:>5d} orders ({maker_taker['maker_pct']:.1f}%)  qty={maker_taker['maker_quantity']:>10.2f}")
    print(f"    Taker (MARKET): {maker_taker['taker_orders']:>5d} orders ({maker_taker['taker_pct']:.1f}%)  qty={maker_taker['taker_quantity']:>10.2f}")
    total = maker_taker["total_filled"]
    if total > 0:
        if maker_taker["maker_pct"] < 50:
            print(f"\n    WARNING: Maker ratio ({maker_taker['maker_pct']:.1f}%) is below 50%.")
            print(f"    Consider adjusting urgency thresholds in adaptive_execution.py")
            print(f"    to route more non-urgent orders as LIMIT/passive.")
        else:
            print(f"\n    Maker ratio is healthy ({maker_taker['maker_pct']:.1f}% >= 50%).")

    # Order Type Distribution
    print(f"\n  Order Type x Status Breakdown:")
    print(f"    {'Type':<10s} {'Status':<20s} {'Count':>6s} {'Fill Rate':>10s} {'Avg Fill%':>10s}")
    print(f"    {'-'*10} {'-'*20} {'-'*6} {'-'*10} {'-'*10}")
    for row in order_dist:
        fill_rate = f"{row['fill_rate']:.2f}" if row["fill_rate"] is not None else "N/A"
        avg_fill = f"{row['avg_fill_pct']:.2f}" if row["avg_fill_pct"] is not None else "N/A"
        print(f"    {row['order_type']:<10s} {row['status']:<20s} {row['count']:>6d} {fill_rate:>10s} {avg_fill:>10s}")

    # By Strategy
    print(f"\n  By Strategy:")
    print(f"    {'Strategy':<30s} {'Type':<8s} {'Total':>6s} {'Filled':>7s} {'Partial':>8s} {'Rej/Can':>8s} {'Avg Size':>9s}")
    print(f"    {'-'*30} {'-'*8} {'-'*6} {'-'*7} {'-'*8} {'-'*8} {'-'*9}")
    for row in by_strategy:
        strategy = row["strategy"][:30]
        avg_size = f"{row['avg_order_size']:.1f}" if row["avg_order_size"] is not None else "N/A"
        print(
            f"    {strategy:<30s} {row['order_type']:<8s} "
            f"{row['total_orders']:>6d} {row['filled_orders']:>7d} "
            f"{row['partial_fills']:>8d} {row['rejected_cancelled']:>8d} "
            f"{avg_size:>9s}"
        )

    print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Analyze execution quality metrics")
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=30,
        help="Number of days to look back (default: 30)",
    )
    args = parser.parse_args()

    engine = _get_engine()
    since = datetime.now(timezone.utc) - timedelta(days=args.lookback_days)

    logger.info("analyzing_execution_quality", lookback_days=args.lookback_days)

    order_dist = analyze_order_type_distribution(engine, since)
    maker_taker = analyze_maker_taker_summary(engine, since)
    by_strategy = analyze_by_strategy(engine, since)
    fill_quality = analyze_fill_quality(engine, since)

    print_report(order_dist, maker_taker, by_strategy, fill_quality)


if __name__ == "__main__":
    main()
