#!/usr/bin/env python3
"""
Production health check for IC computation service.

Run this via Railway CLI:
  railway run python scripts/validate_ic_health.py

Or locally:
  python scripts/validate_ic_health.py
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.cache import get_cache, is_redis_cache
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.orchestration.ic_computation_service import get_ic_service

logger = get_logger(__name__)


def check_ic_service_status():
    """Check if IC service is initialized."""
    print("=" * 70)
    print("IC SERVICE STATUS CHECK")
    print("=" * 70)
    print()

    ic_service = get_ic_service()

    if ic_service is None:
        print("❌ IC Service: NOT INITIALIZED")
        print("   Impact: IC computation will NOT run")
        print("   Action: Check initialization logs for errors")
        return False

    print("✅ IC Service: INITIALIZED")
    print()

    # Get service stats
    try:
        stats = ic_service.get_stats()
        print("📊 Service Statistics:")
        print(f"   Last run: {stats.get('last_run', 'Never')}")
        print(f"   Total computations: {stats.get('computation_count', 0)}")
        print(f"   Service active: {stats.get('service_active', False)}")
    except Exception as e:
        print(f"⚠️  Could not get stats: {e}")

    print()
    return True


def check_cache_status():
    """Check cache configuration."""
    print("=" * 70)
    print("CACHE STATUS CHECK")
    print("=" * 70)
    print()

    cache = get_cache()
    using_redis = is_redis_cache()

    if using_redis:
        print("✅ Cache Type: Redis (signal caching enabled)")
        try:
            cache.client.ping()
            print("✅ Redis Status: Connected")

            # Count signal cache keys
            signal_keys = cache.client.keys("*signal:recent:*")
            print(f"📊 Signal cache keys: {len(signal_keys)}")

            if len(signal_keys) > 0:
                print("✅ Signal caching is ACTIVE!")
            else:
                print("⚠️  No signal cache keys yet")
                print("   (Normal if IC hasn't run)")
        except Exception as e:
            print(f"❌ Redis Error: {e}")
    else:
        print("⚠️  Cache Type: In-Memory")
        print("   Impact: Signal caching limited to single process")

    print()


def check_database_ic_metrics():
    """Check if IC metrics exist in database."""
    print("=" * 70)
    print("DATABASE IC METRICS CHECK")
    print("=" * 70)
    print()

    try:
        db = get_database()

        # Check if table exists
        with db.session() as session:
            result = session.execute(
                """
                SELECT COUNT(*) as count
                FROM information_schema.tables
                WHERE table_name = 'strategy_ic_metrics'
                """
            )
            table_exists = result.scalar() > 0

        if not table_exists:
            print("❌ Table 'strategy_ic_metrics' does NOT exist")
            print("   Action: Run migration 025c_add_ic_metrics_table.sql")
            print()
            return

        print("✅ Table 'strategy_ic_metrics' exists")

        # Check for metrics
        with db.session() as session:
            result = session.execute(
                """
                SELECT
                    COUNT(*) as total_metrics,
                    COUNT(DISTINCT strategy_name) as unique_strategies,
                    MAX(analysis_timestamp) as most_recent
                FROM strategy_ic_metrics
                """
            )
            row = result.fetchone()

        total_metrics = row[0]
        unique_strategies = row[1]
        most_recent = row[2]

        print(f"📊 Total IC metrics: {total_metrics}")
        print(f"📊 Unique strategies: {unique_strategies}")
        print(f"📊 Most recent analysis: {most_recent}")

        if total_metrics > 0:
            print("✅ IC metrics are being stored!")
        else:
            print("⚠️  No IC metrics stored yet")
            print("   (Normal if IC hasn't run)")

        print()

    except Exception as e:
        print(f"❌ Database check failed: {e}")
        print()


def check_outcome_data():
    """Check if outcome data exists for IC computation."""
    print("=" * 70)
    print("OUTCOME DATA CHECK")
    print("=" * 70)
    print()

    try:
        db = get_database()

        with db.session() as session:
            result = session.execute(
                """
                SELECT
                    COUNT(*) as total_outcomes,
                    COUNT(CASE WHEN signal_timestamp IS NOT NULL THEN 1 END) as with_signals,
                    COUNT(DISTINCT strategy_name) as unique_strategies
                FROM trade_outcomes
                WHERE exit_timestamp > NOW() - INTERVAL '90 days'
                """
            )
            row = result.fetchone()

        total = row[0]
        with_signals = row[1]
        strategies = row[2]

        print(f"📊 Total outcomes (90d): {total}")
        print(f"📊 Outcomes with signals: {with_signals}")
        print(f"📊 Unique strategies: {strategies}")

        if total >= 80:
            print("✅ Sufficient data for IC computation")
        else:
            print(f"⚠️  Need {80 - total} more outcomes for IC (min 80)")

        print()

    except Exception as e:
        print(f"❌ Outcome data check failed: {e}")
        print()


def main():
    """Run all health checks."""
    print()
    print("=" * 70)
    print("IC COMPUTATION SERVICE - PRODUCTION HEALTH CHECK")
    print("=" * 70)
    print()

    # Run checks
    ic_ok = check_ic_service_status()
    check_cache_status()
    check_database_ic_metrics()
    check_outcome_data()

    # Summary
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print()

    if ic_ok:
        print("✅ IC Service: Operational")
        print()
        print("Next steps:")
        print("1. Wait 24h for scheduled IC computation")
        print("2. OR trigger manually: python scripts/trigger_ic_computation.py")
        print("3. Monitor logs for 'ic_computation_started'")
    else:
        print("❌ IC Service: NOT operational")
        print()
        print("Action required:")
        print("1. Check initialization logs for CRITICAL errors")
        print("2. Verify all dependencies are available")
        print("3. Check that database migrations have run")

    print()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\n❌ Health check failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
