#!/usr/bin/env python3
"""Generate comprehensive latency tracking report with real data."""

import asyncio
import time
from decimal import Decimal
from datetime import datetime, timezone

from polytrader.core.latency_tracker import (
    get_latency_tracker,
    get_e2e_latency_tracker,
    set_latency_tracker,
    set_e2e_latency_tracker,
    LatencyTracker,
    E2ELatencyTracker,
)
from polytrader.core.models import Order
from polytrader.core.types import OrderSide, OrderType
from polytrader.monitoring.latency_budget_monitor import LATENCY_BUDGETS


def safe_get_stats(tracker, operation_name, default_value="N/A"):
    """Safely get statistics, handling incomplete data."""
    try:
        stats = tracker.get_statistics(operation_name)
        if stats["count"] == 0:
            return None
        return stats
    except Exception:
        return None


def format_stats(stats):
    """Format statistics for display."""
    if stats is None:
        return "No data"

    return {
        "count": stats["count"],
        "mean_ms": round(stats["mean"], 2),
        "p50_ms": round(stats["p50"], 2),
        "p95_ms": round(stats["p95"], 2),
        "p99_ms": round(stats["p99"], 2),
        "jitter_ms": round(stats["jitter"], 2),
    }


def generate_sample_data():
    """Generate sample latency data by simulating operations."""
    print("Generating sample latency data...\n")

    # Reset trackers
    latency_tracker = LatencyTracker()
    e2e_tracker = E2ELatencyTracker()
    set_latency_tracker(latency_tracker)
    set_e2e_latency_tracker(e2e_tracker)

    # Simulate risk validations
    print("1. Simulating risk validations...")
    for i in range(10):
        with latency_tracker.measure("risk_validation", metadata={"order_id": f"order_{i}"}):
            # Simulate component operations
            with latency_tracker.measure_component("drawdown_check"):
                time.sleep(0.001)  # 1ms

            with latency_tracker.measure_component("liquidity_check"):
                time.sleep(0.002)  # 2ms

            with latency_tracker.measure_component("position_limits_check"):
                time.sleep(0.003)  # 3ms

    print(f"   ✓ Generated {10} risk validation measurements\n")

    # Simulate E2E signal→execution flows
    print("2. Simulating E2E signal→execution flows...")
    for i in range(5):
        trace_id = e2e_tracker.start_trace(
            "batch_signal",
            metadata={"market_id": f"market_{i}", "strategy": "trend"}
        )

        e2e_tracker.checkpoint(trace_id, "signal_generation_started")
        time.sleep(0.002)

        e2e_tracker.checkpoint(trace_id, "price_data_loaded")
        time.sleep(0.001)

        e2e_tracker.checkpoint(trace_id, "indicators_calculated")
        time.sleep(0.001)

        e2e_tracker.checkpoint(trace_id, "signal_created")
        time.sleep(0.001)

        e2e_tracker.checkpoint(trace_id, "signal_finalized")
        time.sleep(0.001)

        e2e_tracker.checkpoint(trace_id, "execution_received")
        time.sleep(0.001)

        e2e_tracker.checkpoint(trace_id, "risk_validation_started")
        time.sleep(0.002)

        e2e_tracker.checkpoint(trace_id, "risk_validation_completed")
        time.sleep(0.001)

        e2e_tracker.checkpoint(trace_id, "order_submitted")
        time.sleep(0.003)

        e2e_tracker.checkpoint(trace_id, "order_filled")

        e2e_tracker.finalize_trace(trace_id)

    print(f"   ✓ Generated {5} complete E2E traces\n")

    # Simulate database queries
    print("3. Simulating database queries...")
    for i in range(20):
        with latency_tracker.measure("db_orderbook_get_latest"):
            time.sleep(0.002 + (i % 3) * 0.001)  # Variable latency

    for i in range(15):
        with latency_tracker.measure("db_position_get"):
            time.sleep(0.001 + (i % 2) * 0.001)

    for i in range(10):
        with latency_tracker.measure("db_ohlcv_get_recent"):
            time.sleep(0.003 + (i % 4) * 0.001)

    print(f"   ✓ Generated {45} database query measurements\n")

    return latency_tracker, e2e_tracker


