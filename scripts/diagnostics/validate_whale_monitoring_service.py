#!/usr/bin/env python3
"""
Validate Whale Monitoring Service

This script validates the whale monitoring service can:
1. Initialize and connect to database
2. Start and schedule all jobs
3. Execute individual monitoring tasks
4. Stop gracefully

Usage:
    python scripts/diagnostics/validate_whale_monitoring_service.py

    # Run single monitoring cycle
    python scripts/diagnostics/validate_whale_monitoring_service.py --run-cycle

    # Check database state only
    python scripts/diagnostics/validate_whale_monitoring_service.py --check-db
"""

import argparse
import asyncio
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone

# Add project paths
_project_root = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_project_root))
sys.path.insert(0, str(_project_root / "src"))

from polytrader.core.logging import setup_logging, get_logger

logger = get_logger(__name__)


async def check_database_state():
    """Check whale-related database tables have data."""
    from polytrader.data.storage import get_database
    from sqlalchemy import text

    print("\n" + "=" * 70)
    print("DATABASE STATE CHECK")
    print("=" * 70 + "\n")

    db = get_database()
    results = {}

    async with db.async_session() as session:
        # Check whale_activity_tiers
        print("1. WHALE ACTIVITY TIERS")
        print("-" * 50)
        try:
            result = await session.execute(text("""
                SELECT tracking_status, current_tier, COUNT(*)
                FROM whale_activity_tiers
                GROUP BY tracking_status, current_tier
                ORDER BY tracking_status, current_tier
            """))
            rows = result.fetchall()
            if rows:
                print("   Status/Tier breakdown:")
                for status, tier, count in rows:
                    print(f"      {status}/{tier}: {count}")
                results["whale_tiers_count"] = sum(r[2] for r in rows)
            else:
                print("   No whale tiers found")
                results["whale_tiers_count"] = 0
        except Exception as e:
            print(f"   Error: {e}")
            results["whale_tiers_count"] = 0

        print()

        # Check whale_derived_trades
        print("2. WHALE DERIVED TRADES")
        print("-" * 50)
        try:
            result = await session.execute(text("""
                SELECT trade_status, COUNT(*)
                FROM whale_derived_trades
                GROUP BY trade_status
            """))
            rows = result.fetchall()
            if rows:
                for status, count in rows:
                    print(f"   {status}: {count}")
                results["derived_trades_count"] = sum(r[1] for r in rows)

                # Recent trades
                result = await session.execute(text("""
                    SELECT COUNT(*) FROM whale_derived_trades
                    WHERE entry_timestamp > NOW() - INTERVAL '24 hours'
                """))
                recent = result.scalar()
                print(f"   Recent (24h): {recent}")
                results["recent_derived_trades"] = recent
            else:
                print("   No derived trades found")
                results["derived_trades_count"] = 0
        except Exception as e:
            print(f"   Error: {e}")
            results["derived_trades_count"] = 0

        print()

        # Check whale_position_snapshots
        print("3. WHALE POSITION SNAPSHOTS")
        print("-" * 50)
        try:
            result = await session.execute(text("""
                SELECT COUNT(*) FROM whale_position_snapshots
            """))
            total = result.scalar()
            print(f"   Total snapshots: {total}")
            results["snapshots_count"] = total

            if total > 0:
                result = await session.execute(text("""
                    SELECT MAX(snapshot_timestamp) FROM whale_position_snapshots
                """))
                latest = result.scalar()
                if latest:
                    age = datetime.now(timezone.utc) - (latest.replace(tzinfo=timezone.utc) if latest.tzinfo is None else latest)
                    print(f"   Latest: {latest} ({age.total_seconds()/60:.1f}m ago)")
                    results["snapshot_age_minutes"] = age.total_seconds() / 60
        except Exception as e:
            print(f"   Error: {e}")
            results["snapshots_count"] = 0

        print()

        # Check trader_profiles
        print("4. TRADER PROFILES")
        print("-" * 50)
        try:
            result = await session.execute(text("""
                SELECT trader_tier, COUNT(*)
                FROM trader_profiles
                WHERE trader_tier IS NOT NULL
                GROUP BY trader_tier
                ORDER BY COUNT(*) DESC
            """))
            rows = result.fetchall()
            if rows:
                for tier, count in rows:
                    print(f"   {tier}: {count}")
                results["trader_profiles_count"] = sum(r[1] for r in rows)
            else:
                print("   No trader profiles found")
                results["trader_profiles_count"] = 0
        except Exception as e:
            print(f"   Error: {e}")
            results["trader_profiles_count"] = 0

    print()
    return results


