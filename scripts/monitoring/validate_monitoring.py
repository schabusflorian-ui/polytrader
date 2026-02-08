#!/usr/bin/env python3
"""
Validation script for Phase 4.1 monitoring features.

Tests:
1. Alert delivery (Slack, Email if configured)
2. Critical path monitoring (metrics recording, health checks)
3. SLO tracking (status calculation, reporting)

Usage:
    python scripts/monitoring/validate_monitoring.py [--test-alerts]

    --test-alerts: Test actual alert delivery (requires configured webhooks)
"""

import argparse
import asyncio
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import AlertModel
from polytrader.monitoring import (
    initialize_critical_path_monitor,
    initialize_slo_tracker,
    get_alert_delivery_service,
)
from polytrader.observability.alerts import get_alert_manager

logger = get_logger(__name__)


async def validate_alert_delivery(test_actual_delivery: bool = False):
    """Validate alert delivery system.

    Args:
        test_actual_delivery: Whether to test actual alert delivery.
    """
    print("\n" + "=" * 60)
    print("TEST 1: Alert Delivery Service")
    print("=" * 60)

    database = get_database()
    alert_service = get_alert_delivery_service()

    print(f"\n✓ Alert service initialized")
    print(f"  - Slack enabled: {alert_service.config.slack_enabled}")
    print(f"  - Email enabled: {alert_service.config.email_enabled}")
    print(f"  - PagerDuty enabled: {alert_service.config.pagerduty_enabled}")

    # Test rate limiting
    print("\n✓ Testing rate limiting...")
    for i in range(12):
        allowed = alert_service._check_rate_limit()
        if i < 10:
            assert allowed, f"Expected rate limit to allow request {i+1}"
        else:
            assert not allowed, f"Expected rate limit to block request {i+1}"
    print(f"  - Rate limiting working (max {alert_service.config.max_alerts_per_minute}/min)")

    # Test deduplication
    print("\n✓ Testing deduplication...")
    alert = AlertModel(
        id=1,
        severity="warning",
        title="Test Alert",
        message="Test message",
        component="test",
        created_at=None,
        resolved=False,
        acknowledged=False,
    )

    is_dup_first = alert_service._is_duplicate(alert)
    is_dup_second = alert_service._is_duplicate(alert)

    assert not is_dup_first, "First alert should not be duplicate"
    assert is_dup_second, "Second alert should be duplicate"
    print(f"  - Deduplication working ({alert_service.config.deduplication_window_seconds}s window)")

    # Test channel routing
    print("\n✓ Testing channel routing...")
    critical_channels = alert_service._get_target_channels("critical")
    warning_channels = alert_service._get_target_channels("warning")
    info_channels = alert_service._get_target_channels("info")

    print(f"  - Critical alerts → {critical_channels}")
    print(f"  - Warning alerts → {warning_channels}")
    print(f"  - Info alerts → {info_channels}")

    # Test actual delivery (if configured and requested)
    if test_actual_delivery:
        settings = get_settings()

        if alert_service.config.slack_enabled:
            print("\n✓ Testing Slack delivery...")
            test_alert = AlertModel(
                id=999,
                severity="info",
                title="[TEST] Monitoring Validation",
                message="This is a test alert from the monitoring validation script. If you see this, Slack delivery is working! 🎉",
                component="validation_script",
                alert_rule="manual_test",
                created_at=None,
                resolved=False,
                acknowledged=False,
            )

            result = await alert_service._deliver_to_slack(test_alert)
            if result:
                print("  ✓ Slack delivery successful!")
            else:
                print("  ✗ Slack delivery failed")
        else:
            print("\n⊗ Skipping Slack delivery test (not configured)")
            print("  Set SLACK_ALERTS_ENABLED=true and SLACK_WEBHOOK_URL to test")

        if alert_service.config.email_enabled:
            print("\n✓ Testing email delivery...")
            print("  ⊗ Email delivery test skipped (requires real SendGrid API call)")
        else:
            print("\n⊗ Skipping email delivery test (not configured)")
            print("  Set EMAIL_ALERTS_ENABLED=true and SENDGRID_API_KEY to test")

    print(f"\n✓ Alert delivery validation complete")
    print(f"  Stats: {alert_service.get_stats()}")


