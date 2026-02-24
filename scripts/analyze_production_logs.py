#!/usr/bin/env python3
"""Analyze production logs for latency metrics and E2E traces."""

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Optional


def parse_log_line(line: str) -> Optional[dict]:
    """Parse a structured log line into dict.

    Expected format (structlog JSON):
    {"event": "e2e_trace_completed", "path": "arbitrage", "total_latency_ms": 325.45, ...}
    """
    try:
        # Try JSON format first
        return json.loads(line)
    except json.JSONDecodeError:
        # Try key=value format (Railway/Heroku logs)
        # Example: 2026-02-24 10:08:26 [info] e2e_trace_completed path=arbitrage total_latency_ms=325.45
        match = re.search(r'(\w+)=([^\s]+)', line)
        if not match:
            return None

        data = {}
        for match in re.finditer(r'(\w+)=([^\s]+)', line):
            key, value = match.groups()
            # Try to parse as number
            try:
                if '.' in value:
                    data[key] = float(value)
                else:
                    data[key] = int(value)
            except ValueError:
                data[key] = value
        return data


def analyze_e2e_traces(log_file: Path) -> dict:
    """Analyze E2E trace completions from logs.

    Args:
        log_file: Path to log file

    Returns:
        Statistics by path
    """
    traces = defaultdict(list)

    with log_file.open() as f:
        for line in f:
            if 'e2e_trace_completed' not in line:
                continue

            data = parse_log_line(line)
            if not data:
                continue

            path = data.get('path')
            latency = data.get('total_latency_ms')

            if path and latency:
                traces[path].append({
                    'latency_ms': latency,
                    'trace_id': data.get('trace_id'),
                    'checkpoints': data.get('checkpoints'),
                    'breakdown': data.get('breakdown', {}),
                })

    # Compute statistics
    stats = {}
    for path, trace_list in traces.items():
        latencies = sorted([t['latency_ms'] for t in trace_list])
        n = len(latencies)

        if n == 0:
            continue

        mean = sum(latencies) / n
        variance = sum((x - mean) ** 2 for x in latencies) / n if n > 1 else 0.0

        stats[path] = {
            'count': n,
            'mean': mean,
            'p50': latencies[int(n * 0.50)] if n > 0 else 0,
            'p95': latencies[int(n * 0.95)] if n > 1 else latencies[-1],
            'p99': latencies[int(n * 0.99)] if n > 2 else latencies[-1],
            'jitter': variance ** 0.5,
            'min': latencies[0],
            'max': latencies[-1],
            'traces': trace_list[:5],  # Keep first 5 for inspection
        }

    return stats


def analyze_budget_violations(log_file: Path) -> list[dict]:
    """Extract budget violations from logs.

    Args:
        log_file: Path to log file

    Returns:
        List of violations
    """
    violations = []

    with log_file.open() as f:
        for line in f:
            if 'latency_budget_exceeded' not in line:
                continue

            data = parse_log_line(line)
            if not data:
                continue

            violation = {
                'path': data.get('path') or data.get('operation'),
                'metric': data.get('metric', 'p95'),
                'actual_ms': data.get('actual_ms') or data.get('p95_latency'),
                'budget_ms': data.get('budget_ms') or data.get('budget'),
                'violation_pct': data.get('violation_pct'),
            }

            if violation['path'] and violation['actual_ms']:
                violations.append(violation)

    return violations


def print_report(stats: dict, violations: list[dict]):
    """Print analysis report.

    Args:
        stats: E2E trace statistics
        violations: Budget violations
    """
    print("\n" + "=" * 80)
    print("PRODUCTION LOG ANALYSIS - LATENCY METRICS")
    print("=" * 80)
    print(f"Timestamp: {datetime.now().isoformat()}")
    print()

    # E2E Traces
    if stats:
        print("📊 E2E TRACES FOUND")
        print("-" * 80)

        for path, path_stats in stats.items():
            print(f"\n🎯 {path.replace('_', ' ').title()}")
            print(f"   Traces:    {path_stats['count']}")
            print(f"   Mean:      {path_stats['mean']:.2f}ms")
            print(f"   P50:       {path_stats['p50']:.2f}ms")
            print(f"   P95:       {path_stats['p95']:.2f}ms")
            print(f"   P99:       {path_stats['p99']:.2f}ms")
            print(f"   Jitter:    {path_stats['jitter']:.2f}ms")
            print(f"   Min:       {path_stats['min']:.2f}ms")
            print(f"   Max:       {path_stats['max']:.2f}ms")

            # Show sample traces
            if path_stats['traces']:
                print(f"\n   Sample traces:")
                for trace in path_stats['traces'][:3]:
                    trace_id = trace.get('trace_id', 'unknown')[:8]
                    checkpoints = trace.get('checkpoints', '?')
                    print(f"      - {trace_id}: {trace['latency_ms']:.2f}ms ({checkpoints} checkpoints)")
        print()
    else:
        print("⚠️  No E2E traces found in logs")
        print("   Make sure latency tracking is enabled and trades are happening")
        print()

    # Violations
    if violations:
        print("\n📊 BUDGET VIOLATIONS")
        print("-" * 80)
        print(f"\n⚠️  {len(violations)} violations found:\n")

        for v in violations:
            pct = v['violation_pct'] or ((v['actual_ms'] / v['budget_ms'] - 1) * 100)
            print(f"   - {v['path']}: {v['metric']}={v['actual_ms']:.2f}ms exceeds {v['budget_ms']}ms (+{pct:.1f}%)")
        print()
    else:
        print("\n✅ NO BUDGET VIOLATIONS")
        print("-" * 80)
        print("   All latency budgets met during log period")
        print()

    print("=" * 80)
    print("END OF REPORT")
    print("=" * 80)
    print()


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Analyze production logs for latency metrics"
    )
    parser.add_argument(
        "log_file",
        type=Path,
        help="Path to log file (JSON or key=value format)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output raw JSON instead of formatted report",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        help="Write output to file instead of stdout",
    )

    args = parser.parse_args()

    if not args.log_file.exists():
        print(f"❌ Log file not found: {args.log_file}", file=sys.stderr)
        sys.exit(1)

    try:
        # Analyze logs
        print(f"Analyzing logs: {args.log_file}", file=sys.stderr)
        stats = analyze_e2e_traces(args.log_file)
        violations = analyze_budget_violations(args.log_file)

        # Output
        if args.json:
            output = json.dumps({
                "e2e_traces": stats,
                "violations": violations,
            }, indent=2)
        else:
            # Capture print output
            import io
            buffer = io.StringIO()
            old_stdout = sys.stdout
            sys.stdout = buffer
            print_report(stats, violations)
            sys.stdout = old_stdout
            output = buffer.getvalue()

        # Write to file or stdout
        if args.output:
            args.output.write_text(output)
            print(f"✅ Report written to: {args.output}", file=sys.stderr)
        else:
            print(output)

    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
