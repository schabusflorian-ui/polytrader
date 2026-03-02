#!/usr/bin/env python3
"""
End-to-end latency test against live Polytrader API.

Measures real network round-trip latency to key endpoints and fetches
internal latency metrics from /health/latency. Generates a consolidated
report comparing all metrics against defined budgets.

Usage:
    python scripts/e2e_latency_test.py --url https://polytrader-production-f895.up.railway.app
    python scripts/e2e_latency_test.py --url http://localhost:8000 --iterations 50
    POLYTRADER_API_URL=https://... python scripts/e2e_latency_test.py

Exit code 0 if all budgets met, 1 if violations detected.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timezone

import httpx

# ---------------------------------------------------------------------------
# Budget constants
# Source of truth: tests/performance/latency_targets.py,
#                  src/polytrader/monitoring/latency_budget_monitor.py
# ---------------------------------------------------------------------------

INTERNAL_BUDGETS = {
    "arbitrage_p95": 500,
    "arbitrage_p99": 1000,
    "batch_signal_p95": 2000,
    "db_query_p95": 50,
    "risk_validation_p95": 50,
    "signal_generation_p95": 100,
    "jitter_max": 100,
}

# Network RTT budgets (account for Railway proxy + geographic distance)
NETWORK_RTT_BUDGETS = {
    "health_live_p95": 500,
    "health_latency_p95": 800,
    "health_root_p95": 1500,
    "metrics_p95": 800,
}

ENDPOINTS = [
    ("/health/live", "health_live"),
    ("/health/latency", "health_latency"),
    ("/health/", "health_root"),
    ("/api/metrics", "metrics"),
]


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def calculate_percentiles(latencies: list[float]) -> dict:
    """Calculate latency statistics from a list of measurements in ms."""
    if not latencies:
        return {
            "count": 0, "mean": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0,
            "jitter": 0.0, "min": 0.0, "max": 0.0,
        }
    s = sorted(latencies)
    n = len(s)
    mean = sum(s) / n
    variance = sum((x - mean) ** 2 for x in s) / n if n > 1 else 0.0
    return {
        "count": n,
        "mean": round(mean, 2),
        "p50": round(s[int(n * 0.50)], 2) if n > 0 else 0.0,
        "p95": round(s[min(int(n * 0.95), n - 1)], 2),
        "p99": round(s[min(int(n * 0.99), n - 1)], 2),
        "jitter": round(math.sqrt(variance), 2),
        "min": round(s[0], 2),
        "max": round(s[-1], 2),
    }


# ---------------------------------------------------------------------------
# Network RTT measurement
# ---------------------------------------------------------------------------

def measure_endpoint_rtt(
    client: httpx.Client,
    url: str,
    iterations: int = 20,
    warmup: int = 3,
) -> tuple[list[float], dict, object]:
    """Measure RTT to an endpoint over multiple iterations.

    Returns:
        (latencies_ms, percentile_stats, last_response)
    """
    last_response = None
    errors = 0

    # Warmup
    for _ in range(warmup):
        try:
            client.get(url)
        except httpx.HTTPError:
            pass

    # Measure
    latencies = []
    for _ in range(iterations):
        start = time.perf_counter()
        try:
            resp = client.get(url)
            elapsed_ms = (time.perf_counter() - start) * 1000
            if resp.status_code < 500:
                latencies.append(elapsed_ms)
                last_response = resp
            else:
                errors += 1
        except httpx.HTTPError:
            errors += 1

    stats = calculate_percentiles(latencies)
    stats["errors"] = errors
    return latencies, stats, last_response


# ---------------------------------------------------------------------------
# Concerns detection
# ---------------------------------------------------------------------------

def detect_concerns(
    rtt_results: dict[str, dict],
    internal_data: dict | None,
) -> list[str]:
    """Analyze results and generate actionable concern strings."""
    concerns = []

    # 1. Network RTT concerns
    for endpoint_path, budget_key in [
        ("/health/live", "health_live_p95"),
        ("/health/latency", "health_latency_p95"),
        ("/health/", "health_root_p95"),
        ("/api/metrics", "metrics_p95"),
    ]:
        stats = rtt_results.get(endpoint_path, {})
        if stats.get("errors", 0) > 0:
            concerns.append(
                f"[ERROR] {endpoint_path}: {stats['errors']} request(s) failed. "
                f"Check service availability."
            )
        budget = NETWORK_RTT_BUDGETS[budget_key]
        if stats.get("p95", 0) > budget:
            concerns.append(
                f"[WARN] {endpoint_path} network RTT P95 = {stats['p95']:.0f}ms "
                f"exceeds {budget}ms budget. Check Railway proxy latency or "
                f"geographic distance to deployment region."
            )
        if stats.get("jitter", 0) > 150:
            concerns.append(
                f"[WARN] {endpoint_path} network jitter = {stats['jitter']:.0f}ms. "
                f"High variance suggests network instability or noisy neighbor."
            )

    if not internal_data:
        concerns.append(
            "[ERROR] Could not fetch internal metrics from /health/latency. "
            "Check if the API service is healthy."
        )
        return concerns

    if not internal_data.get("ok"):
        concerns.append(
            f"[ERROR] /health/latency returned error: "
            f"{internal_data.get('error', 'unknown')}"
        )
        return concerns

    # 2. Check if any traffic is flowing
    no_data_count = 0
    for section in ("e2e_paths", "components", "database_queries", "websocket_ingestion"):
        section_data = internal_data.get(section, {})
        for name, entry in section_data.items():
            stats = entry.get("statistics", {})
            if stats.get("count", 0) == 0:
                no_data_count += 1

    total_metrics = sum(
        len(internal_data.get(s, {}))
        for s in ("e2e_paths", "components", "database_queries", "websocket_ingestion")
    )
    if total_metrics > 0 and no_data_count == total_metrics:
        concerns.append(
            "[WARN] All internal metrics show zero measurements. "
            "No traffic is flowing through the system. Verify that "
            "paper-trading and data-collection services are running."
        )
    elif no_data_count > total_metrics * 0.5:
        concerns.append(
            f"[INFO] {no_data_count}/{total_metrics} internal metrics have no data. "
            f"Service may have recently restarted."
        )

    # 3. Internal budget violations
    compliance = internal_data.get("budget_compliance", {})
    for v in compliance.get("violations", []):
        label = v.get("path") or v.get("operation", "unknown")
        concerns.append(
            f"[VIOLATION] {label} {v.get('metric', 'p95')} = "
            f"{v.get('actual_ms', 0):.1f}ms exceeds "
            f"{v.get('budget_ms', 0)}ms budget "
            f"(+{v.get('violation_pct', 0):.1f}%)"
        )

    # 4. Jitter concerns on E2E paths
    for path_name in ("arbitrage", "batch_signal"):
        path_data = internal_data.get("e2e_paths", {}).get(path_name, {})
        stats = path_data.get("statistics", {})
        if stats.get("count", 0) > 0 and stats.get("jitter", 0) > INTERNAL_BUDGETS["jitter_max"]:
            concerns.append(
                f"[WARN] {path_name} path jitter = {stats['jitter']:.1f}ms "
                f"exceeds {INTERNAL_BUDGETS['jitter_max']}ms budget. "
                f"Check for GC pauses or connection pool contention."
            )

    # 5. DB query concerns
    for query_name, query_data in internal_data.get("database_queries", {}).items():
        stats = query_data.get("statistics", {})
        if stats.get("count", 0) > 0 and stats.get("p95", 0) > INTERNAL_BUDGETS["db_query_p95"]:
            concerns.append(
                f"[WARN] DB query '{query_name}' P95 = {stats['p95']:.1f}ms "
                f"exceeds {INTERNAL_BUDGETS['db_query_p95']}ms budget. "
                f"Check query plans and connection pool utilization."
            )

    return concerns


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------

def format_report(
    base_url: str,
    iterations: int,
    warmup: int,
    rtt_results: dict[str, dict],
    internal_data: dict | None,
    concerns: list[str],
) -> str:
    """Build the formatted report string."""
    lines = []
    w = lines.append

    w("=" * 80)
    w("POLYTRADER E2E LATENCY TEST REPORT")
    w("=" * 80)
    w(f"Timestamp:   {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
    w(f"Target:      {base_url}")
    w(f"Iterations:  {iterations} (warmup: {warmup})")
    w("")

    # --- Network RTT ---
    w("-" * 80)
    w("NETWORK ROUND-TRIP LATENCY")
    w("-" * 80)
    header = f"{'Endpoint':<25} {'P50':>8} {'P95':>8} {'P99':>8} {'Mean':>8} {'Jitter':>8} {'Err':>5} {'Status':>8}"
    w(header)

    rtt_violations = 0
    for endpoint_path, budget_key in [
        ("/health/live", "health_live_p95"),
        ("/health/latency", "health_latency_p95"),
        ("/health/", "health_root_p95"),
        ("/api/metrics", "metrics_p95"),
    ]:
        stats = rtt_results.get(endpoint_path, {})
        budget = NETWORK_RTT_BUDGETS[budget_key]
        passed = stats.get("p95", 0) <= budget and stats.get("errors", 0) == 0
        if not passed:
            rtt_violations += 1
        status = "PASS" if passed else "FAIL"
        w(
            f"{endpoint_path:<25} "
            f"{stats.get('p50', 0):>7.0f}ms"
            f"{stats.get('p95', 0):>7.0f}ms"
            f"{stats.get('p99', 0):>7.0f}ms"
            f"{stats.get('mean', 0):>7.0f}ms"
            f"{stats.get('jitter', 0):>7.0f}ms"
            f"{stats.get('errors', 0):>5}"
            f"  {status:>6}"
        )
    w("")

    # --- Internal metrics ---
    if internal_data and internal_data.get("ok"):
        # E2E Paths
        w("-" * 80)
        w("INTERNAL LATENCY: E2E PATHS (from /health/latency)")
        w("-" * 80)
        for path_name in ("arbitrage", "batch_signal"):
            path_data = internal_data.get("e2e_paths", {}).get(path_name, {})
            stats = path_data.get("statistics", {})
            budget = path_data.get("budget_p95", "?")
            within = path_data.get("within_budget")

            w(f"\n{path_name.replace('_', ' ').title()} Path:")
            if stats.get("count", 0) == 0:
                w("  No data (0 measurements)")
            else:
                status_95 = "PASS" if within else "FAIL"
                w(f"  Measurements: {stats['count']}")
                w(f"  Mean:    {stats['mean']:.2f}ms")
                w(f"  P95:     {stats['p95']:.2f}ms   {status_95}  (budget: {budget}ms)")
                w(f"  P99:     {stats['p99']:.2f}ms")
                jitter_ok = stats.get("jitter", 0) <= INTERNAL_BUDGETS["jitter_max"]
                w(f"  Jitter:  {stats['jitter']:.2f}ms   {'PASS' if jitter_ok else 'FAIL'}  (budget: {INTERNAL_BUDGETS['jitter_max']}ms)")
        w("")

        # Components
        w("-" * 80)
        w("INTERNAL LATENCY: COMPONENTS")
        w("-" * 80)
        for comp_name, comp_data in internal_data.get("components", {}).items():
            stats = comp_data.get("statistics", {})
            budget = comp_data.get("budget_p95", "?")
            within = comp_data.get("within_budget")
            w(f"\n{comp_name.replace('_', ' ').title()}:")
            if stats.get("count", 0) == 0:
                w("  No data")
            else:
                w(f"  Measurements: {stats['count']}")
                w(f"  P95:     {stats['p95']:.2f}ms   {'PASS' if within else 'FAIL'}  (budget: {budget}ms)")
                w(f"  Jitter:  {stats.get('jitter', 0):.2f}ms")
        w("")

        # Database queries
        w("-" * 80)
        w("INTERNAL LATENCY: DATABASE QUERIES")
        w("-" * 80)
        header = f"{'Query':<30} {'Count':>7} {'P95':>10} {'Budget':>8} {'Status':>8}"
        w(header)
        for qname, qdata in internal_data.get("database_queries", {}).items():
            stats = qdata.get("statistics", {})
            budget = qdata.get("budget_p95", INTERNAL_BUDGETS["db_query_p95"])
            if stats.get("count", 0) == 0:
                w(f"{qname:<30} {'—':>7} {'—':>10} {budget:>7}ms {'N/A':>8}")
            else:
                within = qdata.get("within_budget", True)
                w(
                    f"{qname:<30} {stats['count']:>7} "
                    f"{stats['p95']:>9.1f}ms {budget:>7}ms "
                    f"{'PASS' if within else 'FAIL':>8}"
                )
        w("")

        # WebSocket ingestion
        w("-" * 80)
        w("INTERNAL LATENCY: WEBSOCKET INGESTION")
        w("-" * 80)
        for ws_name, ws_data in internal_data.get("websocket_ingestion", {}).items():
            stats = ws_data.get("statistics", {})
            budget = ws_data.get("budget_p95", 50)
            if stats.get("count", 0) > 0:
                within = ws_data.get("within_budget", True)
                w(f"  {ws_name:<25} P95={stats['p95']:.1f}ms  (budget: {budget}ms)  {'PASS' if within else 'FAIL'}")
            else:
                w(f"  {ws_name:<25} No data")
        w("")
    else:
        w("-" * 80)
        w("INTERNAL METRICS: UNAVAILABLE")
        w("-" * 80)
        if internal_data:
            w(f"  Error: {internal_data.get('error', 'unknown')}")
        else:
            w("  Could not fetch /health/latency")
        w("")

    # --- Concerns ---
    w("-" * 80)
    w("CONCERNS AND RECOMMENDATIONS")
    w("-" * 80)
    if concerns:
        for i, concern in enumerate(concerns, 1):
            w(f"  {i}. {concern}")
    else:
        w("  No concerns detected. All metrics within budget.")
    w("")

    # --- Summary ---
    total_violations = len([c for c in concerns if c.startswith("[VIOLATION]") or c.startswith("[ERROR]")])
    w("=" * 80)
    if total_violations == 0:
        w("RESULT: ALL CHECKS PASSED")
    else:
        w(f"RESULT: {total_violations} issue(s) detected. Exit code: 1")
    w("=" * 80)

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="End-to-end latency test against live Polytrader API"
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("POLYTRADER_API_URL", "http://localhost:8000"),
        help="API base URL (default: POLYTRADER_API_URL env var or http://localhost:8000)",
    )
    parser.add_argument(
        "--iterations", "-n",
        type=int,
        default=20,
        help="Number of measurement iterations per endpoint (default: 20)",
    )
    parser.add_argument(
        "--warmup",
        type=int,
        default=3,
        help="Number of warmup requests (default: 3)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=15.0,
        help="Request timeout in seconds (default: 15.0)",
    )
    parser.add_argument(
        "--json-output",
        action="store_true",
        help="Output raw JSON instead of formatted report",
    )

    args = parser.parse_args()
    base_url = args.url.rstrip("/")

    # 1. Connectivity check
    print(f"Testing connectivity to {base_url} ...")
    try:
        with httpx.Client(timeout=args.timeout) as client:
            resp = client.get(f"{base_url}/health/live")
            print(f"  -> {resp.status_code} ({resp.elapsed.total_seconds()*1000:.0f}ms)")
    except httpx.HTTPError as e:
        print(f"\nERROR: Cannot reach {base_url}/health/live: {e}", file=sys.stderr)
        print("Check that the API service is running and the URL is correct.", file=sys.stderr)
        sys.exit(1)

    # 2. Measure RTT to each endpoint
    rtt_results: dict[str, dict] = {}
    internal_response = None

    with httpx.Client(timeout=args.timeout) as client:
        for endpoint_path, budget_key in ENDPOINTS:
            url = f"{base_url}{endpoint_path}"
            print(f"Measuring {endpoint_path} ({args.iterations} iterations, {args.warmup} warmup) ...")
            latencies, stats, last_resp = measure_endpoint_rtt(
                client, url, iterations=args.iterations, warmup=args.warmup,
            )
            rtt_results[endpoint_path] = stats
            print(f"  -> P50={stats['p50']:.0f}ms  P95={stats['p95']:.0f}ms  P99={stats['p99']:.0f}ms  errors={stats['errors']}")

            if endpoint_path == "/health/latency" and last_resp is not None:
                try:
                    internal_response = last_resp.json()
                except Exception:
                    internal_response = None

    # 3. Detect concerns
    concerns = detect_concerns(rtt_results, internal_response)

    # 4. Generate report
    if args.json_output:
        output = json.dumps({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "target": base_url,
            "iterations": args.iterations,
            "network_rtt": rtt_results,
            "internal_metrics": internal_response,
            "concerns": concerns,
        }, indent=2)
    else:
        output = format_report(
            base_url, args.iterations, args.warmup,
            rtt_results, internal_response, concerns,
        )

    print()
    print(output)

    # 5. Exit code
    has_issues = any(c.startswith("[VIOLATION]") or c.startswith("[ERROR]") for c in concerns)
    sys.exit(1 if has_issues else 0)


if __name__ == "__main__":
    main()
