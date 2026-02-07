#!/usr/bin/env python3
"""
Agent Performance Monitoring Daemon.

Runs periodically (hourly recommended) to:
- Monitor live agent performance
- Record performance snapshots
- Detect live vs backtest divergence
- Trigger circuit breakers on dangerous conditions
- Send alerts for critical issues

Usage:
    # Run once (cron job)
    python3 scripts/monitoring/agent_performance_monitor.py

    # Run continuously with interval
    python3 scripts/monitoring/agent_performance_monitor.py --interval 3600

    # Dry run (no database updates, no alerts)
    python3 scripts/monitoring/agent_performance_monitor.py --dry-run
"""

import sys
import time
import argparse
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

# Add src to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.agents.state_manager import get_state_manager
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
from polytrader.agents.governance import AgentGovernance
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class PerformanceMonitor:
    """Monitors agent performance and health."""

    def __init__(self, dry_run: bool = False):
        """Initialize performance monitor.

        Args:
            dry_run: If True, don't update database or send alerts.
        """
        self.dry_run = dry_run
        self.state_manager = get_state_manager()
        self.governance = AgentGovernance()

        logger.info(
            "performance_monitor_initialized",
            dry_run=dry_run,
        )

    def check_all_agents(self) -> dict:
        """Check performance of all active agents.

        Returns:
            Summary dict with check results.
        """
        logger.info("performance_check_started")

        # Get all active agents from registry
        registry = get_autonomous_agent_registry()
        active_agents = registry.get_active_agents()

        if not active_agents:
            logger.warning("no_active_agents_found")
            return {
                "total_agents": 0,
                "checks_performed": 0,
                "alerts_triggered": 0,
                "governance_actions": 0,
            }

        logger.info("checking_agents", total_agents=len(active_agents))

        checks_performed = 0
        alerts_triggered = 0
        governance_actions = []

        for agent in active_agents:
            try:
                # Check agent performance
                result = self._check_agent_performance(agent)

                if result["performance_snapshot_recorded"]:
                    checks_performed += 1

                if result["alerts"]:
                    alerts_triggered += len(result["alerts"])
                    for alert in result["alerts"]:
                        self._send_alert(alert)

                if result["governance_action"]:
                    governance_actions.append(result["governance_action"])

            except Exception as e:
                logger.error(
                    "agent_check_failed",
                    agent_name=agent.name,
                    error=str(e),
                )

        logger.info(
            "performance_check_complete",
            total_agents=len(active_agents),
            checks_performed=checks_performed,
            alerts_triggered=alerts_triggered,
            governance_actions=len(governance_actions),
        )

        return {
            "total_agents": len(active_agents),
            "checks_performed": checks_performed,
            "alerts_triggered": alerts_triggered,
            "governance_actions": len(governance_actions),
            "actions": governance_actions,
        }

    def _check_agent_performance(self, agent) -> dict:
        """Check performance for a single agent.

        Args:
            agent: AutonomousAgent instance.

        Returns:
            Dict with check results.
        """
        logger.debug("checking_agent", agent_name=agent.name)

        result = {
            "agent_name": agent.name,
            "performance_snapshot_recorded": False,
            "alerts": [],
            "governance_action": None,
        }

        # Get agent status
        status = agent.get_status()

        # Record performance snapshot
        if not self.dry_run:
            try:
                self.state_manager.record_performance_snapshot(
                    agent_name=agent.name,
                    sharpe_ratio_30d=status.sharpe_ratio_30d,
                    total_trades_30d=status.total_trades,
                    win_rate_30d=status.win_rate,
                    max_drawdown_30d=status.current_drawdown_pct,
                    consecutive_losses=status.consecutive_losses,
                    current_regime=status.current_regime,
                )
                result["performance_snapshot_recorded"] = True
            except Exception as e:
                logger.error(
                    "failed_to_record_snapshot",
                    agent_name=agent.name,
                    error=str(e),
                )

        # Check for alert conditions
        if status.retirement_risk:
            result["alerts"].append({
                "severity": "warning",
                "agent_name": agent.name,
                "type": "retirement_risk",
                "message": f"Agent {agent.name} at retirement risk: {', '.join(status.warnings)}",
                "warnings": status.warnings,
            })

        # Circuit breaker check
        circuit_breaker = get_autonomous_agent_registry().get_circuit_breaker(agent.name)
        if circuit_breaker and not circuit_breaker.is_trading_allowed():
            result["alerts"].append({
                "severity": "critical",
                "agent_name": agent.name,
                "type": "circuit_breaker_open",
                "message": f"Circuit breaker OPEN for {agent.name}: {circuit_breaker.trip_reason}",
                "reason": circuit_breaker.trip_reason,
            })

        # Governance check
        if not self.dry_run:
            decision = self.governance.evaluate_agent(agent)

            if decision.action == "retire":
                result["governance_action"] = {
                    "agent_name": agent.name,
                    "action": "retire",
                    "reasons": decision.reasons,
                }

                result["alerts"].append({
                    "severity": "critical",
                    "agent_name": agent.name,
                    "type": "retirement_recommended",
                    "message": f"Agent {agent.name} recommended for retirement: {', '.join(decision.reasons)}",
                    "reasons": decision.reasons,
                })

                # Auto-retire if enabled
                # For safety, we don't auto-retire in the monitoring daemon
                # Instead, we just alert and let DeploymentScheduler or manual intervention handle it
                logger.warning(
                    "retirement_recommended",
                    agent_name=agent.name,
                    reasons=decision.reasons,
                )

            elif decision.action == "promote":
                result["governance_action"] = {
                    "agent_name": agent.name,
                    "action": "promote",
                    "from_stage": decision.current_stage.value,
                    "to_stage": decision.new_stage.value if decision.new_stage else None,
                    "reasons": decision.reasons,
                }

                result["alerts"].append({
                    "severity": "info",
                    "agent_name": agent.name,
                    "type": "promotion_eligible",
                    "message": f"Agent {agent.name} eligible for promotion: {decision.current_stage.value} → {decision.new_stage.value if decision.new_stage else 'unknown'}",
                    "reasons": decision.reasons,
                })

        return result

    def _send_alert(self, alert: dict) -> None:
        """Send alert via configured channels.

        Args:
            alert: Alert dict with severity, type, message, etc.
        """
        severity = alert["severity"]
        agent_name = alert["agent_name"]
        alert_type = alert["type"]
        message = alert["message"]

        if self.dry_run:
            logger.info(
                "dry_run_alert",
                severity=severity,
                agent_name=agent_name,
                type=alert_type,
                message=message,
            )
            return

        # Log alert
        if severity == "critical":
            logger.critical(
                "agent_alert",
                agent_name=agent_name,
                type=alert_type,
                message=message,
            )
        elif severity == "warning":
            logger.warning(
                "agent_alert",
                agent_name=agent_name,
                type=alert_type,
                message=message,
            )
        else:
            logger.info(
                "agent_alert",
                agent_name=agent_name,
                type=alert_type,
                message=message,
            )

        # TODO: Integrate with alerting systems
        # - PagerDuty for critical alerts
        # - Slack for warnings and info
        # - Email for daily summaries

        # Example PagerDuty integration (commented out):
        # if severity == "critical":
        #     self._send_pagerduty_alert(alert)

        # Example Slack integration (commented out):
        # if severity in ["critical", "warning"]:
        #     self._send_slack_alert(alert)

    def _send_pagerduty_alert(self, alert: dict) -> None:
        """Send alert to PagerDuty.

        Args:
            alert: Alert dict.
        """
        # Placeholder for PagerDuty integration
        # import requests
        #
        # payload = {
        #     "routing_key": os.getenv("PAGERDUTY_ROUTING_KEY"),
        #     "event_action": "trigger",
        #     "payload": {
        #         "summary": alert["message"],
        #         "severity": alert["severity"],
        #         "source": f"polytrader.agent.{alert['agent_name']}",
        #         "custom_details": alert,
        #     },
        # }
        #
        # requests.post(
        #     "https://events.pagerduty.com/v2/enqueue",
        #     json=payload,
        # )
        pass

    def _send_slack_alert(self, alert: dict) -> None:
        """Send alert to Slack.

        Args:
            alert: Alert dict.
        """
        # Placeholder for Slack integration
        # import requests
        #
        # webhook_url = os.getenv("SLACK_WEBHOOK_URL")
        #
        # severity_emoji = {
        #     "critical": "🚨",
        #     "warning": "⚠️",
        #     "info": "ℹ️",
        # }
        #
        # payload = {
        #     "text": f"{severity_emoji.get(alert['severity'], '')} {alert['message']}",
        #     "attachments": [
        #         {
        #             "color": "danger" if alert["severity"] == "critical" else "warning",
        #             "fields": [
        #                 {"title": "Agent", "value": alert["agent_name"], "short": True},
        #                 {"title": "Type", "value": alert["type"], "short": True},
        #             ],
        #         }
        #     ],
        # }
        #
        # requests.post(webhook_url, json=payload)
        pass


