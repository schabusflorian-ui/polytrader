#!/usr/bin/env python3
"""
Insider Detection Service Entry Point for Railway.

This script runs migrations first, then starts the insider detection pipeline.
Single entry point to avoid command chaining issues.
"""
print("=" * 60, flush=True)
print("INSIDER DETECTION - ENTRY POINT", flush=True)
print("=" * 60, flush=True)

import sys
import subprocess
from pathlib import Path

# Get project root
PROJECT_ROOT = Path(__file__).parents[2]
print(f"Project root: {PROJECT_ROOT}", flush=True)

# Step 1: Run migrations
print("\n[1/2] Running database migrations...", flush=True)
migration_result = subprocess.run(
    [sys.executable, str(PROJECT_ROOT / "deployment" / "railway" / "run-migrations.py")],
    cwd=str(PROJECT_ROOT)
)

if migration_result.returncode != 0:
    print(f"ERROR: Migrations failed with exit code {migration_result.returncode}", flush=True)
    sys.exit(migration_result.returncode)

print("[1/2] Migrations complete\n", flush=True)

# Step 2: Run insider detection pipeline
print("[2/2] Starting insider detection pipeline...", flush=True)
print("=" * 60, flush=True)

# Import and run the pipeline directly (not subprocess) for better error reporting
sys.path.insert(0, str(PROJECT_ROOT / "src"))

try:
    from scripts.agents.run_insider_detection_pipeline import main
    main()
except Exception as e:
    print(f"ERROR: Pipeline failed: {e}", flush=True)
    import traceback
    traceback.print_exc()
    sys.exit(1)
