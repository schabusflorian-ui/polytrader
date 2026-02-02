#!/usr/bin/env python3
"""
Parse Paper Trading Log — Health & Signals Per Cycle

Parses the log produced by deploy_all_agents_paper_trading.py and prints
a compact per-cycle report: markets, strategy calls, results (with signals /
empty / None), exceptions, and any signal lines.

Usage:
    python scripts/monitoring/parse_paper_trading_log.py paper_trading_20260130_1417.log
    python scripts/monitoring/parse_paper_trading_log.py --watch paper_trading_20260130_1417.log
    tail -f paper_trading.log | python scripts/monitoring/parse_paper_trading_log.py
"""

import argparse
import re
import sys
from pathlib import Path


def parse_log(stream):
    """Parse log stream; yield (cycle_num, health_dict, signal_lines, cycle_duration_s)."""
    cycle_num = None
    health = {}
    signal_lines = []
    cycle_duration_s = None

    # Patterns
    re_cycle = re.compile(r"^\s*CYCLE\s+(\d+)\s+-\s+(.+)")
    re_health_header = re.compile(r"^.*Signal generation health")
    re_markets = re.compile(
        r"Markets:\s*(\d+)\s+total\s+\|\s+(\d+)\s+with outcomes\s+\|\s+(\d+)\s+without"
    )
    re_strategy_calls = re.compile(
        r"Strategy calls:\s*(\d+)\s+\|\s+results:\s*(\d+)\s+with signals\s+\|\s+(\d+)\s+empty\s+\|\s+(\d+)\s+None"
    )
    re_exceptions = re.compile(r"Exceptions:\s*(\d+)")
    re_exception_sample = re.compile(r"^\s+-\s+(.+)")
    re_signal = re.compile(r"^\s+📶\s+(.+)")
    re_cycle_duration = re.compile(r"Cycle completed in\s+([\d.]+)s")

    for line in stream:
        line_stripped = line.strip()
        # Cycle start — emit previous cycle if any
        m = re_cycle.search(line)
        if m:
            if cycle_num is not None and health:
                yield (cycle_num, health, signal_lines, cycle_duration_s)
            cycle_num = int(m.group(1))
            health = {}
            signal_lines = []
            cycle_duration_s = None
            continue

        # Health block
        if re_health_header.search(line):
            # Next few lines are health lines
            continue
        m = re_markets.search(line)
        if m:
            health["markets_total"] = int(m.group(1))
            health["markets_with_outcomes"] = int(m.group(2))
            health["markets_without_outcomes"] = int(m.group(3))
            continue
        m = re_strategy_calls.search(line)
        if m:
            health["strategy_invocations"] = int(m.group(1))
            health["result_with_signals"] = int(m.group(2))
            health["result_empty_signals"] = int(m.group(3))
            health["result_none"] = int(m.group(4))
            continue
        if re_exceptions.search(line):
            m = re_exceptions.search(line)
            if m:
                health["exceptions"] = int(m.group(1))
            continue
        if re_exception_sample.search(line):
            if "exception_messages" not in health:
                health["exception_messages"] = []
            health.setdefault("exception_messages", []).append(
                re_exception_sample.search(line).group(1).strip()
            )
            continue

        # Signal line (📶)
        if re_signal.search(line):
            signal_lines.append(re_signal.search(line).group(1).strip())
            continue

        # Cycle duration
        m = re_cycle_duration.search(line)
        if m:
            cycle_duration_s = float(m.group(1))
            continue

    if cycle_num is not None and health:
        yield (cycle_num, health, signal_lines, cycle_duration_s)


def print_report(cycles_data, verbose=False):
    """Print a compact table and optional signal lines."""
    if not cycles_data:
        print("No complete cycles found in log.")
        return

    print("\n" + "=" * 100)
    print(" PAPER TRADING LOG — PER-CYCLE HEALTH & SIGNALS")
    print("=" * 100)
    print(
        f"{'Cycle':>5} | {'Mkt✓':>5} | {'Calls':>6} | {'Sig':>4} | {'Empty':>6} | {'None':>4} | {'Exc':>4} | {'Dur(s)':>6} | Status"
    )
    print("-" * 100)

    for cycle_num, health, signal_lines, duration_s in cycles_data:
        mkt_ok = health.get("markets_with_outcomes", 0)
        calls = health.get("strategy_invocations", 0)
        sig = health.get("result_with_signals", 0)
        empty = health.get("result_empty_signals", 0)
        none = health.get("result_none", 0)
        exc = health.get("exceptions", 0)
        dur = f"{duration_s:.1f}" if duration_s is not None else "—"

        if exc > 0:
            status = "❌ exceptions"
        elif sig > 0:
            status = f"✅ {sig} signal(s)"
        elif calls > 0:
            status = "ℹ️  no signals"
        else:
            status = "—"

        print(f"{cycle_num:>5} | {mkt_ok:>5} | {calls:>6} | {sig:>4} | {empty:>6} | {none:>4} | {exc:>4} | {dur:>6} | {status}")

        if verbose and signal_lines:
            for s in signal_lines[:20]:
                print(f"       📶 {s[:85]}")
            if len(signal_lines) > 20:
                print(f"       ... and {len(signal_lines) - 20} more")
    print("=" * 100)
    print(" Mkt✓ = markets with outcomes | Calls = strategy invocations | Sig/Empty/None = result counts | Exc = exceptions")
    print("=" * 100 + "\n")


def main():
    parser = argparse.ArgumentParser(
        description="Parse paper trading log and report health & signals per cycle."
    )
    parser.add_argument(
        "logfile",
        nargs="?",
        type=Path,
        default=None,
        help="Log file path (default: stdin)",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Re-parse log file every 30s (ignored when reading stdin)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Print signal lines under each cycle",
    )
    args = parser.parse_args()

    if args.logfile and not args.logfile.exists():
        print(f"Error: file not found: {args.logfile}", file=sys.stderr)
        sys.exit(1)

    def do_parse():
        if args.logfile:
            with open(args.logfile, "r", encoding="utf-8", errors="replace") as f:
                cycles = list(parse_log(f))
        else:
            cycles = list(parse_log(sys.stdin))
        return cycles

    if args.watch and args.logfile:
        import time

        while True:
            cycles = do_parse()
            print_report(cycles, verbose=args.verbose)
            print(f"(Next refresh in 30s — Ctrl+C to stop)")
            time.sleep(30)
    else:
        cycles = do_parse()
        print_report(cycles, verbose=args.verbose)


if __name__ == "__main__":
    main()
