#!/usr/bin/env python3
"""
Start the Polymarket Intelligence Service standalone.

This runs the continuous intelligence service that:
- Discovers and tracks all Polymarket markets
- Analyzes market quality, liquidity, and patterns
- Detects trading opportunities and anomalies
- Updates intelligence cache for agent access
"""

import asyncio
import signal
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.orchestration.events import EventBus
from polytrader.data.intelligence.orchestrator import IntelligenceOrchestrator

# CRITICAL: Initialize logging first, before any loggers are created
# This enables Railway log filtering (drops INFO/DEBUG to prevent rate limiting)
setup_logging()

logger = get_logger(__name__)

# Global orchestrator for signal handling
orchestrator = None


def signal_handler(signum, frame):
    """Handle shutdown signals."""
    logger.info("shutdown_signal_received", signal=signum)
    if orchestrator:
        asyncio.create_task(orchestrator.stop())
    sys.exit(0)


async def main():
    """Run the intelligence service."""
    global orchestrator
    
    logger.info("starting_intelligence_service")
    
    # Initialize components
    database = get_database()
    event_bus = EventBus()
    
    # Create intelligence orchestrator
    orchestrator = IntelligenceOrchestrator(
        database=database,
        event_bus=event_bus,
    )
    
    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    try:
        # Start the service
        logger.info("intelligence_service_starting")
        print("🔴 Starting Polymarket Intelligence Service...")
        print("=" * 60)
        
        await orchestrator.start()
        
        print("✅ Intelligence Service running!")
        print(f"📊 Tracking markets and generating intelligence...")
        print(f"🌐 View in frontend: http://localhost:5173")
        print(f"📡 API available at: http://localhost:8000/api/intelligence/continuous/stats")
        print("=" * 60)
        print("Press Ctrl+C to stop\n")
        
        # Keep running
        while True:
            await asyncio.sleep(60)
            
            # Print periodic status
            logger.info("intelligence_service_running")
            
    except KeyboardInterrupt:
        logger.info("intelligence_service_interrupted")
        print("\n🛑 Stopping Intelligence Service...")
        await orchestrator.stop()
        print("✅ Service stopped")
    except Exception as e:
        logger.error("intelligence_service_error", error=str(e), exc_info=True)
        print(f"❌ Error: {e}")
        if orchestrator:
            await orchestrator.stop()
        raise


if __name__ == "__main__":
    asyncio.run(main())
# Deployment trigger: Sat Feb 21 10:30:59 CET 2026
