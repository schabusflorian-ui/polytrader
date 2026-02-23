#!/usr/bin/env bash
# Full test suite run (critical and thorough) — see docs/audit and .cursor/plans full_test_suite_run_plan.
#
# Prerequisites:
#   - Activate project venv; pip install -e ".[dev]"
#   - Optional: DATABASE_URL for integration (e.g. postgresql://user:pass@localhost:5432/test_db)
#   - Optional: SKIP_NETWORK_TESTS=true, SKIP_KELLY_TESTS=true
#
# Usage:
#   ./scripts/run_full_tests.sh              # Phases 1–3, then critical-path
#   ./scripts/run_full_tests.sh --phase1     # Phase 1 only (unit)
#   ./scripts/run_full_tests.sh --phase2     # Phase 2 only (integration)
#   ./scripts/run_full_tests.sh --phase3     # Phase 3 only (validation/agents/strategies)
#   ./scripts/run_full_tests.sh --phase4     # Phase 4 optional (performance/stress/backtest)
#   ./scripts/run_full_tests.sh --critical   # Critical-path subset only
#   ./scripts/run_full_tests.sh --full       # Single full run (not kelly, not slow)
#   ./scripts/run_full_tests.sh --exclude-known  # Unit phase excludes known flaky (M-033 data_quality_fixes)
#   ./scripts/run_full_tests.sh --junit report.xml  # Emit JUnit XML (phase 1)
#
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

PYTEST="python3 -m pytest"
VERBOSE="-v --tb=short"
JUNIT_XML=""
RUN_PHASE1=false
RUN_PHASE2=false
RUN_PHASE3=false
RUN_PHASE4=false
RUN_CRITICAL=false
RUN_FULL=false
EXCLUDE_KNOWN=false

while [[ $# -gt 0 ]]; do
  case $1 in
    --phase1) RUN_PHASE1=true ;;
    --phase2) RUN_PHASE2=true ;;
    --phase3) RUN_PHASE3=true ;;
    --phase4) RUN_PHASE4=true ;;
    --critical) RUN_CRITICAL=true ;;
    --full) RUN_FULL=true ;;
    --exclude-known) EXCLUDE_KNOWN=true ;;
    --junit) JUNIT_XML="$2"; shift ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
  shift
done

# Default: run phases 1–3 and critical-path
if ! $RUN_PHASE1 && ! $RUN_PHASE2 && ! $RUN_PHASE3 && ! $RUN_PHASE4 && ! $RUN_CRITICAL && ! $RUN_FULL; then
  RUN_PHASE1=true
  RUN_PHASE2=true
  RUN_PHASE3=true
  RUN_CRITICAL=true
fi

run_cmd() {
  echo "--- $*"
  "$@"
}

# Phase 1 — Unit tests
if $RUN_PHASE1; then
  echo "========== Phase 1: Unit tests =========="
  args=(tests/unit/ $VERBOSE -m "not kelly" --no-cov)
  [[ -n "$JUNIT_XML" ]] && args+=(--junitxml="$JUNIT_XML")
  $EXCLUDE_KNOWN && args+=(--ignore=tests/unit/data/test_data_quality_fixes.py)
  run_cmd $PYTEST "${args[@]}" || true
fi

# Phase 2 — Integration tests
if $RUN_PHASE2; then
  echo "========== Phase 2: Integration tests =========="
  run_cmd $PYTEST tests/integration/ $VERBOSE -m "not kelly" || true
  echo "--- Critical subset (trade execution, lifecycle, risk enforcement)"
  run_cmd $PYTEST tests/integration/test_trade_execution_integration.py tests/integration/test_trade_lifecycle.py tests/integration/test_risk_enforcement.py $VERBOSE || true
fi

# Phase 3 — Validation, agents, strategies
if $RUN_PHASE3; then
  echo "========== Phase 3: Validation, agents, strategies =========="
  run_cmd $PYTEST tests/validation/ tests/agents/ tests/strategies/ $VERBOSE || true
fi

# Phase 4 — Performance, stress, backtest (optional)
if $RUN_PHASE4; then
  echo "========== Phase 4: Performance, stress, backtest (optional) =========="
  run_cmd $PYTEST tests/performance/ $VERBOSE || true
  run_cmd $PYTEST tests/stress/ $VERBOSE || true
  run_cmd $PYTEST tests/backtest/ $VERBOSE || true
fi

# Critical-path subset (audit validation)
if $RUN_CRITICAL; then
  echo "========== Critical-path subset (audit) =========="
  run_cmd $PYTEST tests/unit/execution/ tests/unit/risk/ $VERBOSE || true
  run_cmd $PYTEST tests/integration/test_trade_execution_integration.py tests/integration/test_trade_lifecycle.py tests/integration/test_risk_enforcement.py $VERBOSE || true
  run_cmd $PYTEST tests/unit/ -k "signal_engine or signal" $VERBOSE || true
  run_cmd $PYTEST tests/unit/data/ tests/unit/test_pipeline_monitor.py tests/integration/test_data_ingestion.py $VERBOSE || true
  run_cmd $PYTEST tests/unit/ -k "api or intelligence" $VERBOSE || true
  run_cmd $PYTEST tests/unit/ tests/integration/safety/ $VERBOSE || true
fi

# Single full run (not kelly, not slow)
if $RUN_FULL; then
  echo "========== Full run (not kelly and not slow) =========="
  run_cmd $PYTEST tests/ $VERBOSE -m "not kelly and not slow" --ignore=tests/chaos --ignore=tests/benchmarks || true
fi

echo "========== Done =========="
