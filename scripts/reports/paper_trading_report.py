#!/usr/bin/env python3
"""
Paper Trading Report Generator.

Generates comprehensive reports for paper trading performance analysis.
Supports per-strategy and per-trade breakdowns with multiple output formats.

Usage:
    python scripts/reports/paper_trading_report.py strategies
    python scripts/reports/paper_trading_report.py strategies --strategy whale_momentum
    python scripts/reports/paper_trading_report.py trades --limit 50
    python scripts/reports/paper_trading_report.py trades --strategy whale_momentum --winners-only
    python scripts/reports/paper_trading_report.py summary
    python scripts/reports/paper_trading_report.py summary --format json --output report.json
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


# =============================================================================
# OUTPUT FORMATTERS
# =============================================================================


def format_table(rows: list[list[str]], headers: list[str], title: str = "") -> str:
    """Format data as an aligned ASCII table.

    Args:
        rows: List of row data (each row is a list of strings)
        headers: Column headers
        title: Optional title for the table

    Returns:
        Formatted ASCII table string
    """
    if not rows:
        return f"\n{title}\n\nNo data available.\n" if title else "No data available.\n"

    # Calculate column widths
    col_widths = [len(str(h)) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            if i < len(col_widths):
                col_widths[i] = max(col_widths[i], len(str(cell)))

    # Build table
    separator = "=" * (sum(col_widths) + len(col_widths) * 2 + 2)
    result = []

    if title:
        result.append(separator)
        result.append(title.center(len(separator)))
        result.append(separator)

    # Headers
    header_line = "  ".join(str(h).ljust(col_widths[i]) for i, h in enumerate(headers))
    result.append(header_line)
    result.append("  ".join("-" * w for w in col_widths))

    # Data rows
    for row in rows:
        row_line = "  ".join(
            str(cell).ljust(col_widths[i]) if i < len(col_widths) else str(cell)
            for i, cell in enumerate(row)
        )
        result.append(row_line)

    result.append(separator)
    return "\n".join(result) + "\n"


def format_json(data: Any) -> str:
    """Format data as JSON.

    Args:
        data: Data to serialize

    Returns:
        JSON string with indentation
    """

    def default_serializer(obj):
        if isinstance(obj, Decimal):
            return float(obj)
        if isinstance(obj, datetime):
            return obj.isoformat()
        return str(obj)

    return json.dumps(data, indent=2, default=default_serializer)


def format_csv_output(rows: list[list[str]], headers: list[str]) -> str:
    """Format data as CSV.

    Args:
        rows: List of row data
        headers: Column headers

    Returns:
        CSV string
    """
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(rows)
    return output.getvalue()


# =============================================================================
# REPORTER CLASS
# =============================================================================


class PaperTradingReporter:
    """Generate paper trading performance reports."""

    def __init__(self, database=None):
        """Initialize reporter with database connection.

        Args:
            database: Optional database instance. If None, uses default.
        """
        self.database = database

    def _get_db(self):
        """Get database instance (lazy load)."""
        if self.database is None:
            self.database = get_database()
        return self.database

    def get_strategy_reports(
        self,
        strategy_name: Optional[str] = None,
        top_n: Optional[int] = None,
        sort_by: str = "win_rate",
        since: Optional[datetime] = None,
    ) -> list[dict]:
        """Get strategy performance reports.

        Args:
            strategy_name: Filter by specific strategy name
            top_n: Limit to top N strategies
            sort_by: Sort field (win_rate, pnl, trades)
            since: Filter by time (not currently used, for future expansion)

        Returns:
            List of strategy report dictionaries
        """
        from polytrader.data.storage.repositories.strategy_repository import (
            StrategyPerformanceRepository,
            StrategyHealthRepository,
        )

        db = self._get_db()
        reports = []

        with db.session() as session:
            perf_repo = StrategyPerformanceRepository(session)
            health_repo = StrategyHealthRepository(session)

            # Get performance data
            if strategy_name:
                perf = perf_repo.get(strategy_name)
                perfs = [perf] if perf else []
            else:
                perfs = perf_repo.get_all()

            # Build reports with health data
            for perf in perfs:
                health = health_repo.get(perf.strategy_name)

                report = {
                    "strategy_name": perf.strategy_name,
                    "total_signals": perf.total_signals,
                    "total_trades": perf.total_trades,
                    "profitable_trades": perf.profitable_trades,
                    "total_pnl": float(perf.total_pnl) if perf.total_pnl else 0.0,
                    "win_rate": float(perf.win_rate) if perf.win_rate else 0.0,
                    "average_pnl": float(perf.average_pnl) if perf.average_pnl else 0.0,
                    "last_signal_time": perf.last_signal_time,
                    "last_trade_time": perf.last_trade_time,
                    # Health metrics
                    "status": health.status if health else "unknown",
                    "error_count": health.error_count if health else 0,
                    "avg_latency_ms": (
                        float(health.average_latency_ms) if health and health.average_latency_ms else 0.0
                    ),
                }
                reports.append(report)

            # Sort
            sort_keys = {
                "win_rate": lambda x: x["win_rate"],
                "pnl": lambda x: x["total_pnl"],
                "trades": lambda x: x["total_trades"],
            }
            sort_key = sort_keys.get(sort_by, sort_keys["win_rate"])
            reports.sort(key=sort_key, reverse=True)

            # Limit
            if top_n:
                reports = reports[:top_n]

        return reports

    def get_trade_reports(
        self,
        strategy_name: Optional[str] = None,
        market_id: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
        winners_only: bool = False,
        losers_only: bool = False,
        since: Optional[datetime] = None,
    ) -> list[dict]:
        """Get individual trade reports.

        Args:
            strategy_name: Filter by strategy
            market_id: Filter by market
            limit: Maximum trades to return
            offset: Skip first N trades
            winners_only: Only show winning trades
            losers_only: Only show losing trades
            since: Filter by time

        Returns:
            List of trade report dictionaries
        """
        from sqlalchemy import desc, text

        db = self._get_db()
        trades = []

        with db.session() as session:
            # Build query
            query = """
                SELECT
                    t.id as trade_id,
                    t.strategy_id as strategy_name,
                    t.market_id,
                    t.outcome_id,
                    t.side,
                    t.price,
                    t.quantity,
                    t.fee,
                    t.timestamp,
                    m.question as market_question,
                    br.profit_loss as pnl,
                    br.outcome as is_winner
                FROM trades t
                LEFT JOIN markets m ON t.market_id = m.id
                LEFT JOIN bet_results br ON t.id = br.bet_id
                WHERE 1=1
            """
            params = {}

            if strategy_name:
                query += " AND t.strategy_id = :strategy_name"
                params["strategy_name"] = strategy_name

            if market_id:
                query += " AND t.market_id = :market_id"
                params["market_id"] = market_id

            if since:
                query += " AND t.timestamp >= :since"
                params["since"] = since

            if winners_only:
                query += " AND br.outcome = true"
            elif losers_only:
                query += " AND br.outcome = false"

            query += " ORDER BY t.timestamp DESC"
            query += f" LIMIT {limit} OFFSET {offset}"

            result = session.execute(text(query), params)

            for row in result:
                trade = {
                    "trade_id": row.trade_id,
                    "strategy_name": row.strategy_name or "unknown",
                    "market_id": row.market_id,
                    "outcome_id": row.outcome_id,
                    "market_question": (
                        row.market_question[:40] + "..."
                        if row.market_question and len(row.market_question) > 40
                        else row.market_question
                    ),
                    "side": row.side,
                    "price": float(row.price) if row.price else 0.0,
                    "quantity": float(row.quantity) if row.quantity else 0.0,
                    "fee": float(row.fee) if row.fee else 0.0,
                    "timestamp": row.timestamp,
                    "pnl": float(row.pnl) if row.pnl else None,
                    "is_winner": row.is_winner,
                }
                trades.append(trade)

        return trades

    def get_portfolio_summary(self, since: Optional[datetime] = None) -> dict:
        """Get overall portfolio summary.

        Args:
            since: Filter by time

        Returns:
            Portfolio summary dictionary
        """
        from polytrader.data.storage.repositories.expert_repositories import BetResultsRepository

        db = self._get_db()

        with db.session() as session:
            # Get overall performance from BetResultsRepository
            bet_repo = BetResultsRepository(session)

            try:
                summary = bet_repo.get_performance_summary()
            except Exception as e:
                logger.warning(f"Could not get bet results summary: {e}")
                summary = {"has_data": False}

            # Get strategy-level data for best/worst
            strategies = self.get_strategy_reports()

            # Calculate aggregates
            total_strategies = len(strategies)
            active_strategies = len([s for s in strategies if s["total_trades"] > 0])
            total_trades = sum(s["total_trades"] for s in strategies)
            total_pnl = sum(s["total_pnl"] for s in strategies)
            total_wins = sum(s["profitable_trades"] for s in strategies)

            # Find best/worst
            best_strategy = max(strategies, key=lambda x: x["total_pnl"]) if strategies else None
            worst_strategy = min(strategies, key=lambda x: x["total_pnl"]) if strategies else None

            return {
                "total_strategies": total_strategies,
                "active_strategies": active_strategies,
                "total_trades": total_trades,
                "total_pnl": total_pnl,
                "overall_win_rate": total_wins / total_trades if total_trades > 0 else 0.0,
                "profit_factor": summary.get("profit_factor", 0.0),
                "roi_pct": summary.get("roi_pct", 0.0),
                "best_strategy": {
                    "name": best_strategy["strategy_name"],
                    "win_rate": best_strategy["win_rate"],
                    "pnl": best_strategy["total_pnl"],
                }
                if best_strategy
                else None,
                "worst_strategy": {
                    "name": worst_strategy["strategy_name"],
                    "win_rate": worst_strategy["win_rate"],
                    "pnl": worst_strategy["total_pnl"],
                }
                if worst_strategy
                else None,
                "strategies": strategies,
            }


# =============================================================================
# CLI COMMANDS
# =============================================================================


def cmd_strategies(args):
    """Handle 'strategies' command."""
    reporter = PaperTradingReporter()

    # Parse since date
    since = None
    if args.since:
        try:
            since = datetime.fromisoformat(args.since)
        except ValueError:
            print(f"Error: Invalid date format '{args.since}'. Use YYYY-MM-DD.", file=sys.stderr)
            sys.exit(1)

    reports = reporter.get_strategy_reports(
        strategy_name=args.strategy,
        top_n=args.top,
        sort_by=args.sort_by,
        since=since,
    )

    if args.format == "json":
        output = format_json(reports)
    elif args.format == "csv":
        headers = [
            "Strategy",
            "Trades",
            "Win Rate",
            "Total P&L",
            "Avg P&L",
            "Status",
            "Errors",
            "Latency (ms)",
        ]
        rows = [
            [
                r["strategy_name"],
                r["total_trades"],
                f"{r['win_rate']:.1%}",
                f"${r['total_pnl']:.2f}",
                f"${r['average_pnl']:.2f}",
                r["status"],
                r["error_count"],
                f"{r['avg_latency_ms']:.1f}",
            ]
            for r in reports
        ]
        output = format_csv_output(rows, headers)
    else:  # table
        headers = ["Strategy", "Trades", "Win Rate", "Total P&L", "Avg P&L", "Status"]
        rows = [
            [
                r["strategy_name"][:30],
                r["total_trades"],
                f"{r['win_rate']:.1%}",
                f"${r['total_pnl']:.2f}",
                f"${r['average_pnl']:.2f}",
                r["status"],
            ]
            for r in reports
        ]
        output = format_table(rows, headers, "STRATEGY PERFORMANCE REPORT")

    _write_output(output, args.output)


def cmd_trades(args):
    """Handle 'trades' command."""
    reporter = PaperTradingReporter()

    # Parse since date
    since = None
    if args.since:
        try:
            since = datetime.fromisoformat(args.since)
        except ValueError:
            print(f"Error: Invalid date format '{args.since}'. Use YYYY-MM-DD.", file=sys.stderr)
            sys.exit(1)

    reports = reporter.get_trade_reports(
        strategy_name=args.strategy,
        market_id=args.market,
        limit=args.limit,
        offset=args.offset,
        winners_only=args.winners_only,
        losers_only=args.losers_only,
        since=since,
    )

    if args.format == "json":
        output = format_json(reports)
    elif args.format == "csv":
        headers = ["Trade ID", "Strategy", "Market", "Side", "Price", "Qty", "P&L", "Time", "Winner"]
        rows = [
            [
                r["trade_id"][:12] if r["trade_id"] else "",
                r["strategy_name"][:20] if r["strategy_name"] else "",
                r["market_question"][:25] if r["market_question"] else r["market_id"][:15],
                r["side"],
                f"${r['price']:.4f}",
                f"{r['quantity']:.2f}",
                f"${r['pnl']:.2f}" if r["pnl"] is not None else "N/A",
                r["timestamp"].strftime("%Y-%m-%d %H:%M") if r["timestamp"] else "",
                "Y" if r["is_winner"] else ("N" if r["is_winner"] is False else ""),
            ]
            for r in reports
        ]
        output = format_csv_output(rows, headers)
    else:  # table
        title = "TRADE DETAILS"
        if args.strategy:
            title += f" - {args.strategy}"
        if args.winners_only:
            title += " (Winners Only)"
        if args.losers_only:
            title += " (Losers Only)"

        headers = ["Trade ID", "Market", "Side", "Price", "Qty", "P&L", "Time", "Win"]
        rows = [
            [
                r["trade_id"][:10] + "..." if r["trade_id"] and len(r["trade_id"]) > 10 else r["trade_id"],
                r["market_question"][:20] + "..." if r["market_question"] else r["market_id"][:15] + "...",
                r["side"],
                f"${r['price']:.4f}",
                f"{r['quantity']:.1f}",
                f"${r['pnl']:.2f}" if r["pnl"] is not None else "N/A",
                r["timestamp"].strftime("%m-%d %H:%M") if r["timestamp"] else "",
                "Y" if r["is_winner"] else ("N" if r["is_winner"] is False else "?"),
            ]
            for r in reports
        ]
        output = format_table(rows, headers, title)

        # Add summary line
        if reports:
            total_pnl = sum(r["pnl"] for r in reports if r["pnl"] is not None)
            wins = sum(1 for r in reports if r["is_winner"] is True)
            losses = sum(1 for r in reports if r["is_winner"] is False)
            win_rate = wins / (wins + losses) if (wins + losses) > 0 else 0
            output += f"\nSummary: {len(reports)} trades | {wins} wins | {win_rate:.1%} win rate | ${total_pnl:.2f} total P&L\n"

    _write_output(output, args.output)


def cmd_summary(args):
    """Handle 'summary' command."""
    reporter = PaperTradingReporter()

    # Parse since date
    since = None
    if args.since:
        try:
            since = datetime.fromisoformat(args.since)
        except ValueError:
            print(f"Error: Invalid date format '{args.since}'. Use YYYY-MM-DD.", file=sys.stderr)
            sys.exit(1)

    summary = reporter.get_portfolio_summary(since=since)

    if args.format == "json":
        output = format_json(summary)
    elif args.format == "csv":
        # Flatten for CSV
        headers = [
            "Total Strategies",
            "Active Strategies",
            "Total Trades",
            "Win Rate",
            "Total P&L",
            "Profit Factor",
            "ROI %",
            "Best Strategy",
            "Worst Strategy",
        ]
        rows = [
            [
                summary["total_strategies"],
                summary["active_strategies"],
                summary["total_trades"],
                f"{summary['overall_win_rate']:.1%}",
                f"${summary['total_pnl']:.2f}",
                f"{summary['profit_factor']:.2f}",
                f"{summary['roi_pct']:.1f}%",
                summary["best_strategy"]["name"] if summary["best_strategy"] else "N/A",
                summary["worst_strategy"]["name"] if summary["worst_strategy"] else "N/A",
            ]
        ]
        output = format_csv_output(rows, headers)
    else:  # table
        lines = []
        sep = "=" * 60
        lines.append(sep)
        lines.append("PORTFOLIO SUMMARY".center(60))
        lines.append(sep)
        lines.append("")
        lines.append(f"Total Strategies:    {summary['total_strategies']}")
        lines.append(f"Active Strategies:   {summary['active_strategies']}")
        lines.append(f"Total Trades:        {summary['total_trades']}")
        lines.append(f"Win Rate:            {summary['overall_win_rate']:.1%}")
        lines.append(f"Total P&L:           ${summary['total_pnl']:,.2f}")
        lines.append(f"Profit Factor:       {summary['profit_factor']:.2f}")
        lines.append(f"ROI:                 {summary['roi_pct']:.1f}%")
        lines.append("")
        lines.append(sep)

        if summary["best_strategy"]:
            best = summary["best_strategy"]
            lines.append(f"Best Strategy:  {best['name']} ({best['win_rate']:.1%} WR, ${best['pnl']:.2f} P&L)")

        if summary["worst_strategy"]:
            worst = summary["worst_strategy"]
            lines.append(f"Worst Strategy: {worst['name']} ({worst['win_rate']:.1%} WR, ${worst['pnl']:.2f} P&L)")

        lines.append(sep)
        output = "\n".join(lines) + "\n"

    _write_output(output, args.output)


def _write_output(content: str, output_path: Optional[str]):
    """Write output to file or stdout.

    Args:
        content: Content to write
        output_path: Optional file path. If None, writes to stdout.
    """
    if output_path:
        with open(output_path, "w") as f:
            f.write(content)
        print(f"Report written to: {output_path}")
    else:
        print(content)


# =============================================================================
# MAIN
# =============================================================================


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Paper Trading Report Generator for Polytrader",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s strategies                           # All strategies
  %(prog)s strategies --top 5 --sort-by pnl    # Top 5 by P&L
  %(prog)s trades --limit 20                    # Last 20 trades
  %(prog)s trades --strategy whale_momentum     # Trades for one strategy
  %(prog)s trades --winners-only                # Only winning trades
  %(prog)s summary --format json                # Portfolio summary as JSON
        """,
    )

    # Global options
    parser.add_argument(
        "--format",
        choices=["table", "json", "csv"],
        default="table",
        help="Output format (default: table)",
    )
    parser.add_argument(
        "--since",
        help="Filter results since date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--output",
        "-o",
        help="Write output to file instead of stdout",
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # strategies command
    strategies_parser = subparsers.add_parser("strategies", help="Strategy performance overview")
    strategies_parser.add_argument("--strategy", help="Filter by specific strategy name")
    strategies_parser.add_argument("--top", type=int, help="Show only top N strategies")
    strategies_parser.add_argument(
        "--sort-by",
        choices=["win_rate", "pnl", "trades"],
        default="win_rate",
        help="Sort strategies by metric (default: win_rate)",
    )
    strategies_parser.set_defaults(func=cmd_strategies)

    # trades command
    trades_parser = subparsers.add_parser("trades", help="Individual trade details")
    trades_parser.add_argument("--strategy", help="Filter by strategy name")
    trades_parser.add_argument("--market", help="Filter by market ID")
    trades_parser.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Maximum trades to show (default: 50)",
    )
    trades_parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Skip first N trades (pagination)",
    )
    trades_parser.add_argument(
        "--winners-only",
        action="store_true",
        help="Show only winning trades",
    )
    trades_parser.add_argument(
        "--losers-only",
        action="store_true",
        help="Show only losing trades",
    )
    trades_parser.set_defaults(func=cmd_trades)

    # summary command
    summary_parser = subparsers.add_parser("summary", help="Portfolio summary statistics")
    summary_parser.set_defaults(func=cmd_summary)

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(0)

    # Run command
    try:
        args.func(args)
    except Exception as e:
        logger.error(f"Error running report: {e}", exc_info=True)
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
