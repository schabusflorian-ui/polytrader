#!/usr/bin/env python3
"""
Check Orderbook Collection Status

Quick status check for orderbook snapshot collection.
Shows collection progress, rates, and data quality metrics.

Usage:
    python scripts/check_orderbook_collection.py
    python scripts/check_orderbook_collection.py --detailed
    python scripts/check_orderbook_collection.py --watch
"""

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database
from sqlalchemy import text


def check_collection_status(detailed: bool = False):
    """Check current orderbook collection status.

    Args:
        detailed: Show detailed market-level statistics.
    """
    db = get_database()

    print("=" * 80)
    print("ORDERBOOK COLLECTION STATUS")
    print("=" * 80)
    print(f"Checked at: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print()

    with db.session() as session:
        # Total snapshots
        result = session.execute(text("SELECT COUNT(*) FROM orderbook_snapshots"))
        total = result.scalar()

        print(f"📊 Total Snapshots: {total:,}")

        if total == 0:
            print()
            print("❌ No orderbook snapshots collected yet!")
            print()
            print("To start collection:")
            print("  python scripts/start_orderbook_collection.py --mode snapshot")
            print()
            return

        # Time range
        result = session.execute(
            text(
                """
            SELECT 
                MIN(timestamp) as earliest,
                MAX(timestamp) as latest,
                COUNT(DISTINCT market_id) as markets,
                COUNT(DISTINCT outcome_id) as outcomes
            FROM orderbook_snapshots
        """
            )
        )
        row = result.fetchone()

        earliest = row.earliest
        latest = row.latest
        markets = row.markets
        outcomes = row.outcomes

        coverage_hours = (
            (latest - earliest).total_seconds() / 3600 if earliest and latest else 0
        )

        print(f"🗓️  Time Range:")
        print(f"   Earliest: {earliest}")
        print(f"   Latest:   {latest}")
        print(f"   Coverage: {coverage_hours:.1f} hours")
        print()

        print(f"📈 Markets:")
        print(f"   Unique markets:  {markets:,}")
        print(f"   Unique outcomes: {outcomes:,}")
        print()

        # Collection rate
        if coverage_hours > 0:
            snapshots_per_hour = total / coverage_hours
            snapshots_per_market = total / markets if markets > 0 else 0

            print(f"⚡ Collection Rate:")
            print(f"   {snapshots_per_hour:.1f} snapshots/hour")
            print(f"   {snapshots_per_market:.1f} snapshots/market")
            print()

        # Recent activity (last hour)
        one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
        result = session.execute(
            text(
                """
            SELECT COUNT(*) 
            FROM orderbook_snapshots 
            WHERE timestamp >= :cutoff
        """
            ),
            {"cutoff": one_hour_ago},
        )
        recent = result.scalar()

        print(f"🕐 Recent Activity (Last Hour):")
        print(f"   Snapshots: {recent:,}")
        if recent == 0:
            print("   ⚠️  WARNING: No recent snapshots! Collection may be stopped.")
        elif recent < 10:
            print("   ⚠️  WARNING: Low collection rate.")
        else:
            print("   ✅ Active collection")
        print()

        # Data quality checks
        result = session.execute(
            text(
                """
            SELECT 
                COUNT(*) as total,
                COUNT(CASE WHEN bid_price IS NULL THEN 1 END) as no_bid,
                COUNT(CASE WHEN ask_price IS NULL THEN 1 END) as no_ask,
                COUNT(CASE WHEN bid_price IS NOT NULL AND ask_price IS NOT NULL 
                      AND ask_price <= bid_price THEN 1 END) as crossed,
                AVG(CASE WHEN bid_price IS NOT NULL AND ask_price IS NOT NULL 
                    THEN ask_price - bid_price END) as avg_spread
            FROM orderbook_snapshots
            WHERE timestamp >= :cutoff
        """
            ),
            {"cutoff": one_hour_ago},
        )
        row = result.fetchone()

        if row.total > 0:
            print(f"🔍 Data Quality (Last Hour):")
            print(f"   Total snapshots:     {row.total:,}")
            print(f"   Missing bids:        {row.no_bid:,} ({row.no_bid/row.total*100:.1f}%)")
            print(f"   Missing asks:        {row.no_ask:,} ({row.no_ask/row.total*100:.1f}%)")
            print(f"   Crossed books:       {row.crossed:,} ({row.crossed/row.total*100:.1f}%)")
            if row.avg_spread is not None:
                print(f"   Average spread:      {float(row.avg_spread):.4f}")
            print()

        # Top markets by snapshot count
        if detailed:
            print("🏆 Top 10 Markets by Snapshot Count:")
            result = session.execute(
                text(
                    """
                SELECT 
                    m.question,
                    COUNT(o.id) as snapshot_count,
                    MIN(o.timestamp) as earliest,
                    MAX(o.timestamp) as latest
                FROM orderbook_snapshots o
                JOIN markets m ON o.market_id = m.id
                GROUP BY m.id, m.question
                ORDER BY snapshot_count DESC
                LIMIT 10
            """
                )
            )

            for i, row in enumerate(result, 1):
                question = (
                    row.question[:50] + "..."
                    if len(row.question) > 50
                    else row.question
                )
                duration_hours = (
                    (row.latest - row.earliest).total_seconds() / 3600
                    if row.earliest and row.latest
                    else 0
                )
                print(f"  {i}. {question}")
                print(f"     Snapshots: {row.snapshot_count:,} over {duration_hours:.1f} hours")

            print()

        # Storage size estimate
        result = session.execute(
            text(
                """
            SELECT pg_size_pretty(pg_total_relation_size('orderbook_snapshots')) as size
        """
            )
        )
        row = result.fetchone()
        print(f"💾 Storage:")
        print(f"   Table size: {row.size}")
        print()

        # Recommendations
        if total < 1000:
            print("💡 Recommendations:")
            print("   - Collection just started, continue for 24+ hours")
            print("   - Monitor every hour to ensure stability")
            print("   - Aim for at least 288 snapshots per market (24 hours @ 5min)")
        elif recent < 10:
            print("⚠️  Recommendations:")
            print("   - Collection may have stopped, check service logs")
            print("   - Restart collection: python scripts/start_orderbook_collection.py")
        elif total >= 10000:
            print("✅ Recommendations:")
            print("   - Good data coverage! Microstructure strategies can use this")
            print("   - Consider analyzing: spread patterns, liquidity events, flow toxicity")
            print("   - See: examples/microstructure_example.py")

    print("=" * 80)


def watch_collection(interval_seconds: int = 10):
    """Watch collection status in real-time.

    Args:
        interval_seconds: Seconds between updates.
    """
    print("👀 Watching orderbook collection (Ctrl+C to stop)...")
    print()

    prev_count = 0

    try:
        while True:
            db = get_database()
            with db.session() as session:
                result = session.execute(text("SELECT COUNT(*) FROM orderbook_snapshots"))
                current_count = result.scalar()

                result = session.execute(
                    text("SELECT MAX(timestamp) FROM orderbook_snapshots")
                )
                latest = result.scalar()

                if prev_count > 0:
                    new_snapshots = current_count - prev_count
                    rate = new_snapshots / interval_seconds * 60  # per minute

                    print(
                        f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] "
                        f"Total: {current_count:,} | "
                        f"New: {new_snapshots:+} | "
                        f"Rate: {rate:.1f}/min | "
                        f"Latest: {latest.strftime('%H:%M:%S') if latest else 'N/A'}"
                    )
                else:
                    print(
                        f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] "
                        f"Total: {current_count:,}"
                    )

                prev_count = current_count

            time.sleep(interval_seconds)

    except KeyboardInterrupt:
        print("\n\nStopped watching")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Check orderbook collection status")
    parser.add_argument(
        "--detailed", action="store_true", help="Show detailed market-level statistics"
    )
    parser.add_argument(
        "--watch", action="store_true", help="Watch collection in real-time"
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=10,
        help="Watch interval in seconds (default: 10)",
    )

    args = parser.parse_args()

    if args.watch:
        watch_collection(interval_seconds=args.interval)
    else:
        check_collection_status(detailed=args.detailed)

    return 0


if __name__ == "__main__":
    sys.exit(main())
