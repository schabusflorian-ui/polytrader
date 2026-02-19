#!/usr/bin/env python3
"""
Railway Backtest Entry Point.

Dispatches to either:
- Research pipeline (BACKTEST_RUN_MODE=research)
- Q4 2024 backtest (BACKTEST_RUN_MODE=q4 or default)

Set BACKTEST_RUN_MODE environment variable in Railway dashboard to control.
"""

import os
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))


def main():
    mode = os.environ.get("BACKTEST_RUN_MODE", "q4").lower()

    print(f"=" * 80)
    print(f"RAILWAY BACKTEST DISPATCHER")
    print(f"=" * 80)
    print(f"Mode: {mode}")
    print(f"=" * 80)

    if mode == "research":
        print("\nLaunching RESEARCH PIPELINE...")
        print("Reading config from RESEARCH_* environment variables")
        print()

        # Import and run research pipeline
        from polytrader.core.logging import setup_logging
        setup_logging()

        # Import the research module's main function
        scripts_dir = Path(__file__).parent.parent
        research_script = scripts_dir / "research" / "run_research_railway.py"

        if not research_script.exists():
            print(f"ERROR: Research script not found at {research_script}")
            sys.exit(1)

        # Execute research script
        exec(open(research_script).read())

    elif mode == "q4":
        print("\nLaunching Q4 2024 BACKTEST...")
        print()

        # Import and run Q4 backtest
        q4_script = Path(__file__).parent / "run_q4_2024_backtest.py"

        if not q4_script.exists():
            print(f"ERROR: Q4 backtest script not found at {q4_script}")
            sys.exit(1)

        # Execute Q4 script
        exec(open(q4_script).read())

    else:
        print(f"\nERROR: Unknown mode '{mode}'")
        print("Valid modes: research, q4")
        sys.exit(1)


if __name__ == "__main__":
    main()
