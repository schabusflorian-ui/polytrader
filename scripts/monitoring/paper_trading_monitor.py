#!/usr/bin/env python3
"""
Paper Trading Monitor for Week 5 Self-Learning System.

Monitors the self-learning system during paper trading validation period.
Tracks learning events, market selector updates, regime transitions, and
automation triggers.

Usage:
    python scripts/monitoring/paper_trading_monitor.py --days 7
    python scripts/monitoring/paper_trading_monitor.py --report
    python scripts/monitoring/paper_trading_monitor.py --live
"""

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from decimal import Decimal

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

from sqlalchemy import text
from polytrader.data.storage.database import get_engine
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class PaperTradingMonitor:
    """Monitors self-learning system during paper trading validation."""

    def __init__(self):
        """Initialize monitor."""
        self.engine = get_engine()
        self.start_time = datetime.now(timezone.utc)

    def get_summary(self, days: int = 7) -> dict:
        """Get summary of self-learning activity over last N days.

        Args:
            days: Number of days to look back.

        Returns:
            Summary dict with all metrics.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        summary = {
            "period_days": days,
            "start_date": cutoff.isoformat(),
            "end_date": datetime.now(timezone.utc).isoformat(),
        }

        with self.engine.connect() as conn:
            # Learning events
            result = conn.execute(
                text("""
                    SELECT
                        COUNT(*) as total_events,
                        COUNT(DISTINCT agent_name) as unique_agents,
                        COUNT(CASE WHEN event_type = 'online_update' THEN 1 END) as online_updates,
                        COUNT(CASE WHEN trigger_reason = 'trade_outcome' THEN 1 END) as trade_outcomes
                    FROM agent_learning_events
                    WHERE event_time > :cutoff
                """),
                {"cutoff": cutoff},
            )
            row = result.fetchone()
            summary["learning_events"] = {
                "total": row[0],
                "unique_agents": row[1],
                "online_updates": row[2],
                "trade_outcomes": row[3],
            }

            # Market preferences
            result = conn.execute(
                text("""
                    SELECT
                        COUNT(*) as total_agents,
                        AVG(sample_size) as avg_sample_size,
                        MAX(sample_size) as max_sample_size,
                        COUNT(CASE WHEN last_updated > :cutoff THEN 1 END) as updated_recently
                    FROM agent_market_preferences
                """),
                {"cutoff": cutoff},
            )
            row = result.fetchone()
            summary["market_preferences"] = {
                "total_agents": row[0],
                "avg_sample_size": float(row[1]) if row[1] else 0,
                "max_sample_size": row[2] or 0,
                "updated_recently": row[3],
            }

            # Regime transitions
            result = conn.execute(
                text("""
                    SELECT
                        COUNT(*) as total_transitions,
                        COUNT(DISTINCT agent_name) as agents_with_transitions,
                        from_regime,
                        to_regime,
                        COUNT(*) as count
                    FROM agent_regime_transitions
                    WHERE transition_time > :cutoff
                    GROUP BY from_regime, to_regime
                    ORDER BY count DESC
                    LIMIT 5
                """),
                {"cutoff": cutoff},
            )
            transitions = []
            total_transitions = 0
            agents_with_transitions = set()
            for row in result.fetchall():
                total_transitions += row[4]
                if row[1]:
                    agents_with_transitions.add(row[1])
                transitions.append({
                    "from_regime": row[2],
                    "to_regime": row[3],
                    "count": row[4],
                })

            summary["regime_transitions"] = {
                "total": total_transitions,
                "agents_with_transitions": len(agents_with_transitions),
                "top_transitions": transitions,
            }

            # Trade outcomes
            result = conn.execute(
                text("""
                    SELECT
                        COUNT(*) as total_trades,
                        COUNT(CASE WHEN metadata->>'was_profitable' = 'true' THEN 1 END) as winning_trades,
                        AVG(CAST(metadata->>'realized_pnl' AS DECIMAL)) as avg_pnl,
                        AVG(CAST(metadata->>'hold_duration_hours' AS DECIMAL)) as avg_hold_hours
                    FROM agent_learning_events
                    WHERE event_type = 'online_update'
                        AND trigger_reason = 'trade_outcome'
                        AND event_time > :cutoff
                """),
                {"cutoff": cutoff},
            )
            row = result.fetchone()
            if row[0]:
                win_rate = (row[1] / row[0] * 100) if row[0] > 0 else 0
                summary["trade_performance"] = {
                    "total_trades": row[0],
                    "winning_trades": row[1],
                    "win_rate_pct": round(win_rate, 2),
                    "avg_pnl": float(row[2]) if row[2] else 0,
                    "avg_hold_hours": float(row[3]) if row[3] else 0,
                }
            else:
                summary["trade_performance"] = {
                    "total_trades": 0,
                    "winning_trades": 0,
                    "win_rate_pct": 0,
                    "avg_pnl": 0,
                    "avg_hold_hours": 0,
                }

            # Agent activity
            result = conn.execute(
                text("""
                    SELECT
                        agent_name,
                        COUNT(*) as events
                    FROM agent_learning_events
                    WHERE event_time > :cutoff
                    GROUP BY agent_name
                    ORDER BY events DESC
                    LIMIT 10
                """),
                {"cutoff": cutoff},
            )
            summary["top_agents"] = [
                {"agent_name": row[0], "events": row[1]}
                for row in result.fetchall()
            ]

        return summary

    def print_summary(self, summary: dict):
        """Print summary in human-readable format.

        Args:
            summary: Summary dict from get_summary().
        """
        print("\n" + "=" * 80)
        print(f"  Week 5 Self-Learning System - Paper Trading Monitor")
        print("=" * 80)

        print(f"\nPeriod: {summary['period_days']} days")
        print(f"Start: {summary['start_date']}")
        print(f"End: {summary['end_date']}")

        print("\n--- Learning Events ---")
        le = summary['learning_events']
        print(f"Total events: {le['total']}")
        print(f"Unique agents: {le['unique_agents']}")
        print(f"Online updates: {le['online_updates']}")
        print(f"Trade outcomes: {le['trade_outcomes']}")

        print("\n--- Market Preferences ---")
        mp = summary['market_preferences']
        print(f"Agents with learned criteria: {mp['total_agents']}")
        print(f"Average sample size: {mp['avg_sample_size']:.1f}")
        print(f"Max sample size: {mp['max_sample_size']}")
        print(f"Updated in period: {mp['updated_recently']}")

        print("\n--- Regime Transitions ---")
        rt = summary['regime_transitions']
        print(f"Total transitions: {rt['total']}")
        print(f"Agents with transitions: {rt['agents_with_transitions']}")
        if rt['top_transitions']:
            print("\nTop transitions:")
            for t in rt['top_transitions']:
                print(f"  {t['from_regime']} → {t['to_regime']}: {t['count']}")

        print("\n--- Trade Performance ---")
        tp = summary['trade_performance']
        print(f"Total trades: {tp['total_trades']}")
        print(f"Winning trades: {tp['winning_trades']}")
        print(f"Win rate: {tp['win_rate_pct']:.1f}%")
        print(f"Average P&L: ${tp['avg_pnl']:.2f}")
        print(f"Average hold time: {tp['avg_hold_hours']:.1f} hours")

        print("\n--- Top Active Agents ---")
        if summary['top_agents']:
            for agent in summary['top_agents']:
                print(f"  {agent['agent_name']}: {agent['events']} events")
        else:
            print("  (no agent activity yet)")

        print("\n" + "=" * 80)

    def live_monitor(self, interval_seconds: int = 300):
        """Run live monitoring loop.

        Args:
            interval_seconds: Seconds between updates (default 5 minutes).
        """
        print(f"\nStarting live monitor (updating every {interval_seconds}s)")
        print("Press Ctrl+C to stop\n")

        try:
            while True:
                summary = self.get_summary(days=1)  # Last 24 hours

                print(f"\n[{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}]")
                print(f"  Learning events: {summary['learning_events']['total']}")
                print(f"  Trade outcomes: {summary['trade_performance']['total_trades']}")
                print(f"  Regime transitions: {summary['regime_transitions']['total']}")
                print(f"  Win rate: {summary['trade_performance']['win_rate_pct']:.1f}%")

                if summary['top_agents']:
                    print(f"  Most active: {summary['top_agents'][0]['agent_name']} ({summary['top_agents'][0]['events']} events)")

                time.sleep(interval_seconds)

        except KeyboardInterrupt:
            print("\n\nMonitoring stopped.")

    def validate_self_learning(self, days: int = 7) -> dict:
        """Validate that self-learning is working correctly.

        Args:
            days: Number of days to validate.

        Returns:
            Validation results dict.
        """
        summary = self.get_summary(days=days)

        results = {
            "period_days": days,
            "tests": [],
        }

        # Test 1: Learning events exist
        test = {
            "name": "Learning events recorded",
            "expected": "> 0",
            "actual": summary['learning_events']['total'],
            "passed": summary['learning_events']['total'] > 0,
        }
        results["tests"].append(test)

        # Test 2: Trade outcomes captured
        test = {
            "name": "Trade outcomes captured",
            "expected": "> 0",
            "actual": summary['trade_performance']['total_trades'],
            "passed": summary['trade_performance']['total_trades'] > 0,
        }
        results["tests"].append(test)

        # Test 3: Market preferences updated (if trades exist)
        if summary['trade_performance']['total_trades'] > 0:
            test = {
                "name": "Market preferences updated",
                "expected": "> 0",
                "actual": summary['market_preferences']['updated_recently'],
                "passed": summary['market_preferences']['updated_recently'] > 0,
            }
            results["tests"].append(test)

        # Test 4: Regime transitions detected (if enough activity)
        if summary['learning_events']['total'] > 100:
            test = {
                "name": "Regime transitions detected",
                "expected": "> 0",
                "actual": summary['regime_transitions']['total'],
                "passed": summary['regime_transitions']['total'] > 0,
            }
            results["tests"].append(test)

        # Calculate pass rate
        passed = sum(1 for t in results["tests"] if t["passed"])
        results["pass_rate"] = (passed / len(results["tests"]) * 100) if results["tests"] else 0
        results["all_passed"] = all(t["passed"] for t in results["tests"])

        return results

    def print_validation(self, results: dict):
        """Print validation results.

        Args:
            results: Validation results from validate_self_learning().
        """
        print("\n" + "=" * 80)
        print(f"  Self-Learning System Validation ({results['period_days']} days)")
        print("=" * 80)

        for test in results["tests"]:
            status = "✅ PASS" if test["passed"] else "❌ FAIL"
            print(f"\n{status} {test['name']}")
            print(f"  Expected: {test['expected']}")
            print(f"  Actual: {test['actual']}")

        print("\n" + "-" * 80)
        print(f"Pass Rate: {results['pass_rate']:.0f}% ({sum(1 for t in results['tests'] if t['passed'])}/{len(results['tests'])})")

        if results["all_passed"]:
            print("\n✅ All validation tests passed!")
        else:
            print("\n⚠️  Some validation tests failed. Review activity logs.")

        print("=" * 80 + "\n")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Monitor Week 5 self-learning system during paper trading"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="Number of days to monitor (default: 7)",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="Generate summary report",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run live monitoring loop",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Validate self-learning is working",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=300,
        help="Seconds between updates in live mode (default: 300)",
    )

    args = parser.parse_args()

    monitor = PaperTradingMonitor()

    if args.live:
        monitor.live_monitor(interval_seconds=args.interval)
    elif args.validate:
        results = monitor.validate_self_learning(days=args.days)
        monitor.print_validation(results)
    else:
        summary = monitor.get_summary(days=args.days)
        monitor.print_summary(summary)


if __name__ == "__main__":
    main()
