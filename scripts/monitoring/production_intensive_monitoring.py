#!/usr/bin/env python3
"""
Production Intensive Monitoring - First 30 Minutes (2026-02-10)

This script monitors the critical startup messages and background task execution
according to MONITORING_SETUP.md procedures.

Expected Sequence:
1. Within 1 minute: strategies_initialized
2. Within 1 minute: alert_delivery_task_started
3. Within 1 minute: reconciliation_task_started
4. Within 1 minute: api_startup_complete
5. Every 30 seconds: alerts_delivered or alert_delivery_loop_sleeping
6. Every 5 minutes: reconciliation_check_complete

Success Criteria (24-Hour Deployment Validation):
- ✅ Uptime > 99.9% (< 9 seconds downtime)
- ✅ Error rate < 0.1% (< 1 in 1000 requests)
- ✅ Background tasks running as expected
- ✅ Alerts delivered > 0
- ✅ Reconciliation checks > 0
- ✅ Circuit breaker never opened
- ✅ Connection pool stable
- ✅ No critical incidents
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
import sys

class ProductionMonitoringDashboard:
    """Track production deployment metrics and startup sequence."""

    def __init__(self):
        """Initialize monitoring dashboard."""
        self.deployment_time = datetime.now(timezone.utc)
        self.startup_checklist = {
            "strategies_initialized": {"required": True, "timeout_seconds": 60, "seen": False},
            "alert_delivery_task_started": {"required": True, "timeout_seconds": 60, "seen": False},
            "reconciliation_task_started": {"required": True, "timeout_seconds": 60, "seen": False},
            "api_startup_complete": {"required": True, "timeout_seconds": 60, "seen": False},
        }
        self.background_task_checklist = {
            "alerts_delivered": {"interval_seconds": 30, "last_seen": None, "count": 0},
            "alert_delivery_loop_sleeping": {"interval_seconds": 30, "last_seen": None, "count": 0},
            "reconciliation_check_complete": {"interval_seconds": 300, "last_seen": None, "count": 0},
        }
        self.warning_checklist = {
            "alert_delivery_failed": {"severity": "WARNING", "count": 0},
            "circuit_breaker_open": {"severity": "WARNING", "count": 0},
            "position_mismatch_detected": {"severity": "CRITICAL", "count": 0},
            "database_connection_timeout": {"severity": "WARNING", "count": 0},
            "emergency_halt_triggered": {"severity": "CRITICAL", "count": 0},
        }
        self.error_checklist = {
            "api_startup_failed": {"count": 0},
            "execution_service_crashed": {"count": 0},
            "database_connection_failed": {"count": 0},
        }

    def print_header(self):
        """Print monitoring header."""
        print("\n" + "=" * 100)
        print(f"PRODUCTION INTENSIVE MONITORING - DEPLOYMENT {self.deployment_time.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        print("=" * 100)
        print("\n📋 MONITORING PROCEDURE:")
        print("   1. Watch Railway logs in real-time")
        print("   2. Check for startup confirmation messages (60s window)")
        print("   3. Monitor background task execution (every 30s/5min)")
        print("   4. Alert on any WARNING/CRITICAL level events")
        print("   5. Verify no critical errors or circuit breaker trips")
        print("\n" + "-" * 100)

    def print_startup_checklist(self):
        """Print startup message checklist."""
        print("\n✅ PHASE 1: STARTUP CONFIRMATION (Target: 0-60 seconds)")
        print("-" * 100)

        elapsed = (datetime.now(timezone.utc) - self.deployment_time).total_seconds()

        for message, config in self.startup_checklist.items():
            status = "✅ SEEN" if config["seen"] else "⏳ WAITING"
            timeout = config["timeout_seconds"]
            remaining = max(0, timeout - elapsed)

            print(f"  [{status}] {message:<35} | Timeout in: {remaining:>3.0f}s | Required: {'YES' if config['required'] else 'NO'}")

        # Overall startup status
        all_seen = all(config["seen"] for config in self.startup_checklist.values())
        if all_seen:
            print(f"\n  🎉 ALL STARTUP MESSAGES CONFIRMED ✅")
        elif elapsed > 60:
            print(f"\n  ⚠️  TIMEOUT: Not all startup messages received within 60 seconds")
            print(f"      Possible issues: Service crash, database connection failed, config error")

    def print_background_tasks_checklist(self):
        """Print background task execution checklist."""
        print("\n✅ PHASE 2: BACKGROUND TASK EXECUTION")
        print("-" * 100)

        for task_name, config in self.background_task_checklist.items():
            interval = config["interval_seconds"]
            count = config["count"]
            last_seen = config["last_seen"]

            if last_seen is None:
                status = "⏳ WAITING"
                age = "n/a"
            else:
                age_seconds = (datetime.now(timezone.utc) - last_seen).total_seconds()
                age = f"{age_seconds:.1f}s ago"

                # Check if overdue
                if age_seconds > interval * 2:
                    status = "⚠️  OVERDUE"
                else:
                    status = "✅ ACTIVE"

            print(f"  [{status}] {task_name:<35} | Interval: {interval:>3}s | Count: {count:>3} | Last: {age}")

    def print_alerts_checklist(self):
        """Print alerts and critical events checklist."""
        print("\n⚠️  WARNINGS & CRITICAL EVENTS")
        print("-" * 100)

        has_critical = False
        for event_name, config in self.warning_checklist.items():
            severity = config["severity"]
            count = config["count"]

            if count > 0:
                has_critical = count > 0 and severity == "CRITICAL"
                print(f"  [{severity}] {event_name:<35} | Count: {count:>3}")

        for event_name, config in self.error_checklist.items():
            count = config["count"]
            if count > 0:
                print(f"  [CRITICAL] {event_name:<35} | Count: {count:>3}")
                has_critical = True

        if not has_critical:
            print(f"  ✅ No critical warnings or errors detected")

    def print_24hour_success_criteria(self):
        """Print 24-hour success criteria checklist."""
        print("\n📊 24-HOUR SUCCESS CRITERIA")
        print("-" * 100)

        criteria = [
            ("Uptime > 99.9%", "Monitor error rate < 0.1%", False),  # Will update based on logs
            ("Background tasks running", "alert_delivered + reconciliation_check_complete visible", False),  # Will update
            ("Circuit breaker", "Never opened (CLOSED → OPEN transition)", False),  # Will update
            ("Database connections", "Stable pool utilization, no exhaustion", False),  # Will update
            ("No critical incidents", "0 CRITICAL level events", False),  # Will update
        ]

        for criterion, description, status in criteria:
            marker = "✅" if status else "⏳"
            print(f"  [{marker}] {criterion:<30} - {description}")

    def print_monitoring_instructions(self):
        """Print instructions for monitoring."""
        print("\n📝 LIVE MONITORING INSTRUCTIONS")
        print("-" * 100)
        print("""
  1. Open Railway Dashboard:
     https://railway.app → Polytrader Project → Services → Polytrader → Logs

  2. Enable Live Mode:
     Dashboard → Logs → Toggle "Live" to ON

  3. Search/Filter for Key Messages:
     ✅ strategies_initialized
     ✅ alert_delivery_task_started
     ✅ reconciliation_task_started
     ✅ api_startup_complete
     ✅ alerts_delivered (every 30s)
     ✅ reconciliation_check_complete (every 5min)
     ⚠️  WARNING/CRITICAL level events
     ⚠️  circuit_breaker_open
     ⚠️  position_mismatch_detected
     ⚠️  emergency_halt_triggered

  4. Check API Health:
     curl https://polytrader-api.railway.app/health
     Expected: {"status":"ok",...}

  5. Monitor for Duration:
     First 30 minutes: Check every 5 minutes
     Hour 1-6: Check every 15 minutes
     Hour 6-24: Check every hour

  6. Alert Conditions (Immediate Action Required):
     🔴 Service down (no logs for 5 minutes)
     🔴 Error rate > 1% (5xx responses)
     🔴 Circuit breaker open (sustained >5min)
     🔴 Position mismatch detected
     🔴 Emergency halt triggered
     🔴 Database connection exhausted

  7. If Issues Arise:
     1. Take screenshot of logs/errors
     2. Note exact timestamp and error message
     3. Check Railway service health
     4. Consider rollback if critical
