#!/usr/bin/env python3
"""
Check whale data in the database.

Verifies that whale monitoring is collecting data correctly.

Usage:
    python scripts/diagnostics/check_whale_data.py
"""

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Add project root to path
project_root = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(project_root / "src"))


async def check_whale_data():
    """Check whale data in database."""
    from sqlalchemy import text

    from polytrader.data.storage import get_database

    db = get_database()

    print("=" * 60)
    print("WHALE DATA DIAGNOSTIC")
    print("=" * 60)
    print(f"Time: {datetime.now(timezone.utc).isoformat()}Z")
    print()

    # Use separate sessions for each query to avoid transaction cascade failures

    # Check whale_activity_tiers
    print("1. whale_activity_tiers")
    print("-" * 40)
    try:
        async with db.async_session() as session:
            result = await session.execute(
                text("""
                    SELECT
                        current_tier,
                        tracking_status,
                        COUNT(*) as count
                    FROM whale_activity_tiers
                    GROUP BY current_tier, tracking_status
                    ORDER BY current_tier, tracking_status
                """)
            )
            rows = result.fetchall()
            if rows:
                for row in rows:
                    print(f"   Tier {row[0]} ({row[1]}): {row[2]} whales")
            else:
                print("   No data - table is empty")
    except Exception as e:
        print(f"   ERROR: {e}")
    print()

    # Check whale_position_snapshots
    print("2. whale_position_snapshots (recent)")
    print("-" * 40)
    try:
        async with db.async_session() as session:
            result = await session.execute(
                text("""
                    SELECT
                        COUNT(*) as total,
                        COUNT(DISTINCT whale_address) as unique_whales,
                        MAX(snapshot_timestamp) as latest,
                        MIN(snapshot_timestamp) as earliest
                    FROM whale_position_snapshots
                """)
            )
            row = result.fetchone()
            if row and row[0] > 0:
                print(f"   Total snapshots: {row[0]:,}")
                print(f"   Unique whales:   {row[1]:,}")
                print(f"   Latest:          {row[2]}")
                print(f"   Earliest:        {row[3]}")

                # Check last hour
                result2 = await session.execute(
                    text("""
                        SELECT COUNT(*) FROM whale_position_snapshots
                        WHERE snapshot_timestamp > NOW() - INTERVAL '1 hour'
                    """)
                )
                recent = result2.scalar()
                print(f"   Last hour:       {recent:,}")
            else:
                print("   No data - table is empty")
    except Exception as e:
        print(f"   ERROR: {e}")
    print()

    # Check whale_derived_trades
    print("3. whale_derived_trades")
    print("-" * 40)
    try:
        async with db.async_session() as session:
            result = await session.execute(
                text("""
                    SELECT
                        trade_status,
                        COUNT(*) as count
                    FROM whale_derived_trades
                    GROUP BY trade_status
                """)
            )
            rows = result.fetchall()
            if rows:
                for row in rows:
                    print(f"   {row[0]}: {row[1]:,} trades")
            else:
                print("   No data - table is empty")
    except Exception as e:
        print(f"   ERROR: {e}")
    print()

    # Check trader_profiles
    print("4. trader_profiles")
    print("-" * 40)
    try:
        async with db.async_session() as session:
            result = await session.execute(
                text("""
                    SELECT
                        COUNT(*) as total,
                        COUNT(CASE WHEN win_rate IS NOT NULL THEN 1 END) as with_winrate
                    FROM trader_profiles
                """)
            )
            row = result.fetchone()
            if row and row[0] > 0:
                print(f"   Total profiles:  {row[0]:,}")
                print(f"   With win rate:   {row[1]:,}")
            else:
                print("   No data - table is empty")
    except Exception as e:
        print(f"   ERROR: {e}")
    print()

    # Check discovered_whales
    print("5. discovered_whales (from leaderboard)")
    print("-" * 40)
    try:
        async with db.async_session() as session:
            result = await session.execute(
                text("""
                    SELECT
                        discovery_source,
                        COUNT(*) as count
                    FROM discovered_whales
                    GROUP BY discovery_source
                """)
            )
            rows = result.fetchall()
            if rows:
                for row in rows:
                    print(f"   {row[0]}: {row[1]:,}")
            else:
                print("   No data - table is empty")
    except Exception as e:
        print(f"   ERROR: {e}")

    print("=" * 60)
    print("DIAGNOSTIC COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    from polytrader.core.logging import setup_logging

    setup_logging()
    asyncio.run(check_whale_data())
