#!/usr/bin/env python3
"""
Analyze E2E latency from structured logs.

Reads log lines (stdin or --file), filters for e2e_trace_completed or
arbitrage_e2e_latency_complete, extracts total_latency_ms, and prints
count, mean, P50/P95/P99, jitter. Optionally compares to latency targets.

Usage:
  cat logs/polytrader.log | python scripts/analyze_e2e_latency_from_logs.py
  python scripts/analyze_e2e_latency_from_logs.py --file logs/polytrader.log
  python scripts/analyze_e2e_latency_from_logs.py --file logs/polytrader.log --targets
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# Latency targets (ms) - match ARCHITECTURE.md and tests/performance/latency_targets.py
LATENCY_TARGETS = {
    "arbitrage_p95": 500,
    "arbitrage_p99": 1000,
    "jitter_max": 100,
}

E2E_EVENT_PATTERNS = [
    "e2e_trace_completed",
    "arbitrage_e2e_latency_complete",
]
LATENCY_RE = re.compile(r"total_latency_ms=([\d.]+)")


def extract_latencies(lines):
    """Extract total_latency_ms from lines that contain an E2E completion event."""
    latencies = []
    for line in lines:
        if not any(p in line for p in E2E_EVENT_PATTERNS):
            continue
        match = LATENCY_RE.search(line)
        if match:
            try:
                latencies.append(float(match.group(1)))
            except ValueError:
                continue
    return latencies


def stats(latencies):
    """Compute count, mean, p50, p95, p99, jitter (stddev)."""
    if not latencies:
        return {"count": 0, "mean": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "jitter": 0.0}
    n = len(latencies)
    sorted_lat = sorted(latencies)
    mean = sum(latencies) / n
    variance = sum((x - mean) ** 2 for x in latencies) / n if n > 1 else 0.0
    jitter = variance**0.5
    return {
        "count": n,
        "mean": mean,
        "p50": sorted_lat[int(n * 0.50)] if n > 0 else 0.0,
        "p95": sorted_lat[int(n * 0.95)] if n > 1 else sorted_lat[-1],
        "p99": sorted_lat[int(n * 0.99)] if n > 2 else sorted_lat[-1],
        "jitter": jitter,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Analyze E2E latency from polytrader logs (e2e_trace_completed / arbitrage_e2e_latency_complete)"
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=None,
        help="Log file path (default: read from stdin)",
    )
    parser.add_argument(
        "--targets",
        action="store_true",
        help="Print target comparison (P95, jitter vs ARCHITECTURE.md targets)",
    )
    args = parser.parse_args()

    if args.file is not None:
        if not args.file.exists():
            print(f"Error: file not found: {args.file}", file=sys.stderr)
            sys.exit(1)
        with open(args.file, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    else:
        lines = sys.stdin.readlines()

    latencies = extract_latencies(lines)
    s = stats(latencies)

    print("E2E Latency Summary (from logs)")
    print("=" * 50)
    print(f"  Count:  {s['count']}")
    print(f"  Mean:   {s['mean']:.2f} ms")
    print(f"  P50:    {s['p50']:.2f} ms")
    print(f"  P95:    {s['p95']:.2f} ms")
    print(f"  P99:    {s['p99']:.2f} ms")
    print(f"  Jitter: {s['jitter']:.2f} ms")
    print("=" * 50)

    if args.targets and s["count"] > 0:
        print("\nTarget comparison (ARCHITECTURE.md):")
        p95_ok = s["p95"] < LATENCY_TARGETS["arbitrage_p95"]
        p99_ok = s["p99"] < LATENCY_TARGETS["arbitrage_p99"]
        jitter_ok = s["jitter"] < LATENCY_TARGETS["jitter_max"]
        print(f"  P95 < {LATENCY_TARGETS['arbitrage_p95']} ms: {'PASS' if p95_ok else 'FAIL'} ({s['p95']:.2f} ms)")
        print(f"  P99 < {LATENCY_TARGETS['arbitrage_p99']} ms: {'PASS' if p99_ok else 'FAIL'} ({s['p99']:.2f} ms)")
        print(f"  Jitter < {LATENCY_TARGETS['jitter_max']} ms: {'PASS' if jitter_ok else 'FAIL'} ({s['jitter']:.2f} ms)")

    if s["count"] == 0:
        print("\nNo E2E trace events found. Look for e2e_trace_completed or arbitrage_e2e_latency_complete in logs.")
        sys.exit(1)


if __name__ == "__main__":
    main()
