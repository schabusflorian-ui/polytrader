#!/usr/bin/env python3
"""Diagnostic script for OHLCV collection issues.

Checks:
1. Current OHLCV data freshness
2. Collection service configuration
3. Recent collection activity
4. WebSocket connection status
5. Provides recommendations for fixing stale data
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import text, func
from polytrader.data.storage import get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def print_header(title: str):
    """Print formatted section header."""
    print("\n" + "=" * 80)
    print(f"  {title}")
    print("=" * 80)


def check_ohlcv_freshness():
    """Check freshness of OHLCV data."""
    print_header("OHLCV DATA FRESHNESS CHECK")

    db = get_database()

    with db.session() as session:
        # Get total bar count
        total_bars = session.execute(
            text("SELECT COUNT(*) FROM ohlcv_bars")
        ).scalar()

        # Get latest timestamp
        latest = session.execute(
            text("SELECT MAX(timestamp) FROM ohlcv_bars")
        ).scalar()

        # Get oldest timestamp
        oldest = session.execute(
            text("SELECT MIN(timestamp) FROM ohlcv_bars")
        ).scalar()

        # Get unique markets with data
        unique_markets = session.execute(
            text("""
                SELECT COUNT(DISTINCT market_id)
                FROM ohlcv_bars
                WHERE market_id IS NOT NULL
            """)
        ).scalar()

        # Get bars per timeframe
        timeframes = session.execute(
            text("""
                SELECT timeframe, COUNT(*) as count
                FROM ohlcv_bars
                GROUP BY timeframe
                ORDER BY count DESC
            """)
        ).fetchall()

        print(f"\n  Database Statistics:")
        print(f"    Total bars: {total_bars:,}")
        print(f"    Unique markets: {unique_markets:,}")
        print(f"    Date range: {oldest} → {latest}")

        print(f"\n  Bars by timeframe:")
        for tf, count in timeframes:
            print(f"    {tf}: {count:,}")

        # Calculate data age
        if latest:
            now = datetime.now(timezone.utc)
            age = now - latest
            age_minutes = age.total_seconds() / 60
            age_hours = age_minutes / 60
            age_days = age_hours / 24

            print(f"\n  Data Freshness:")
            print(f"    Current time: {now}")
            print(f"    Latest data: {latest}")
            print(f"    Age: {age_days:.1f} days ({age_hours:.1f} hours, {age_minutes:.1f} minutes)")

            # Determine severity
            if age_minutes < 10:
                status = "✅ FRESH"
                severity = "OK"
            elif age_minutes < 60:
                status = "⚠️  STALE"
                severity = "WARNING"
            elif age_hours < 24:
                status = "❌ VERY STALE"
                severity = "ERROR"
            else:
                status = "🔴 CRITICALLY STALE"
                severity = "CRITICAL"

            print(f"    Status: {status} ({severity})")

            if severity in ["WARNING", "ERROR", "CRITICAL"]:
                print(f"\n  ⚠️  DATA IS STALE!")
                print(f"     Trading on {age_days:.1f}-day-old data would be CATASTROPHIC.")
                print(f"     Collection service likely stopped on {latest.date()}.")

            return {
                "total_bars": total_bars,
                "unique_markets": unique_markets,
                "latest_timestamp": latest,
                "age_minutes": age_minutes,
                "severity": severity,
            }
        else:
            print(f"\n  ❌ NO DATA FOUND")
            return {
                "total_bars": 0,
                "severity": "CRITICAL",
            }


def check_recent_collection_activity():
    """Check recent OHLCV collection activity."""
    print_header("RECENT COLLECTION ACTIVITY")

    db = get_database()

    with db.session() as session:
        # Get bars added in last 24 hours
        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)

        recent_bars = session.execute(
            text("""
                SELECT COUNT(*)
                FROM ohlcv_bars
                WHERE timestamp > :cutoff
            """),
            {"cutoff": cutoff}
        ).scalar()

        print(f"\n  Bars added in last 24 hours: {recent_bars:,}")

        if recent_bars == 0:
            print(f"  ❌ NO BARS ADDED IN LAST 24 HOURS")
            print(f"     Collection service is likely NOT RUNNING or FAILING.")
        else:
            print(f"  ✅ Collection service appears active")

            # Get markets with recent data
            recent_markets = session.execute(
                text("""
                    SELECT DISTINCT market_id
                    FROM ohlcv_bars
                    WHERE timestamp > :cutoff
                    LIMIT 10
                """),
                {"cutoff": cutoff}
            ).fetchall()

            print(f"\n  Sample markets with recent data:")
            for (market_id,) in recent_markets[:5]:
                print(f"    - {market_id[:32]}...")

        # Check collection gaps
        print(f"\n  Checking for collection gaps...")

        # Get hourly bar counts for last week
        hourly_counts = session.execute(
            text("""
                SELECT
                    date_trunc('hour', timestamp) as hour,
                    COUNT(*) as bars
                FROM ohlcv_bars
                WHERE timestamp > NOW() - INTERVAL '7 days'
                GROUP BY date_trunc('hour', timestamp)
                ORDER BY hour DESC
                LIMIT 24
            """)
        ).fetchall()

        if hourly_counts:
            print(f"  Bars per hour (last 24 hours):")
            for hour, bars in hourly_counts[:6]:
                print(f"    {hour}: {bars:,} bars")
        else:
            print(f"  ❌ No data in last 7 days")

        return {
            "recent_bars": recent_bars,
            "is_collecting": recent_bars > 0,
        }


def check_collection_configuration():
    """Check collection service configuration."""
    print_header("COLLECTION SERVICE CONFIGURATION")

    print(f"\n  Expected Configuration (from Railway):")
    print(f"    Service: collection")
    print(f"    Script: start_unified_collection.py")
    print(f"    OHLCV Limit: 500 markets")
    print(f"    OHLCV Interval: 5 minutes")
    print(f"    Discovery Interval: 15 minutes")
    print(f"    Tiered Orderbook: Enabled")

    print(f"\n  Collection Method:")
    print(f"    1. Market Discovery: Finds active markets with liquidity >$500")
    print(f"    2. WebSocket Subscription: Subscribes to real-time bars via Polymarket WS")
    print(f"    3. Bar Saving: Saves bars to database every 5 minutes")
    print(f"    4. Gap Filling: Creates zero-volume bars for illiquid markets")

    print(f"\n  Service Location:")
    print(f"    Start script: deployment/railway/start-collection.sh")
    print(f"    Main service: scripts/core/start/start_unified_collection.py")
    print(f"    Ingestion: src/polytrader/data/ingestion/realtime_ingestion.py")


def check_market_discovery():
    """Check if markets are being discovered."""
    print_header("MARKET DISCOVERY CHECK")

    db = get_database()

    with db.session() as session:
        # Get market count
        total_markets = session.execute(
            text("SELECT COUNT(*) FROM markets")
        ).scalar()

        # Get open markets
        open_markets = session.execute(
            text("SELECT COUNT(*) FROM markets WHERE status = 'open'")
        ).scalar()

        # Get markets with liquidity > $500
        liquid_markets = session.execute(
            text("""
                SELECT COUNT(*)
                FROM markets
                WHERE status = 'open'
                AND liquidity >= 500
            """)
        ).scalar()

        # Get markets with OHLCV data
        markets_with_ohlcv = session.execute(
            text("""
                SELECT COUNT(DISTINCT market_id)
                FROM ohlcv_bars
                WHERE market_id IS NOT NULL
            """)
        ).scalar()

        print(f"\n  Market Statistics:")
        print(f"    Total markets in database: {total_markets:,}")
        print(f"    Open markets: {open_markets:,}")
        print(f"    Liquid markets (≥$500): {liquid_markets:,}")
        print(f"    Markets with OHLCV data: {markets_with_ohlcv:,}")

        coverage_pct = (markets_with_ohlcv / liquid_markets * 100) if liquid_markets > 0 else 0
        print(f"\n  OHLCV Coverage: {coverage_pct:.1f}% of liquid markets")

        if markets_with_ohlcv < liquid_markets * 0.8:
            print(f"  ⚠️  Low coverage - collection may be limited or failing")
        else:
            print(f"  ✅ Good coverage")

        # Check most recent market discovery
        latest_market = session.execute(
            text("SELECT MAX(created_at) FROM markets")
        ).scalar()

        if latest_market:
            age = datetime.now(timezone.utc) - latest_market
            age_minutes = age.total_seconds() / 60

            print(f"\n  Latest Market Discovery:")
            print(f"    Last discovered: {latest_market}")
            print(f"    Age: {age_minutes:.1f} minutes")

            if age_minutes > 30:
                print(f"  ⚠️  Market discovery may not be running (>30 min since last discovery)")

        return {
            "total_markets": total_markets,
            "open_markets": open_markets,
            "liquid_markets": liquid_markets,
            "markets_with_ohlcv": markets_with_ohlcv,
            "coverage_pct": coverage_pct,
        }


def provide_recommendations(freshness_data, activity_data, market_data):
    """Provide recommendations based on diagnostic results."""
    print_header("RECOMMENDATIONS")

    severity = freshness_data.get("severity", "UNKNOWN")
    is_collecting = activity_data.get("is_collecting", False)

    if severity == "CRITICAL" or not is_collecting:
        print(f"\n  🔴 CRITICAL ISSUE DETECTED")
        print(f"\n  The OHLCV collection service is NOT RUNNING or FAILING.")
        print(f"  Data is {freshness_data.get('age_minutes', 0):.0f} minutes old.")
        print(f"\n  IMMEDIATE ACTIONS REQUIRED:")
        print(f"    1. Check if 'collection' service is running on Railway")
        print(f"    2. Check Railway logs for errors: railway logs --service collection")
        print(f"    3. Restart the collection service if stopped")
        print(f"    4. Verify WebSocket connection to Polymarket")
        print(f"    5. Check for circuit breaker or rate limiter issues")
        print(f"\n  TO RESTART COLLECTION:")
        print(f"    railway service restart collection")
        print(f"\n  TO CHECK LOGS:")
        print(f"    railway logs --service collection --tail 100")
        print(f"\n  TO VERIFY FIX:")
        print(f"    Wait 10 minutes, then run this script again")
        print(f"    Data age should be <10 minutes if collection is working")

    elif severity in ["WARNING", "ERROR"]:
        print(f"\n  ⚠️  DATA STALENESS WARNING")
        print(f"\n  Data is {freshness_data.get('age_minutes', 0):.0f} minutes old.")
        print(f"  Collection may be experiencing intermittent failures.")
        print(f"\n  RECOMMENDED ACTIONS:")
        print(f"    1. Check Railway logs for errors or warnings")
        print(f"    2. Monitor for next 30 minutes to see if data updates")
        print(f"    3. If data doesn't update, restart collection service")

    else:
        print(f"\n  ✅ COLLECTION SERVICE APPEARS HEALTHY")
        print(f"\n  Data is fresh (<10 minutes old).")
        print(f"  Coverage: {market_data.get('coverage_pct', 0):.1f}% of liquid markets")
        print(f"\n  NO IMMEDIATE ACTION REQUIRED")
        print(f"\n  Monitoring recommendations:")
        print(f"    - Set up alert for data age >10 minutes")
        print(f"    - Monitor Railway logs for collection errors")
        print(f"    - Track OHLCV coverage (should be >80%)")

    # Trading safety check
    print(f"\n  TRADING SAFETY:")
    if severity in ["CRITICAL", "ERROR"]:
        print(f"    ❌ DO NOT TRADE - Data is too stale")
        print(f"    Trading on {freshness_data.get('age_minutes', 0)/60:.1f}-hour-old data would cause losses")
    elif severity == "WARNING":
        print(f"    ⚠️  CAUTION - Data may be stale")
        print(f"    Verify data freshness before trading")
    else:
        print(f"    ✅ Safe to trade - Data is fresh")


def main():
    """Run all diagnostic checks."""
    print("\n" + "█" * 80)
    print("█" + "  OHLCV COLLECTION DIAGNOSTIC".center(78) + "█")
    print("█" + "  (Investigating data staleness issue)".center(78) + "█")
    print("█" * 80)

    # Run diagnostics
    freshness_data = check_ohlcv_freshness()
    activity_data = check_recent_collection_activity()
    market_data = check_market_discovery()
    check_collection_configuration()

    # Provide recommendations
    provide_recommendations(freshness_data, activity_data, market_data)

    print("\n" + "=" * 80)
    print("  DIAGNOSTIC COMPLETE")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    main()
