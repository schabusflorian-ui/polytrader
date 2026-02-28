#!/usr/bin/env python3
"""
Start paper trading with all operational safeguards.

This script runs:
1. Trading orchestrator (paper trading mode)
2. Position reconciliation monitor (every 5 min)
3. Data staleness monitor (every 30 sec)
4. Kill switch monitoring

All critical safeguards from UPDATED_PRODUCTION_READINESS.md are active.
"""

import asyncio
import os
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path

# IMPORTANT: Set latency-optimized pool sizes BEFORE any database imports
# Paper trading is latency-critical, so we use larger pools than other services
# This ensures we never wait for a connection during trading operations
os.environ.setdefault("DB_SYNC_POOL_SIZE", "5")
os.environ.setdefault("DB_SYNC_MAX_OVERFLOW", "10")
os.environ.setdefault("DB_ASYNC_POOL_SIZE", "5")
os.environ.setdefault("DB_ASYNC_MAX_OVERFLOW", "10")

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger, setup_logging

# CRITICAL: Initialize logging first, before any loggers are created
# This enables Railway log filtering (drops INFO/DEBUG to prevent rate limiting)
setup_logging()

from polytrader.execution.reconciliation_service import reconciliation_monitor_loop
from polytrader.monitoring.data_staleness_monitor import staleness_monitor_loop
from polytrader.orchestration.kill_switch import get_kill_switch
from polytrader.orchestration.trading_loop import TradingOrchestrator

logger = get_logger(__name__)

# Global flag for graceful shutdown
should_stop = False


def signal_handler(signum, frame):
    """Handle shutdown signals gracefully."""
    global should_stop
    logger.info("shutdown_signal_received", signal=signum)
    should_stop = True


async def main():
    """Run paper trading with all monitoring services."""
    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # IMPORTANT: Establish database connection FIRST with retry logic
    # This ensures we wait for PostgreSQL to be ready before any other initialization
    # The retry logic in get_database() will handle Railway startup timing issues
    from polytrader.data.storage.database import get_database
    logger.info("waiting_for_database_connection")
    try:
        db = get_database(verify=True, retry=True, jitter=True)
        logger.info("database_connection_established", pool_status=db.get_pool_status())
    except Exception as e:
        logger.critical("database_unavailable_after_retries", error=str(e))
        print("\n" + "="*80)
        print("  FATAL: Could not connect to database after multiple retries")
        print(f"  Error: {e}")
        print("="*80 + "\n")
        sys.exit(1)

    settings = get_settings()

    # Verify paper trading mode
    if not settings.paper_trading:
        logger.error(
            "paper_trading_mode_required",
            current_mode="LIVE" if settings.is_live_trading() else "UNKNOWN",
            message="This script requires PAPER_TRADING=true in .env"
        )
        sys.exit(1)

    logger.info(
        "paper_trading_starting",
        start_time=datetime.now(timezone.utc).isoformat(),
        execution_mode="PAPER TRADING" if settings.paper_trading else "LIVE",
        environment=settings.environment,
        database_url=settings.get_database_url_safe(),
    )

    # Banner
    print("\n" + "="*80)
    print("  POLYTRADER - PAPER TRADING MODE")
    print("="*80)
    print(f"  Execution Mode: PAPER TRADING (Simulated)")
    print(f"  Environment: {settings.environment}")
    print(f"  Database: {settings.get_database_url_safe()}")
    print(f"  Start Time: {datetime.now(timezone.utc).isoformat()}")
    print("="*80)
    print("\n  Operational Safeguards Active:")
    print("    ✓ Position Reconciliation (every 5 min)")
    print("    ✓ Data Staleness Detection (every 30 sec)")
    print("    ✓ Kill Switch Monitoring")
    print("    ✓ Risk Limits Enforcement")
    print("="*80 + "\n")

    # Initialize orchestrator
    orchestrator = TradingOrchestrator()

    # Check kill switch status at startup
    kill_switch = get_kill_switch()
    if kill_switch.is_active():
        state = kill_switch.get_state()
        logger.critical(
            "kill_switch_active_at_startup",
            message="Kill switch is ACTIVE. Trading will not start.",
            reason=state.activation_reason or "Unknown",
        )
        print("\n⚠️  KILL SWITCH IS ACTIVE - Trading will NOT start")
        print(f"    Reason: {state.activation_reason or 'Unknown'}")
        print("    Deactivate with: polytrader kill-switch deactivate\n")
        return

    try:
        # Start all services concurrently
        logger.info("starting_all_services")

        # Start background monitoring tasks
        reconciliation_task = asyncio.create_task(
            reconciliation_monitor_loop(check_interval=300),  # 5 minutes
            name="position_reconciliation_monitor"
        )

        staleness_task = asyncio.create_task(
            staleness_monitor_loop(check_interval=30),  # 30 seconds
            name="data_staleness_monitor"
        )

        # Start trading orchestrator
        trading_task = asyncio.create_task(
            orchestrator.run(),
            name="trading_orchestrator"
        )

        logger.info(
            "all_services_started",
            services=["trading_orchestrator", "position_reconciliation", "data_staleness_monitor"]
        )

        # Wait for any task to complete (or fail)
        done, pending = await asyncio.wait(
            [reconciliation_task, staleness_task, trading_task],
            return_when=asyncio.FIRST_COMPLETED
        )

        # If any task completed, check for errors
        for task in done:
            if task.exception():
                logger.error(
                    "service_failed",
                    task_name=task.get_name(),
                    error=str(task.exception()),
                    exc_info=task.exception()
                )

        # Cancel remaining tasks
        for task in pending:
            logger.info("cancelling_task", task_name=task.get_name())
            task.cancel()

        # Wait for cancellation
        await asyncio.gather(*pending, return_exceptions=True)

    except KeyboardInterrupt:
        logger.info("keyboard_interrupt_received")
    except Exception as e:
        logger.error("paper_trading_error", error=str(e), exc_info=True)
        raise
    finally:
        logger.info("paper_trading_shutting_down")

        # Shutdown orchestrator
        if hasattr(orchestrator, 'shutdown'):
            await orchestrator.shutdown()

        logger.info("paper_trading_stopped")
        print("\n" + "="*80)
        print("  Paper Trading Stopped")
        print("="*80 + "\n")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\nShutdown complete.")
        sys.exit(0)
