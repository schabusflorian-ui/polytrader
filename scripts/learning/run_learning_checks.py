#!/usr/bin/env python3
"""
Hourly Learning Check Script.

Checks all deployed agents for learning triggers and initiates re-optimization when needed.

Usage:
    python scripts/learning/run_learning_checks.py [--dry-run] [--verbose]

Cron Configuration:
    # Run every hour during trading hours (9am-5pm ET)
    0 9-17 * * * cd /app && python3 scripts/learning/run_learning_checks.py

    # Or run every hour continuously
    0 * * * * cd /app && python3 scripts/learning/run_learning_checks.py
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.agents.learning_manager import get_learning_manager
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def run_learning_checks(dry_run: bool = False, verbose: bool = False) -> dict:
    """Run learning checks on all deployed agents.

    Args:
        dry_run: If True, check status but don't trigger optimizations.
        verbose: If True, log detailed status for all agents.

    Returns:
        Summary dict with results.
    """
    logger.info(
        "learning_check_started",
        dry_run=dry_run,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )

    try:
        learning_manager = get_learning_manager()

        # Check all agents
        statuses = learning_manager.check_all_agents()

        # Summary counters
        summary = {
            "total_checked": len(statuses),
            "needs_optimization": 0,
            "consecutive_losses": 0,
            "performance_degradation": 0,
            "triggered_optimization": 0,
            "failed_triggers": 0,
        }

        # Process each status
        for status in statuses:
            # Count issue types
            if status.should_trigger_optimization:
                summary["needs_optimization"] += 1

                # Count specific trigger types
                for reason in status.trigger_reasons:
                    if "Performance degraded" in reason:
                        summary["performance_degradation"] += 1
                    elif "Consecutive losses" in reason:
                        summary["consecutive_losses"] += 1

            # Trigger optimization if needed (unless dry-run)
            if status.should_trigger_optimization:
                if dry_run:
                    logger.info(
                        "dry_run_would_trigger_optimization",
                        agent_name=status.agent_name,
                        strategy_name=status.strategy_name,
                        reasons=status.trigger_reasons,
                        trades_since_opt=status.trades_since_optimization,
                        days_since_opt=status.days_since_optimization,
                        current_sharpe=status.current_sharpe,
                        optimization_sharpe=status.optimization_sharpe,
                        consecutive_losses=status.consecutive_losses,
                    )
                else:
                    logger.warning(
                        "triggering_offline_optimization",
                        agent_name=status.agent_name,
                        strategy_name=status.strategy_name,
                        reasons=status.trigger_reasons,
                        trades_since_opt=status.trades_since_optimization,
                        days_since_opt=status.days_since_optimization,
                    )

                    # Trigger optimization
                    success = learning_manager.trigger_offline_optimization(
                        agent_name=status.agent_name,
                        strategy_name=status.strategy_name,
                    )

                    if success:
                        summary["triggered_optimization"] += 1
                        logger.info(
                            "optimization_triggered_successfully",
                            agent_name=status.agent_name,
                            strategy_name=status.strategy_name,
                        )
                    else:
                        summary["failed_triggers"] += 1
                        logger.error(
                            "optimization_trigger_failed",
                            agent_name=status.agent_name,
                            strategy_name=status.strategy_name,
                        )

            # Verbose logging
            elif verbose:
                logger.info(
                    "agent_status_ok",
                    agent_name=status.agent_name,
                    strategy_name=status.strategy_name,
                    trades_since_opt=status.trades_since_optimization,
                    days_since_opt=status.days_since_optimization,
                    consecutive_losses=status.consecutive_losses,
                )

        # Log summary
        logger.info(
            "learning_check_completed",
            summary=summary,
            duration_seconds=(datetime.now(timezone.utc) - datetime.now(timezone.utc)).total_seconds(),
        )

        return summary

    except Exception as e:
        logger.error(
            "learning_check_failed",
            error=str(e),
            exc_info=True,
        )
        return {"error": str(e)}


def send_alert(summary: dict) -> None:
    """Send alert if critical thresholds exceeded.

    Args:
        summary: Summary dict from run_learning_checks().
    """
    # Alert thresholds
    MAX_NEEDS_OPTIMIZATION = 5  # Alert if >5 agents need optimization
    MAX_CONSECUTIVE_LOSSES = 3  # Alert if >3 agents have consecutive losses
    MAX_PERFORMANCE_DEGRADATION = 2  # Alert if >2 agents have performance issues

    alerts = []

    if summary.get("needs_optimization", 0) > MAX_NEEDS_OPTIMIZATION:
        alerts.append(
            f"⚠️ {summary['needs_optimization']} agents need re-optimization"
        )

    if summary.get("consecutive_losses", 0) > MAX_CONSECUTIVE_LOSSES:
        alerts.append(
            f"⚠️ {summary['consecutive_losses']} agents have consecutive losses"
        )

    if summary.get("performance_degradation", 0) > MAX_PERFORMANCE_DEGRADATION:
        alerts.append(
            f"⚠️ {summary['performance_degradation']} agents have performance degradation"
        )

    if summary.get("failed_triggers", 0) > 0:
        alerts.append(
            f"🚨 {summary['failed_triggers']} optimization triggers failed"
        )

    if alerts:
        alert_message = "\n".join(alerts)
        logger.warning(
            "learning_check_alert",
            alert_message=alert_message,
            summary=summary,
        )

        # TODO: Send to alerting system (PagerDuty, Slack, etc.)
        # For now, just log at WARNING level so it shows up in monitoring


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Run hourly learning checks on deployed agents"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Check status but don't trigger optimizations",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Log detailed status for all agents",
    )

    args = parser.parse_args()

    logger.info(
        "starting_learning_checks",
        dry_run=args.dry_run,
        verbose=args.verbose,
    )

    # Run checks
    summary = run_learning_checks(dry_run=args.dry_run, verbose=args.verbose)

    # Send alerts if needed
    if not args.dry_run:
        send_alert(summary)

    # Exit code based on summary
    if summary.get("error"):
        logger.error("learning_check_exited_with_error", summary=summary)
        sys.exit(1)
    elif summary.get("failed_triggers", 0) > 0:
        logger.warning("learning_check_had_failures", summary=summary)
        sys.exit(2)
    else:
        logger.info("learning_check_completed_successfully", summary=summary)
        sys.exit(0)


if __name__ == "__main__":
    main()
