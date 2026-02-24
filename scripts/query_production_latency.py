#!/usr/bin/env python3
"""Query and analyze production latency metrics from running system."""

import argparse
import json
import sys
from datetime import datetime
from typing import Optional

import httpx


def fetch_latency_metrics(api_url: str, timeout: float = 10.0) -> dict:
    """Fetch latency metrics from production API.

    Args:
        api_url: Base URL of the API (e.g., http://localhost:8000 or https://api.polytrader.io)
        timeout: Request timeout in seconds

    Returns:
        Latency metrics dictionary

    Raises:
        httpx.HTTPError: If request fails
    """
    endpoint = f"{api_url.rstrip('/')}/health/latency"
    print(f"Fetching latency metrics from: {endpoint}")

    with httpx.Client(timeout=timeout) as client:
        response = client.get(endpoint)
        response.raise_for_status()
        return response.json()


def format_stats(stats: dict, indent: int = 0) -> str:
    """Format statistics dictionary for display."""
    prefix = "  " * indent
    if stats["count"] == 0:
        return f"{prefix}No data"

    lines = [
        f"{prefix}Measurements: {stats['count']}",
        f"{prefix}Mean:         {stats['mean']:.2f}ms",
        f"{prefix}P50:          {stats['p50']:.2f}ms",
        f"{prefix}P95:          {stats['p95']:.2f}ms",
        f"{prefix}P99:          {stats['p99']:.2f}ms",
        f"{prefix}Jitter:       {stats['jitter']:.2f}ms",
        f"{prefix}Min:          {stats['min']:.2f}ms",
        f"{prefix}Max:          {stats['max']:.2f}ms",
    ]
    return "\n".join(lines)


def print_report(data: dict, verbose: bool = False):
    """Print formatted latency report.

    Args:
        data: Latency metrics from API
        verbose: Show detailed component breakdowns
    """
    print("\n" + "=" * 80)
    print("PRODUCTION LATENCY METRICS REPORT")
    print("=" * 80)
    print(f"Timestamp: {datetime.now().isoformat()}")
    print()

    # Budget targets
    if "targets" in data:
        print("📋 LATENCY BUDGETS")
        print("-" * 80)
        targets = data["targets"]
        print(f"  Arbitrage P95:       {targets.get('arbitrage_p95', 'N/A')}ms")
        print(f"  Batch Signal P95:    {targets.get('batch_signal_p95', 'N/A')}ms")
        print(f"  DB Query P95:        {targets.get('db_query_p95', 'N/A')}ms")
        print(f"  Jitter Max:          {targets.get('jitter_max', 'N/A')}ms")
        print()

    # E2E Paths
    if "e2e_paths" in data:
        print("📊 E2E PATH PERFORMANCE")
        print("-" * 80)

        for path_name, path_data in data["e2e_paths"].items():
            stats = path_data.get("statistics", {})
            budget = path_data.get("budget_p95")
            within_budget = path_data.get("within_budget")
            violation_pct = path_data.get("violation_pct")

            if stats.get("count", 0) > 0:
                status = "✅ PASS" if within_budget else f"❌ FAIL (+{violation_pct}%)"
                print(f"\n🎯 {path_name.replace('_', ' ').title()}")
                print(f"   Budget: {budget}ms | Status: {status}")
                print(format_stats(stats, indent=1))
            else:
                print(f"\n🎯 {path_name.replace('_', ' ').title()}: No data")
        print()

    # Component Performance
    if "components" in data and verbose:
        print("\n📊 COMPONENT PERFORMANCE")
        print("-" * 80)

        for comp_name, comp_data in data["components"].items():
            stats = comp_data.get("statistics", {})
            budget = comp_data.get("budget_p95")
            within_budget = comp_data.get("within_budget")

            if stats.get("count", 0) > 0:
                status = "✅" if within_budget else "❌"
                print(f"\n{status} {comp_name.replace('_', ' ').title()}")
                print(f"   Budget: {budget}ms")
                print(format_stats(stats, indent=1))
        print()

    # Database Queries
    if "database_queries" in data:
        print("\n📊 DATABASE QUERY PERFORMANCE")
        print("-" * 80)

        for query_name, query_data in data["database_queries"].items():
            stats = query_data.get("statistics", {})
            budget = query_data.get("budget_p95")
            within_budget = query_data.get("within_budget")

            if stats.get("count", 0) > 0:
                status = "✅" if within_budget else "❌"
                print(f"\n{status} {query_name.replace('_', ' ').title()}")
                print(f"   Budget: {budget}ms")
                print(format_stats(stats, indent=1))
        print()

    # WebSocket Ingestion
    if "websocket_ingestion" in data and verbose:
        print("\n📊 WEBSOCKET INGESTION")
        print("-" * 80)

        for ws_name, ws_data in data["websocket_ingestion"].items():
            stats = ws_data.get("statistics", {})
            budget = ws_data.get("budget_p95")
            within_budget = ws_data.get("within_budget")

            if stats.get("count", 0) > 0:
                status = "✅" if within_budget else "❌"
                print(f"\n{status} {ws_name.replace('_', ' ').title()}")
                print(f"   Budget: {budget}ms")
                print(format_stats(stats, indent=1))
        print()

    # Budget Compliance Summary
    if "budget_compliance" in data:
        print("\n📊 BUDGET COMPLIANCE SUMMARY")
        print("-" * 80)

        compliance = data["budget_compliance"]
        status = compliance.get("status", "unknown")
        violations = compliance.get("violations", [])

        if status == "compliant":
            print("\n✅ ALL BUDGETS MET - SYSTEM WITHIN TARGETS")
        else:
            print(f"\n⚠️  {len(violations)} BUDGET VIOLATIONS DETECTED:")
            for v in violations:
                if "path" in v:
                    print(f"   - {v['path']}: {v['metric']}={v['actual_ms']:.2f}ms exceeds {v['budget_ms']}ms (+{v['violation_pct']:.1f}%)")
                else:
                    print(f"   - {v['operation']}: {v['metric']}={v['actual_ms']:.2f}ms exceeds {v['budget_ms']}ms (+{v['violation_pct']:.1f}%)")

        print()

    print("=" * 80)
    print("END OF REPORT")
    print("=" * 80)
    print()


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Query and analyze production latency metrics"
    )
    parser.add_argument(
        "--api-url",
        default="http://localhost:8000",
        help="API base URL (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Request timeout in seconds (default: 10.0)",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show detailed component breakdowns",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output raw JSON instead of formatted report",
    )
    parser.add_argument(
        "--output",
        "-o",
        help="Write output to file instead of stdout",
    )

    args = parser.parse_args()

    try:
        # Fetch metrics
        data = fetch_latency_metrics(args.api_url, args.timeout)

        if not data.get("ok", False):
            print(f"❌ API returned error: {data.get('error', 'Unknown error')}", file=sys.stderr)
            sys.exit(1)

        # Output
        if args.json:
            output = json.dumps(data, indent=2)
        else:
            # Capture print output
            import io
            buffer = io.StringIO()
            old_stdout = sys.stdout
            sys.stdout = buffer
            print_report(data, verbose=args.verbose)
            sys.stdout = old_stdout
            output = buffer.getvalue()

        # Write to file or stdout
        if args.output:
            with open(args.output, "w") as f:
                f.write(output)
            print(f"✅ Report written to: {args.output}")
        else:
            print(output)

    except httpx.HTTPError as e:
        print(f"❌ HTTP Error: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