async def validate_service_initialization():
    """Validate the service can be initialized."""
    from polytrader.analytics.factors.whale_monitoring_service import (
        WhaleMonitoringService,
    )

    print("\n" + "=" * 70)
    print("SERVICE INITIALIZATION")
    print("=" * 70 + "\n")

    try:
        service = WhaleMonitoringService(
            tier1_interval_minutes=2,
            tier2_interval_minutes=5,
            tier3_interval_minutes=15,
            alert_threshold_usd=10000.0,
        )
        print("   Service created successfully")
        print(f"      Tier 1 interval: {service.tier1_interval} min")
        print(f"      Tier 2 interval: {service.tier2_interval} min")
        print(f"      Tier 3 interval: {service.tier3_interval} min")
        print(f"      Alert threshold: ${service.alert_threshold}")

        return {"initialized": True, "service": service}
    except Exception as e:
        print(f"   FAILED: {e}")
        return {"initialized": False, "error": str(e)}


async def validate_service_startup():
    """Validate the service can start and schedule jobs."""
    from polytrader.analytics.factors.whale_monitoring_service import (
        WhaleMonitoringService,
    )

    print("\n" + "=" * 70)
    print("SERVICE STARTUP")
    print("=" * 70 + "\n")

    service = WhaleMonitoringService()

    try:
        await service.start()
        print("   Service started successfully")
        print(f"      Running: {service.is_running}")

        # Check scheduled jobs
        jobs = service.scheduler.get_jobs()
        print(f"      Jobs scheduled: {len(jobs)}")

        expected_jobs = [
            "whale_tier1_hot",
            "whale_tier2_warm",
            "whale_tier3_cold",
            "whale_trade_derivation",
            "whale_tier_demotion",
            "whale_snapshot_collection",
            "whale_leaderboard_discovery",
            "whale_lifecycle_check",
            "whale_profile_updates",
            "whale_performance_history",
        ]

        job_ids = [job.id for job in jobs]
        missing_jobs = [j for j in expected_jobs if j not in job_ids]

        if missing_jobs:
            print(f"      Missing jobs: {missing_jobs}")
        else:
            print("      All expected jobs scheduled")

        for job in jobs:
            next_run = job.next_run_time
            if next_run:
                print(f"         - {job.id}: next run {next_run.strftime('%H:%M:%S')}")

        # Stop gracefully
        await service.stop()
        print("   Service stopped successfully")
        print(f"      Running: {service.is_running}")

        return {"started": True, "jobs_count": len(jobs), "missing_jobs": missing_jobs}

    except Exception as e:
        print(f"   FAILED: {e}")
        import traceback
        traceback.print_exc()

        # Try to stop
        try:
            await service.stop()
        except Exception:
            pass

        return {"started": False, "error": str(e)}


