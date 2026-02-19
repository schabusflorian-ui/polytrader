#!/usr/bin/env python3
"""
Start Whale Monitoring Service

Runs the whale monitoring service as a standalone async process.
This service handles all whale data processing independently from the trading loop.

Scheduled Tasks:
- Tier 1 (HOT):      Every 2 min  - active whales or open positions
- Tier 2 (WARM):     Every 5 min  - active in last 7 days
- Tier 3 (COLD):     Every 15 min - all other curated whales
- Trade derivation:  Every 5 min  - derive trades from snapshots
- Tier demotion:     Every 15 min - demote inactive whales
- Snapshot collect:  Every 15 min - collect position snapshots
- Leaderboard:       Every 6 hours - discover new whales
- Lifecycle check:   Daily        - validate/remove whales
- Profile updates:   Daily        - update trader profiles

Usage:
    python scripts/core/start/start_whale_monitoring_service.py

Environment Variables:
    WHALE_TIER1_INTERVAL:     Minutes between tier 1 monitoring (default: 2)
    WHALE_TIER2_INTERVAL:     Minutes between tier 2 monitoring (default: 5)
    WHALE_TIER3_INTERVAL:     Minutes between tier 3 monitoring (default: 15)
    WHALE_ALERT_THRESHOLD_USD: Minimum position change for alerts (default: 10000)
    DATABASE_URL:             PostgreSQL connection string

Examples:
    # Default intervals
    python scripts/core/start/start_whale_monitoring_service.py

    # Custom intervals
    WHALE_TIER1_INTERVAL=1 WHALE_TIER2_INTERVAL=3 python scripts/core/start/start_whale_monitoring_service.py
"""

import asyncio
import os
import signal
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.analytics.factors.whale_monitoring_service import (
    WhaleMonitoringService,
)
from polytrader.core.logging import get_logger, setup_logging

# Initialize logging
setup_logging()
logger = get_logger(__name__)


async def main():
    """Start the whale monitoring service."""
    # Configuration from environment
    tier1_interval = int(os.getenv("WHALE_TIER1_INTERVAL", "2"))
    tier2_interval = int(os.getenv("WHALE_TIER2_INTERVAL", "5"))
    tier3_interval = int(os.getenv("WHALE_TIER3_INTERVAL", "15"))
    alert_threshold = float(os.getenv("WHALE_ALERT_THRESHOLD_USD", "10000"))

    logger.info(
        "whale_monitoring_service_config",
        tier1_interval_min=tier1_interval,
        tier2_interval_min=tier2_interval,
        tier3_interval_min=tier3_interval,
        alert_threshold_usd=alert_threshold,
    )

    service = WhaleMonitoringService(
        tier1_interval_minutes=tier1_interval,
        tier2_interval_minutes=tier2_interval,
        tier3_interval_minutes=tier3_interval,
        alert_threshold_usd=alert_threshold,
    )

    # Signal handlers for graceful shutdown
    shutdown_event = asyncio.Event()

    def handle_signal(signum, frame):
        logger.info("shutdown_signal_received", signal=signum)
        shutdown_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    print("=" * 60)
    print("WHALE MONITORING SERVICE")
    print("=" * 60)
    print(f"Tier 1 (HOT) interval:  {tier1_interval} minutes")
    print(f"Tier 2 (WARM) interval: {tier2_interval} minutes")
    print(f"Tier 3 (COLD) interval: {tier3_interval} minutes")
    print(f"Alert threshold:        ${alert_threshold:,.0f}")
    print("=" * 60)

    try:
        await service.start()

        logger.info("whale_monitoring_service_running")
        print("\nService started. Press Ctrl+C to stop.\n")

        # Keep running until shutdown signal
        while service.is_running and not shutdown_event.is_set():
            await asyncio.sleep(60)

            # Log status every minute
            status = service.get_status()
            logger.debug(
                "whale_monitoring_heartbeat",
                uptime_seconds=status.get("uptime_seconds"),
                stats=status.get("stats"),
            )

    except KeyboardInterrupt:
        logger.info("shutdown_requested_keyboard")
    except Exception as e:
        logger.error("whale_monitoring_service_error", error=str(e), exc_info=True)
        raise
    finally:
        await service.stop()
        logger.info("whale_monitoring_service_shutdown_complete")
        print("\nService stopped.")


if __name__ == "__main__":
    asyncio.run(main())