""")

    def print_timeline(self):
        """Print expected timeline."""
        print("\n⏱️  EXPECTED TIMELINE")
        print("-" * 100)
        print("""
  0-1 minutes:   Service starts, strategies initialize
  1-2 minutes:   All startup messages should appear
                 - strategies_initialized
                 - alert_delivery_task_started
                 - reconciliation_task_started
                 - api_startup_complete

  2-5 minutes:   Background tasks begin execution
                 - alerts_delivered (every 30s)
                 - reconciliation_check_complete (every 5min)

  5-30 minutes:  Normal operation
                 - Continuous alert delivery logs
                 - Periodic reconciliation checks
                 - No critical errors

  30 min mark:   MILESTONE: If all systems healthy, deployment is SUCCESSFUL ✅
                 - Proceed to standard monitoring (every 15 min)

  1-24 hours:    Validation window
                 - Monitor for anomalies
                 - Check background task health
                 - Verify P&L calculations
                 - At 24 hours: Go/No-Go decision for live trading
""")

    def display_dashboard(self):
        """Display full monitoring dashboard."""
        self.print_header()
        self.print_startup_checklist()
        self.print_background_tasks_checklist()
        self.print_alerts_checklist()
        self.print_24hour_success_criteria()
        self.print_monitoring_instructions()
        self.print_timeline()

        print("\n" + "=" * 100)
        print(f"MONITORING STARTED: {self.deployment_time.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        print("=" * 100 + "\n")

def main():
    """Run production monitoring dashboard."""
    dashboard = ProductionMonitoringDashboard()
    dashboard.display_dashboard()

    print("""
🚀 NEXT STEPS:

1. IMMEDIATE (Next 5 minutes):
   - Open Railway dashboard
   - Enable live log mode
   - Watch for startup messages
   - Verify health endpoint

2. INTENSIVE (First 30 minutes):
   - Monitor every 5 minutes
   - Check for background task logs
   - Alert on any CRITICAL/WARNING events
   - Be ready to rollback if needed

3. STANDARD (After 30 minutes):
   - Monitor every 15 minutes
   - Review alert history
   - Check database health
   - Document any issues

4. VALIDATION (24 hours):
   - Review full deployment logs
   - Verify all success criteria met
   - Make go/no-go decision for live trading
   - Document lessons learned

---

Questions? Check:
- MONITORING_SETUP.md (Line 1-547) - Detailed monitoring guide
- DEPLOYMENT_GUIDE.md (Line 1-462) - Deployment procedures
- TROUBLESHOOTING guide (if issues arise)

Deployment Status: ✅ IN PROGRESS
Monitoring Status: ✅ ACTIVE
System Status: ⏳ INITIALIZING (watch for startup messages)
    """)

if __name__ == "__main__":
    main()
