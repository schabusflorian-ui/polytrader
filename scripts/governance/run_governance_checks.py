#!/usr/bin/env python3
"""
Agent Governance Automation - Hourly Checks.

Checks all agents and applies governance rules:
- Auto-retire on poor performance (Sharpe < 0.0 for 7 days)
- Circuit breaker on consecutive losses (10+)
- Circuit breaker on max drawdown (> 20%)
- Log promotion recommendations (human approval required)

Run as cron job:
    0 * * * * python scripts/governance/run_governance_checks.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from polytrader.agents.performance_tracker import AgentPerformanceTracker
from polytrader.core.logging import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)


# Governance thresholds
THRESHOLDS = {
    "auto_retire_sharpe": 0.0,  # Retire if Sharpe < 0.0 for 7 days
    "auto_retire_min_trades": 30,  # Need 30+ trades before retirement
    "circuit_breaker_consecutive_losses": 10,  # Pause on 10 consecutive losses
    "circuit_breaker_drawdown": 0.20,  # Pause on 20% drawdown
    "promotion_sharpe": 1.0,  # Recommend promotion if Sharpe >= 1.0
    "promotion_min_trades": 50,  # Need 50+ trades for promotion
}


def check_agent_governance(agent_name: str, tracker: AgentPerformanceTracker) -> dict:
    """Check governance rules for a single agent.

    Args:
        agent_name: Agent bundle name.
        tracker: Performance tracker instance.

    Returns:
        Dictionary with governance actions to take.
    """
    # Get 7-day performance
    perf = tracker.get_agent_performance(agent_name, days=7)

    actions = {
        "agent_name": agent_name,
        "retire": False,
        "pause": False,
        "promote": False,
        "reason": None,
    }

    # AUTO-RETIREMENT: Sharpe < 0.0 for 7 days with 30+ trades
    if (
        perf.sharpe_ratio is not None
        and perf.sharpe_ratio < THRESHOLDS["auto_retire_sharpe"]
        and perf.total_trades >= THRESHOLDS["auto_retire_min_trades"]
    ):
        actions["retire"] = True
        actions["reason"] = f"sharpe_below_zero (sharpe={perf.sharpe_ratio:.2f}, trades={perf.total_trades})"
        logger.warning(
            "agent_auto_retirement_triggered",
            agent=agent_name,
            sharpe=perf.sharpe_ratio,
            trades=perf.total_trades,
        )

    # CIRCUIT BREAKER: 10 consecutive losses
    if perf.consecutive_losses >= THRESHOLDS["circuit_breaker_consecutive_losses"]:
        actions["pause"] = True
        actions["reason"] = f"consecutive_losses ({perf.consecutive_losses})"
        logger.warning(
            "circuit_breaker_triggered_consecutive_losses",
            agent=agent_name,
            consecutive_losses=perf.consecutive_losses,
        )

    # CIRCUIT BREAKER: Max drawdown > 20%
    if perf.current_drawdown > 0:
        drawdown_pct = float(perf.current_drawdown / max(abs(perf.total_pnl), 1))
        if drawdown_pct > THRESHOLDS["circuit_breaker_drawdown"]:
            actions["pause"] = True
            actions["reason"] = f"max_drawdown ({drawdown_pct:.1%})"
            logger.warning(
                "circuit_breaker_triggered_drawdown",
                agent=agent_name,
                drawdown_pct=drawdown_pct,
                current_drawdown=float(perf.current_drawdown),
            )

    # PROMOTION RECOMMENDATION: Sharpe >= 1.0 with 50+ trades
    if (
        perf.sharpe_ratio is not None
        and perf.sharpe_ratio >= THRESHOLDS["promotion_sharpe"]
        and perf.total_trades >= THRESHOLDS["promotion_min_trades"]
    ):
        actions["promote"] = True
        actions["reason"] = f"strong_performance (sharpe={perf.sharpe_ratio:.2f}, trades={perf.total_trades})"
        logger.info(
            "agent_promotion_recommended",
            agent=agent_name,
            sharpe=perf.sharpe_ratio,
            trades=perf.total_trades,
            win_rate=perf.win_rate,
        )

    return actions


def execute_governance_actions(actions: dict) -> None:
    """Execute governance actions (retire, pause, promote).

    NOTE: Currently just logs actions. Integration with AutonomousAgentRegistry
    would enable actual retirement/pausing.

    Args:
        actions: Governance actions from check_agent_governance().
    """
    agent_name = actions["agent_name"]

    if actions["retire"]:
        logger.warning(
            "agent_retirement_required",
            agent=agent_name,
            reason=actions["reason"],
            action="LOG_ONLY",  # Would call: registry.retire_agent(agent_name)
        )

    if actions["pause"]:
        logger.warning(
            "agent_pause_required",
            agent=agent_name,
            reason=actions["reason"],
            action="LOG_ONLY",  # Would call: registry.pause_agent(agent_name)
        )

    if actions["promote"]:
        logger.info(
            "agent_promotion_recommended",
            agent=agent_name,
            reason=actions["reason"],
            action="HUMAN_APPROVAL_REQUIRED",
        )


def main():
    """Run governance checks for all agents."""
    logger.info("governance_checks_started")

    tracker = AgentPerformanceTracker()

    # Get all agent performance
    all_performance = tracker.get_all_agent_performance(days=7)

    # Check governance for each agent
    results = {
        "retirements": [],
        "pauses": [],
        "promotions": [],
    }

    for agent_name, perf in all_performance.items():
        logger.info(
            "checking_agent_governance",
            agent=agent_name,
            trades=perf.total_trades,
            sharpe=perf.sharpe_ratio,
            consecutive_losses=perf.consecutive_losses,
        )

        actions = check_agent_governance(agent_name, tracker)

        if actions["retire"]:
            results["retirements"].append(actions)
            execute_governance_actions(actions)

        if actions["pause"]:
            results["pauses"].append(actions)
            execute_governance_actions(actions)

        if actions["promote"]:
            results["promotions"].append(actions)
            execute_governance_actions(actions)

    # Summary
    logger.info(
        "governance_checks_completed",
        agents_checked=len(all_performance),
        retirements=len(results["retirements"]),
        pauses=len(results["pauses"]),
        promotions=len(results["promotions"]),
    )

    # Exit with error if any retirements or pauses (for alerting)
    if results["retirements"] or results["pauses"]:
        logger.warning(
            "governance_actions_required",
            retirements=len(results["retirements"]),
            pauses=len(results["pauses"]),
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