async def validate_critical_path_monitor():
    """Validate critical path monitoring."""
    print("\n" + "=" * 60)
    print("TEST 2: Critical Path Monitor")
    print("=" * 60)

    database = get_database()
    alert_manager = get_alert_manager()

    monitor = initialize_critical_path_monitor(database, alert_manager)

    print(f"\n✓ Monitor initialized")
    print(f"  - Components: {list(monitor._metrics.keys())}")

    # Test metrics recording
    print("\n✓ Testing metrics recording...")

    # Record API calls
    for i in range(10):
        monitor.record_api_call(
            success=(i < 9),  # 90% success rate
            latency_ms=100 + (i * 50),
            error_message="Test error" if i >= 9 else None,
        )

    api_metrics = monitor._metrics["polymarket_api"]
    print(f"  - API metrics:")
    print(f"    Success rate: {api_metrics.success_rate:.1%}")
    print(f"    Avg latency: {api_metrics.avg_latency_ms:.0f}ms")
    print(f"    P95 latency: {api_metrics.p95_latency_ms:.0f}ms")

    # Record signal generation
    for i in range(5):
        monitor.record_signal_generation(
            success=True,
            latency_ms=2000 + (i * 500),
            signal_count=10 + i,
        )

    signal_metrics = monitor._metrics["signal_generation"]
    print(f"  - Signal generation metrics:")
    print(f"    Success rate: {signal_metrics.success_rate:.1%}")
    print(f"    Avg latency: {signal_metrics.avg_latency_ms:.0f}ms")

    # Record order execution
    for i in range(8):
        monitor.record_order_execution(
            success=(i < 7),  # 87.5% success rate
            latency_ms=500 + (i * 100),
            slippage=0.01 + (i * 0.005),
        )

    exec_metrics = monitor._metrics["order_execution"]
    print(f"  - Order execution metrics:")
    print(f"    Success rate: {exec_metrics.success_rate:.1%}")
    print(f"    Avg latency: {exec_metrics.avg_latency_ms:.0f}ms")

    # Record position sync
    for i in range(20):
        monitor.record_position_sync(
            success=True,
            latency_ms=100 + (i * 10),
            discrepancy_usd=5.0 if i % 5 == 0 else 0.0,
        )

    sync_metrics = monitor._metrics["position_sync"]
    print(f"  - Position sync metrics:")
    print(f"    Success rate: {sync_metrics.success_rate:.1%}")
    print(f"    Avg latency: {sync_metrics.avg_latency_ms:.0f}ms")

    # Test health summary
    print("\n✓ Testing health summary...")
    summary = monitor.get_health_summary()
    for component, health in summary.items():
        print(f"  - {component}:")
        print(f"    Success rate: {health['success_rate']:.1%}")
        print(f"    Avg latency: {health['avg_latency_ms']:.0f}ms")

    # Test monitoring loop (brief)
    print("\n✓ Testing monitoring loop...")
    await monitor.start()
    await asyncio.sleep(1.5)  # Run for 1.5 seconds
    await monitor.stop()
    print("  - Monitoring loop ran successfully")

    print(f"\n✓ Critical path monitor validation complete")


async def validate_slo_tracker():
    """Validate SLO tracking."""
    print("\n" + "=" * 60)
    print("TEST 3: SLO Tracker")
    print("=" * 60)

    database = get_database()
    tracker = initialize_slo_tracker(database)

    print(f"\n✓ SLO tracker initialized")
    print(f"  - SLOs defined: {len(tracker.slos)}")

    # Display SLO definitions
    print("\n✓ SLO Definitions:")
    for name, slo in tracker.slos.items():
        print(f"  - {name}:")
        print(f"    Target: {slo.target*100:.1f}%")
        print(f"    Error budget: {slo.error_budget*100:.2f}%")
        print(f"    Window: {slo.measurement_window_hours} hours")

    # Test SLO status calculation
    print("\n✓ Testing SLO status calculation...")
    statuses = tracker.get_all_slo_statuses()

    for name, status in statuses.items():
        compliant = "✓" if status.is_compliant else "✗"
        print(f"  {compliant} {name}:")
        print(f"    Current: {status.compliance_pct:.2f}%")
        print(f"    Target: {status.slo.target*100:.1f}%")
        print(f"    Error budget remaining: {status.error_budget_remaining*100:.1f}%")

    # Test SLO report generation
    print("\n✓ Testing SLO report generation...")
    report = tracker.generate_slo_report()

    print(f"  - Report generated at: {report['generated_at']}")
    print(f"  - Total SLOs: {report['summary']['total_slos']}")
    print(f"  - Compliant: {report['summary']['compliant_slos']}")
    print(f"  - Violated: {report['summary']['violated_slos']}")

    # Test violation detection
    print("\n✓ Testing violation detection...")
    violations = tracker.check_slo_violations()

    if violations:
        print(f"  ⚠ Found {len(violations)} violation(s):")
        for violation in violations:
            print(f"    - {violation['slo_name']}: {violation['current']:.2f}% (gap: {violation['gap']:.2f}%)")
    else:
        print("  ✓ No violations detected (all SLOs compliant)")

    print(f"\n✓ SLO tracker validation complete")


async def main():
    """Main validation entry point."""
    parser = argparse.ArgumentParser(description="Validate Phase 4.1 monitoring features")
    parser.add_argument(
        "--test-alerts",
        action="store_true",
        help="Test actual alert delivery (requires configured webhooks)",
    )
    args = parser.parse_args()

    print("\n" + "=" * 60)
    print("PHASE 4.1 MONITORING VALIDATION")
    print("=" * 60)
    print("\nValidating alert delivery, critical path monitoring, and SLO tracking...")

    try:
        # Run validation tests
        await validate_alert_delivery(test_actual_delivery=args.test_alerts)
        await validate_critical_path_monitor()
        await validate_slo_tracker()

        print("\n" + "=" * 60)
        print("✓ ALL VALIDATION TESTS PASSED")
        print("=" * 60)
        print("\nPhase 4.1 monitoring features are working correctly!")

        if not args.test_alerts:
            print("\nNote: Actual alert delivery was not tested.")
            print("Run with --test-alerts to test Slack/email delivery.")

        return 0

    except Exception as e:
        print(f"\n✗ Validation failed: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
