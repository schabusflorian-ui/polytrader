#!/usr/bin/env python3
"""
Main entry point for running the Polytrader trading system.

Starts the orchestration layer and runs the main trading loop.
"""

from __future__ import annotations

import asyncio
import signal
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging
from polytrader.orchestration import TradingOrchestrator

# Global orchestrator instance for signal handling
orchestrator: TradingOrchestrator | None = None
shutdown_event: asyncio.Event | None = None


def signal_handler(signum: int, frame: any) -> None:  # type: ignore[type-arg]
    """Handle shutdown signals.

    Args:
        signum: Signal number.
        frame: Current stack frame.
    """
    print(f"\nReceived signal {signum}, shutting down...")
    if shutdown_event:
        shutdown_event.set()


async def main() -> None:
    """Main entry point."""
    global orchestrator, shutdown_event

    # Setup logging
    setup_logging()

    # Create shutdown event
    shutdown_event = asyncio.Event()

    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # Create orchestrator
    orchestrator = TradingOrchestrator()

    # Create task to monitor shutdown event
    async def monitor_shutdown():
        await shutdown_event.wait()
        await orchestrator.stop()

    # Start shutdown monitor
    shutdown_task = asyncio.create_task(monitor_shutdown())

    try:
        # Run orchestrator
        await orchestrator.run()
    except KeyboardInterrupt:
        print("\nShutting down...")
    except Exception as e:
        print(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        # Cancel shutdown monitor
        shutdown_task.cancel()
        try:
            await shutdown_task
        except asyncio.CancelledError:
            pass


if __name__ == "__main__":
    asyncio.run(main())
