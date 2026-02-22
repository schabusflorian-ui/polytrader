#!/usr/bin/env python3
"""
Diagnose IC service status in production.

This script checks:
1. Whether IC service is initialized
2. Whether IC computation task is scheduled
3. Database state (outcomes, metrics)
4. Any errors preventing IC from running

Run via: railway run python scripts/diagnose_ic_production.py
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


def main():
    print("=" * 70)
    print("IC SERVICE DIAGNOSTIC - PRODUCTION")
    print("=" * 70)
    print()

    # Check 1: IC Service Initialization
    print("1. IC Service Initialization Status")
    print("-" * 70)
    try:
        from polytrader.orchestration.ic_computation_service import get_ic_service

        ic_service = get_ic_service()

        if ic_service is None:
            print("❌ IC Service: NOT INITIALIZED")
            print("   This means initialize_ic_service() was never called,")
            print("   or it failed with an exception during initialization.")
            print()
        else:
            print("✅ IC Service: INITIALIZED")
            print(f"   Type: {type(ic_service).__name__}")
            print(f"   Database: {ic_service.database is not None}")
            print(f"   IC Calculator: {ic_service.ic_calc is not None}")
            print(f"   Outcome Store: {ic_service.outcome_store is not None}")

            # Get service stats
            try:
                stats = ic_service.get_stats()
                print(f"   Last run: {stats.get('last_run', 'Never')}")
                print(f"   Computation count: {stats.get('computation_count', 0)}")
                print(f"   Service active: {stats.get('service_active', False)}")
            except Exception as e:
                print(f"   ⚠️  Could not get stats: {e}")

            print()

    except Exception as e:
        print(f"❌ Error checking IC service: {e}")
        import traceback
        traceback.print_exc()
        print()

    # Check 2: Outcome Store
    print("2. Outcome Store Status")
    print("-" * 70)
    try:
        from polytrader.data.storage.outcome_store import get_outcome_store

        outcome_store = get_outcome_store()

        if outcome_store is None:
            print("❌ Outcome Store: NOT INITIALIZED")
            print()
        else:
            print("✅ Outcome Store: INITIALIZED")
            print(f"   Type: {type(outcome_store).__name__}")
            print()

    except Exception as e:
        print(f"❌ Error checking outcome store: {e}")
        print()

    # Check 3: Database - Trade Outcomes
    print("3. Trade Outcomes (Data for IC Computation)")
    print("-" * 70)
    try:
        from polytrader.data.storage import get_database

        db = get_database()

        with db.session() as session:
            result = session.execute(
                """
                SELECT
                    COUNT(*) as total_outcomes,
                    COUNT(CASE WHEN signal_timestamp IS NOT NULL THEN 1 END) as with_signals,
                    COUNT(DISTINCT strategy_name) as unique_strategies,
                    MAX(exit_timestamp) as most_recent
                FROM trade_outcomes
                WHERE exit_timestamp > NOW() - INTERVAL '90 days'
                """
            )
            row = result.fetchone()

        total = row[0]
        with_signals = row[1]
        strategies = row[2]
        most_recent = row[3]

        print(f"   Total outcomes (90d): {total}")
        print(f"   With signals: {with_signals}")
        print(f"   Unique strategies: {strategies}")
        print(f"   Most recent: {most_recent or 'None'}")

        if total >= 80:
            print("   ✅ Sufficient data for IC computation")
        elif total > 0:
            print(f"   ⚠️  Need {80 - total} more outcomes for IC (min 80)")
        else:
            print("   ❌ NO TRADE OUTCOMES FOUND")
            print("      IC computation cannot run without trade outcome data")

        print()

    except Exception as e:
        print(f"❌ Error checking trade outcomes: {e}")
        import traceback
        traceback.print_exc()
        print()

    # Check 4: Database - IC Metrics
    print("4. IC Metrics (IC Computation Results)")
    print("-" * 70)
    try:
        from polytrader.data.storage import get_database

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
            print("   ❌ Table 'strategy_ic_metrics' does NOT exist")
            print("      Run migration: 025c_add_ic_metrics_table.sql")
            print()
        else:
            print("   ✅ Table 'strategy_ic_metrics' exists")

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

            print(f"   Total IC metrics: {total_metrics}")
            print(f"   Unique strategies: {unique_strategies}")
            print(f"   Most recent: {most_recent or 'Never'}")

            if total_metrics > 0:
                print("   ✅ IC metrics are being stored!")
            else:
                print("   ⚠️  No IC metrics stored yet")
                print("      (Normal if IC hasn't run or no trade outcomes)")

            print()

    except Exception as e:
        print(f"❌ Error checking IC metrics: {e}")
        import traceback
        traceback.print_exc()
        print()

    # Check 5: Cache Configuration
    print("5. Cache Configuration (Signal Caching)")
    print("-" * 70)
    try:
        from polytrader.core.cache import get_cache, is_redis_cache

        cache = get_cache()
        using_redis = is_redis_cache()

        if using_redis:
            print("   ✅ Cache Type: Redis (signal caching enabled)")
            try:
                cache.client.ping()
                print("   ✅ Redis Status: Connected")

                # Count signal cache keys
                signal_keys = cache.client.keys("*signal:recent:*")
                print(f"   Signal cache keys: {len(signal_keys)}")

                if len(signal_keys) > 0:
                    print("   ✅ Signal caching is ACTIVE!")
                else:
                    print("   ⚠️  No signal cache keys yet")
                    print("      (Normal if IC hasn't run)")

            except Exception as e:
                print(f"   ❌ Redis Error: {e}")

        else:
            print("   ⚠️  Cache Type: In-Memory")
            print("      Signal caching limited to single process")

        print()

    except Exception as e:
        print(f"❌ Error checking cache: {e}")
        print()

    # Summary
    print("=" * 70)
    print("DIAGNOSTIC SUMMARY")
    print("=" * 70)
    print()

    try:
        from polytrader.orchestration.ic_computation_service import get_ic_service
        from polytrader.data.storage import get_database

        ic_service = get_ic_service()
        db = get_database()

        with db.session() as session:
            result = session.execute(
                "SELECT COUNT(*) FROM trade_outcomes WHERE exit_timestamp > NOW() - INTERVAL '90 days'"
            )
            outcome_count = result.scalar()

        if ic_service is None:
            print("❌ CRITICAL: IC service not initialized")
            print()
            print("Possible causes:")
            print("1. initialize_ic_service() failed with exception")
            print("2. Check for CRITICAL logs: ic_service_initialization_failed")
            print("3. Verify Database, ICCalculator, and OutcomeStore are available")
            print()
            print("Next steps:")
            print("1. Check Railway logs for: ic_service_initialization_failed")
            print("2. Look for traceback in logs")
            print("3. Verify dependencies are properly initialized")

        elif outcome_count == 0:
            print("✅ IC service: Initialized")
            print("⚠️  Trade outcomes: NONE")
            print()
            print("Diagnosis:")
            print("IC service is working, but has no data to process.")
            print()
            print("Why no trade outcomes?")
            print("1. No trades have been executed yet")
            print("2. Outcome tracking not enabled on executed trades")
            print("3. Database table 'trade_outcomes' is empty")
            print()
            print("Next steps:")
            print("1. Execute some trades to generate outcomes")
            print("2. Verify outcome tracking is enabled in trading loop")
            print("3. Wait for trades to complete and outcomes to be recorded")

        else:
            print("✅ IC service: Initialized")
            print(f"✅ Trade outcomes: {outcome_count} available")
            print()
            print("System looks healthy!")
            print()
            print("To trigger IC computation manually:")
            print("1. Run: python scripts/trigger_ic_computation.py")
            print("2. Or wait for daily scheduled run (every 24h)")
            print()
            print("Expected logs after IC runs:")
            print("- ic_computation_started")
            print("- signals_retrieved_for_ic")
            print("- signal_cache_hit (on second+ query)")
            print("- ic_analysis_complete")
            print("- ic_metrics_stored")

    except Exception as e:
        print(f"❌ Error generating summary: {e}")

    print()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\n❌ Diagnostic failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