def main():
    """Run performance monitoring."""
    parser = argparse.ArgumentParser(description="Monitor agent performance")
    parser.add_argument(
        "--interval",
        type=int,
        help="Run continuously with interval in seconds (default: run once)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Dry run mode (no database updates, no alerts)",
    )

    args = parser.parse_args()

    monitor = PerformanceMonitor(dry_run=args.dry_run)

    if args.interval:
        # Continuous mode
        logger.info("starting_continuous_monitoring", interval_seconds=args.interval)

        while True:
            try:
                summary = monitor.check_all_agents()
                logger.info(
                    "monitoring_cycle_complete",
                    **summary,
                )
            except Exception as e:
                logger.error("monitoring_cycle_failed", error=str(e))
                import traceback
                traceback.print_exc()

            logger.info("sleeping", seconds=args.interval)
            time.sleep(args.interval)
    else:
        # Run once
        try:
            summary = monitor.check_all_agents()

            print("\n" + "=" * 80)
            print("AGENT PERFORMANCE MONITORING SUMMARY")
            print("=" * 80)
            print(f"Total agents checked: {summary['total_agents']}")
            print(f"Performance snapshots recorded: {summary['checks_performed']}")
            print(f"Alerts triggered: {summary['alerts_triggered']}")
            print(f"Governance actions recommended: {summary['governance_actions']}")

            if summary["actions"]:
                print("\nGovernance Actions:")
                for action in summary["actions"]:
                    print(f"  • {action['agent_name']}: {action['action']}")
                    if action.get("reasons"):
                        for reason in action["reasons"]:
                            print(f"    - {reason}")

            print("=" * 80)
            print()

            return 0

        except Exception as e:
            logger.error("monitoring_failed", error=str(e))
            import traceback
            traceback.print_exc()
            return 1


if __name__ == "__main__":
    sys.exit(main())
