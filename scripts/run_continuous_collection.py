#!/usr/bin/env python3
"""
Continuous data collection loop.

Runs collection every N minutes to build up historical OHLCV data.
"""

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def run_collection(trades: int, interval: str):
    """Run a single collection cycle."""
    import subprocess
    
    script_path = Path(__file__).parent / "collect_trades_to_db.py"
    cmd = [
        "python3",
        str(script_path),
        "--trades", str(trades),
        "--interval", interval,
    ]
    
    logger.info("collection_starting", trades=trades, interval=interval)
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if result.returncode == 0:
        logger.info("collection_success")
        # Print last few lines of output
        lines = result.stdout.strip().split('\n')
        for line in lines[-10:]:
            if line.strip():
                print(line)
    else:
        logger.error("collection_failed", error=result.stderr)
        print(f"Error: {result.stderr}")
    
    return result.returncode == 0


def main():
    parser = argparse.ArgumentParser(description="Continuous data collection")
    parser.add_argument(
        "--trades",
        type=int,
        default=50000,
        help="Number of trades to collect per cycle (default: 50000)",
    )
    parser.add_argument(
        "--interval",
        choices=["1m", "5m", "15m", "1h"],
        default="5m",
        help="OHLCV bar interval (default: 5m)",
    )
    parser.add_argument(
        "--sleep",
        type=int,
        default=300,
        help="Seconds to sleep between collections (default: 300 = 5 minutes)",
    )
    parser.add_argument(
        "--max-cycles",
        type=int,
        default=0,
        help="Maximum number of cycles (0 = infinite, default: 0)",
    )
    
    args = parser.parse_args()
    
    print("=" * 80)
    print("CONTINUOUS DATA COLLECTION")
    print("=" * 80)
    print(f"Trades per cycle: {args.trades}")
    print(f"OHLCV interval: {args.interval}")
    print(f"Sleep between cycles: {args.sleep}s")
    print(f"Max cycles: {'infinite' if args.max_cycles == 0 else args.max_cycles}")
    print("=" * 80)
    print("\nPress Ctrl+C to stop gracefully\n")
    
    cycle = 0
    try:
        while True:
            cycle += 1
            print(f"\n{'='*80}")
            print(f"CYCLE {cycle} - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"{'='*80}\n")
            
            success = run_collection(args.trades, args.interval)
            
            if args.max_cycles > 0 and cycle >= args.max_cycles:
                logger.info("max_cycles_reached", cycles=cycle)
                print(f"\n✓ Completed {cycle} cycles")
                break
            
            if success:
                print(f"\n✓ Cycle {cycle} complete. Sleeping {args.sleep}s...")
                print(f"Next collection at: {datetime.now().strftime('%H:%M:%S')}")
                time.sleep(args.sleep)
            else:
                print(f"\n✗ Cycle {cycle} failed. Retrying in 60s...")
                time.sleep(60)
    
    except KeyboardInterrupt:
        print(f"\n\n{'='*80}")
        print(f"STOPPED - Completed {cycle} cycles")
        print(f"{'='*80}\n")
        logger.info("collection_stopped", cycles=cycle)


if __name__ == "__main__":
    main()