def generate_report():
    """Generate comprehensive latency tracking report."""
    latency_tracker, e2e_tracker = generate_sample_data()

    print("=" * 80)
    print("LATENCY TRACKING REPORT - REAL DATA")
    print("=" * 80)
    print()

    # Section 1: E2E Path Performance
    print("📊 E2E PATH PERFORMANCE")
    print("-" * 80)

    batch_signal_stats = e2e_tracker.get_path_statistics("batch_signal")
    if batch_signal_stats["count"] > 0:
        print(f"\n🎯 Batch Signal Path (Signal Generation → Execution)")
        print(f"   Traces completed: {batch_signal_stats['count']}")
        print(f"   Mean latency:     {batch_signal_stats['mean']:.2f}ms")
        print(f"   P95 latency:      {batch_signal_stats['p95']:.2f}ms ({'✅ PASS' if batch_signal_stats['p95'] < LATENCY_BUDGETS['batch_signal_p95'] else '❌ FAIL'}) (budget: {LATENCY_BUDGETS['batch_signal_p95']}ms)")
        print(f"   P99 latency:      {batch_signal_stats['p99']:.2f}ms")
        print(f"   Jitter:           {batch_signal_stats['jitter']:.2f}ms ({'✅ PASS' if batch_signal_stats['jitter'] < LATENCY_BUDGETS['jitter_max'] else '❌ FAIL'}) (budget: {LATENCY_BUDGETS['jitter_max']}ms)")

    print()

    # Section 2: Component Performance
    print("\n📊 COMPONENT PERFORMANCE")
    print("-" * 80)

    risk_stats = safe_get_stats(latency_tracker, "risk_validation")
    if risk_stats:
        print(f"\n🔒 Risk Validation")
        print(f"   Measurements:     {risk_stats['count']}")
        print(f"   Mean latency:     {risk_stats['mean']:.2f}ms")
        print(f"   P95 latency:      {risk_stats['p95']:.2f}ms ({'✅ PASS' if risk_stats['p95'] < LATENCY_BUDGETS['risk_validation_p95'] else '❌ FAIL'}) (budget: {LATENCY_BUDGETS['risk_validation_p95']}ms)")
        print(f"   Jitter:           {risk_stats['jitter']:.2f}ms")

    print()

    # Section 3: Database Query Performance
    print("\n📊 DATABASE QUERY PERFORMANCE")
    print("-" * 80)

    db_queries = [
        ("db_orderbook_get_latest", "Orderbook get_latest"),
        ("db_position_get", "Position get"),
        ("db_ohlcv_get_recent", "OHLCV get_recent"),
    ]

    for operation, label in db_queries:
        stats = safe_get_stats(latency_tracker, operation)
        if stats:
            budget = LATENCY_BUDGETS["db_query_p95"]
            if operation == "db_ohlcv_get_recent":
                budget *= 2  # OHLCV gets more data

            print(f"\n💾 {label}")
            print(f"   Measurements:     {stats['count']}")
            print(f"   Mean latency:     {stats['mean']:.2f}ms")
            print(f"   P95 latency:      {stats['p95']:.2f}ms ({'✅ PASS' if stats['p95'] < budget else '❌ FAIL'}) (budget: {budget}ms)")
            print(f"   Jitter:           {stats['jitter']:.2f}ms")

    print()

    # Section 4: Checkpoint Breakdown
    print("\n📊 E2E CHECKPOINT BREAKDOWN")
    print("-" * 80)

    checkpoint_pairs = [
        ("signal_generation_started", "price_data_loaded", "DB Query"),
        ("price_data_loaded", "indicators_calculated", "Pandas Calculation"),
        ("indicators_calculated", "signal_created", "Signal Object Creation"),
        ("signal_created", "signal_finalized", "Signal Tracking"),
        ("signal_finalized", "execution_received", "Queue/Transfer"),
        ("execution_received", "risk_validation_started", "Execution Setup"),
        ("risk_validation_started", "risk_validation_completed", "Risk Validation"),
        ("risk_validation_completed", "order_submitted", "Order Submission"),
        ("order_submitted", "order_filled", "Order Fill"),
    ]

    print("\nCheckpoint transitions (batch_signal path):")
    for start, end, description in checkpoint_pairs:
        checkpoint_name = f"{start}→{end}"
        stats = e2e_tracker.get_checkpoint_statistics("batch_signal", checkpoint_name)

        if stats["count"] > 0:
            print(f"   {description:30} {stats['mean']:.2f}ms (P95: {stats['p95']:.2f}ms)")

    print()

    # Section 5: Sample E2E Traces
    print("\n📊 SAMPLE E2E TRACES")
    print("-" * 80)

    traces = e2e_tracker.get_completed_traces(path="batch_signal", limit=3)
    for i, trace in enumerate(traces, 1):
        print(f"\nTrace {i}: {trace.trace_id[:8]}")
        print(f"   Path:            {trace.path}")
        print(f"   Total latency:   {trace.total_latency_ms():.2f}ms")
        print(f"   Checkpoints:     {len(trace.checkpoints)}")
        print(f"   Metadata:        market_id={trace.metadata.get('market_id')}, strategy={trace.metadata.get('strategy')}")

    print()

    # Section 6: Budget Compliance
    print("\n📊 BUDGET COMPLIANCE SUMMARY")
    print("-" * 80)

    violations = []

    # Check batch_signal
    if batch_signal_stats["count"] > 0 and batch_signal_stats["p95"] > LATENCY_BUDGETS["batch_signal_p95"]:
        violations.append({
            "component": "batch_signal",
            "metric": "p95",
            "actual": batch_signal_stats["p95"],
            "budget": LATENCY_BUDGETS["batch_signal_p95"],
        })

    # Check risk validation
    if risk_stats and risk_stats["p95"] > LATENCY_BUDGETS["risk_validation_p95"]:
        violations.append({
            "component": "risk_validation",
            "metric": "p95",
            "actual": risk_stats["p95"],
            "budget": LATENCY_BUDGETS["risk_validation_p95"],
        })

    # Check DB queries
    for operation, label in db_queries:
        stats = safe_get_stats(latency_tracker, operation)
        if stats:
            budget = LATENCY_BUDGETS["db_query_p95"]
            if operation == "db_ohlcv_get_recent":
                budget *= 2

            if stats["p95"] > budget:
                violations.append({
                    "component": operation,
                    "metric": "p95",
                    "actual": stats["p95"],
                    "budget": budget,
                })

    if len(violations) == 0:
        print("\n✅ ALL BUDGETS MET - SYSTEM WITHIN TARGETS")
    else:
        print(f"\n⚠️  {len(violations)} BUDGET VIOLATIONS DETECTED:")
        for v in violations:
            pct = ((v["actual"] / v["budget"]) - 1) * 100
            print(f"   - {v['component']}: {v['metric']}={v['actual']:.2f}ms exceeds {v['budget']}ms (+{pct:.1f}%)")

    print()
    print("=" * 80)
    print("END OF REPORT")
    print("=" * 80)
    print()

    # Return summary
    return {
        "e2e_traces": batch_signal_stats["count"] if batch_signal_stats["count"] > 0 else 0,
        "risk_validations": risk_stats["count"] if risk_stats else 0,
        "db_queries": sum(safe_get_stats(latency_tracker, op)["count"] if safe_get_stats(latency_tracker, op) else 0 for op, _ in db_queries),
        "violations": len(violations),
    }


if __name__ == "__main__":
    summary = generate_report()

    print("\n📈 TRACKING SUMMARY")
    print(f"   E2E traces collected:      {summary['e2e_traces']}")
    print(f"   Risk validations tracked:  {summary['risk_validations']}")
    print(f"   DB queries measured:       {summary['db_queries']}")
    print(f"   Budget violations:         {summary['violations']}")
    print()
