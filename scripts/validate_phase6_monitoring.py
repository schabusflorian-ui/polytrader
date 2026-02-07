#!/usr/bin/env python3
"""
Validation script for Phase 6: Production Deployment & Monitoring.

Tests:
- Performance monitoring daemon
- Runbook completeness
- Alert configuration
- Dashboard queries
- Deployment scheduler
"""

import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timedelta

# Add src to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.agents.autonomous_registry import (
    AutonomousAgentRegistry,
    get_autonomous_agent_registry,
)
from polytrader.agents.autonomous_agent import AutonomousAgent, AgentLifecycleStage
from polytrader.agents.circuit_breaker import AgentCircuitBreaker, CircuitBreakerConfig
from polytrader.agents.state_manager import get_state_manager
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def reset_global_registry():
    """Reset global registry singleton for test isolation."""
    import polytrader.agents.autonomous_registry as registry_module
    registry_module._autonomous_agent_registry = None


def validate_monitoring_daemon():
    """Test performance monitoring daemon."""
    print("\n" + "=" * 80)
    print("TEST 1: PERFORMANCE MONITORING DAEMON")
    print("=" * 80)

    try:
        # Reset global registry for test isolation
        reset_global_registry()

        # Import monitoring daemon
        sys.path.insert(0, str(project_root / "scripts" / "monitoring"))
        from agent_performance_monitor import PerformanceMonitor

        # Test 1: Initialize monitor
        print("\n[1/3] Initializing performance monitor...")
        monitor = PerformanceMonitor(dry_run=True)
        print("  ✓ Monitor initialized")

        # Test 2: Create test agents
        print("\n[2/3] Creating test agents...")
        registry = get_autonomous_agent_registry(total_capital=Decimal("100000"))

        # Create live agent
        agent1 = registry.register_agent(
            name="test_monitor_agent_1",
            version="1.0.0",
            strategy_names=["orderflow_strategy"],
            initial_capital=Decimal("10000"),
            lifecycle_stage=AgentLifecycleStage.LIVE,
        )

        # Create agent with retirement risk
        agent2 = registry.register_agent(
            name="test_monitor_agent_2",
            version="1.0.0",
            strategy_names=["momentum_strategy"],
            initial_capital=Decimal("5000"),
            lifecycle_stage=AgentLifecycleStage.LIVE,
        )

        # Add poor performance snapshot to trigger retirement risk
        state_manager = get_state_manager()
        state_manager.record_performance_snapshot(
            agent_name=agent2.name,
            sharpe_ratio_30d=0.2,  # Below 0.3 threshold
            total_trades_30d=50,
            max_drawdown_30d=25.0,  # Above 20% threshold
            consecutive_losses=12,  # Above 10 threshold
        )

        print("  ✓ Created 2 test agents")

        # Test 3: Run monitoring check
        print("\n[3/3] Running monitoring check...")
        summary = monitor.check_all_agents()

        print(f"  Total agents: {summary['total_agents']}")
        print(f"  Checks performed: {summary['checks_performed']}")
        print(f"  Alerts triggered: {summary['alerts_triggered']}")
        print(f"  Governance actions: {summary['governance_actions']}")

        assert summary['total_agents'] >= 2, "Should find test agents"
        assert summary['alerts_triggered'] > 0, "Should trigger alerts for poor performance"

        print("  ✓ Monitoring check working correctly")

        print("\n✅ Performance monitoring daemon tests passed")
        return True

    except Exception as e:
        print(f"\n❌ Monitoring daemon test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def validate_runbooks():
    """Validate runbook completeness."""
    print("\n" + "=" * 80)
    print("TEST 2: OPERATIONAL RUNBOOKS")
    print("=" * 80)

    required_runbooks = [
        "01_MANUAL_AGENT_RETIREMENT.md",
        "02_ROLLBACK_DEPLOYMENT.md",
        "03_CIRCUIT_BREAKER_RESPONSE.md",
        "04_MANUAL_AGENT_PROMOTION.md",
    ]

    runbooks_dir = project_root / "docs" / "runbooks"

    print(f"\n[1/1] Checking runbook completeness...")

    missing = []
    found = []

    for runbook in required_runbooks:
        runbook_path = runbooks_dir / runbook
        if runbook_path.exists():
            # Check minimum content
            content = runbook_path.read_text()
            if len(content) > 1000:  # At least 1KB
                found.append(runbook)
                print(f"  ✓ {runbook} ({len(content)} bytes)")
            else:
                missing.append(f"{runbook} (too short: {len(content)} bytes)")
        else:
            missing.append(f"{runbook} (not found)")

    if missing:
        print("\n  ❌ Missing or incomplete runbooks:")
        for m in missing:
            print(f"    - {m}")
        return False

    print(f"\n  ✓ All {len(found)} required runbooks present and complete")

    print("\n✅ Runbook validation passed")
    return True


def validate_dashboard_config():
    """Validate dashboard configuration."""
    print("\n" + "=" * 80)
    print("TEST 3: DASHBOARD CONFIGURATION")
    print("=" * 80)

    required_docs = [
        "GRAFANA_DASHBOARDS.md",
        "ALERT_CONFIGURATION.md",
    ]

    docs_dir = project_root / "docs" / "monitoring"

    print(f"\n[1/1] Checking dashboard documentation...")

    missing = []
    found = []

    for doc in required_docs:
        doc_path = docs_dir / doc
        if doc_path.exists():
            content = doc_path.read_text()
            if len(content) > 5000:  # Substantial documentation
                found.append(doc)
                print(f"  ✓ {doc} ({len(content)} bytes)")

                # Check for key sections
                if "SQL Query" in content or "PromQL" in content:
                    print(f"    - Contains query examples")
                if "Alert" in content or "Severity" in content:
                    print(f"    - Contains alert configuration")
            else:
                missing.append(f"{doc} (too short: {len(content)} bytes)")
        else:
            missing.append(f"{doc} (not found)")

    if missing:
        print("\n  ❌ Missing or incomplete documentation:")
        for m in missing:
            print(f"    - {m}")
        return False

    print(f"\n  ✓ All {len(found)} required documents present")

    print("\n✅ Dashboard configuration validation passed")
    return True


def validate_deployment_scheduler():
    """Validate deployment scheduler script."""
    print("\n" + "=" * 80)
    print("TEST 4: DEPLOYMENT SCHEDULER")
    print("=" * 80)

    print(f"\n[1/2] Checking deployment scheduler script...")

    scheduler_script = project_root / "scripts" / "deployment" / "schedule_daily_deployment.sh"

    if not scheduler_script.exists():
        print(f"  ❌ Scheduler script not found: {scheduler_script}")
        return False

    # Check if executable
    import stat
    is_executable = scheduler_script.stat().st_mode & stat.S_IXUSR

    if not is_executable:
        print(f"  ❌ Scheduler script not executable")
        return False

    print(f"  ✓ Scheduler script exists and is executable")

    # Check script content
    content = scheduler_script.read_text()

    required_features = [
        ("Lock file handling", "LOCK_FILE"),
        ("Logging", "LOG_FILE"),
        ("Error handling", "error_exit"),
        ("Dry run support", "DRY_RUN"),
        ("Tournament results check", "TOURNAMENT_RESULTS_FILE"),
        ("Alert integration", "SLACK_WEBHOOK_URL"),
    ]

    print(f"\n[2/2] Checking scheduler features...")

    for feature, keyword in required_features:
        if keyword in content:
            print(f"  ✓ {feature}")
        else:
            print(f"  ❌ Missing: {feature}")
            return False

    print("\n✅ Deployment scheduler validation passed")
    return True


def validate_end_to_end_flow():
    """Validate end-to-end monitoring flow."""
    print("\n" + "=" * 80)
    print("TEST 5: END-TO-END MONITORING FLOW")
    print("=" * 80)

    try:
        # Reset global registry for test isolation
        reset_global_registry()

        print("\n[1/5] Creating test agent...")
        registry = get_autonomous_agent_registry(total_capital=Decimal("100000"))

        agent = registry.register_agent(
            name="test_e2e_agent",
            version="1.0.0",
            strategy_names=["orderflow_strategy"],
            initial_capital=Decimal("10000"),
            lifecycle_stage=AgentLifecycleStage.LIVE,
        )
        print("  ✓ Agent created")

        print("\n[2/5] Recording performance snapshot...")
        state_manager = get_state_manager()
        state_manager.record_performance_snapshot(
            agent_name=agent.name,
            sharpe_ratio_30d=0.9,
            total_trades_30d=50,
            max_drawdown_30d=5.0,
            win_rate_30d=0.65,
        )
        print("  ✓ Performance snapshot recorded")

        print("\n[3/5] Triggering circuit breaker...")
        circuit_breaker = registry.get_circuit_breaker(agent.name)

        # Trigger with consecutive losses
        for i in range(5):
            event = circuit_breaker.record_loss(Decimal("-10"))
            if event:
                print(f"  ✓ Circuit breaker tripped after {i+1} losses")
                break

        assert not circuit_breaker.is_trading_allowed(), "Circuit breaker should be open"

        print("\n[4/5] Running monitoring check on circuit breaker...")
        sys.path.insert(0, str(project_root / "scripts" / "monitoring"))
        from agent_performance_monitor import PerformanceMonitor

        monitor = PerformanceMonitor(dry_run=True)
        summary = monitor.check_all_agents()

        # Should detect circuit breaker alert
        assert summary['alerts_triggered'] > 0, "Should detect circuit breaker alert"
        print(f"  ✓ Monitoring detected {summary['alerts_triggered']} alerts")

        print("\n[5/5] Testing governance action...")
        from polytrader.agents.governance import AgentGovernance

        governance = AgentGovernance()
        decision = governance.evaluate_agent(agent)

        print(f"  Governance decision: {decision.action}")
        print(f"  ✓ Governance system functional")

        print("\n✅ End-to-end monitoring flow passed")
        return True

    except Exception as e:
        print(f"\n❌ End-to-end flow test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all Phase 6 validation tests."""
    print("\n" + "=" * 80)
    print("PHASE 6: PRODUCTION DEPLOYMENT & MONITORING VALIDATION")
    print("=" * 80)

    results = {
        "Monitoring Daemon": validate_monitoring_daemon(),
        "Operational Runbooks": validate_runbooks(),
        "Dashboard Configuration": validate_dashboard_config(),
        "Deployment Scheduler": validate_deployment_scheduler(),
        "End-to-End Flow": validate_end_to_end_flow(),
    }

    print("\n" + "=" * 80)
    print("VALIDATION SUMMARY")
    print("=" * 80)

    all_passed = True
    for test_name, passed in results.items():
        status = "✅ PASSED" if passed else "❌ FAILED"
        print(f"  {test_name:<30} {status}")
        if not passed:
            all_passed = False

    print("\n" + "=" * 80)

    if all_passed:
        print("✅ PHASE 6 VALIDATION PASSED")
        print("=" * 80)
        print("\n🎉 All monitoring and operational components validated!")
        print("\nWhat's been validated:")
        print("  ✓ Performance monitoring daemon functional")
        print("  ✓ Operational runbooks complete")
        print("  ✓ Dashboard configuration documented")
        print("  ✓ Deployment scheduler ready")
        print("  ✓ End-to-end monitoring flow working")
        print("\nReady for Production:")
        print("  • Set up cron job for deployment scheduler")
        print("  • Set up cron job for performance monitoring")
        print("  • Configure Grafana dashboards")
        print("  • Configure PagerDuty/Slack integrations")
        print("  • Conduct war room rehearsal")
        print()
        return 0
    else:
        print("❌ PHASE 6 VALIDATION FAILED")
        print("=" * 80)
        print("\nPlease fix failing tests before production deployment")
        print()
        return 1


if __name__ == "__main__":
    sys.exit(main())
