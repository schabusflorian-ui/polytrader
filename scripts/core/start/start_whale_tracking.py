#!/usr/bin/env python3
"""
Start continuous whale position tracking.

This service runs in the background and periodically:
- Collects whale positions (every 6 hours)
- Calculates flow metrics (every 5 minutes)  
- Calculates trader performance (daily at midnight)
- Generates factor scores (hourly)

Usage:
    python3 scripts/start_whale_tracking.py
    
    # With custom intervals:
    python3 scripts/start_whale_tracking.py --whale-interval 3600 --flow-interval 300

Configuration:
    Whale addresses should be configured in: config/whale_addresses.txt
    One address per line, lines starting with # are comments.
"""

import argparse
import os
import subprocess
import sys
import time
from datetime import datetime, time as dt_time, timezone
from pathlib import Path
from threading import Event
from typing import Optional
import schedule

# Project root: scripts/core/start/start_whale_tracking.py -> 4 parents to repo root
_project_root = Path(__file__).resolve().parent.parent.parent.parent
# Add src to path
sys.path.insert(0, str(_project_root / "src"))

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class WhaleTrackingService:
    """Continuous whale tracking and data collection service."""
    
    def __init__(
        self,
        whale_addresses_file: Optional[str] = None,
        whale_interval_seconds: int = 21600,  # 6 hours
        flow_interval_seconds: int = 300,  # 5 minutes
        performance_time: str = "00:00",  # Midnight UTC
        factors_interval_seconds: int = 3600,  # 1 hour
    ):
        """Initialize whale tracking service.
        
        Args:
            whale_addresses_file: Path to file with whale addresses
            whale_interval_seconds: How often to collect whale positions (default: 6 hours)
            flow_interval_seconds: How often to calculate flow metrics (default: 5 minutes)
            performance_time: Time to calculate daily performance (HH:MM UTC)
            factors_interval_seconds: How often to generate factors (default: 1 hour)
        """
        self.whale_addresses_file = whale_addresses_file or "config/whale_addresses.txt"
        self.whale_interval_seconds = whale_interval_seconds
        self.flow_interval_seconds = flow_interval_seconds
        self.performance_time = performance_time
        self.factors_interval_seconds = factors_interval_seconds
        
        self.stop_event = Event()
        self.stats = {
            "whale_collections": 0,
            "flow_calculations": 0,
            "performance_calculations": 0,
            "factor_generations": 0,
            "errors": 0,
            "started_at": None,
        }
    
    def load_whale_addresses(self) -> list[str]:
        """Load whale addresses from configuration file.
        
        Returns:
            List of whale wallet addresses
        """
        addresses_path = Path(self.whale_addresses_file)
        
        if not addresses_path.exists():
            logger.warning(f"Whale addresses file not found: {addresses_path}")
            logger.warning("Create the file with one wallet address per line")
            return []
        
        addresses = []
        with open(addresses_path) as f:
            for line in f:
                line = line.strip()
                # Skip empty lines and comments
                if line and not line.startswith("#"):
                    addresses.append(line)
        
        logger.info(f"Loaded {len(addresses)} whale addresses from {addresses_path}")
        return addresses
    
    def collect_whale_positions(self):
        """Collect whale positions (called periodically) via app WhalePositionMonitor."""
        try:
            logger.info("Starting whale position collection...")
            script = _project_root / "scripts" / "analysis" / "run_whale_position_snapshots.py"
            if not script.exists():
                logger.warning("Whale snapshot script not found", path=str(script))
                return
            result = subprocess.run(
                [sys.executable, str(script)],
                cwd=str(_project_root),
                env={**os.environ, "PYTHONPATH": str(_project_root) + os.pathsep + str(_project_root / "src")},
                capture_output=True,
                text=True,
                timeout=3600,
            )
            if result.returncode != 0:
                self.stats["errors"] += 1
                logger.error("Whale collection failed", stderr=result.stderr or result.stdout)
                return
            self.stats["whale_collections"] += 1
            logger.info("Whale collection complete", stdout=(result.stdout or "")[:500])
        except subprocess.TimeoutExpired:
            self.stats["errors"] += 1
            logger.error("Whale collection timed out")
        except Exception as e:
            self.stats["errors"] += 1
            logger.error(f"Whale collection failed: {e}", exc_info=True)
    
    def calculate_flow_metrics(self):
        """Calculate flow metrics (called periodically) via OHLCV-based script."""
        try:
            logger.info("Starting flow metrics calculation...")
            script = _project_root / "scripts" / "analysis" / "calculate_flow_metrics_from_ohlcv.py"
            if not script.exists():
                logger.warning("Flow metrics script not found", path=str(script))
                return
            result = subprocess.run(
                [sys.executable, str(script), "--top-n", "100", "--interval", "5", "--lookback", "1"],
                cwd=str(_project_root),
                env={**os.environ, "PYTHONPATH": str(_project_root) + os.pathsep + str(_project_root / "src")},
                capture_output=True,
                text=True,
                timeout=1800,
            )
            if result.returncode != 0:
                self.stats["errors"] += 1
                logger.error("Flow calculation failed", stderr=result.stderr or result.stdout)
                return
            self.stats["flow_calculations"] += 1
            logger.info("Flow calculation complete", stdout=(result.stdout or "")[:500])
        except subprocess.TimeoutExpired:
            self.stats["errors"] += 1
            logger.error("Flow calculation timed out")
        except Exception as e:
            self.stats["errors"] += 1
            logger.error(f"Flow calculation failed: {e}", exc_info=True)
    
    def calculate_trader_performance(self):
        """Calculate trader performance (called daily) via analysis script."""
        try:
            logger.info("Starting daily trader performance calculation...")
            script = _project_root / "scripts" / "analysis" / "calculate_trader_performance.py"
            if not script.exists():
                logger.warning("Trader performance script not found", path=str(script))
                return
            result = subprocess.run(
                [sys.executable, str(script)],
                cwd=str(_project_root),
                env={**os.environ, "PYTHONPATH": str(_project_root) + os.pathsep + str(_project_root / "src")},
                capture_output=True,
                text=True,
                timeout=1800,
            )
            if result.returncode != 0:
                self.stats["errors"] += 1
                logger.error("Performance calculation failed", stderr=result.stderr or result.stdout)
                return
            self.stats["performance_calculations"] += 1
            logger.info("Performance calculation complete", stdout=(result.stdout or "")[:500])
        except subprocess.TimeoutExpired:
            self.stats["errors"] += 1
            logger.error("Performance calculation timed out")
        except Exception as e:
            self.stats["errors"] += 1
            logger.error(f"Performance calculation failed: {e}", exc_info=True)
    
    def calculate_market_success(self):
        """Calculate market success metrics (called hourly) via analysis script."""
        try:
            logger.info("Starting market success metrics calculation...")
            script = _project_root / "scripts" / "analysis" / "calculate_market_success_metrics.py"
            if not script.exists():
                logger.warning("Market success script not found", path=str(script))
                return
            result = subprocess.run(
                [sys.executable, str(script), "--top-n", "100", "--lookback", "30"],
                cwd=str(_project_root),
                env={**os.environ, "PYTHONPATH": str(_project_root) + os.pathsep + str(_project_root / "src")},
                capture_output=True,
                text=True,
                timeout=1800,
            )
            if result.returncode != 0:
                self.stats["errors"] += 1
                logger.error("Market success calculation failed", stderr=result.stderr or result.stdout)
                return
            logger.info("Market success calculation complete", stdout=(result.stdout or "")[:500])
        except subprocess.TimeoutExpired:
            self.stats["errors"] += 1
            logger.error("Market success calculation timed out")
        except Exception as e:
            self.stats["errors"] += 1
            logger.error(f"Market success calculation failed: {e}", exc_info=True)
    
    def generate_factors(self):
        """Generate factor scores (called periodically). Stubbed until populate_agent04_factors exists."""
        try:
            script = _project_root / "scripts" / "analysis" / "populate_agent04_factors.py"
            if not script.exists():
                logger.debug("Factor script not found (populate_agent04_factors); skipping factor generation")
                return
            logger.info("Starting factor generation...")
            result = subprocess.run(
                [sys.executable, str(script)],
                cwd=str(_project_root),
                env={**os.environ, "PYTHONPATH": str(_project_root) + os.pathsep + str(_project_root / "src")},
                capture_output=True,
                text=True,
                timeout=1800,
            )
            if result.returncode != 0:
                self.stats["errors"] += 1
                logger.error("Factor generation failed", stderr=result.stderr or result.stdout)
                return
            self.stats["factor_generations"] += 1
            logger.info("Factor generation complete", stdout=(result.stdout or "")[:500])
        except subprocess.TimeoutExpired:
            self.stats["errors"] += 1
            logger.error("Factor generation timed out")
        except Exception as e:
            self.stats["errors"] += 1
            logger.error(f"Factor generation failed: {e}", exc_info=True)
    
    def print_stats(self):
        """Print service statistics."""
        uptime = ""
        if self.stats["started_at"]:
            elapsed = datetime.now(timezone.utc) - self.stats["started_at"]
            hours = elapsed.total_seconds() / 3600
            uptime = f"{hours:.1f}h"
        
        logger.info(
            "whale_tracking_stats",
            uptime=uptime,
            whale_collections=self.stats["whale_collections"],
            flow_calculations=self.stats["flow_calculations"],
            performance_calculations=self.stats["performance_calculations"],
            factor_generations=self.stats["factor_generations"],
            errors=self.stats["errors"],
        )
    
    def start(self):
        """Start the whale tracking service."""
        logger.info("="*70)
        logger.info("WHALE TRACKING SERVICE STARTING")
        logger.info("="*70)
        logger.info(f"Whale collection interval: {self.whale_interval_seconds}s")
        logger.info(f"Flow metrics interval: {self.flow_interval_seconds}s")
        logger.info(f"Performance calculation time: {self.performance_time} UTC")
        logger.info(f"Factor generation interval: {self.factors_interval_seconds}s")
        logger.info(f"Whale addresses file: {self.whale_addresses_file}")
        logger.info("="*70)
        
        self.stats["started_at"] = datetime.now(timezone.utc)
        
        # Schedule periodic tasks
        # Whale positions every N hours
        schedule.every(self.whale_interval_seconds).seconds.do(self.collect_whale_positions)
        
        # Flow metrics every N minutes
        schedule.every(self.flow_interval_seconds).seconds.do(self.calculate_flow_metrics)
        
        # Performance calculation daily at specified time
        schedule.every().day.at(self.performance_time).do(self.calculate_trader_performance)
        
        # Factor generation every N hours
        schedule.every(self.factors_interval_seconds).seconds.do(self.generate_factors)
        
        # Stats printing every hour
        schedule.every(3600).seconds.do(self.print_stats)
        
        # Run initial collection immediately
        logger.info("Running initial data collection...")
        self.collect_whale_positions()
        self.calculate_flow_metrics()
        self.generate_factors()
        
        # Main loop
        logger.info("Entering main service loop...")
        try:
            while not self.stop_event.is_set():
                schedule.run_pending()
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Received shutdown signal")
        finally:
            self.stop()
    
    def stop(self):
        """Stop the whale tracking service."""
        logger.info("Stopping whale tracking service...")
        self.stop_event.set()
        self.print_stats()
        logger.info("Whale tracking service stopped")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Whale tracking continuous service")
    parser.add_argument(
        "--whale-addresses",
        type=str,
        help="Path to whale addresses file (default: config/whale_addresses.txt)",
    )
    parser.add_argument(
        "--whale-interval",
        type=int,
        default=21600,  # 6 hours
        help="Whale collection interval in seconds (default: 21600 = 6 hours)",
    )
    parser.add_argument(
        "--flow-interval",
        type=int,
        default=300,  # 5 minutes
        help="Flow metrics interval in seconds (default: 300 = 5 minutes)",
    )
    parser.add_argument(
        "--performance-time",
        type=str,
        default="00:00",
        help="Daily performance calculation time HH:MM UTC (default: 00:00)",
    )
    parser.add_argument(
        "--factors-interval",
        type=int,
        default=3600,  # 1 hour
        help="Factor generation interval in seconds (default: 3600 = 1 hour)",
    )
    
    args = parser.parse_args()
    
    # Create service
    service = WhaleTrackingService(
        whale_addresses_file=args.whale_addresses,
        whale_interval_seconds=args.whale_interval,
        flow_interval_seconds=args.flow_interval,
        performance_time=args.performance_time,
        factors_interval_seconds=args.factors_interval,
    )
    
    # Start service
    service.start()


if __name__ == "__main__":
    main()
