#!/usr/bin/env python3
"""
Data exploration CLI tool.

Provides command-line interface for exploring Polymarket data and generating
strategic insights.

Usage:
    python scripts/explore_data.py structure
    python scripts/explore_data.py statistics --correlation
    python scripts/explore_data.py patterns
    python scripts/explore_data.py insights
    python scripts/explore_data.py full --output report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.types import Timeframe
from polytrader.data.exploration import DataExplorationAgent

setup_logging()
logger = get_logger(__name__)


def cmd_structure(args: argparse.Namespace) -> int:
    """Run market structure analysis.

    Args:
        args: Command arguments.

    Returns:
        Exit code.
    """
    logger.info("running_structure_analysis")
    agent = DataExplorationAgent()

    try:
        structure = agent.analyze_market_structure()
        print(json.dumps(structure, indent=2, default=str))
        return 0
    except Exception as e:
        logger.error("structure_analysis_failed", error=str(e), exc_info=True)
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_statistics(args: argparse.Namespace) -> int:
    """Run statistical analysis.

    Args:
        args: Command arguments.

    Returns:
        Exit code.
    """
    logger.info("running_statistical_analysis")
    agent = DataExplorationAgent()

    try:
        timeframe = Timeframe(args.timeframe) if args.timeframe else Timeframe.HOUR_1
        statistics = agent.analyze_statistics(
            correlation=args.correlation,
            covariance=args.covariance,
            distributions=args.distributions,
            timeframe=timeframe,
            days_back=args.days_back,
        )
        print(json.dumps(statistics, indent=2, default=str))
        return 0
    except Exception as e:
        logger.error("statistical_analysis_failed", error=str(e), exc_info=True)
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_patterns(args: argparse.Namespace) -> int:
    """Run pattern detection.

    Args:
        args: Command arguments.

    Returns:
        Exit code.
    """
    logger.info("running_pattern_detection")
    agent = DataExplorationAgent()

    try:
        timeframe = Timeframe(args.timeframe) if args.timeframe else Timeframe.HOUR_1
        patterns = agent.detect_patterns(
            timeframe=timeframe,
            days_back=args.days_back,
        )
        print(json.dumps(patterns, indent=2, default=str))
        return 0
    except Exception as e:
        logger.error("pattern_detection_failed", error=str(e), exc_info=True)
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_insights(args: argparse.Namespace) -> int:
    """Generate strategy insights.

    Args:
        args: Command arguments.

    Returns:
        Exit code.
    """
    logger.info("generating_strategy_insights")
    agent = DataExplorationAgent()

    try:
        insights = agent.generate_insights()
        print(json.dumps(insights, indent=2, default=str))
        return 0
    except Exception as e:
        logger.error("insights_generation_failed", error=str(e), exc_info=True)
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_full(args: argparse.Namespace) -> int:
    """Generate full exploration report.

    Args:
        args: Command arguments.

    Returns:
        Exit code.
    """
    logger.info("generating_full_report")
    agent = DataExplorationAgent()

    try:
        timeframe = Timeframe(args.timeframe) if args.timeframe else Timeframe.HOUR_1

        if args.output:
            # Generate and save report
            output_path = Path(args.output)
            format = output_path.suffix[1:] if output_path.suffix else "json"

            agent.generate_report(
                output_path=str(output_path),
                format=format,
                include_correlation=args.correlation,
                include_covariance=args.covariance,
                include_distributions=args.distributions,
                timeframe=timeframe,
                days_back=args.days_back,
            )
            print(f"Report generated: {output_path}")
        else:
            # Just print to stdout
            report = agent.generate_full_report(
                include_correlation=args.correlation,
                include_covariance=args.covariance,
                include_distributions=args.distributions,
                timeframe=timeframe,
                days_back=args.days_back,
            )
            print(json.dumps(report, indent=2, default=str))

        return 0
    except Exception as e:
        logger.error("full_report_generation_failed", error=str(e), exc_info=True)
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_correlation(args: argparse.Namespace) -> int:
    """Run correlation analysis only.

    Args:
        args: Command arguments.

    Returns:
        Exit code.
    """
    logger.info("running_correlation_analysis")
    agent = DataExplorationAgent()

    try:
        timeframe = Timeframe(args.timeframe) if args.timeframe else Timeframe.HOUR_1
        correlation = agent.statistical_analyzer.analyze_correlation(
            timeframe=timeframe,
            days_back=args.days_back,
        )
        print(json.dumps(correlation, indent=2, default=str))
        return 0
    except Exception as e:
        logger.error("correlation_analysis_failed", error=str(e), exc_info=True)
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_liquidity(args: argparse.Namespace) -> int:
    """Run liquidity analysis only.

    Args:
        args: Command arguments.

    Returns:
        Exit code.
    """
    logger.info("running_liquidity_analysis")
    agent = DataExplorationAgent()

    try:
        structure = agent.analyze_market_structure()
        liquidity = structure.get("liquidity_analysis", {})
        print(json.dumps(liquidity, indent=2, default=str))
        return 0
    except Exception as e:
        logger.error("liquidity_analysis_failed", error=str(e), exc_info=True)
        print(f"Error: {e}", file=sys.stderr)
        return 1


def main() -> int:
    """Main entry point.

    Returns:
        Exit code.
    """
    parser = argparse.ArgumentParser(
        description="Data exploration tool for Polymarket strategic insights"
    )

    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Structure command
    structure_parser = subparsers.add_parser("structure", help="Market structure analysis")

    # Statistics command
    statistics_parser = subparsers.add_parser("statistics", help="Statistical analysis")
    statistics_parser.add_argument(
        "--correlation", action="store_true", help="Include correlation analysis"
    )
    statistics_parser.add_argument(
        "--covariance", action="store_true", help="Include covariance analysis"
    )
    statistics_parser.add_argument(
        "--distributions", action="store_true", help="Include distribution analysis"
    )
    statistics_parser.add_argument(
        "--timeframe",
        type=str,
        default="1h",
        help="Timeframe for analysis (default: 1h)",
    )
    statistics_parser.add_argument(
        "--days-back",
        type=int,
        default=30,
        help="Number of days to look back (default: 30)",
    )

    # Patterns command
    patterns_parser = subparsers.add_parser("patterns", help="Pattern detection")
    patterns_parser.add_argument(
        "--timeframe",
        type=str,
        default="1h",
        help="Timeframe for analysis (default: 1h)",
    )
    patterns_parser.add_argument(
        "--days-back",
        type=int,
        default=30,
        help="Number of days to look back (default: 30)",
    )

    # Insights command
    insights_parser = subparsers.add_parser("insights", help="Strategy insights")

    # Full command
    full_parser = subparsers.add_parser("full", help="Full analysis report")
    full_parser.add_argument(
        "--output",
        type=str,
        help="Output file path (JSON, CSV, HTML, or Markdown)",
    )
    full_parser.add_argument(
        "--correlation", action="store_true", default=True, help="Include correlation analysis"
    )
    full_parser.add_argument(
        "--covariance", action="store_true", help="Include covariance analysis"
    )
    full_parser.add_argument(
        "--distributions", action="store_true", help="Include distribution analysis"
    )
    full_parser.add_argument(
        "--timeframe",
        type=str,
        default="1h",
        help="Timeframe for analysis (default: 1h)",
    )
    full_parser.add_argument(
        "--days-back",
        type=int,
        default=30,
        help="Number of days to look back (default: 30)",
    )

    # Correlation command
    correlation_parser = subparsers.add_parser("correlation", help="Correlation analysis only")
    correlation_parser.add_argument(
        "--timeframe",
        type=str,
        default="1h",
        help="Timeframe for analysis (default: 1h)",
    )
    correlation_parser.add_argument(
        "--days-back",
        type=int,
        default=30,
        help="Number of days to look back (default: 30)",
    )

    # Liquidity command
    liquidity_parser = subparsers.add_parser("liquidity", help="Liquidity analysis only")

    # Parse arguments
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 1

    # Route to command handler
    commands = {
        "structure": cmd_structure,
        "statistics": cmd_statistics,
        "patterns": cmd_patterns,
        "insights": cmd_insights,
        "full": cmd_full,
        "correlation": cmd_correlation,
        "liquidity": cmd_liquidity,
    }

    handler = commands.get(args.command)
    if not handler:
        print(f"Unknown command: {args.command}", file=sys.stderr)
        return 1

    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
