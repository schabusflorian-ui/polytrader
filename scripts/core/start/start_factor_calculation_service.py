#!/usr/bin/env python3
"""
Start Factor Calculation Service

Runs the factor calculation service as a standalone process with tiered scheduling.

Usage:
    python scripts/start_factor_calculation_service.py

Configuration (via environment variables):
    FACTOR_TIER1_INTERVAL: Minutes between tier 1 calculations (default: 15)
    FACTOR_TIER2_INTERVAL: Minutes between tier 2 calculations (default: 60)
    FACTOR_TIER1_COUNT: Number of markets in tier 1 (default: 100)
    FACTOR_MIN_LIQUIDITY: Minimum liquidity for tier 2 (default: 100.0)

Railway: On Railway, INFO logs are dropped by default (WARNING only). You will still
    see factor_tier1_run / factor_tier2_run (WARNING) and low_factor_coverage (ERROR).
    Set RAILWAY_LOG_LEVEL=INFO for this service to see full Tier 1/2 completion and
    factor_health_ok logs (this service is low volume, so rate limiting is unlikely).
"""

import asyncio
import os
import sys
from pathlib import Path

# Add project root's src directory to path
# Script is at scripts/core/start/, need to go up 3 levels to project root, then into src
project_root = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.analytics.factors.factor_calculation_service import FactorCalculationService
from polytrader.core.logging import get_logger, setup_logging

# CRITICAL: Initialize logging first, before any loggers are created
# This enables Railway log filtering (drops INFO/DEBUG to prevent rate limiting)
setup_logging()

logger = get_logger(__name__)


async def main():
    """Start the factor calculation service."""
    
    # Configuration from environment
    tier1_interval = int(os.getenv("FACTOR_TIER1_INTERVAL", "15"))
    tier2_interval = int(os.getenv("FACTOR_TIER2_INTERVAL", "60"))
    tier1_count = int(os.getenv("FACTOR_TIER1_COUNT", "100"))
    
    logger.info(
        "starting_factor_calculation_service",
        tier1_interval=tier1_interval,
        tier2_interval=tier2_interval,
        tier1_count=tier1_count
    )
    
    # Create and start service
    service = FactorCalculationService(
        tier1_interval_minutes=tier1_interval,
        tier2_interval_minutes=tier2_interval,
        tier1_market_count=tier1_count
    )
    
    try:
        await service.start()
        
        logger.info("factor_calculation_service_running")
        print("=" * 80)
        print("  Factor Calculation Service Running")
        print("=" * 80)
        print(f"  Tier 1: Top {tier1_count} markets every {tier1_interval} minutes")
        print(f"  Tier 2: All active markets every {tier2_interval} minutes")
        print(f"  Tier 3: Category aggregates every hour")
        print("=" * 80)
        print("\nPress Ctrl+C to stop\n")
        
        # Keep running
        while True:
            await asyncio.sleep(60)
            status = service.get_status()
            logger.debug("service_status", **status)
            
    except KeyboardInterrupt:
        logger.info("shutdown_requested")
        print("\nShutting down gracefully...")
    finally:
        await service.stop()
        logger.info("service_shutdown_complete")
        print("Service stopped.")


if __name__ == "__main__":
    asyncio.run(main())
