"""
Lifecycle management for system startup and shutdown.

Handles graceful startup, shutdown, and health monitoring.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Optional

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


class SystemState(str, Enum):
    """System lifecycle states."""

    INITIALIZING = "initializing"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    ERROR = "error"


class LifecycleManager:
    """Manages system lifecycle: startup, shutdown, and health checks."""

    def __init__(self, database: Optional[Database] = None) -> None:
        """Initialize lifecycle manager.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()
        self.state = SystemState.INITIALIZING
        self.start_time: Optional[datetime] = None
        self.shutdown_callbacks: list[Callable[[], Any]] = []
        self.startup_callbacks: list[Callable[[], Any]] = []
        self._health_checks: dict[str, Callable[[], bool]] = {}
        self._lock = asyncio.Lock()

    async def startup(self) -> None:
        """Perform system startup sequence."""
        async with self._lock:
            if self.state != SystemState.INITIALIZING:
                logger.warning("startup_already_called", current_state=self.state.value)
                return

            self.state = SystemState.STARTING
            logger.info("system_startup_started")

        try:
            # Run startup callbacks
            for callback in self.startup_callbacks:
                try:
                    if asyncio.iscoroutinefunction(callback):
                        await callback()
                    else:
                        await asyncio.to_thread(callback)
                except Exception as e:
                    logger.error("startup_callback_failed", error=str(e), exc_info=True)

            # Verify database connectivity
            await self._check_database_health()

            async with self._lock:
                self.state = SystemState.RUNNING
                self.start_time = datetime.now(timezone.utc)

            logger.info("system_startup_completed", start_time=self.start_time.isoformat())

        except Exception as e:
            async with self._lock:
                self.state = SystemState.ERROR
            logger.error("system_startup_failed", error=str(e), exc_info=True)
            raise

    async def shutdown(self, timeout: float = 30.0) -> None:
        """Perform graceful shutdown.

        Args:
            timeout: Maximum time to wait for shutdown in seconds.
        """
        async with self._lock:
            if self.state in (SystemState.STOPPING, SystemState.STOPPED):
                logger.warning("shutdown_already_called", current_state=self.state.value)
                return

            self.state = SystemState.STOPPING
            logger.info("system_shutdown_started")

        try:
            # Run shutdown callbacks in reverse order
            for callback in reversed(self.shutdown_callbacks):
                try:
                    if asyncio.iscoroutinefunction(callback):
                        await asyncio.wait_for(callback(), timeout=timeout / len(self.shutdown_callbacks))
                    else:
                        await asyncio.wait_for(asyncio.to_thread(callback), timeout=timeout / len(self.shutdown_callbacks))
                except asyncio.TimeoutError:
                    logger.warning("shutdown_callback_timeout", callback=str(callback))
                except Exception as e:
                    logger.error("shutdown_callback_failed", error=str(e), exc_info=True)

            async with self._lock:
                self.state = SystemState.STOPPED

            logger.info("system_shutdown_completed")

        except Exception as e:
            async with self._lock:
                self.state = SystemState.ERROR
            logger.error("system_shutdown_failed", error=str(e), exc_info=True)
            raise

    def register_startup_callback(self, callback: Callable[[], Any]) -> None:
        """Register a callback to run during startup.

        Args:
            callback: Callback function (sync or async).
        """
        self.startup_callbacks.append(callback)
        logger.debug("startup_callback_registered", callback=str(callback))

    def register_shutdown_callback(self, callback: Callable[[], Any]) -> None:
        """Register a callback to run during shutdown.

        Args:
            callback: Callback function (sync or async).
        """
        self.shutdown_callbacks.append(callback)
        logger.debug("shutdown_callback_registered", callback=str(callback))

    def register_health_check(self, name: str, check: Callable[[], bool]) -> None:
        """Register a health check.

        Args:
            name: Health check name.
            check: Health check function (sync, returns bool).
        """
        self._health_checks[name] = check
        logger.debug("health_check_registered", name=name)

    async def check_health(self) -> dict[str, Any]:
        """Run all health checks.

        Returns:
            Dictionary with health check results.
        """
        results: dict[str, Any] = {
            "state": self.state.value,
            "uptime_seconds": None,
            "checks": {},
        }

        if self.start_time:
            uptime = (datetime.now(timezone.utc) - self.start_time).total_seconds()
            results["uptime_seconds"] = uptime

        # Run health checks
        for name, check in self._health_checks.items():
            try:
                if asyncio.iscoroutinefunction(check):
                    result = await check()
                else:
                    result = await asyncio.to_thread(check)
                results["checks"][name] = {"healthy": result, "error": None}
            except Exception as e:
                results["checks"][name] = {"healthy": False, "error": str(e)}
                logger.warning("health_check_failed", name=name, error=str(e))

        # Check database health
        db_healthy = await self._check_database_health()
        results["checks"]["database"] = {"healthy": db_healthy, "error": None}

        overall_healthy = all(
            check.get("healthy", False) for check in results["checks"].values()
        ) and self.state == SystemState.RUNNING

        results["healthy"] = overall_healthy

        return results

    async def _check_database_health(self) -> bool:
        """Check database connectivity.

        Returns:
            True if database is healthy.
        """
        try:
            # Simple query to check connectivity
            def _check():
                with self.database.session() as session:
                    from sqlalchemy import text
                    session.execute(text("SELECT 1"))
                return True

            return await asyncio.to_thread(_check)
        except Exception as e:
            logger.error("database_health_check_failed", error=str(e))
            return False

    def get_state(self) -> SystemState:
        """Get current system state.

        Returns:
            Current system state.
        """
        return self.state

    def get_uptime(self) -> Optional[float]:
        """Get system uptime in seconds.

        Returns:
            Uptime in seconds, or None if not started.
        """
        if not self.start_time:
            return None
        return (datetime.now(timezone.utc) - self.start_time).total_seconds()
