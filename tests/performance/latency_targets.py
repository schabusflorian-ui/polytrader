"""
Shared latency targets for E2E and performance tests.

Derived from ARCHITECTURE.md performance requirements. Used by test_e2e_latency.py,
full-stack E2E arbitrage latency test, and log analysis script so CI and reports
use the same numbers.
"""

# Latency targets (milliseconds)
# - Arbitrage opportunities close within 1-5 seconds; must execute before price adjusts.
# - Reserve ~200-250ms for external CLOB API; internal budget ~250-300ms for 500ms total.
# See: ARCHITECTURE.md#performance-requirements
LATENCY_TARGETS = {
    "arbitrage_p95": 500,  # Arbitrage path P95 (excluding network)
    "arbitrage_p99": 1000,  # Upper bound before opportunity likely expired
    "batch_signal_p95": 2000,  # Batch signal path P95 (non-latency-critical)
    "db_query_p95": 50,  # Database query P95 (part of E2E budget)
    "jitter_max": 100,  # Maximum acceptable jitter - consistency > raw speed
}

# Relaxed targets for integration/CI (e.g. shared DB, cold cache, coverage runs).
# Use these when asserting in full-stack tests; coverage adds ~20-40% overhead.
LATENCY_TARGETS_RELAXED = {
    "arbitrage_p95": 2500,  # Allow 2.5s in test env (coverage, shared DB)
    "arbitrage_p99": 4000,
    "jitter_max": 200,
}
