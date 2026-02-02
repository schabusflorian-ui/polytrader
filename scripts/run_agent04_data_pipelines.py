#!/usr/bin/env python3
"""
Run Agent 04 (Information Edge) data pipelines in sequence.

Populates the tables required for Agent 4 strategies:
- market_flow_metrics (from OHLCV)
- whale_position_snapshots (from WhalePositionMonitor)
- trader_performance_history (from trader_profiles)

Prerequisites:
- Tables exist: run `python scripts/core/start/init_trader_tables.py` once if needed.
- DATABASE_URL set if using PostgreSQL; otherwise SQLite at project root.
- For whale snapshots: Polymarket API / data client for positions.

Usage:
    From project root:
    python scripts/run_agent04_data_pipelines.py
    python scripts/run_agent04_data_pipelines.py --skip-whale --skip-performance  # flow only
    python scripts/run_agent04_data_pipelines.py --dry-run
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_ANALYSIS = PROJECT_ROOT / "scripts" / "analysis"
PYTHONPATH = os.pathsep.join([str(PROJECT_ROOT), str(PROJECT_ROOT / "src")])
ENV = {**os.environ, "PYTHONPATH": PYTHONPATH}


def run(cmd: list[str], name: str, timeout: int = 1800) -> bool:
    """Run a command; return True on success."""
    print(f"\n--- {name} ---")
    result = subprocess.run(cmd, cwd=str(PROJECT_ROOT), env=ENV, timeout=timeout, text=True)
    if result.returncode != 0:
        print(f"FAILED: {name}", file=sys.stderr)
        if result.stderr:
            print(result.stderr[:2000], file=sys.stderr)
        return False
    if result.stdout:
        print(result.stdout[:1500])
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Agent 04 data pipelines")
    parser.add_argument("--skip-flow", action="store_true", help="Skip flow metrics")
    parser.add_argument("--skip-whale", action="store_true", help="Skip whale snapshots")
    parser.add_argument("--skip-performance", action="store_true", help="Skip trader performance")
    parser.add_argument("--dry-run", action="store_true", help="Pass --dry-run where supported")
    args = parser.parse_args()

    ok = True
    dry = ["--dry-run"] if args.dry_run else []

    if not args.skip_flow:
        script = SCRIPTS_ANALYSIS / "calculate_flow_metrics_from_ohlcv.py"
        if script.exists():
            ok = run(
                [sys.executable, str(script), "--top-n", "100", "--interval", "5", "--lookback", "1"] + dry,
                "Flow metrics (OHLCV)",
            ) and ok
        else:
            print(f"Skip flow: script not found {script}")

    if not args.skip_whale:
        script = SCRIPTS_ANALYSIS / "run_whale_position_snapshots.py"
        if script.exists():
            ok = run([sys.executable, str(script)] + dry, "Whale position snapshots", timeout=3600) and ok
        else:
            print(f"Skip whale: script not found {script}")

    if not args.skip_performance:
        script = SCRIPTS_ANALYSIS / "calculate_trader_performance.py"
        if script.exists():
            ok = run([sys.executable, str(script)] + dry, "Trader performance") and ok
        else:
            print(f"Skip performance: script not found {script}")

    print("\n--- Done ---")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
