#!/usr/bin/env python3
"""
Real-time deployment monitoring dashboard.

Watches for signals and trades in real-time, displays status updates.

Usage:
    python3 scripts/watch_deployment.py
"""

import sys
import time
import json
from pathlib import Path
from datetime import datetime
from collections import deque

# ANSI colors
GREEN = '\033[0;32m'
YELLOW = '\033[1;33m'
RED = '\033[0;31m'
BLUE = '\033[0;34m'
MAGENTA = '\033[0;35m'
CYAN = '\033[0;36m'
BOLD = '\033[1m'
NC = '\033[0m'  # No Color


class DeploymentMonitor:
    """Monitor deployment in real-time."""
    
    def __init__(self):
        self.signals_file = Path("signals_detected.jsonl")
        self.trades_file = Path("paper_trades.jsonl")
        self.monitor_log = Path("signal_monitor.log")
        self.trading_log = Path("paper_trading.log")
        
        self.signals_count = 0
        self.trades_count = 0
        self.last_signal_time = None
        self.last_trade_time = None
        self.start_time = datetime.now()
        
        self.recent_signals = deque(maxlen=5)
        self.recent_trades = deque(maxlen=5)
    
    def count_lines(self, filepath: Path) -> int:
        """Count lines in a file."""
        if not filepath.exists():
            return 0
        try:
            with open(filepath) as f:
                return sum(1 for _ in f)
        except Exception:
            return 0
    
    def get_latest_entry(self, filepath: Path) -> dict:
        """Get the last entry from a JSONL file."""
        if not filepath.exists():
            return None
        try:
            with open(filepath) as f:
                lines = f.readlines()
                if lines:
                    return json.loads(lines[-1])
        except Exception:
            pass
        return None
    
    def format_market_question(self, question: str, max_len: int = 50) -> str:
        """Format market question for display."""
        if len(question) > max_len:
            return question[:max_len-3] + "..."
        return question
    
    def check_processes(self) -> dict:
        """Check if monitoring and trading processes are running."""
        import subprocess
        
        try:
            monitor_running = subprocess.run(
                ["pgrep", "-f", "monitor_signals_continuous"],
                capture_output=True,
                text=True
            ).returncode == 0
        except Exception:
            monitor_running = False
        
        try:
            trading_running = subprocess.run(
                ["pgrep", "-f", "paper_trading_simulator"],
                capture_output=True,
                text=True
            ).returncode == 0
        except Exception:
            trading_running = False
        
        return {
            "monitor": monitor_running,
            "trading": trading_running,
        }
    
    def print_header(self):
        """Print dashboard header."""
        print(f"\n{BOLD}{'='*80}{NC}")
        print(f"{BOLD}{CYAN}  VALUE HUNTER DEPLOYMENT - LIVE MONITORING{NC}")
        print(f"{BOLD}{'='*80}{NC}\n")
    
    def print_status(self):
        """Print current status."""
        # Update counts
        self.signals_count = self.count_lines(self.signals_file)
        self.trades_count = self.count_lines(self.trades_file)
        
        # Get latest entries
        latest_signal = self.get_latest_entry(self.signals_file)
        latest_trade = self.get_latest_entry(self.trades_file)
        
        if latest_signal:
            self.last_signal_time = latest_signal.get("timestamp")
        if latest_trade:
            self.last_trade_time = latest_trade.get("entry_time")
        
        # Check processes
        processes = self.check_processes()
        
        # Clear screen
        print("\033[2J\033[H", end="")
        
        self.print_header()
        
        # Runtime
        runtime = datetime.now() - self.start_time
        runtime_str = str(runtime).split('.')[0]  # Remove microseconds
        print(f"{BOLD}Runtime:{NC} {runtime_str}\n")
        
        # Process status
        print(f"{BOLD}{'─'*80}{NC}")
        print(f"{BOLD}PROCESS STATUS{NC}")
        print(f"{BOLD}{'─'*80}{NC}")
        
        monitor_status = f"{GREEN}✓ RUNNING{NC}" if processes["monitor"] else f"{RED}✗ STOPPED{NC}"
        trading_status = f"{GREEN}✓ RUNNING{NC}" if processes["trading"] else f"{RED}✗ STOPPED{NC}"
        
        print(f"Signal Monitor:  {monitor_status}")
        print(f"Paper Trading:   {trading_status}\n")
        
        # Signals status
        print(f"{BOLD}{'─'*80}{NC}")
        print(f"{BOLD}SIGNALS{NC}")
        print(f"{BOLD}{'─'*80}{NC}")
        
        if self.signals_count == 0:
            print(f"{YELLOW}⏳ Waiting for first signal...{NC}")
            print(f"   Monitoring system scans markets every 5 minutes")
        else:
            print(f"{GREEN}✓{NC} Total Signals: {BOLD}{self.signals_count}{NC}")
            if self.last_signal_time:
                print(f"   Last Signal: {self.last_signal_time}")
            
            if latest_signal:
                print(f"\n   {CYAN}Latest Signal:{NC}")
                print(f"   Market: {self.format_market_question(latest_signal.get('market_question', 'N/A'))}")
                print(f"   Category: {latest_signal.get('category', 'N/A')}")
                
                # Show which strategies generated signals
                for strategy, result in latest_signal.get("strategies", {}).items():
                    if result.get("signals", 0) > 0:
                        print(f"   - {strategy}: {result['signals']} signal(s), conf={result.get('confidence', 0):.2f}")
        
        print()
        
        # Trades status
        print(f"{BOLD}{'─'*80}{NC}")
        print(f"{BOLD}PAPER TRADES{NC}")
        print(f"{BOLD}{'─'*80}{NC}")
        
        if self.trades_count == 0:
            if self.signals_count == 0:
                print(f"{YELLOW}⏳ Waiting for signals first...{NC}")
            else:
                print(f"{YELLOW}⏳ Waiting for trade conditions...{NC}")
                print(f"   {self.signals_count} signal(s) detected but not meeting entry criteria yet")
        else:
            print(f"{GREEN}✓{NC} Total Trades: {BOLD}{self.trades_count}{NC}")
            if self.last_trade_time:
                print(f"   Last Trade: {self.last_trade_time}")
            
            if latest_trade:
                print(f"\n   {CYAN}Latest Trade:{NC}")
                print(f"   ID: {latest_trade.get('trade_id', 'N/A')}")
                print(f"   Strategy: {latest_trade.get('strategy', 'N/A')}")
                print(f"   Direction: {latest_trade.get('direction', 'N/A')}")
                print(f"   Entry Price: ${latest_trade.get('entry_price', 0):.3f}")
                print(f"   Size: ${latest_trade.get('size', 0):.2f}")
                print(f"   Status: {latest_trade.get('status', 'N/A')}")
                
                if latest_trade.get('status') == 'closed' and latest_trade.get('pnl') is not None:
                    pnl = latest_trade['pnl']
                    pnl_color = GREEN if pnl > 0 else RED
                    print(f"   PnL: {pnl_color}${pnl:+.2f}{NC}")
        
        print()
        
        # Files
        print(f"{BOLD}{'─'*80}{NC}")
        print(f"{BOLD}DATA FILES{NC}")
        print(f"{BOLD}{'─'*80}{NC}")
        print(f"Signals: {self.signals_file} ({self.signals_count} entries)")
        print(f"Trades:  {self.trades_file} ({self.trades_count} entries)")
        print(f"Monitor Log: {self.monitor_log}")
        print(f"Trading Log: {self.trading_log}\n")
        
        # Instructions
        print(f"{BOLD}{'─'*80}{NC}")
        print(f"{BOLD}COMMANDS{NC}")
        print(f"{BOLD}{'─'*80}{NC}")
        print(f"View signals:     {CYAN}tail -f signals_detected.jsonl{NC}")
        print(f"View trades:      {CYAN}tail -f paper_trades.jsonl{NC}")
        print(f"Monitor log:      {CYAN}tail -f signal_monitor.log{NC}")
        print(f"Trading log:      {CYAN}tail -f paper_trading.log{NC}")
        print(f"Analyze data:     {CYAN}python3 scripts/analyze_learnings.py{NC}")
        print(f"\n{YELLOW}Press Ctrl+C to exit{NC}")
        print(f"{BOLD}{'─'*80}{NC}\n")
    
    def run(self):
        """Run monitoring loop."""
        try:
            while True:
                self.print_status()
                time.sleep(5)  # Update every 5 seconds
        except KeyboardInterrupt:
            print(f"\n\n{BOLD}Monitoring stopped.{NC}\n")


def main():
    """Main entry point."""
    monitor = DeploymentMonitor()
    monitor.run()


if __name__ == "__main__":
    main()
