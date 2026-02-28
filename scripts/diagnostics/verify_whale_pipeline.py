#!/usr/bin/env python3
"""
Verify Whale Pipeline End-to-End

Run this script on Railway to check:
1. Preloaded whales are in the system
2. Position snapshots are being collected
3. Factor calculations have whale data
4. Signals can be generated

Usage:
    railway run python scripts/diagnostics/verify_whale_pipeline.py
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone

# Add project paths
_project_root = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_project_root))
sys.path.insert(0, str(_project_root / "src"))

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)


async def verify_whale_pipeline():
    """Run all whale pipeline verification checks."""

    print("\n" + "=" * 70)
    print("WHALE PIPELINE VERIFICATION")
    print("=" * 70 + "\n")

    db = get_database()
    results = {}

    async with db.async_session() as session:
        from sqlalchemy import text

        # =====================================================================
        # CHECK 1: Preloaded Whales in curated_whales.py
        # =====================================================================
        print("1. PRELOADED WHALES (curated_whales.py)")
        print("-" * 50)
        try:
            from polytrader.analytics.factors.curated_whales import get_all_whale_addresses, KNOWN_WHALES
            whale_addresses = get_all_whale_addresses()
            print(f"   ✅ Curated whale addresses: {len(whale_addresses)}")
            print(f"   ✅ KNOWN_WHALES dict entries: {len(KNOWN_WHALES)}")
            results["curated_whales"] = len(whale_addresses)

            # Show first 5
            print("\n   Sample addresses:")
            for addr in whale_addresses[:5]:
                print(f"      - {addr[:20]}...{addr[-8:]}")
        except Exception as e:
            print(f"   ❌ Error loading curated whales: {e}")
            results["curated_whales"] = 0

        print()

        # =====================================================================
        # CHECK 2: Whale Position Snapshots Table
        # =====================================================================
        print("2. WHALE POSITION SNAPSHOTS")
        print("-" * 50)
        try:
            # Total count
            result = await session.execute(text("SELECT COUNT(*) FROM whale_position_snapshots"))
            total_snapshots = result.scalar()
            print(f"   Total snapshots: {total_snapshots}")
            results["total_snapshots"] = total_snapshots

            # Recent snapshots (last 24h)
            result = await session.execute(text("""
                SELECT COUNT(*) FROM whale_position_snapshots
                WHERE snapshot_timestamp > NOW() - INTERVAL '24 hours'
            """))
            recent_snapshots = result.scalar()
            print(f"   Snapshots (last 24h): {recent_snapshots}")
            results["recent_snapshots_24h"] = recent_snapshots

            # Unique whales tracked
            result = await session.execute(text("""
                SELECT COUNT(DISTINCT whale_address) FROM whale_position_snapshots
            """))
            unique_whales = result.scalar()
            print(f"   Unique whales tracked: {unique_whales}")
            results["unique_whales_tracked"] = unique_whales

            # Latest snapshot time
            result = await session.execute(text("""
                SELECT MAX(snapshot_timestamp) FROM whale_position_snapshots
            """))
            latest = result.scalar()
            if latest:
                age = datetime.now(timezone.utc) - (latest.replace(tzinfo=timezone.utc) if latest.tzinfo is None else latest)
                print(f"   Latest snapshot: {latest} ({age.total_seconds()/3600:.1f}h ago)")
                results["latest_snapshot_age_hours"] = age.total_seconds() / 3600
            else:
                print("   ⚠️ No snapshots found!")
                results["latest_snapshot_age_hours"] = None

        except Exception as e:
            print(f"   ❌ Error querying snapshots: {e}")
            results["total_snapshots"] = 0

        print()

        # =====================================================================
        # CHECK 3: Trader Profiles Table
        # =====================================================================
        print("3. TRADER PROFILES")
        print("-" * 50)
        try:
            # Total trader profiles
            result = await session.execute(text("SELECT COUNT(*) FROM trader_profiles"))
            total_profiles = result.scalar()
            print(f"   Total profiles: {total_profiles}")
            results["total_profiles"] = total_profiles

            # Profiles by tier
            result = await session.execute(text("""
                SELECT trader_tier, COUNT(*)
                FROM trader_profiles
                GROUP BY trader_tier
                ORDER BY COUNT(*) DESC
            """))
            tiers = result.fetchall()
            print("   By tier:")
            for tier, count in tiers:
                print(f"      - {tier or 'unknown'}: {count}")

            # Recently updated (last 7 days)
            result = await session.execute(text("""
                SELECT COUNT(*) FROM trader_profiles
                WHERE api_last_updated > NOW() - INTERVAL '7 days'
            """))
            recent_profiles = result.scalar()
            print(f"   Recently updated (7d): {recent_profiles}")
            results["recent_profiles_7d"] = recent_profiles

        except Exception as e:
            print(f"   ❌ Error querying trader_profiles: {e}")
            results["total_profiles"] = 0

        print()

        # =====================================================================
        # CHECK 4: Trader Market Activity
        # =====================================================================
        print("4. TRADER MARKET ACTIVITY")
        print("-" * 50)
        try:
            result = await session.execute(text("SELECT COUNT(*) FROM trader_market_activity"))
            total_activity = result.scalar()
            print(f"   Total activity records: {total_activity}")
            results["total_market_activity"] = total_activity

            # Whale activity specifically
            result = await session.execute(text("""
                SELECT COUNT(*) FROM trader_market_activity tma
                JOIN trader_profiles tp ON tma.trader_id = tp.id
                WHERE tp.trader_tier IN ('whale', 'profitable')
            """))
            whale_activity = result.scalar()
            print(f"   Whale/profitable activity: {whale_activity}")
            results["whale_market_activity"] = whale_activity

        except Exception as e:
            print(f"   ❌ Error querying trader_market_activity: {e}")
            results["total_market_activity"] = 0

        print()

        # =====================================================================
        # CHECK 5: Market Factor Scores (Phase 2 Factors)
        # =====================================================================
        print("5. MARKET FACTOR SCORES (Phase 2 Whale Factors)")
        print("-" * 50)
        try:
            # Check if Phase 2 columns exist
            result = await session.execute(text("""
                SELECT column_name FROM information_schema.columns
                WHERE table_name = 'market_factor_scores'
                AND column_name IN ('smart_money_factor', 'whale_activity_factor')
            """))
            columns = [row[0] for row in result.fetchall()]
            print(f"   Phase 2 columns exist: {columns}")
            results["phase2_columns"] = columns

            if 'smart_money_factor' in columns:
                # Check for non-null values
                result = await session.execute(text("""
                    SELECT COUNT(*) FROM market_factor_scores
                    WHERE smart_money_factor IS NOT NULL
                """))
                smart_money_count = result.scalar()
                print(f"   Rows with smart_money_factor: {smart_money_count}")
                results["smart_money_factor_count"] = smart_money_count

                result = await session.execute(text("""
                    SELECT COUNT(*) FROM market_factor_scores
                    WHERE whale_activity_factor IS NOT NULL
                """))
                whale_activity_count = result.scalar()
                print(f"   Rows with whale_activity_factor: {whale_activity_count}")
                results["whale_activity_factor_count"] = whale_activity_count

                # Sample values
                result = await session.execute(text("""
                    SELECT market_id, smart_money_factor, whale_activity_factor, score_date
                    FROM market_factor_scores
                    WHERE smart_money_factor IS NOT NULL
                    ORDER BY score_date DESC
                    LIMIT 5
                """))
                samples = result.fetchall()
                if samples:
                    print("\n   Sample factor values:")
                    for market_id, smf, waf, date in samples:
                        print(f"      {market_id[:30]}... smf={smf:.3f}, waf={waf:.3f} @ {date}")
            else:
                print("   ⚠️ Phase 2 columns not found - run migration 067!")
                results["smart_money_factor_count"] = 0
                results["whale_activity_factor_count"] = 0

        except Exception as e:
            print(f"   ❌ Error querying market_factor_scores: {e}")
            results["phase2_columns"] = []

        print()

        # =====================================================================
        # CHECK 6: Whale Discovery (New Whales)
        # =====================================================================
        print("6. WHALE DISCOVERY (New Whales)")
        print("-" * 50)
        try:
            # Check for whales discovered in last 30 days
            result = await session.execute(text("""
                SELECT COUNT(*) FROM trader_profiles
                WHERE trader_tier = 'whale'
                AND created_at > NOW() - INTERVAL '30 days'
            """))
            new_whales = result.scalar()
            print(f"   New whales (last 30d): {new_whales}")
            results["new_whales_30d"] = new_whales

            # High performers discovered
            result = await session.execute(text("""
                SELECT COUNT(*) FROM trader_profiles
                WHERE win_rate >= 0.60 AND total_positions >= 20
                AND created_at > NOW() - INTERVAL '30 days'
            """))
            high_performers = result.scalar()
            print(f"   High performers discovered (30d): {high_performers}")
            results["high_performers_30d"] = high_performers

        except Exception as e:
            print(f"   ❌ Error querying whale discovery: {e}")
            results["new_whales_30d"] = 0

        print()

        # =====================================================================
        # SUMMARY
        # =====================================================================
        print("=" * 70)
        print("SUMMARY")
        print("=" * 70)

        issues = []

        if results.get("curated_whales", 0) < 10:
            issues.append("⚠️ Less than 10 curated whales loaded")

        if results.get("total_snapshots", 0) == 0:
            issues.append("❌ NO whale position snapshots! Collection not running?")
        elif results.get("recent_snapshots_24h", 0) == 0:
            issues.append("⚠️ No snapshots in last 24h - collection may be stalled")

        if results.get("latest_snapshot_age_hours") and results["latest_snapshot_age_hours"] > 12:
            issues.append(f"⚠️ Latest snapshot is {results['latest_snapshot_age_hours']:.1f}h old")

        if results.get("total_profiles", 0) == 0:
            issues.append("❌ NO trader profiles! Profiling not running?")

        if results.get("recent_profiles_7d", 0) == 0:
            issues.append("⚠️ No profiles updated in 7 days")

        if not results.get("phase2_columns"):
            issues.append("❌ Phase 2 columns missing - run migration 067!")
        elif results.get("smart_money_factor_count", 0) == 0:
            issues.append("⚠️ No smart_money_factor values - factor calculation not storing Phase 2?")

        if results.get("whale_market_activity", 0) == 0:
            issues.append("⚠️ No whale market activity - can't calculate whale factors")

        if issues:
            print("\nISSUES FOUND:")
            for issue in issues:
                print(f"   {issue}")
        else:
            print("\n✅ All checks passed! Whale pipeline appears healthy.")

        print("\n" + "=" * 70)

        return results


async def main():
    """Main entry point."""
    try:
        results = await verify_whale_pipeline()

        # Exit with error code if critical issues
        if results.get("total_snapshots", 0) == 0:
            sys.exit(1)
        if not results.get("phase2_columns"):
            sys.exit(1)

    except Exception as e:
        print(f"\n❌ FATAL ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