async def run_single_monitoring_cycle():
    """Run a single monitoring cycle to verify functionality."""
    from polytrader.analytics.factors.whale_monitoring_service import (
        WhaleMonitoringService,
    )

    print("\n" + "=" * 70)
    print("SINGLE MONITORING CYCLE")
    print("=" * 70 + "\n")

    service = WhaleMonitoringService()
    results = {}

    try:
        # Initialize tracker
        print("1. Initializing whale activity tracker...")
        await service._initialize_tracker()
        if service._whale_activity_tracker:
            stats = service._whale_activity_tracker.get_tier_stats()
            print(f"   Tier stats: {stats}")
            results["tracker_initialized"] = True
        else:
            print("   WARNING: Tracker not initialized")
            results["tracker_initialized"] = False

        # Run tier 1 monitoring
        print("\n2. Running Tier 1 (hot) monitoring...")
        stats_before = service._stats.copy()
        await service._monitor_tier1_hot()
        print(f"   Tier 1 runs: {service._stats['tier1_runs']}")
        print(f"   Errors: {service._stats['errors']}")
        results["tier1_success"] = service._stats["errors"] == stats_before["errors"]

        # Run trade derivation
        print("\n3. Running trade derivation...")
        stats_before = service._stats.copy()
        await service._derive_whale_trades()
        print(f"   Derivation runs: {service._stats['derivation_runs']}")
        print(f"   Errors: {service._stats['errors']}")
        results["derivation_success"] = service._stats["errors"] == stats_before["errors"]

        # Run tier demotion check
        print("\n4. Running tier demotion check...")
        stats_before = service._stats.copy()
        await service._check_tier_demotions()
        print(f"   Errors: {service._stats['errors']}")
        results["demotion_success"] = service._stats["errors"] == stats_before["errors"]

        print("\n" + "-" * 50)
        print("Cycle Summary:")
        print(f"   Total stats: {service._stats}")

        return results

    except Exception as e:
        print(f"   FAILED: {e}")
        import traceback
        traceback.print_exc()
        return {"error": str(e)}


async def main():
    parser = argparse.ArgumentParser(
        description="Validate Whale Monitoring Service"
    )
    parser.add_argument(
        "--run-cycle",
        action="store_true",
        help="Run a single monitoring cycle",
    )
    parser.add_argument(
        "--check-db",
        action="store_true",
        help="Only check database state",
    )
    args = parser.parse_args()

    setup_logging()

    print("\n" + "=" * 70)
    print("WHALE MONITORING SERVICE VALIDATION")
    print(f"Time: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 70)

    all_results = {}
    issues = []

    # Always check database
    db_results = await check_database_state()
    all_results["database"] = db_results

    if db_results.get("whale_tiers_count", 0) == 0:
        issues.append("No whale activity tiers - service may need to initialize")
    if db_results.get("snapshots_count", 0) == 0:
        issues.append("No position snapshots - snapshot collection not running")

    if args.check_db:
        # Exit early if only checking DB
        pass
    else:
        # Validate initialization
        init_results = await validate_service_initialization()
        all_results["initialization"] = init_results

        if not init_results.get("initialized"):
            issues.append(f"Service init failed: {init_results.get('error')}")
        else:
            # Validate startup
            startup_results = await validate_service_startup()
            all_results["startup"] = startup_results

            if not startup_results.get("started"):
                issues.append(f"Service startup failed: {startup_results.get('error')}")
            elif startup_results.get("missing_jobs"):
                issues.append(f"Missing jobs: {startup_results['missing_jobs']}")

            # Run single cycle if requested
            if args.run_cycle:
                cycle_results = await run_single_monitoring_cycle()
                all_results["cycle"] = cycle_results

                if cycle_results.get("error"):
                    issues.append(f"Cycle failed: {cycle_results['error']}")
                elif not cycle_results.get("tracker_initialized"):
                    issues.append("Tracker initialization failed")

    # Summary
    print("\n" + "=" * 70)
    print("VALIDATION SUMMARY")
    print("=" * 70)

    if issues:
        print("\nISSUES FOUND:")
        for issue in issues:
            print(f"   {issue}")
        print("\n")
        sys.exit(1)
    else:
        print("\n All validations passed!")
        print("\nThe whale monitoring service is ready for deployment.")
        print("\nTo deploy on Railway, add a new service with:")
        print("   Start command: deployment/railway/start-whale-monitoring.sh")
        print("\n")


if __name__ == "__main__":
    asyncio.run(main())
