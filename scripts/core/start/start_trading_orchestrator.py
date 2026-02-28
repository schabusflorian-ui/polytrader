#!/usr/bin/env python3
"""
Start the trading orchestrator for continuous trading.

This script initializes and runs the trading loop continuously.
"""

import asyncio
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.orchestration.trading_loop import TradingOrchestrator

# Initialize logging with proper level from settings
setup_logging()
logger = get_logger(__name__)

# Global flag for graceful shutdown
should_stop = False


def signal_handler(signum, frame):
    """Handle shutdown signals gracefully."""
    global should_stop
    logger.info("shutdown_signal_received", signal=signum)
    should_stop = True


async def main():
    """Run the trading orchestrator."""
    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    logger.info(
        "trading_orchestrator_starting",
        start_time=datetime.now(timezone.utc).isoformat(),
        version="1.0.0",
    )
    
    # Initialize orchestrator
    orchestrator = TradingOrchestrator()
    
    try:
        # Start the orchestrator
        await orchestrator.run()
        
    except KeyboardInterrupt:
        logger.info("keyboard_interrupt_received")
    except Exception as e:
        logger.error("trading_orchestrator_error", error=str(e), exc_info=True)
        raise
    finally:
        logger.info("trading_orchestrator_shutting_down")
        # Cleanup
        if hasattr(orchestrator, 'shutdown'):
            await orchestrator.shutdown()
        logger.info("trading_orchestrator_stopped")


if __name__ == "__main__":
    asyncio.run(main())
