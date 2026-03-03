"""
Lightweight Health Server for Data Collection Service

Exposes health check endpoints for monitoring WebSocket connection status
and data collection pipeline health from within the data-collection service process.

This allows external monitoring tools to check the actual WebSocket connection status
instead of relying on stats from a different process (API service).
"""

import asyncio
import json
import logging
import time
from typing import Optional

from aiohttp import web
from sqlalchemy import text

from polytrader.data.polymarket.websocket_client import get_websocket_stats
from polytrader.data.storage.database import get_database

logger = logging.getLogger(__name__)


class HealthServer:
    """Lightweight HTTP server for health checks in data-collection service."""

    def __init__(self, port: int = 8001, host: str = "0.0.0.0"):
        """Initialize health server.

        Args:
            port: Port to listen on (default 8001).
            host: Host to bind to (default 0.0.0.0 for Railway).
        """
        self.port = port
        self.host = host
        self.app = web.Application()
        self._setup_routes()
        self._runner: Optional[web.AppRunner] = None
        self._site: Optional[web.TCPSite] = None
        self._start_time = time.time()

    def _setup_routes(self) -> None:
        """Setup HTTP routes."""
        self.app.router.add_get("/health/websocket", self._websocket_health)
        self.app.router.add_get("/health/live", self._liveness)
        self.app.router.add_get("/health", self._overall_health)

    async def _websocket_health(self, request: web.Request) -> web.Response:
        """WebSocket connection health check.

        Returns:
            JSON response with WebSocket stats and connection status.
        """
        try:
            stats = get_websocket_stats()

            # Determine status based on connection state
            if stats["connected"]:
                if stats["connection_failures"] > 5:
                    status = "degraded"
                else:
                    status = "healthy"
            elif stats["total_connects"] == 0:
                status = "unknown"
            else:
                status = "unhealthy"

            response = {
                "ok": True,
                "status": status,
                "connected": stats["connected"],
                "uptime_seconds": stats.get("uptime_seconds"),
                "active_subscriptions": stats["active_subscriptions"],
                "connection_stats": {
                    "total_connects": stats["total_connects"],
                    "total_disconnects": stats["total_disconnects"],
                    "total_reconnects": stats["total_reconnects"],
                    "connection_failures": stats["connection_failures"],
                    "current_reconnect_attempt": stats["current_reconnect_attempt"],
                },
                "message_stats": {
                    "received": stats["messages_received"],
                    "sent": stats["messages_sent"],
                    "errors": stats["message_errors"],
                },
                "service": "data-collection",
            }

            return web.json_response(response)

        except Exception as e:
            logger.error(f"websocket_health_check_error: {e}", exc_info=True)
            return web.json_response(
                {"ok": False, "error": str(e), "service": "data-collection"},
                status=500,
            )

    async def _liveness(self, request: web.Request) -> web.Response:
        """Kubernetes-style liveness probe.

        Returns:
            200 if service is alive, 503 otherwise.
        """
        try:
            # Simple database connectivity check
            database = get_database()
            with database.session() as session:
                session.execute(text("SELECT 1"))

            return web.json_response({"alive": True, "service": "data-collection"})

        except Exception as e:
            logger.error(f"liveness_check_failed: {e}", exc_info=True)
            return web.json_response(
                {"alive": False, "error": str(e), "service": "data-collection"},
                status=503,
            )

    def _check_data_freshness(self) -> dict:
        """Check OHLCV data freshness.

        Returns dict with freshness status. Data older than 30 minutes
        is considered stale — the pipeline is likely broken.

        Age is computed in SQL to avoid timezone mismatches between the
        DB server and Python process.
        """
        try:
            database = get_database()
            with database.session() as session:
                row = session.execute(
                    text(
                        "SELECT MAX(timestamp), "
                        "EXTRACT(EPOCH FROM (NOW() - MAX(timestamp))) / 60.0 AS age_minutes "
                        "FROM ohlcv_bars WHERE timeframe = '5m'"
                    )
                ).fetchone()

            if not row or not row[0] or row[1] is None:
                return {"status": "unknown", "latest_bar": None, "age_minutes": None}

            latest = row[0]
            age_minutes = round(float(row[1]), 1)

            if age_minutes <= 30:
                status = "fresh"
            elif age_minutes <= 120:
                status = "stale"
            else:
                status = "dead"

            return {
                "status": status,
                "latest_bar": str(latest),
                "age_minutes": age_minutes,
            }

        except Exception as e:
            logger.error(f"data_freshness_check_error: {e}")
            return {"status": "error", "error": str(e)}

    async def _overall_health(self, request: web.Request) -> web.Response:
        """Overall health check combining all components.

        Returns:
            JSON response with overall health status.
        """
        try:
            # Check database
            database = get_database()
            with database.session() as session:
                session.execute(text("SELECT 1"))
            database_healthy = True
        except Exception as e:
            logger.error(f"database_check_failed: {e}", exc_info=True)
            database_healthy = False

        # Check WebSocket
        ws_stats = get_websocket_stats()
        websocket_healthy = ws_stats["connected"]

        # Check data freshness (most important for catching silent pipeline failures)
        data_freshness = self._check_data_freshness()
        data_flowing = data_freshness["status"] == "fresh"

        # Determine overall status
        # Data freshness is critical — healthy WebSocket + stale data = broken pipeline
        if database_healthy and websocket_healthy and data_flowing:
            overall_status = "healthy"
        elif database_healthy and data_flowing:
            overall_status = "degraded"
        elif database_healthy and websocket_healthy:
            overall_status = "degraded"  # Connected but data not flowing
        else:
            overall_status = "unhealthy"

        uptime = time.time() - self._start_time

        response = {
            "ok": True,
            "status": overall_status,
            "service": "data-collection",
            "uptime_seconds": uptime,
            "components": {
                "database": "healthy" if database_healthy else "unhealthy",
                "websocket": "healthy" if websocket_healthy else "unhealthy",
                "data_freshness": data_freshness["status"],
            },
            "data_freshness": data_freshness,
            "websocket_stats": {
                "connected": ws_stats["connected"],
                "active_subscriptions": ws_stats["active_subscriptions"],
                "messages_received": ws_stats["messages_received"],
            },
        }

        return web.json_response(response)

    async def start(self) -> None:
        """Start the health server."""
        self._runner = web.AppRunner(self.app)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, self.host, self.port)
        await self._site.start()
        logger.info(
            "health_server_started",
            host=self.host,
            port=self.port,
            endpoints=["/health", "/health/websocket", "/health/live"],
        )

    async def stop(self) -> None:
        """Stop the health server."""
        if self._site:
            await self._site.stop()
        if self._runner:
            await self._runner.cleanup()
        logger.info("health_server_stopped")


async def run_health_server(port: int = 8001, host: str = "0.0.0.0") -> HealthServer:
    """Run the health server.

    Args:
        port: Port to listen on.
        host: Host to bind to.

    Returns:
        Running HealthServer instance.
    """
    server = HealthServer(port=port, host=host)
    await server.start()
    return server
