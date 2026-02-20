#!/usr/bin/env python3
"""
Latency Measurement Harness.

Standalone script for measuring end-to-end latency across trading paths.

Modes:
    database:   Benchmark database query latencies
    e2e:        Full end-to-end arbitrage path measurement
    report:     Generate baseline latency report

Usage:
    python scripts/measure_latency.py --mode=database --iterations=500
    python scripts/measure_latency.py --mode=e2e --duration=3600
    python scripts/measure_latency.py --mode=report
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.latency_tracker import (
    E2ELatencyTracker,
    LatencyTracker,
    get_e2e_latency_tracker,
    get_latency_tracker,
    set_e2e_latency_tracker,
    set_latency_tracker,
)
from polytrader.core.logging import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)


def measure_database_latency(iterations: int = 100) -> dict:
    """Benchmark database query latencies.

    Args:
        iterations: Number of iterations per query type.

    Returns:
        Dict with latency statistics per query type.
    """
    from polytrader.data.storage import get_database
    from polytrader.data.storage.repositories import (
        MarketRepository,
        OutcomeRepository,
        OrderbookSnapshotRepository,
    )

    print("\n" + "=" * 60)
    print("DATABASE LATENCY BENCHMARK")
    print("=" * 60)

    database = get_database()
    results = {}

    # Warm up connection pool
    print("\nWarming up connection pool...")
    for _ in range(5):
        with database.session() as session:
            pass

    # Market lookup
    print(f"\nBenchmarking MarketRepository.get() ({iterations} iterations)...")
    latencies = []
    with database.session() as session:
        repo = MarketRepository(session)
        # Get a sample market_id
        markets = repo.list(limit=1)
        if markets:
            sample_id = markets[0].id
            for _ in range(iterations):
                start = time.perf_counter()
                repo.get(sample_id)
                elapsed_ms = (time.perf_counter() - start) * 1000
                latencies.append(elapsed_ms)

    if latencies:
        latencies.sort()
        results["market_get"] = {
            "mean": sum(latencies) / len(latencies),
            "p50": latencies[len(latencies) // 2],
            "p95": latencies[int(len(latencies) * 0.95)],
            "p99": latencies[int(len(latencies) * 0.99)],
            "min": latencies[0],
            "max": latencies[-1],
        }
        print(f"  P50: {results['market_get']['p50']:.2f}ms")
        print(f"  P95: {results['market_get']['p95']:.2f}ms")
        print(f"  P99: {results['market_get']['p99']:.2f}ms")
    else:
        print("  No markets found to benchmark")

    # Outcome lookup
    print(f"\nBenchmarking OutcomeRepository.get_by_market() ({iterations} iterations)...")
    latencies = []
    with database.session() as session:
        repo = OutcomeRepository(session)
        market_repo = MarketRepository(session)
        markets = market_repo.list(limit=1)
        if markets:
            sample_market_id = markets[0].id
            for _ in range(iterations):
                start = time.perf_counter()
                repo.get_by_market(sample_market_id)
                elapsed_ms = (time.perf_counter() - start) * 1000
                latencies.append(elapsed_ms)

    if latencies:
        latencies.sort()
        results["outcome_get_by_market"] = {
            "mean": sum(latencies) / len(latencies),
            "p50": latencies[len(latencies) // 2],
            "p95": latencies[int(len(latencies) * 0.95)],
            "p99": latencies[int(len(latencies) * 0.99)],
            "min": latencies[0],
            "max": latencies[-1],
        }
        print(f"  P50: {results['outcome_get_by_market']['p50']:.2f}ms")
        print(f"  P95: {results['outcome_get_by_market']['p95']:.2f}ms")
        print(f"  P99: {results['outcome_get_by_market']['p99']:.2f}ms")
    else:
        print("  No markets found to benchmark")

    # Orderbook snapshot lookup
    print(f"\nBenchmarking OrderbookSnapshotRepository.get_latest() ({iterations} iterations)...")
    latencies = []
    with database.session() as session:
        repo = OrderbookSnapshotRepository(session)
        market_repo = MarketRepository(session)
        markets = market_repo.list(limit=1)
        if markets:
            sample_market_id = markets[0].id
            for _ in range(iterations):
                start = time.perf_counter()
                repo.get_latest(market_id=sample_market_id, outcome_id=None)
                elapsed_ms = (time.perf_counter() - start) * 1000
                latencies.append(elapsed_ms)

    if latencies:
        latencies.sort()
        results["orderbook_get_latest"] = {
            "mean": sum(latencies) / len(latencies),
            "p50": latencies[len(latencies) // 2],
            "p95": latencies[int(len(latencies) * 0.95)],
            "p99": latencies[int(len(latencies) * 0.99)],
            "min": latencies[0],
            "max": latencies[-1],
        }
        print(f"  P50: {results['orderbook_get_latest']['p50']:.2f}ms")
        print(f"  P95: {results['orderbook_get_latest']['p95']:.2f}ms")
        print(f"  P99: {results['orderbook_get_latest']['p99']:.2f}ms")
    else:
        print("  No markets found to benchmark")

    print("\n" + "=" * 60)
    return results


async def measure_e2e_latency(duration_seconds: int = 60) -> dict:
    """Measure end-to-end latency with synthetic traffic.

    Args:
        duration_seconds: How long to run the measurement.

    Returns:
        Dict with E2E latency statistics.
    """
    from polytrader.signals.polymarket.realtime_arbitrage_detector import (
        ArbitrageOpportunity,
        RealtimeArbitrageDetector,
    )

    print("\n" + "=" * 60)
    print("E2E LATENCY MEASUREMENT (Synthetic Traffic)")
    print("=" * 60)
    print(f"\nRunning for {duration_seconds} seconds...")

    e2e_tracker = E2ELatencyTracker()
    set_e2e_latency_tracker(e2e_tracker)

    detector = RealtimeArbitrageDetector(
        database=None,  # Isolated, no DB
        min_deviation=Decimal("0.003"),
    )

    # Pre-populate market state
    detector._market_states["synthetic_market"] = type(
        "MarketPriceState",
        (),
        {
            "market_id": "synthetic_market",
            "outcome_prices": {"outcome1": Decimal("0.45")},
            "outcome_count": 2,
        },
    )()

    start_time = time.time()
    iterations = 0

    while (time.time() - start_time) < duration_seconds:
        entry_ts = time.perf_counter_ns()

        # Simulate price update
        data = {
            "market": "synthetic_market",
            "outcome_id": "outcome2",
            "price": "0.45",  # Total = 0.90
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        await detector.on_price_update(data, entry_timestamp_ns=entry_ts)

        # Reset state
        detector._market_states["synthetic_market"].outcome_prices = {
            "outcome1": Decimal("0.45")
        }
        detector._last_signal_time.clear()

        iterations += 1

        # Rate limit to avoid overwhelming
        await asyncio.sleep(0.01)  # 100 ops/sec max

    # Get statistics
    stats = e2e_tracker.get_path_statistics("arbitrage")

    print(f"\nCompleted {iterations} iterations")
    print(f"\nArbitrage Path Statistics:")
    print(f"  Count:  {stats['count']}")
    print(f"  Mean:   {stats['mean']:.2f}ms")
    print(f"  P95:    {stats['p95']:.2f}ms")
    print(f"  P99:    {stats['p99']:.2f}ms")
    print(f"  Jitter: {stats['jitter']:.2f}ms")

    print("\n" + "=" * 60)
    return stats


def generate_report() -> None:
    """Generate comprehensive latency baseline report."""
    print("\n" + "=" * 80)
    print("POLYTRADER LATENCY BASELINE REPORT")
    print(f"Generated: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 80)

    # Database latency
    print("\n[1/3] Measuring database latency...")
    db_results = measure_database_latency(iterations=100)

    # E2E latency (short run)
    print("\n[2/3] Measuring E2E latency (30s synthetic run)...")
    e2e_results = asyncio.run(measure_e2e_latency(duration_seconds=30))

    # Summary
    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)

    print("\nDatabase Queries (P95):")
    for query_name, stats in db_results.items():
        status = "PASS" if stats["p95"] < 50 else "WARN"
        print(f"  {query_name}: {stats['p95']:.2f}ms [{status}]")

    print("\nArbitrage Path:")
    status = "PASS" if e2e_results["p95"] < 500 else "WARN"
    print(f"  P95: {e2e_results['p95']:.2f}ms [{status}]")
    status = "PASS" if e2e_results["jitter"] < 100 else "WARN"
    print(f"  Jitter: {e2e_results['jitter']:.2f}ms [{status}]")

    print("\nSLO Compliance:")
    print("  [Target] DB Query P95 < 50ms")
    print("  [Target] Arbitrage P95 < 500ms (excluding network)")
    print("  [Target] Jitter < 100ms")

    print("\n" + "=" * 80)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Latency measurement harness for Polytrader"
    )
    parser.add_argument(
        "--mode",
        choices=["database", "e2e", "report"],
        default="report",
        help="Measurement mode",
    )
    parser.add_argument(
        "--iterations",
        type=int,
        default=100,
        help="Number of iterations (for database mode)",
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=60,
        help="Duration in seconds (for e2e mode)",
    )

    args = parser.parse_args()

    if args.mode == "database":
        measure_database_latency(iterations=args.iterations)
    elif args.mode == "e2e":
        asyncio.run(measure_e2e_latency(duration_seconds=args.duration))
    elif args.mode == "report":
        generate_report()


if __name__ == "__main__":
    main()
